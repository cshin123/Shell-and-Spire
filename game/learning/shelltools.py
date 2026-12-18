"""The Flowing Channels' tools: grep, find, sort, uniq, wc, cut, tr, sed, awk, xargs, tee.

A mixin for FileSystem: methods use self.get / self.can / self.stdin / self.out.
"""
from __future__ import annotations

import fnmatch
import posixpath
import re

from .shellcore import Node, Res, ShellError

POSIX_CLASSES = {"[:digit:]": "0-9", "[:alpha:]": "A-Za-z", "[:alnum:]": "A-Za-z0-9", "[:upper:]": "A-Z",
                 "[:lower:]": "a-z", "[:space:]": " \\t\\n\\r\\f\\v", "[:blank:]": " \\t",
                 "[:punct:]": "!-/:-@\\[-`{-~", "[:xdigit:]": "0-9A-Fa-f"}


def to_python_regex(pat: str, extended: bool) -> str:
    """Translate a grep/sed regex (basic or extended) into Python's dialect."""
    out = []
    i = 0
    in_class = False
    while i < len(pat):
        c = pat[i]
        if in_class:
            if c == "[" and pat[i:i + 2] == "[:":
                k = pat.find(":]", i)
                if k > 0:
                    out.append(POSIX_CLASSES.get(pat[i:k + 2], ""))
                    i = k + 2
                    continue
            if c == "]" and not (out and out[-1] in ("[", "[^")):
                in_class = False
            if c == "\\":
                out.append("\\\\")
                i += 1
                continue
            out.append(c)
            i += 1
            continue
        if c == "[":
            in_class = True
            if pat[i + 1:i + 2] == "^":
                out.append("[^")
                i += 2
            else:
                out.append("[")
                i += 1
            if pat[i:i + 1] == "]":
                out.append("\\]")
                i += 1
            continue
        if c == "\\" and i + 1 < len(pat):
            d = pat[i + 1]
            if d in "<>":
                out.append("\\b")
            elif not extended and d in "+?|(){}":
                out.append(d)  # \( in basic regex is a group
            elif d.isdigit() or d in "wWsSbB.*[]^$\\/":
                out.append("\\" + d)
            else:
                out.append(re.escape(d))
            i += 2
            continue
        if not extended and c in "+?|(){}":
            out.append("\\" + c)
            i += 1
            continue
        out.append(c)
        i += 1
    return "".join(out)


def _lines(text: str) -> list[str]:
    if not text:
        return []
    return text[:-1].split("\n") if text.endswith("\n") else text.split("\n")


def _join(lines: list[str]) -> str:
    return "".join(ln + "\n" for ln in lines)


def _num(s: str) -> float:
    m = re.match(r"\s*-?\d+(\.\d+)?", s)
    return float(m.group(0)) if m else 0.0


def _field_list(spec: str, cmd: str) -> list[tuple[int, int]]:
    out = []
    for part in spec.split(","):
        try:
            if "-" in part:
                a, _, b = part.partition("-")
                out.append((int(a) if a else 1, int(b) if b else 10 ** 6))
            else:
                out.append((int(part), int(part)))
        except ValueError:
            raise ShellError(f"{cmd}: invalid field value '{part}'")
    return out


def _tr_set(s: str) -> str:
    for k, v in {"[:lower:]": "a-z", "[:upper:]": "A-Z", "[:digit:]": "0-9", "[:space:]": " \t\n",
                 "[:alpha:]": "a-zA-Z", "[:alnum:]": "a-zA-Z0-9", "[:punct:]": "!-/:-@[-`{-~"}.items():
        s = s.replace(k, v)
    s = s.replace("\\n", "\n").replace("\\t", "\t").replace("\\\\", "\\")
    out = []
    i = 0
    while i < len(s):
        if i + 2 < len(s) and s[i + 1] == "-":
            a, b = ord(s[i]), ord(s[i + 2])
            out.extend(chr(x) for x in range(a, b + 1))
            i += 3
        else:
            out.append(s[i])
            i += 1
    return "".join(out)


