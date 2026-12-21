"""The code runner for "write the code" challenges (PRD §9.2).

The player's code runs in a separate Python process, in a temporary folder, with a
time limit. Inputs come from the problem's visible examples, its edge cases, random
tests, and one large input that only an efficient solution finishes in time. Expected
answers are computed by running the problem's model solution here, in the game, so
nothing is stored by hand.

Isolation is about safety from mistakes, not from attackers: it's the player's own
code on their own machine. The child process gets no network (the socket module is
disabled), runs in a throwaway folder, and is killed if it runs too long.
"""
from __future__ import annotations

import copy
import json
import os
import subprocess
import sys
import tempfile
import time
from dataclasses import dataclass, field
from typing import Any

from .problems import PROBLEMS, Problem, pyshow

HARNESS = r'''
import json, sys, time, traceback, io, builtins

def _no_net(*a, **k):
    raise PermissionError("the Cipher Wastes have no network")
try:
    import socket
    socket.socket = _no_net
    socket.create_connection = _no_net
except Exception:
    pass
try:
    import resource
    resource.setrlimit(resource.RLIMIT_AS, (1 << 30, 1 << 30))
except Exception:
    pass

def _plain(v):
    if isinstance(v, tuple):
        return [_plain(x) for x in v]
    if isinstance(v, list):
        return [_plain(x) for x in v]
    if isinstance(v, dict):
        return {str(k): _plain(x) for k, x in v.items()}
    if isinstance(v, set):
        return sorted(_plain(x) for x in v)
    return v

def _user_line(tb):
    line = None
    for fr in traceback.extract_tb(tb):
        if fr.filename == "<your code>":
            line = fr.lineno
    return line

spec = json.load(open("tests.json", encoding="utf-8"))
src = open("user.py", encoding="utf-8").read()
out = {"results": [], "printed": ""}
printed = io.StringIO()
real_stdout = sys.stdout
ns = {"__name__": "__solution__"}
pre = {}
if spec.get("prelude"):
    exec(compile(spec["prelude"], "<prelude>", "exec"), pre)
    ns["Node"] = pre["Node"]
try:
    code = compile(src, "<your code>", "exec")
    sys.stdout = printed
    exec(code, ns)
    sys.stdout = real_stdout
except SyntaxError as e:
    sys.stdout = real_stdout
    out["error"] = {"kind": "syntax", "line": e.lineno, "msg": f"SyntaxError: {e.msg}"}
except BaseException as e:
    sys.stdout = real_stdout
    out["error"] = {"kind": "load", "line": _user_line(e.__traceback__), "msg": f"{type(e).__name__}: {e}"}
if "error" not in out:
    fn = ns.get(spec["func"])
    if not callable(fn):
        out["error"] = {"kind": "missing", "line": None,
                        "msg": "No function named " + spec["func"] + "(...) was defined."}
    else:
        for args in spec["tests"]:
            t0 = time.perf_counter()
            sys.stdout = printed
            try:
                if pre:
                    ret = pre["_invoke"](fn, args, spec["linked"], spec["linked_ret"])
                else:
                    ret = fn(*args)
                sys.stdout = real_stdout
                res = {"ok": True, "ret": _plain(ret), "args": _plain(args)}
            except RecursionError:
                sys.stdout = real_stdout
                res = {"ok": False, "line": None, "msg": "RecursionError: recursion too deep"}
            except Exception as e:
                sys.stdout = real_stdout
                res = {"ok": False, "line": _user_line(e.__traceback__), "msg": f"{type(e).__name__}: {e}"}
            res["ms"] = (time.perf_counter() - t0) * 1000
            out["results"].append(res)
            if not res["ok"]:
                break
out["printed"] = printed.getvalue()[-400:]
json.dump(out, open("results.json", "w", encoding="utf-8"))
'''


@dataclass
class Verdict:
    passed: bool
    summary: str                       # one line: what happened
    details: list[str] = field(default_factory=list)  # input / expected / got, or an error
    line: int | None = None            # a line in the player's code to highlight
    tests: int = 0                     # tests passed
    total: int = 0
    large_ms: float | None = None
    printed: str = ""


def python_cmd() -> list[str]:
    exe = sys.executable
    # inside a frozen build, sys.executable is the game; fall back to a Python on PATH
    if getattr(sys, "frozen", False):
        exe = "python"
    return [exe, "-I", "-X", "utf8"]


def _run_child(code: str, func: str, tests: list[list[Any]], timeout: float,
               p: Problem | None = None) -> tuple[dict | None, bool]:
    """Run the player's code on some tests. Returns (results, timed_out)."""
    with tempfile.TemporaryDirectory(prefix="cipher_") as d:
        with open(os.path.join(d, "user.py"), "w", encoding="utf-8") as f:
            f.write(code)
        with open(os.path.join(d, "harness.py"), "w", encoding="utf-8") as f:
            f.write(HARNESS)
        with open(os.path.join(d, "tests.json"), "w", encoding="utf-8") as f:
            spec = {"func": func, "tests": tests}
            if p is not None and (p.linked or p.linked_ret):
                from .problems import LINKED_PRELUDE
                spec.update(prelude=LINKED_PRELUDE, linked=list(p.linked), linked_ret=p.linked_ret)
            json.dump(spec, f)
        flags = getattr(subprocess, "CREATE_NO_WINDOW", 0)
        env = {k: v for k, v in os.environ.items() if k.upper() in ("SYSTEMROOT", "PATH", "TEMP", "TMP")}
        try:
            subprocess.run(python_cmd() + ["harness.py"], cwd=d, timeout=timeout, capture_output=True,
                           creationflags=flags, env=env)
        except subprocess.TimeoutExpired:
            return None, True
        path = os.path.join(d, "results.json")
        if not os.path.exists(path):
            return None, False
        with open(path, encoding="utf-8") as f:
            return json.load(f), False


