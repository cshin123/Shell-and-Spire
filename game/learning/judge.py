"""Checks answers to the non-shell challenge types (mc, fill, order, estimate)."""
from __future__ import annotations

import re

from .content import Challenge


def normalize(text: str, case_insensitive: bool = False) -> str:
    text = re.sub(r"\s+", " ", text.strip())
    return text.lower() if case_insensitive else text


def mc_correct_option(ch: Challenge) -> str:
    options = ch.data["options"]
    ans = ch.data["answer"]
    return options[ans] if isinstance(ans, int) else str(ans)


def check_mc(ch: Challenge, chosen: str) -> tuple[bool, str]:
    """Returns (correct, why-this-option-is-wrong)."""
    correct = chosen == mc_correct_option(ch)
    why = "" if correct else str((ch.data.get("wrong_explanations") or {}).get(chosen, ""))
    return correct, why


def check_multi(ch: Challenge, chosen: set[str]) -> tuple[bool, str]:
    """Choose all that apply: right only if exactly the correct set is picked."""
    want = set(map(str, ch.data["answers"]))
    chosen = set(map(str, chosen))
    if chosen == want:
        return True, ""
    wrong = (ch.data.get("wrong_explanations") or {})
    parts = []
    for o in sorted(chosen - want):
        parts.append(f"Not this one: {o}." + (f" {wrong[o]}" if o in wrong else ""))
    missed = len(want - chosen)
    if missed:
        parts.append(f"You missed {missed} that also belong{'s' if missed == 1 else ''}.")
    return False, " ".join(parts)


def check_fill(ch: Challenge, text: str) -> tuple[bool, str]:
    sym = ch.data.get("symbolic")
    if sym:  # any chmod spec that turns `from` into `to` is right, not just the one we thought of
        from .shell import apply_symbolic, parse_octal
        given = text.strip().removeprefix("chmod").strip().split(" ")[0]
        try:
            ok = apply_symbolic(parse_octal(str(sym["from"])), given) == parse_octal(str(sym["to"]))
        except (ValueError, KeyError):
            return False, "That isn't a valid symbolic spec. The form is who (u g o a), then + - or =, then letters."
        return ok, "" if ok else "Apply it class by class: that spec doesn't produce the target."
    ci = bool(ch.data.get("case_insensitive", False))
    given = normalize(text, ci)
    answers = [normalize(str(a), ci) for a in ch.data["answers"]]
    if given in answers:
        return True, ""
    if ch.data.get("any_order"):  # a list: "Wren, Bram, Tamsin" == "tamsin,wren, bram"
        def items(t):
            return sorted(x.strip() for x in re.split(r"[,\s]+", t) if x.strip())
        if any(items(given) == items(a) for a in answers):
            return True, ""
    wrong = {normalize(str(k), ci): v for k, v in (ch.data.get("wrong_explanations") or {}).items()}
    return False, str(wrong.get(given, ""))


UNITS = {"k": 1e3, "thousand": 1e3, "m": 1e6, "million": 1e6, "mm": 1e6, "b": 1e9, "billion": 1e9,
         "g": 1e9, "t": 1e12, "trillion": 1e12, "%": 0.01}
UNIT_RE = re.compile(r"^([-+]?\d*\.?\d+(?:e[-+]?\d+)?)\s*([a-z%]*)")


def parse_number(text: str) -> float | None:
    """'1,200' -> 1200; '3.5k' -> 3500; '40 million' -> 4e7; '2e6' -> 2000000; '12%' -> 0.12."""
    t = text.strip().lower().replace(",", "").replace("_", "")
    for word in ("req/s", "qps", "rps", "/s", "per second", "servers", "server", "bytes", "requests"):
        t = t.replace(word, "")
    m = UNIT_RE.match(t.strip())
    if not m:
        return None
    value = float(m.group(1))
    unit = m.group(2)
    if unit in ("tb", "gb", "mb", "kb"):
        return value * {"kb": 1e3, "mb": 1e6, "gb": 1e9, "tb": 1e12}[unit]
    if unit and unit not in UNITS:
        return None
    return value * UNITS.get(unit, 1)