class TextMixin:
    # ----- input helpers -----
    def _input(self, files: list[str], cmd: str) -> list[tuple[str, str]]:
        """[(name, text)] from the files, or from stdin when no files are given."""
        if files:
            out = []
            for f in files:
                if f == "-":
                    out.append(("(standard input)", self.stdin.read_all() if self.stdin else ""))
                    continue
                out.append((f, self._read(f, cmd)))
            return out
        if self.stdin is None:
            raise ShellError(f"{cmd}: (waiting for input... give {cmd} a file, or pipe something into it)")
        return [("(standard input)", self.stdin.read_all())]

    def _text_in(self, files, cmd) -> str:
        return "".join(t if t.endswith("\n") or not t else t + "\n" for _, t in self._input(files, cmd))

    @staticmethod
    def _opts(args, takes_value: str, cmd: str, flags_ok: str, long_ok: dict | None = None):
        """Parse short flags. takes_value: letters that consume the next arg (or the rest of this one)."""
        flags: dict[str, str | bool] = {}
        rest: list[str] = []
        i = 0
        while i < len(args):
            a = args[i]
            if a == "--":
                rest += args[i + 1:]
                break
            if a.startswith("--") and len(a) > 2:
                name, eq, val = a[2:].partition("=")
                if long_ok is None or name not in long_ok:
                    raise ShellError(f"{cmd}: unrecognized option '{a}'", 2)
                flags[long_ok[name]] = val if eq else True
                i += 1
                continue
            if a.startswith("-") and len(a) > 1 and not (a[1:].isdigit() and "n" in takes_value + flags_ok):
                j = 1
                while j < len(a):
                    ch = a[j]
                    if ch in takes_value:
                        val = a[j + 1:]
                        if not val:
                            i += 1
                            if i >= len(args):
                                raise ShellError(f"{cmd}: option requires an argument -- '{ch}'", 2)
                            val = args[i]
                        flags[ch] = val
                        break
                    if ch not in flags_ok:
                        raise ShellError(f"{cmd}: invalid option -- '{ch}'", 2)
                    flags[ch] = True
                    j += 1
            else:
                rest.append(a)
            i += 1
        return flags, rest

    # ----- grep -----
    def cmd_grep(self, args):
        if args and args[0] == "-E":
            pass
        f, rest = self._opts(args, "e", "grep", "ivcnlLrRwoEFhHqsx", {"color": "color", "colour": "color"})
        if "e" in f:
            pattern = f["e"]
        else:
            if not rest:
                raise ShellError("Usage: grep [OPTION]... PATTERNS [FILE]...", 2)
            pattern, rest = rest[0], rest[1:]
        if "F" in f:
            rx = re.escape(pattern)
        else:
            rx = to_python_regex(pattern, extended="E" in f)
        if "w" in f:
            rx = r"(?<!\w)(?:" + rx + r")(?!\w)"
        if "x" in f:
            rx = r"^(?:" + rx + r")$"
        try:
            creg = re.compile(rx, re.I if "i" in f else 0)
        except re.error:
            raise ShellError("grep: Unmatched ( or [ or \\{", 2)
        sources: list[tuple[str, str]] = []
        errors = []
        recursive = "r" in f or "R" in f
        if recursive and not rest:
            rest = ["."]
        if rest:
            for p in rest:
                node = self.get(p)
                if node is None:
                    errors.append(f"grep: {p}: No such file or directory")
                elif node.is_dir:
                    if recursive:
                        for path, n in self._walk(p, node, errors, "grep"):
                            if not n.is_dir:
                                if self.can(n, "r"):
                                    sources.append((path, n.content))
                                else:
                                    errors.append(f"grep: {path}: Permission denied")
                    else:
                        errors.append(f"grep: {p}: Is a directory")
                elif not self.can(node, "r"):
                    errors.append(f"grep: {p}: Permission denied")
                else:
                    sources.append((p, node.content))
        else:
            sources = self._input([], "grep")
        multi = (len(rest) > 1 or recursive) and "h" not in f or "H" in f
        out = []
        found = False
        for name, text in sources:
            hits = 0
            for k, line in enumerate(_lines(text), 1):
                m = creg.search(line)
                if bool(m) == ("v" not in f):
                    hits += 1
                    found = True
                    if "c" in f or "l" in f or "L" in f or "q" in f:
                        continue
                    prefix = (name + ":" if multi else "") + (f"{k}:" if "n" in f else "")
                    if "o" in f and "v" not in f:
                        out += [prefix + mm.group(0) for mm in creg.finditer(line) if mm.group(0)]
                    else:
                        out.append(prefix + line)
            if "c" in f:
                out.append((name + ":" if multi else "") + str(hits))
            elif "l" in f and hits:
                out.append(name)
            elif "L" in f and not hits:
                out.append(name)
        for e in errors:
            if "s" not in f:
                self.err.write(e + "\n")
        if "q" in f:
            return Res("", 0 if found else 1)
        return Res(_join(out), 2 if errors and not found else (0 if found else 1))

    def _walk(self, path: str, node: Node, errors: list, cmd: str, depth: int = 0, maxdepth: int = 10 ** 6):
        """Yield (path, node) for node and everything under it, depth-first in name order."""
        yield path, node
        if not node.is_dir or depth >= maxdepth:
            return
        if not (self.can(node, "r") and self.can(node, "x")):
            errors.append(f"{cmd}: '{path}': Permission denied")
            return
        for name in sorted(node.children):
            child = node.children[name]
            yield from self._walk(posixpath.join(path, name) if path != "/" else "/" + name, child, errors, cmd,
                                  depth + 1, maxdepth)

    # ----- find -----
    def cmd_find(self, args):
        starts = []
        i = 0
        while i < len(args) and not args[i].startswith("-") and args[i] not in ("!", "("):
            starts.append(args[i])
            i += 1
        starts = starts or ["."]
        tests = []
        maxdepth, mindepth = 10 ** 6, 0
        action = None
        exec_cmd: list[str] = []
        negate = False
        while i < len(args):
            a = args[i]
            nxt = args[i + 1] if i + 1 < len(args) else None
            if a == "!" or a == "-not":
                negate = True
                i += 1
                continue
            if a in ("-name", "-iname", "-type", "-size", "-mtime", "-user", "-perm", "-path", "-newer",
                     "-maxdepth", "-mindepth", "-group"):
                if nxt is None:
                    raise ShellError(f"find: missing argument to `{a}'")
                if a == "-maxdepth":
                    maxdepth = int(nxt)
                elif a == "-mindepth":
                    mindepth = int(nxt)
                else:
                    tests.append((a, nxt, negate))
                negate = False
                i += 2
                continue
            if a in ("-empty", "-executable"):
                tests.append((a, None, negate))
                negate = False
                i += 1
                continue
            if a in ("-print",):
                i += 1
                continue
            if a == "-delete":
                action = "delete"
                i += 1
                continue
            if a in ("-exec", "-ok"):
                j = i + 1
                while j < len(args) and args[j] not in (";", "+"):
                    j += 1
                if j >= len(args):
                    raise ShellError("find: missing argument to `-exec'")
                exec_cmd = args[i + 1:j]
                action = "exec+" if args[j] == "+" else "exec"
                i = j + 1
                continue
            if a in ("-o", "-or", "-a", "-and", "(", ")"):
                i += 1
                continue
            raise ShellError(f"find: unknown predicate `{a}'")
        out = []
        errors: list[str] = []
        matches = []
        for s in starts:
            node = self.get(s)
            if node is None:
                errors.append(f"find: '{s}': No such file or directory")
                continue
            for path, n, depth in self._walk_depth(s, node, errors, maxdepth):
                if depth < mindepth:
                    continue
                if all(self._find_test(t, v, path, n) != neg for t, v, neg in tests):
                    matches.append((path, n))
        for path, n in matches:
            if action == "delete":
                parent, name = self._parent(path)
                if n.is_dir and n.children:
                    errors.append(f"find: cannot delete '{path}': Directory not empty")
                elif parent is not None and self.can(parent, "w"):
                    parent.children.pop(name, None)
                else:
                    errors.append(f"find: cannot delete '{path}': Permission denied")
            elif action == "exec":
                argv = [path if x == "{}" else x.replace("{}", path) for x in exec_cmd]
                try:
                    out.append(self._dispatch(argv).rstrip("\n"))
                except ShellError as e:
                    if str(e):
                        errors.append(str(e))
            elif action is None:
                out.append(path)
        if action == "exec+" and matches:
            argv = []
            for x in exec_cmd:
                argv += [p for p, _ in matches] if x == "{}" else [x]
            try:
                out.append(self._dispatch(argv).rstrip("\n"))
            except ShellError as e:
                if str(e):
                    errors.append(str(e))
        for e in errors:
            self.err.write(e + "\n")
        return Res(_join([o for o in out if o != ""]), 1 if errors else 0)

    def _walk_depth(self, path, node, errors, maxdepth, depth=0):
        yield path, node, depth
        if not node.is_dir or depth >= maxdepth:
            return
        if not (self.can(node, "r") and self.can(node, "x")):
            errors.append(f"find: '{path}': Permission denied")
            return
        for name in sorted(node.children):
            child = node.children[name]
            yield from self._walk_depth(path.rstrip("/") + "/" + name if path != "/" else "/" + name, child,
                                        errors, maxdepth, depth + 1)

    def _find_test(self, t: str, v, path: str, n: Node) -> bool:
        if t == "-name":
            return fnmatch.fnmatchcase(n.name if path not in (".", "/") else path, v)
        if t == "-iname":
            return fnmatch.fnmatchcase(n.name.lower(), v.lower())
        if t == "-path":
            return fnmatch.fnmatchcase(path, v)
        if t == "-type":
            return (v == "d") == n.is_dir and v in ("f", "d")
        if t == "-user":
            return n.owner == v
        if t == "-group":
            return n.group == v
        if t == "-empty":
            return not n.children if n.is_dir else n.size == 0
        if t == "-executable":
            return self.can(n, "x")
        if t == "-perm":
            want = v.lstrip("-/")
            try:
                bits = int(want, 8)
            except ValueError:
                raise ShellError(f"find: invalid mode `{v}'")
            if v.startswith("-"):
                return n.mode & bits == bits
            if v.startswith("/"):
                return bool(n.mode & bits)
            return n.mode & 0o7777 == bits
        if t == "-size":
            m = re.fullmatch(r"([+-]?)(\d+)([ckMG]?)", v)
            if not m:
                raise ShellError(f"find: invalid argument `{v}' to `-size'")
            sign, num, unit = m.groups()
            if n.is_dir:
                return False
            scale = {"c": 1, "k": 1024, "M": 1024 ** 2, "G": 1024 ** 3, "": 512}[unit]
            size = -(-n.size // scale)  # find rounds up to whole units
            num = int(num)
            return size > num if sign == "+" else size < num if sign == "-" else size == num
        if t == "-mtime":
            m = re.fullmatch(r"([+-]?)(\d+)", v)
            if not m:
                raise ShellError(f"find: invalid argument `{v}' to `-mtime'")
            sign, num = m.group(1), int(m.group(2))
            days = int(n.age)
            return days > num if sign == "+" else days < num if sign == "-" else days == num
        if t == "-newer":
            other = self.get(v)
            return other is not None and n.age < other.age
        return True

    # ----- sort / uniq / wc / cut / tr -----
    def cmd_sort(self, args):
        f, rest = self._opts(args, "kto", "sort", "nrufhbV")
        lines = _lines(self._text_in(rest, "sort"))
        sep = f.get("t")
        key = f.get("k")

        def keyf(line):
            s = line
            if key:
                a, _, b = str(key).partition(",")
                a = int(re.match(r"\d+", a).group(0))
                b = int(re.match(r"\d+", b).group(0)) if b else None
                parts = line.split(sep) if sep else line.split()
                s = (sep or " ").join(parts[a - 1:b] if b else parts[a - 1:])
            if "f" in f:
                s = s.lower()
            if "h" in f:
                m = re.match(r"\s*([\d.]+)\s*([KMGTP]?)", s)
                if m:
                    return ("KMGTP".find(m.group(2)) + 1 if m.group(2) else 0, float(m.group(1)), s)
                return (-1, 0.0, s)
            if "n" in f:
                return (_num(s), s)
            return (0, s)
        lines.sort(key=keyf, reverse="r" in f)
        if "u" in f:
            seen, uniq = set(), []
            for ln in lines:
                k = keyf(ln)
                if k not in seen:
                    seen.add(k)
                    uniq.append(ln)
            lines = uniq
        if "o" in f:
            node = self.get(f["o"]) or self._create(f["o"], is_dir=False, cmd="sort")
            node.content = _join(lines)
            return None
        return Res(_join(lines))

    def cmd_uniq(self, args):
        f, rest = self._opts(args, "", "uniq", "cdui")
        lines = _lines(self._text_in(rest[:1], "uniq"))
        groups: list[list] = []
        for ln in lines:
            k = ln.lower() if "i" in f else ln
            if groups and groups[-1][0] == k:
                groups[-1][2] += 1
            else:
                groups.append([k, ln, 1])
        out = []
        for _, ln, n in groups:
            if "d" in f and n < 2 or "u" in f and n > 1:
                continue
            out.append(f"{n:>7} {ln}" if "c" in f else ln)
        return Res(_join(out))

    def cmd_wc(self, args):
        f, rest = self._opts(args, "", "wc", "lwcm")
        which = [k for k in "lwc" if k in f or (k == "c" and "m" in f)] or ["l", "w", "c"]
        rows = []
        tot = {"l": 0, "w": 0, "c": 0}
        for name, text in self._input(rest, "wc"):
            vals = {"l": text.count("\n"), "w": len(text.split()), "c": len(text.encode())}
            for k in tot:
                tot[k] += vals[k]
            rows.append(([vals[k] for k in which], name if rest else ""))
        if len(rows) > 1:
            rows.append(([tot[k] for k in which], "total"))
        width = max(len(str(v)) for vals, _ in rows for v in vals) if len(which) > 1 or len(rows) > 1 else 0
        out = []
        for vals, name in rows:
            nums = " ".join(f"{v:>{width}}" for v in vals)
            out.append(f"{nums} {name}".rstrip() if name else nums)
        return "\n".join(out)

    def cmd_cut(self, args):
        f, rest = self._opts(args, "dfc", "cut", "s")
        if "f" not in f and "c" not in f:
            raise ShellError("cut: you must specify a list of bytes, characters, or fields")
        text = self._text_in(rest, "cut")
        out = []
        if "c" in f:
            spans = _field_list(f["c"], "cut")
            for ln in _lines(text):
                out.append("".join(ch for k, ch in enumerate(ln, 1) if any(a <= k <= b for a, b in spans)))
            return Res(_join(out))
        d = f.get("d", "\t")
        if len(d) != 1:
            raise ShellError("cut: the delimiter must be a single character")
        spans = _field_list(f["f"], "cut")
        for ln in _lines(text):
            if d not in ln:
                if "s" not in f:
                    out.append(ln)
                continue
            parts = ln.split(d)
            out.append(d.join(p for k, p in enumerate(parts, 1) if any(a <= k <= b for a, b in spans)))
        return Res(_join(out))

    def cmd_tr(self, args):
        f, rest = self._opts(args, "", "tr", "dsc")
        if not rest:
            raise ShellError("tr: missing operand")
        if self.stdin is None:
            raise ShellError("tr: (tr only reads stdin: pipe text into it, or use < FILE)")
        text = self.stdin.read_all()
        s1 = _tr_set(rest[0])
        if "d" in f:
            if "c" in f:
                text = "".join(ch for ch in text if ch in s1)
            else:
                text = "".join(ch for ch in text if ch not in s1)
            if "s" in f and len(rest) > 1:
                text = self._squeeze(text, _tr_set(rest[1]))
            return Res(text)
        if len(rest) > 1:
            s2 = _tr_set(rest[1])
            if s2:
                s2 = s2 + s2[-1] * max(0, len(s1) - len(s2))
                table = {ord(a): b for a, b in zip(s1, s2)}
                text = text.translate(table)
            if "s" in f:
                text = self._squeeze(text, s2)
        elif "s" in f:
            text = self._squeeze(text, s1)
        else:
            raise ShellError("tr: missing operand after SET1")
        return Res(text)

    @staticmethod
    def _squeeze(text: str, chars: str) -> str:
        out = []
        for ch in text:
            if out and ch == out[-1] and ch in chars:
                continue
            out.append(ch)
        return "".join(out)

    def cmd_tee(self, args):
        f, rest = self._opts(args, "", "tee", "a")
        text = self.stdin.read_all() if self.stdin else ""
        for p in rest:
            node = self.get(p)
            if node is None:
                node = self._create(p, is_dir=False, cmd="tee")
            elif node.is_dir:
                raise ShellError(f"tee: {p}: Is a directory")
            elif not self.can(node, "w"):
                self.err.write(f"tee: {p}: Permission denied\n")
                continue
            node.content = node.content + text if "a" in f else text
        return Res(text)

    def cmd_xargs(self, args):
        f, rest = self._opts(args, "nI", "xargs", "r0t")
        text = self.stdin.read_all() if self.stdin else ""
        items = text.split("\0") if "0" in f else text.split()
        items = [x for x in items if x]
        cmd = rest or ["echo"]
        if not items and "r" in f:
            return None
        if "I" in f:
            ph = f["I"]
            batches = [[x.replace(ph, it) for x in cmd] for it in text.splitlines() if it.strip()]
        else:
            n = int(f["n"]) if "n" in f else len(items) or 1
            batches = [cmd + items[k:k + n] for k in range(0, max(len(items), 1), n)] if items else [cmd]
        out = []
        status = 0
        for argv in batches:
            try:
                out.append(self._dispatch(argv))
            except ShellError as e:
                status = 123
                if str(e):
                    self.err.write(str(e) + "\n")
        return Res("".join(out), status)

    # ----- sed -----
    def cmd_sed(self, args):
        scripts = []
        files = []
        flags = set()
        i = 0
        while i < len(args):
            a = args[i]
            if a == "-e" and i + 1 < len(args):
                scripts.append(args[i + 1])
                i += 2
                continue
            if a.startswith("-") and len(a) > 1 and not scripts and a != "-":
                for ch in a[1:]:
                    if ch not in "niErs":
                        raise ShellError(f"sed: invalid option -- '{ch}'")
                    flags.add(ch)
                i += 1
                continue
            if not scripts:
                scripts.append(a)
            else:
                files.append(a)
            i += 1
        if not scripts:
            raise ShellError("Usage: sed [OPTION]... {script} [input-file]...")
        prog = self._sed_parse("\n".join(scripts), extended=bool(flags & {"E", "r"}))
        if "i" in flags:
            if not files:
                raise ShellError("sed: no input files")
            for p in files:
                node = self.get(p)
                if node is None or node.is_dir:
                    raise ShellError(f"sed: can't read {p}: No such file or directory")
                if not self.can(node, "w") or not self.can(node, "r"):
                    raise ShellError(f"sed: couldn't open {p}: Permission denied")
                node.content = _join(self._sed_run(prog, _lines(node.content), "n" in flags))
            return None
        lines = _lines(self._text_in(files, "sed"))
        return Res(_join(self._sed_run(prog, lines, "n" in flags)))

    def _sed_parse(self, src: str, extended: bool) -> list:
        cmds = []
        i = 0
        n = len(src)

        def addr(i):
            if i < n and src[i].isdigit():
                j = i
                while j < n and src[j].isdigit():
                    j += 1
                return ("line", int(src[i:j])), j
            if i < n and src[i] == "$":
                return ("last", None), i + 1
            if i < n and src[i] in "/\\":
                delim = src[i] if src[i] == "/" else src[i + 1]
                start = i + 1 if src[i] == "/" else i + 2
                j = start
                while j < n and src[j] != delim:
                    j += 2 if src[j] == "\\" else 1
                if j >= n:
                    raise ShellError("sed: -e expression #1: unterminated address regex")
                rx = re.compile(to_python_regex(src[start:j], extended))
                return ("re", rx), j + 1
            return None, i

        while i < n:
            while i < n and src[i] in " \t\n;":
                i += 1
            if i >= n:
                break
            a1, i = addr(i)
            a2 = None
            if a1 and i < n and src[i] == ",":
                a2, i = addr(i + 1)
            neg = False
            while i < n and src[i] in " !":
                if src[i] == "!":
                    neg = True
                i += 1
            if i >= n:
                raise ShellError("sed: -e expression #1: missing command")
            c = src[i]
            i += 1
            if c == "s":
                delim = src[i]
                parts = []
                j = i + 1
                cur = []
                while j < n and len(parts) < 2:
                    if src[j] == "\\" and j + 1 < n:
                        if src[j + 1] == delim:
                            cur.append(delim)
                        else:
                            cur.append(src[j:j + 2])
                        j += 2
                        continue
                    if src[j] == delim:
                        parts.append("".join(cur))
                        cur = []
                        j += 1
                        continue
                    cur.append(src[j])
                    j += 1
                if len(parts) < 2:
                    raise ShellError("sed: -e expression #1: unterminated `s' command")
                k = j
                while k < n and src[k] not in ";\n}":
                    k += 1
                fl = src[j:k].strip()
                i = k
                if any(ch not in "gipI0123456789" for ch in fl):
                    raise ShellError(f"sed: -e expression #1: unknown option to `s'")
                try:
                    rx = re.compile(to_python_regex(parts[0], extended), re.I if ("i" in fl or "I" in fl) else 0)
                except re.error:
                    raise ShellError("sed: -e expression #1: invalid regex")
                rep = re.sub(r"\\(\d)", r"\\g<\1>", parts[1].replace("\\&", "\0AMP\0"))
                rep = rep.replace("&", "\\g<0>").replace("\0AMP\0", "&").replace("\\n", "\n")
                count = 0 if "g" in fl else int(re.sub(r"\D", "", fl) or 1)
                cmds.append((a1, a2, neg, "s", (rx, rep, "g" in fl, count, "p" in fl)))
            elif c in "dpqP=":
                cmds.append((a1, a2, neg, c, None))
            elif c in "aic":
                j = i
                while j < n and src[j] in " \\":
                    j += 1
                k = j
                while k < n and src[k] != "\n":
                    k += 1
                cmds.append((a1, a2, neg, c, src[j:k]))
                i = k
            elif c == "y":
                delim = src[i]
                p = src[i + 1:].split(delim)
                if len(p) < 3 or len(p[0]) != len(p[1]):
                    raise ShellError("sed: -e expression #1: strings for `y' command are different lengths")
                cmds.append((a1, a2, neg, "y", str.maketrans(p[0], p[1])))
                i = i + 1 + len(p[0]) + 1 + len(p[1]) + 1
            else:
                raise ShellError(f"sed: -e expression #1: unknown command: `{c}'")
        return cmds

    def _sed_run(self, prog: list, lines: list[str], quiet: bool) -> list[str]:
        out = []
        active: dict[int, bool] = {}
        total = len(lines)
        for ln_no, line in enumerate(lines, 1):
            deleted = False
            before, after = [], []
            quit_now = False
            for k, (a1, a2, neg, c, arg) in enumerate(prog):
                hit = self._sed_match(k, a1, a2, ln_no, total, line, active)
                if hit == neg:
                    continue
                if c == "s":
                    rx, rep, g, count, p = arg
                    if g:
                        new, nsub = rx.subn(rep, line)
                    else:
                        nsub = 0
                        new = line
                        matches = list(rx.finditer(line))
                        if len(matches) >= count:
                            m = matches[count - 1]
                            new = line[:m.start()] + m.expand(rep) + line[m.end():]
                            nsub = 1
                    line = new
                    if nsub and p:
                        out.append(line)
                elif c == "d":
                    deleted = True
                    break
                elif c in "pP":
                    out.append(line)
                elif c == "=":
                    out.append(str(ln_no))
                elif c == "q":
                    quit_now = True
                    break
                elif c == "a":
                    after.append(arg)
                elif c == "i":
                    before.append(arg)
                elif c == "c":
                    out.append(arg)
                    deleted = True
                    break
                elif c == "y":
                    line = line.translate(arg)
            out[len(out):] = []
            if before:
                out[len(out):] = before
            if not deleted and not quiet:
                out.append(line)
            out += after
            if quit_now:
                break
        return out

    @staticmethod
    def _sed_match(k, a1, a2, ln_no, total, line, active) -> bool:
        def one(a):
            kind, v = a
            if kind == "line":
                return ln_no == v
            if kind == "last":
                return ln_no == total
            return bool(v.search(line))
        if a1 is None:
            return True
        if a2 is None:
            return one(a1)
        if active.get(k):
            if (a2[0] == "line" and ln_no >= a2[1]) or (a2[0] != "line" and one(a2)):
                active[k] = False
            return True
        if one(a1):
            active[k] = not (a2[0] == "line" and ln_no >= a2[1])
            return True
        return False

    # ----- awk -----
    def cmd_awk(self, args):
        sep = None
        assigns = {}
        i = 0
        while i < len(args) and args[i].startswith("-") and args[i] != "-":
            a = args[i]
            if a.startswith("-F"):
                if len(a) > 2:
                    sep = a[2:]
                else:
                    i += 1
                    sep = args[i] if i < len(args) else None
            elif a == "-v" and i + 1 < len(args):
                k, _, v = args[i + 1].partition("=")
                assigns[k] = v
                i += 1
            else:
                raise ShellError(f"awk: not an option: {a}")
            i += 1
        if i >= len(args):
            raise ShellError("usage: awk [-F fs][-v var=value] 'prog' [file ...]")
        from .awk import Awk, AwkError
        try:
            prog = Awk(args[i])
        except AwkError as e:
            raise ShellError(f"awk: syntax error: {e}", 2)
        text = self._text_in(args[i + 1:], "awk")
        if sep == "t" or sep == "\\t":
            sep = "\t"
        try:
            return Res(prog.run(_lines(text), sep, assigns))
        except AwkError as e:
            raise ShellError(f"awk: {e}", 2)
