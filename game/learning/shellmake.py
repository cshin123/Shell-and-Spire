"""make, and a stand-in C compiler, for the shell simulation.

make reads ./Makefile (or -f FILE): variables (=, :=, ?=, +=), rules
`target: prerequisites` with recipe lines (a TAB, or in this game any indent),
.PHONY, automatic variables $@ $< $^, and @ (quiet) / - (ignore errors) prefixes.
A target is rebuilt when it's missing or any prerequisite is newer: files carry
a write clock (Node.stamp), so editing one source rebuilds only what depends on it.

gcc / cc fake compilation: -c a.c -o a.o makes an "object"; linking objects
makes an executable that prints what it was built from. A source containing
`#error` or `SYNTAX ERROR` fails to compile, with a line number.
"""
from __future__ import annotations

import posixpath
import re

from .shellcore import Res, ShellError

MAX_DEPTH = 40


class MakeError(Exception):
    pass


def _parse_makefile(text: str, overrides: dict) -> tuple[dict, dict, list, set]:
    """Returns (variables, rules {target: (prereqs, recipe lines, lineno)}, target order, phony)."""
    vars_: dict[str, str] = {}
    rules: dict[str, tuple[list[str], list[str], int]] = {}
    order: list[str] = []
    phony: set[str] = set()
    current: list[str] = []
    lines = text.replace("\\\n", " ").split("\n")
    for n, raw in enumerate(lines, 1):
        if raw.startswith(("\t", " ")) and raw.strip():
            if not current:
                if raw.startswith("\t"):
                    raise MakeError(f"Makefile:{n}: *** recipe commences before first target.  Stop.")
                continue
            for t in current:
                rules[t][1].append(raw.strip())
            continue
        line = raw.split("#", 1)[0].rstrip()
        if not line.strip():
            continue
        m = re.match(r"^\s*([A-Za-z_][\w.]*)\s*(\?=|:=|::=|\+=|=)\s*(.*)$", line)
        if m:
            name, op, val = m.groups()
            current = []
            if name in overrides:
                continue
            if op == "?=" and name in vars_:
                continue
            if op in (":=", "::="):
                val = _expand(val, vars_, {})
            if op == "+=":
                val = (vars_.get(name, "") + " " + val).strip()
            vars_[name] = val
            continue
        if ":" in line:
            left, right = line.split(":", 1)
            targets = _expand(left, vars_, {}).split()
            prereqs = _expand(right.split(";")[0], vars_, {}).split()
            if left.strip() == ".PHONY":
                phony.update(prereqs)
                current = []
                continue
            current = targets
            for t in targets:
                if t not in rules:
                    rules[t] = ([], [], n)
                    order.append(t)
                rules[t][0].extend(prereqs)
            if ";" in right:
                for t in targets:
                    rules[t][1].append(right.split(";", 1)[1].strip())
            continue
        raise MakeError(f"Makefile:{n}: *** missing separator.  Stop.")
    vars_.update(overrides)
    return vars_, rules, order, phony


def _expand(s: str, vars_: dict, auto: dict, depth: int = 0) -> str:
    if depth > 10:
        return s

    def sub(m):
        name = m.group(1) or m.group(2) or m.group(3)
        if name in auto:
            return auto[name]
        if name.startswith("wildcard "):
            return name  # handled by the caller's fs; rare in these puzzles
        return _expand(vars_.get(name, ""), vars_, auto, depth + 1)
    s = s.replace("$$", "\0")
    s = re.sub(r"\$\(([^)]+)\)|\$\{([^}]+)\}|\$([@<^?*])", sub, s)
    return s.replace("\0", "$")