def estimate_bounds(ch: Challenge) -> tuple[float, float]:
    ans = float(ch.data["answer"])
    tol = float(ch.data.get("tolerance", 0.5))
    return ans * (1 - tol), ans * (1 + tol)


def check_estimate(ch: Challenge, text: str) -> tuple[bool, str]:
    """Accept anything within the tolerance (default ±50%): estimation is about the right magnitude."""
    v = parse_number(text)
    if v is None:
        return False, "Give a number, like 1200, 1.2k or 3 million."
    lo, hi = estimate_bounds(ch)
    if lo <= v <= hi:
        return True, ""
    ratio = v / float(ch.data["answer"]) if float(ch.data["answer"]) else 0
    if ratio > 0 and (ratio >= 8 or ratio <= 1 / 8):
        return False, "That's off by about an order of magnitude or more. Check your units (per day vs per second?)."
    return False, "Too high." if v > hi else "Too low."


def check_order(ch: Challenge, sequence: list[str]) -> tuple[bool, str]:
    return sequence == list(ch.data["items"]), ""


# ----------------------------------------------------------------- the Cipher Wastes
_SUP = str.maketrans("²³", "23")


def complexity_key(text: str) -> str:
    """Canonical form of a Big-O answer: 'O(N * log N)', 'n log n', 'nlogn' -> 'nlogn';
    'O(n^2)', 'n²', 'n*n' -> 'n^2'; 'O(1)', 'constant' -> '1'."""
    t = text.strip().lower().translate(_SUP)
    words = {"constant": "1", "linear": "n", "quadratic": "n^2", "logarithmic": "logn", "cubic": "n^3"}
    if t in words:
        return words[t]
    t = re.sub(r"^(big[- ]?)?o\s*\((.*)\)$", r"\2", t)
    t = t.replace("θ", "").replace(" ", "").replace("*", "").replace("·", "").replace("×", "")
    t = re.sub(r"log_?2?\(([^()]*)\)", r"log\1", t)   # log(n), log2(n) -> logn
    t = t.replace("lg", "log")
    t = re.sub(r"\b(\w)\1\b", r"\1^2", t)           # nn -> n^2
    t = re.sub(r"\^\(?(\d)\)?", r"^\1", t)
    t = re.sub(r"(?<=[a-z])(\d)$", r"^\1", t)        # n2 -> n^2
    return t


def check_complexity(ch: Challenge, text: str) -> tuple[bool, str]:
    given = complexity_key(text)
    answers = [complexity_key(str(a)) for a in ch.data["answers"]]
    if given in answers:
        return True, ""
    wrong = {complexity_key(str(k)): v for k, v in (ch.data.get("wrong_explanations") or {}).items()}
    if given in wrong:
        return False, str(wrong[given])
    if not given or not re.fullmatch(r"[0-9a-z^+()]+", given):
        return False, "Write it like O(n), O(n log n), O(n^2), O(log n) or O(1)."
    return False, ""


def check_fix(ch: Challenge, line: int, fix: str) -> tuple[bool, str]:
    """Fix the line: right line AND the right replacement."""
    bug = int(ch.data["bug_line"])
    if line != bug:
        return False, f"Line {line} is fine. The bug is on line {bug}."
    if fix != str(ch.data["answer"]):
        why = (ch.data.get("wrong_explanations") or {}).get(fix, "")
        return False, "Right line, wrong fix." + (f" {why}" if why else "")
    return True, ""


_INIT = re.compile(r"^(\s*)([A-Za-z_]\w*(?:\s*,\s*[A-Za-z_]\w*)*)\s*=\s*([^=].*)$")


