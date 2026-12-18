"""A small awk: enough for the Rootlands' lessons.

Supported: BEGIN/END, /regex/ and expression patterns, fields ($1, $NF, $0),
NR, NF, FS, OFS, variables, associative arrays (count[$1]++), print, printf,
if/else, for (k in arr), C-style for, next, and the functions length, substr,
tolower, toupper, int, index, split, sprintf.
"""
from __future__ import annotations

import re

from .shelltools import to_python_regex


class AwkError(Exception):
    pass


class _Next(Exception):
    pass


def _tokens(src: str) -> list[tuple[str, str]]:
    toks = []
    i, n = 0, len(src)
    prev = None
    while i < n:
        c = src[i]
        if c in " \t\r":
            i += 1
            continue
        if c == "\\" and i + 1 < n and src[i + 1] == "\n":
            i += 2
            continue
        if c == "#":
            while i < n and src[i] != "\n":
                i += 1
            continue
        if c in "\n;":
            toks.append(("nl", c))
            i += 1
            prev = "nl"
            continue
        if c == '"':
            j = i + 1
            out = []
            while j < n and src[j] != '"':
                if src[j] == "\\" and j + 1 < n:
                    out.append({"n": "\n", "t": "\t", '"': '"', "\\": "\\", "/": "/"}.get(src[j + 1], src[j + 1]))
                    j += 2
                    continue
                out.append(src[j])
                j += 1
            if j >= n:
                raise AwkError("unterminated string")
            toks.append(("str", "".join(out)))
            i = j + 1
            prev = "str"
            continue
        if c == "/" and prev in (None, "nl", "op", "{", "(", ",", "!", "~"):
            j = i + 1
            while j < n and src[j] != "/":
                j += 2 if src[j] == "\\" else 1
            if j >= n:
                raise AwkError("unterminated regex")
            toks.append(("re", src[i + 1:j]))
            i = j + 1
            prev = "re"
            continue
        m = re.match(r"\d+(\.\d+)?([eE][-+]?\d+)?", src[i:])
        if m:
            toks.append(("num", m.group(0)))
            i += len(m.group(0))
            prev = "num"
            continue
        m = re.match(r"[A-Za-z_]\w*", src[i:])
        if m:
            toks.append(("name", m.group(0)))
            i += len(m.group(0))
            prev = "name"
            continue
        for op in ("+=", "-=", "*=", "/=", "%=", "++", "--", "==", "!=", "<=", ">=", "&&", "||", "!~",
                   "+", "-", "*", "/", "%", "<", ">", "!", "~", "=", "(", ")", "{", "}", "[", "]", ",", "$",
                   "?", ":"):
            if src.startswith(op, i):
                kind = op if op in ("{", "}", "(", ")") else "op"
                toks.append((kind, op))
                i += len(op)
                prev = kind if op not in (")", "]") else "name"
                break
        else:
            raise AwkError(f"unexpected character '{c}'")
    return toks


def _num(v) -> float:
    if isinstance(v, (int, float)):
        return v
    m = re.match(r"\s*[-+]?(\d+\.?\d*|\.\d+)([eE][-+]?\d+)?", str(v))
    return float(m.group(0)) if m else 0.0


def _looks_num(v) -> bool:
    return isinstance(v, (int, float)) or re.fullmatch(r"\s*[-+]?(\d+\.?\d*|\.\d+)([eE][-+]?\d+)?\s*", str(v)) is not None


def _str(v) -> str:
    if isinstance(v, float):
        if v == int(v) and abs(v) < 1e16:
            return str(int(v))
        return f"{v:.6g}"
    return str(v)