def plain(v):
    """The JSON shape of a value, so the model's and the player's answers compare alike."""
    return json.loads(json.dumps(v, default=lambda o: sorted(o) if isinstance(o, set) else str(o)))


def show(v, limit: int = 70) -> str:
    return pyshow(v, limit)


def show_args(p: Problem, args) -> str:
    return ", ".join(f"{name}={show(a, 50)}" for name, a in zip(p.params, args))


def run(problem: Problem | str, code: str, seed: int | None = None) -> Verdict:
    """Run the player's code against every test for a problem and judge it."""
    p = PROBLEMS[problem] if isinstance(problem, str) else problem
    import random
    rng = random.Random(seed)
    cases = p.test_cases(rng)
    large = p.large(rng) if p.large else None
    expected = [p.expected(c) for c in cases]

    res, timed_out = _run_child(code, p.func, [plain(c) for c in cases], timeout=6.0, p=p)
    if timed_out:
        return Verdict(False, "Your code ran for more than 6 seconds on the small tests.",
                       ["Is there a loop that never ends? (A while loop whose variable never changes?)"])
    if res is None:
        return Verdict(False, "Your code crashed the runner before it could finish.",
                       ["(No results came back. Did it exit or run out of memory?)"])
    printed = res.get("printed", "")
    if "error" in res:
        e = res["error"]
        where = f"Line {e['line']}: " if e.get("line") else ""
        return Verdict(False, "Your code couldn't load." if e["kind"] != "missing" else e["msg"],
                       [where + e["msg"]], line=e.get("line"), total=len(cases), printed=printed)
    for i, (c, want, got) in enumerate(zip(cases, expected, res["results"])):
        label = f"Test {i + 1} of {len(cases)}" + (" (an example)" if i < len(p.examples) else "")
        if not got["ok"]:
            where = f"line {got['line']}: " if got.get("line") else ""
            return Verdict(False, f"{label} raised an error.",
                           [f"Input: {show_args(p, c)}", where + got["msg"]],
                           line=got.get("line"), tests=i, total=len(cases), printed=printed)
        have = p.view(got["ret"], got["args"])
        if not p.same(have, want):
            details = [f"Input: {show_args(p, c)}", f"Expected: {show(want)}", f"Got: {show(have)}"]
            if got["ret"] is None and want is not None and not p.inplace:
                details.append("(Your function returned None. Did you forget to return?)")
            return Verdict(False, f"{label} gave a wrong answer.", details, tests=i, total=len(cases),
                           printed=printed)
    total = len(cases)
    large_ms = None
    if large is not None:
        want = p.expected(large)
        res2, timed_out = _run_child(code, p.func, [plain(large)], timeout=p.time_limit + 2.0, p=p)
        n = p.size_of(large)
        if timed_out or res2 is None or not res2.get("results"):
            return Verdict(False, f"Too slow on n = {n:,}: it didn't finish within {p.time_limit:g} s.",
                           [f"All {total} small tests passed, so the logic is right.",
                            f"Look for a faster pattern: {p.speed_hint}" if p.speed_hint else
                            "Look for a faster pattern."], tests=total, total=total + 1, printed=printed)
        got = res2["results"][0]
        if not got["ok"]:
            where = f"line {got['line']}: " if got.get("line") else ""
            return Verdict(False, f"The large test (n = {n:,}) raised an error.", [where + got["msg"]],
                           line=got.get("line"), tests=total, total=total + 1, printed=printed)
        if not p.same(p.view(got["ret"], got["args"]), want):
            return Verdict(False, f"The large test (n = {n:,}) gave a wrong answer.",
                           [f"Expected: {show(want)}", f"Got: {show(p.view(got['ret'], got['args']))}"],
                           tests=total, total=total + 1, printed=printed)
        large_ms = got["ms"]
        if got["ms"] > p.time_limit * 1000:
            return Verdict(False, f"Too slow on n = {n:,}: {got['ms'] / 1000:.1f} s (the limit is "
                                  f"{p.time_limit:g} s).",
                           [f"All {total} small tests passed, so the logic is right.",
                            f"Look for a faster pattern: {p.speed_hint}" if p.speed_hint else ""],
                           tests=total, total=total + 1, printed=printed, large_ms=large_ms)
        total += 1
    msg = f"All {total} tests passed."
    if large_ms is not None:
        msg += f" The large input (n = {p.size_of(large):,}) took {large_ms:.0f} ms."
    return Verdict(True, msg, tests=total, total=total, large_ms=large_ms, printed=printed)


def available() -> bool:
    """Can we run Python code here? (False in the web build until Pyodide support lands.)"""
    return sys.platform != "emscripten"