class MakeMixin:
    def cmd_make(self, args):
        mfile, targets, overrides, dry, keep_going, always = None, [], {}, False, False, False
        i = 0
        while i < len(args):
            a = args[i]
            if a == "-f" and i + 1 < len(args):
                mfile = args[i + 1]
                i += 1
            elif a == "-C" and i + 1 < len(args):
                self.cmd_cd([args[i + 1]])
                i += 1
            elif a in ("-n", "--dry-run", "--just-print"):
                dry = True
            elif a in ("-k", "--keep-going"):
                keep_going = True
            elif a in ("-B", "--always-make"):
                always = True
            elif a.startswith("-j"):
                pass
            elif "=" in a and not a.startswith("-"):
                k, v = a.split("=", 1)
                overrides[k] = v
            elif not a.startswith("-"):
                targets.append(a)
            i += 1
        names = [mfile] if mfile else ["GNUmakefile", "makefile", "Makefile"]
        node = next((self.get(n) for n in names if self.get(n) is not None), None)
        if node is None:
            if targets:
                raise ShellError(f"make: *** No rule to make target '{targets[0]}'.  Stop.", 2)
            raise ShellError("make: *** No targets specified and no makefile found.  Stop.", 2)
        try:
            vars_, rules, order, phony = _parse_makefile(node.content, overrides)
        except MakeError as e:
            raise ShellError(str(e), 2)
        if not targets:
            first = next((t for t in order if not t.startswith(".")), None)
            if first is None:
                raise ShellError("make: *** No targets.  Stop.", 2)
            targets = [first]
        self._make_state = {"vars": vars_, "rules": rules, "phony": phony, "dry": dry, "done": {}, "always": always,
                            "did": False}
        status = 0
        for t in targets:
            try:
                self._make(t, None, 0)
            except MakeError as e:
                self.err.write(str(e) + "\n")
                status = 2
                if not keep_going:
                    break
        if status == 0 and not self._make_state["did"]:
            t = targets[-1]
            if t in rules and not rules[t][1] and t in phony:
                self.out.write(f"make: Nothing to be done for '{t}'.\n")
            else:
                self.out.write(f"make: '{t}' is up to date.\n")
        return Res("", status)

    def _make(self, target: str, parent: str | None, depth: int) -> bool:
        """Bring target up to date. Returns True if it was (re)built."""
        st = self._make_state
        if target in st["done"]:
            return st["done"][target]
        if depth > MAX_DEPTH:
            raise MakeError(f"make: Circular {parent} <- {target} dependency dropped.")
        rules, phony = st["rules"], st["phony"]
        rule = rules.get(target)
        if rule is None:
            rule = self._pattern_rule(target)
        node = self.get(target)
        if rule is None:
            if node is None:
                need = f", needed by '{parent}'" if parent else ""
                raise MakeError(f"make: *** No rule to make target '{target}'{need}.  Stop.")
            st["done"][target] = False
            return False
        prereqs, recipe, _ = rule
        rebuilt_any = False
        for p in prereqs:
            rebuilt_any |= self._make(p, target, depth + 1)
        node = self.get(target)
        stale = (target in phony or node is None or st["always"] or rebuilt_any and target not in phony and node is None)
        if not stale and node is not None:
            for p in prereqs:
                pn = self.get(p)
                if pn is None or p in phony or pn.newer_than(node):
                    stale = True
                    break
        if not stale:
            st["done"][target] = False
            return False
        auto = {"@": target, "<": prereqs[0] if prereqs else "", "^": " ".join(dict.fromkeys(prereqs)),
                "?": " ".join(p for p in prereqs if node is None or (self.get(p) and self.get(p).newer_than(node))),
                "*": posixpath.splitext(target)[0]}
        for line in recipe:
            cmd = _expand(line, st["vars"], auto)
            quiet, ignore = False, False
            while cmd[:1] in ("@", "-", "+"):
                quiet |= cmd[0] == "@"
                ignore |= cmd[0] == "-"
                cmd = cmd[1:].lstrip()
            if not quiet or st["dry"]:
                self.out.write(cmd + "\n")
            st["did"] = True
            if st["dry"]:
                continue
            code = self.run_source(cmd, [], "make") if cmd.strip() else 0
            if code != 0:
                if ignore:
                    self.out.write(f"make: [Makefile: {target}] Error {code} (ignored)\n")
                    continue
                raise MakeError(f"make: *** [Makefile: {target}] Error {code}")
        st["done"][target] = True
        return True

    def _pattern_rule(self, target: str):
        """%.o: %.c style rules."""
        for name, (pre, recipe, n) in self._make_state["rules"].items():
            if "%" not in name:
                continue
            rx = "^" + re.escape(name).replace("%", "(.+)") + "$"
            m = re.match(rx, target)
            if m:
                stem = m.group(1)
                return [p.replace("%", stem) for p in pre], recipe, n
        return None

    # ----- a stand-in C compiler -----
    def cmd_gcc(self, args):
        out, compile_only, inputs = None, False, []
        i = 0
        while i < len(args):
            a = args[i]
            if a == "-o" and i + 1 < len(args):
                out = args[i + 1]
                i += 1
            elif a == "-c":
                compile_only = True
            elif a.startswith("-"):
                pass
            else:
                inputs.append(a)
            i += 1
        if not inputs:
            raise ShellError("gcc: fatal error: no input files\ncompilation terminated.", 1)
        parts = []
        for p in inputs:
            node = self.get(p)
            if node is None:
                raise ShellError(f"gcc: error: {p}: No such file or directory", 1)
            if p.endswith((".c", ".h")):
                for n, ln in enumerate(node.content.split("\n"), 1):
                    if "#error" in ln or "SYNTAX ERROR" in ln:
                        raise ShellError(f"{p}:{n}:1: error: {ln.strip().replace('#error', '').strip() or 'expected ;'}", 1)
                parts.append(f"compiled({p})")
            elif p.endswith(".o"):
                parts.append(node.content.strip())
            else:
                parts.append(f"linked({p})")
        if compile_only:
            for p in inputs:
                target = out if out and len(inputs) == 1 else posixpath.splitext(posixpath.basename(p))[0] + ".o"
                self._write_out(target, f"compiled({p})\n")
            return ""
        target = out or "a.out"
        self._write_out(target, "#!/bin/bash\necho 'built from: " + " + ".join(parts).replace("'", "") + "'\n",
                        mode=0o755)
        return ""

    cmd_cc = cmd_gcc

    def _write_out(self, path: str, content: str, mode: int = 0o644):
        node = self.get(path)
        if node is None:
            node = self._create(path, is_dir=False, cmd="gcc", content=content)
        else:
            node.content = content
        node.mode = mode if mode != 0o644 or node.mode == 0o644 else node.mode