class Awk:
    def __init__(self, src: str):
        self.toks = _tokens(src)
        self.i = 0
        self.rules = []  # (kind, pattern, action)
        self._parse_program()

    # ---------------------------------------------------------------- parsing
    def peek(self, k=0):
        j = self.i + k
        return self.toks[j] if j < len(self.toks) else ("eof", "")

    def take(self, kind=None, val=None):
        t = self.peek()
        if (kind and t[0] != kind) or (val is not None and t[1] != val):
            raise AwkError(f"unexpected '{t[1] or 'end'}'")
        self.i += 1
        return t

    def skip_nl(self):
        while self.peek()[0] == "nl":
            self.i += 1

    def _parse_program(self):
        self.skip_nl()
        while self.peek()[0] != "eof":
            t = self.peek()
            if t == ("name", "BEGIN") or t == ("name", "END"):
                self.i += 1
                self.skip_nl()
                self.rules.append((t[1], None, self._block()))
            else:
                pat = None
                if t[0] != "{":
                    pat = self._expr()
                    if self.peek()[0] == "op" and self.peek()[1] == ",":
                        raise AwkError("range patterns are not supported here")
                act = self._block() if self.peek()[0] == "{" else None
                self.rules.append(("main", pat, act))
            self.skip_nl()

    def _block(self):
        self.take("{")
        stmts = []
        self.skip_nl()
        while self.peek()[0] != "}":
            if self.peek()[0] == "eof":
                raise AwkError("missing }")
            stmts.append(self._stmt())
            self.skip_nl()
        self.take("}")
        return ("block", stmts)

    def _simple_end(self):
        if self.peek()[0] == "nl":
            self.i += 1

    def _stmt(self):
        t = self.peek()
        if t[0] == "{":
            return self._block()
        if t == ("name", "if"):
            self.i += 1
            self.take("(")
            cond = self._expr()
            self.take(")")
            self.skip_nl()
            body = self._stmt()
            save = self.i
            self.skip_nl()
            if self.peek() == ("name", "else"):
                self.i += 1
                self.skip_nl()
                return ("if", cond, body, self._stmt())
            self.i = save
            return ("if", cond, body, None)
        if t == ("name", "for"):
            self.i += 1
            self.take("(")
            if self.peek()[0] == "name" and self.peek(1) == ("name", "in"):
                var = self.take("name")[1]
                self.i += 1
                arr = self.take("name")[1]
                self.take(")")
                self.skip_nl()
                return ("forin", var, arr, self._stmt())
            init = self._expr() if self.peek()[0] != "nl" else None
            self.take("nl")
            cond = self._expr() if self.peek()[0] != "nl" else None
            self.take("nl")
            step = self._expr() if self.peek()[0] != ")" else None
            self.take(")")
            self.skip_nl()
            return ("for", init, cond, step, self._stmt())
        if t == ("name", "next"):
            self.i += 1
            self._simple_end()
            return ("next",)
        if t[0] == "name" and t[1] in ("print", "printf"):
            self.i += 1
            args = []
            if self.peek()[0] == "(":  # print(a, b) / printf("%s", x)
                save = self.i
                try:
                    self.i += 1
                    inner = [self._expr()]
                    while self.peek() == ("op", ","):
                        self.i += 1
                        inner.append(self._expr())
                    self.take(")")
                    if self.peek()[0] in ("nl", "}", "eof"):
                        self._simple_end()
                        return (t[1], inner)
                except AwkError:
                    pass
                self.i = save
            if self.peek()[0] not in ("nl", "}", "eof"):
                args.append(self._expr(no_gt=True))
                while self.peek() == ("op", ","):
                    self.i += 1
                    args.append(self._expr(no_gt=True))
            if self.peek() == ("op", ">"):
                raise AwkError("print > file is not supported here")
            self._simple_end()
            return (t[1], args)
        e = self._expr()
        self._simple_end()
        return ("expr", e)

    # expressions, lowest to highest precedence
    def _expr(self, no_gt=False):
        return self._ternary(no_gt)

    def _ternary(self, no_gt):
        c = self._or(no_gt)
        if self.peek() == ("op", "?"):
            self.i += 1
            a = self._ternary(no_gt)
            self.take("op", ":")
            b = self._ternary(no_gt)
            return ("?", c, a, b)
        if self.peek()[0] == "op" and self.peek()[1] in ("=", "+=", "-=", "*=", "/=", "%="):
            if c[0] not in ("var", "idx", "field"):
                raise AwkError("can't assign to that")
            op = self.take()[1]
            return ("assign", op, c, self._ternary(no_gt))
        return c

    def _or(self, no_gt):
        a = self._and(no_gt)
        while self.peek() == ("op", "||"):
            self.i += 1
            self.skip_nl()
            a = ("||", a, self._and(no_gt))
        return a

    def _and(self, no_gt):
        a = self._in(no_gt)
        while self.peek() == ("op", "&&"):
            self.i += 1
            self.skip_nl()
            a = ("&&", a, self._in(no_gt))
        return a

    def _in(self, no_gt):
        a = self._match(no_gt)
        if self.peek() == ("name", "in"):
            self.i += 1
            return ("in", a, self.take("name")[1])
        return a

    def _match(self, no_gt):
        a = self._cmp(no_gt)
        while self.peek()[0] == "op" and self.peek()[1] in ("~", "!~"):
            op = self.take()[1]
            a = (op, a, self._cmp(no_gt))
        return a

    def _cmp(self, no_gt):
        a = self._concat(no_gt)
        ops = ("<", "<=", "==", "!=", ">=") + (() if no_gt else (">",))
        if self.peek()[0] == "op" and self.peek()[1] in ops:
            op = self.take()[1]
            return ("cmp", op, a, self._concat(no_gt))
        return a

    def _concat(self, no_gt):
        a = self._add()
        while True:
            t = self.peek()
            starts = t[0] in ("num", "str", "re", "(") or (t[0] == "name" and t[1] not in ("in", "if", "else"))\
                or (t[0] == "op" and t[1] in ("$", "!", "-", "++", "--"))
            if not starts or (t[0] == "op" and t[1] == "-"):
                return a
            a = ("concat", a, self._add())

    def _add(self):
        a = self._mul()
        while self.peek()[0] == "op" and self.peek()[1] in ("+", "-"):
            op = self.take()[1]
            a = ("bin", op, a, self._mul())
        return a

    def _mul(self):
        a = self._unary()
        while self.peek()[0] == "op" and self.peek()[1] in ("*", "/", "%"):
            op = self.take()[1]
            a = ("bin", op, a, self._unary())
        return a

    def _unary(self):
        t = self.peek()
        if t == ("op", "!"):
            self.i += 1
            return ("not", self._unary())
        if t == ("op", "-"):
            self.i += 1
            return ("neg", self._unary())
        if t == ("op", "+"):
            self.i += 1
            return ("num", _num(0)) if False else ("bin", "+", ("num", 0.0), self._unary())
        if t[0] == "op" and t[1] in ("++", "--"):
            self.i += 1
            target = self._postfix()
            return ("preinc", t[1], target)
        return self._postfix()

    def _postfix(self):
        a = self._primary()
        t = self.peek()
        if t[0] == "op" and t[1] in ("++", "--") and a[0] in ("var", "idx", "field"):
            self.i += 1
            return ("postinc", t[1], a)
        return a

    def _primary(self):
        t = self.take()
        kind, v = t
        if kind == "num":
            return ("num", float(v))
        if kind == "str":
            return ("str", v)
        if kind == "re":
            return ("re", re.compile(to_python_regex(v, True)))
        if kind == "(":
            e = self._expr()
            self.take(")")
            return e
        if kind == "op" and v == "$":
            return ("field", self._primary_noconcat())
        if kind == "name":
            if self.peek()[0] == "(" and v in FUNCS:
                self.i += 1
                args = []
                if self.peek()[0] != ")":
                    args.append(self._expr())
                    while self.peek() == ("op", ","):
                        self.i += 1
                        args.append(self._expr())
                self.take(")")
                return ("call", v, args)
            if v == "length":
                return ("call", "length", [])
            if self.peek() == ("op", "["):
                self.i += 1
                k = self._expr()
                while self.peek() == ("op", ","):
                    self.i += 1
                    k = ("concat", ("concat", k, ("str", "\x1c")), self._expr())
                self.take("op", "]")
                return ("idx", v, k)
            return ("var", v)
        raise AwkError(f"unexpected '{v}'")

    def _primary_noconcat(self):
        t = self.peek()
        if t[0] == "op" and t[1] in ("++", "--"):
            return self._unary()
        return self._primary()

    # ---------------------------------------------------------------- running
    def run(self, lines: list[str], fs: str | None, assigns: dict) -> str:
        self.vars: dict = {"NR": 0.0, "NF": 0.0, "FS": fs if fs is not None else " ", "OFS": " ", "ORS": "\n"}
        self.vars.update(assigns)
        self.arrays: dict[str, dict] = {}
        self.out: list[str] = []
        self.fields: list[str] = [""]
        self.steps = 0
        for kind, _, act in self.rules:
            if kind == "BEGIN":
                self._exec(act)
        mains = [r for r in self.rules if r[0] == "main"]
        if mains or any(r[0] == "END" for r in self.rules):
            for line in lines:
                self.vars["NR"] = self.vars["NR"] + 1
                self._set_record(line)
                try:
                    for _, pat, act in mains:
                        if pat is None or self._truth(self._eval(pat)):
                            if act is None:
                                self.out.append(self.fields[0] + self.vars["ORS"])
                            else:
                                self._exec(act)
                except _Next:
                    continue
        for kind, _, act in self.rules:
            if kind == "END":
                self._exec(act)
        return "".join(self.out)

    def _set_record(self, line: str):
        fs = self.vars["FS"]
        if fs == " ":
            parts = line.split()
        elif len(fs) == 1:
            parts = line.split(fs)
        else:
            parts = re.split(fs, line)
        self.fields = [line] + parts
        self.vars["NF"] = float(len(parts))

    def _rebuild(self):
        self.fields[0] = self.vars["OFS"].join(self.fields[1:])

    def _truth(self, v) -> bool:
        if isinstance(v, (int, float)):
            return v != 0
        return v != ""

    def _exec(self, st):
        self.steps += 1
        if self.steps > 200000:
            raise AwkError("the program ran too long")
        k = st[0]
        if k == "block":
            for s in st[1]:
                self._exec(s)
        elif k == "expr":
            self._eval(st[1])
        elif k == "print":
            if not st[1]:
                self.out.append(self.fields[0] + self.vars["ORS"])
            else:
                self.out.append(self.vars["OFS"].join(_str(self._eval(a)) for a in st[1]) + self.vars["ORS"])
        elif k == "printf":
            vals = [self._eval(a) for a in st[1]]
            if vals:
                self.out.append(self._sprintf(_str(vals[0]), vals[1:]))
        elif k == "if":
            if self._truth(self._eval(st[1])):
                self._exec(st[2])
            elif st[3] is not None:
                self._exec(st[3])
        elif k == "forin":
            for key in list(self.arrays.get(st[2], {})):
                self.vars[st[1]] = key
                self._exec(st[3])
        elif k == "for":
            if st[1]:
                self._eval(st[1])
            while st[2] is None or self._truth(self._eval(st[2])):
                self._exec(st[4])
                if st[3]:
                    self._eval(st[3])
                self.steps += 1
                if self.steps > 200000:
                    raise AwkError("the loop ran too long")
        elif k == "next":
            raise _Next()

    @staticmethod
    def _sprintf(fmt: str, vals: list) -> str:
        it = iter(vals)

        def rep(m):
            spec = m.group(0)
            if spec == "%%":
                return "%"
            v = next(it, "")
            if spec[-1] in "di":
                return (spec[:-1] + "d") % int(_num(v))
            if spec[-1] in "fge":
                return spec % _num(v)
            if spec[-1] == "c":
                return str(v)[:1]
            return spec % _str(v)
        return re.sub(r"%[-+ 0#]*\d*(\.\d+)?[sdifgec%]", rep, fmt)

    def _get(self, target):
        k = target[0]
        if k == "var":
            return self.vars.get(target[1], "")
        if k == "idx":
            return self.arrays.setdefault(target[1], {}).setdefault(_str(self._eval(target[2])), "")
        n = int(_num(self._eval(target[1])))
        return self.fields[n] if 0 <= n < len(self.fields) else ""

    def _set(self, target, value):
        k = target[0]
        if k == "var":
            self.vars[target[1]] = value
            if target[1] == "NF":
                n = int(_num(value))
                self.fields = self.fields[:n + 1] + [""] * max(0, n + 1 - len(self.fields))
                self._rebuild()
        elif k == "idx":
            self.arrays.setdefault(target[1], {})[_str(self._eval(target[2]))] = value
        else:
            n = int(_num(self._eval(target[1])))
            if n == 0:
                self._set_record(_str(value))
                return
            while len(self.fields) <= n:
                self.fields.append("")
            self.fields[n] = _str(value)
            self.vars["NF"] = float(len(self.fields) - 1)
            self._rebuild()

    def _eval(self, e):
        k = e[0]
        if k == "num":
            return e[1]
        if k == "str":
            return e[1]
        if k == "re":
            return 1.0 if e[1].search(self.fields[0]) else 0.0
        if k in ("var", "idx", "field"):
            if k == "var" and e[1] in self.arrays:
                raise AwkError(f"can't use array {e[1]} in scalar context")
            return self._get(e)
        if k == "assign":
            op, target, val = e[1], e[2], self._eval(e[3])
            if op != "=":
                cur = _num(self._get(target))
                v = _num(val)
                val = {"+=": cur + v, "-=": cur - v, "*=": cur * v, "/=": cur / v if v else 0.0,
                       "%=": cur % v if v else 0.0}[op]
            self._set(target, val)
            return val
        if k in ("postinc", "preinc"):
            cur = _num(self._get(e[2]))
            new = cur + (1 if e[1] == "++" else -1)
            self._set(e[2], new)
            return cur if k == "postinc" else new
        if k == "bin":
            a, b = _num(self._eval(e[2])), _num(self._eval(e[3]))
            op = e[1]
            if op in "/%" and b == 0:
                raise AwkError("division by zero")
            return {"+": a + b, "-": a - b, "*": a * b, "/": a / b if b else 0, "%": a % b if b else 0}[op]
        if k == "neg":
            return -_num(self._eval(e[1]))
        if k == "not":
            return 0.0 if self._truth(self._eval(e[1])) else 1.0
        if k == "&&":
            return 1.0 if self._truth(self._eval(e[1])) and self._truth(self._eval(e[2])) else 0.0
        if k == "||":
            return 1.0 if self._truth(self._eval(e[1])) or self._truth(self._eval(e[2])) else 0.0
        if k == "concat":
            return _str(self._eval(e[1])) + _str(self._eval(e[2]))
        if k == "cmp":
            a, b = self._eval(e[2]), self._eval(e[3])
            if _looks_num(a) and _looks_num(b) and not (e[2][0] == "str" or e[3][0] == "str"):
                a, b = _num(a), _num(b)
            else:
                a, b = _str(a), _str(b)
            return 1.0 if {"<": a < b, "<=": a <= b, ">": a > b, ">=": a >= b, "==": a == b,
                           "!=": a != b}[e[1]] else 0.0
        if k in ("~", "!~"):
            s = _str(self._eval(e[1]))
            rx = e[2][1] if e[2][0] == "re" else re.compile(to_python_regex(_str(self._eval(e[2])), True))
            hit = rx.search(s) is not None
            return 1.0 if hit == (k == "~") else 0.0
        if k == "in":
            return 1.0 if _str(self._eval(e[1])) in self.arrays.get(e[2], {}) else 0.0
        if k == "?":
            return self._eval(e[2]) if self._truth(self._eval(e[1])) else self._eval(e[3])
        if k == "call":
            return self._call(e[1], e[2])
        raise AwkError("bad expression")

    def _call(self, name, args):
        vals = lambda: [self._eval(a) for a in args]  # noqa: E731
        if name == "length":
            if not args:
                return float(len(self.fields[0]))
            if args[0][0] == "var" and args[0][1] in self.arrays:
                return float(len(self.arrays[args[0][1]]))
            return float(len(_str(self._eval(args[0]))))
        if name == "split":
            if len(args) < 2 or args[1][0] != "var":
                raise AwkError("split needs an array name")
            src = _str(self._eval(args[0]))
            sep = _str(self._eval(args[2])) if len(args) > 2 else self.vars["FS"]
            parts = src.split() if sep == " " else src.split(sep)
            self.arrays[args[1][1]] = {str(i + 1): p for i, p in enumerate(parts)}
            return float(len(parts))
        v = vals()
        if name == "tolower":
            return _str(v[0]).lower()
        if name == "toupper":
            return _str(v[0]).upper()
        if name == "int":
            return float(int(_num(v[0])))
        if name == "substr":
            s = _str(v[0])
            start = int(_num(v[1])) if len(v) > 1 else 1
            if len(v) > 2:
                n = int(_num(v[2]))
                return s[max(start - 1, 0):max(start - 1, 0) + max(n + min(start - 1, 0), 0)]
            return s[max(start - 1, 0):]
        if name == "index":
            return float(_str(v[0]).find(_str(v[1])) + 1)
        if name == "split":
            if len(args) < 2 or args[1][0] != "var":
                raise AwkError("split needs an array name")
            sep = _str(v[2]) if len(v) > 2 else self.vars["FS"]
            parts = _str(v[0]).split() if sep == " " else _str(v[0]).split(sep)
            self.arrays[args[1][1]] = {str(i + 1): p for i, p in enumerate(parts)}
            return float(len(parts))
        if name == "sprintf":
            return self._sprintf(_str(v[0]), v[1:])
        raise AwkError(f"function {name} never defined")


FUNCS = {"length", "tolower", "toupper", "int", "substr", "index", "split", "sprintf"}