def _parsons_key(lines: list[str]) -> list[str]:
    """Sort runs of independent assignments (best = 0 / run = 0) so either order counts."""
    out, group, names = [], [], set()

    def flush():
        out.extend(sorted(group))
        group.clear()
        names.clear()

    for ln in lines:
        m = _INIT.match(ln)
        if m:
            targets = {t.strip() for t in m.group(2).split(",")}
            used = set(re.findall(r"[A-Za-z_]\w*", m.group(3)))
            indent = m.group(1)
            same_indent = not group or re.match(r"\s*", group[0]).group(0) == indent
            if same_indent and not (used & names) and not (targets & names):
                group.append(ln)
                names.update(targets)
                continue
            flush()
            group.append(ln)
            names.update(targets)
            continue
        flush()
        out.append(ln)
    flush()
    return out


def parsons_lines(ch: Challenge) -> tuple[list[str], list[str]]:
    """(solution lines in order, distractor lines) for a Parsons puzzle."""
    if ch.data.get("problem"):
        from .problems import PROBLEMS
        p = PROBLEMS[ch.data["problem"]]
        return p.solution_lines(), [p.distractor] if p.distractor else []
    return list(ch.data["lines"]), list(ch.data.get("distractors") or [])


def check_parsons(ch: Challenge, chosen: list[str]) -> tuple[bool, str]:
    want, distractors = parsons_lines(ch)
    bad = [ln for ln in chosen if ln not in want]
    if bad:
        return False, f"This line doesn't belong in the solution: {bad[0].strip()}"
    if _parsons_key(chosen) == _parsons_key(want):
        return True, ""
    for i, (a, b) in enumerate(zip(chosen, want)):
        if a != b:
            return False, f"Line {i + 1} is out of place."
    return False, ""


def correct_answer_text(ch: Challenge) -> str:
    if ch.type in ("complexity", "trace"):
        a = str(ch.data["answers"][0])
        return a if ch.type == "trace" or a.lower().startswith("o(") else f"O({a})"
    if ch.type == "fix":
        return f"line {ch.data['bug_line']}: {ch.data['answer']}"
    if ch.type in ("parsons", "code"):
        if ch.data.get("script"):
            from .scripts import SCRIPTS
            return "\n" + SCRIPTS[ch.data["script"]].solution.rstrip()
        if ch.data.get("problem"):
            from .problems import PROBLEMS
            return "\n" + PROBLEMS[ch.data["problem"]].solution.rstrip()
        return "\n" + "\n".join(parsons_lines(ch)[0])
    if ch.type == "mc":
        return mc_correct_option(ch)
    if ch.type == "fill":
        return str(ch.data["answers"][0])
    if ch.type == "multi":
        return "; ".join(o for o in ch.data["options"] if o in set(ch.data["answers"]))
    if ch.type == "order":
        return " → ".join(ch.data["items"])
    if ch.type == "shell":
        return str((ch.data.get("accepted_examples") or [""])[0])
    if ch.type == "estimate":
        return f"about {fmt_number(float(ch.data['answer']))}" + (f" {ch.data['unit']}" if ch.data.get("unit") else "")
    if ch.type == "config":
        return "\n" + str(ch.data.get("solution", "")).rstrip()
    if ch.type == "pipeline":
        from .shipsim import Pipeline
        return Pipeline.from_dict(ch.data.get("solution")).summary()
    if ch.type == "design":
        from .designsim import Design
        sol = ch.data.get("solution")
        return Design.from_dict(sol).summary() if sol else "a design that meets every requirement"
    return ""


def fmt_number(v: float) -> str:
    """4300000 -> '4.3 million'; 1250 -> '1,250'."""
    a = abs(v)
    if a >= 1e9:
        return f"{v / 1e9:.3g} billion"
    if a >= 1e6:
        return f"{v / 1e6:.3g} million"
    if a >= 100:
        return f"{v:,.0f}"
    return f"{v:.3g}"
