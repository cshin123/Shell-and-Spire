"""A simulated Terraform, for the Forge Isles' Cartographers' Isle (Tier 6).

`terraform plan` really reads your .tf files (an HCL subset: blocks, attributes, strings with
${...}, lists, maps, references, count and for_each, a few functions, conditionals), compares them
with the state file, refreshes the state from the simulated cloud first (so changes made by hand
show up as drift), and prints a plan in Terraform's own format.

The cloud has one provider, "isles" (the Lattice's survey office), with a handful of resource
types. Its rules are Terraform's: some arguments can change in place, some force the object to be
destroyed and created again ("# forces replacement"), and computed values like ids are
"(known after apply)".

TerraformMixin plugs into FileSystem and provides `terraform` and `isles` (the cloud's own
imperative CLI, which changes things behind Terraform's back).
"""
from __future__ import annotations

import copy
import hashlib
import json
import posixpath
import re
from dataclasses import dataclass, field

from .shellcore import Res, ShellError

# type -> {argument: (kind, required, default, forces_replacement)}, computed attributes, allowed values
SCHEMA = {
    "isles_bucket": {"args": {"name": ("string", True, None, True), "versioning": ("bool", False, False, False),
                              "public": ("bool", False, False, False), "tags": ("map", False, {}, False),
                              "expire_days": ("number", False, None, False)},
                     "computed": ["id", "url"]},
    "isles_server": {"args": {"name": ("string", True, None, False), "size": ("string", True, None, False),
                              "image": ("string", True, None, True), "zone": ("string", False, "tallow-a", True),
                              "network_id": ("string", False, None, True), "tags": ("map", False, {}, False)},
                     "computed": ["id", "ip"]},
    "isles_db": {"args": {"name": ("string", True, None, True), "engine": ("string", True, None, True),
                          "size": ("string", True, None, False), "storage_gb": ("number", False, 20, False),
                          "password": ("string", True, None, False),
                          "deletion_protection": ("bool", False, False, False), "tags": ("map", False, {}, False)},
                 "computed": ["id", "endpoint"], "sensitive": ["password"]},
    "isles_network": {"args": {"name": ("string", True, None, False), "cidr": ("string", True, None, True)},
                      "computed": ["id"]},
    "isles_firewall": {"args": {"name": ("string", True, None, False), "server_id": ("string", True, None, True),
                                "port": ("number", True, None, False), "cidr": ("string", False, "0.0.0.0/0", False)},
                       "computed": ["id"]},
    "isles_dns": {"args": {"name": ("string", True, None, True), "zone": ("string", True, None, True),
                           "target": ("string", True, None, False), "ttl": ("number", False, 300, False)},
                  "computed": ["id", "fqdn"]},
}
VALUES = {("isles_server", "size"): ["small", "medium", "large", "xlarge"],
          ("isles_db", "size"): ["small", "medium", "large"],
          ("isles_db", "engine"): ["pg15", "pg16", "mysql8"]}
PRICES = {("isles_server", "small"): 12, ("isles_server", "medium"): 24, ("isles_server", "large"): 48,
          ("isles_server", "xlarge"): 96, ("isles_db", "small"): 30, ("isles_db", "medium"): 60,
          ("isles_db", "large"): 120}
PREFIX = {"isles_bucket": "bkt", "isles_server": "srv", "isles_db": "db", "isles_network": "net",
          "isles_firewall": "fw", "isles_dns": "dns"}


def monthly_cost(rtype: str, attrs: dict) -> float:
    if rtype == "isles_bucket":
        return 2.0
    if rtype == "isles_db":
        return PRICES.get((rtype, attrs.get("size")), 0) + 0.1 * float(attrs.get("storage_gb") or 0)
    return float(PRICES.get((rtype, attrs.get("size")), 0))


class Unknown:
    """A value Terraform only knows after apply."""

    def __repr__(self):
        return "(known after apply)"

    def __eq__(self, other):
        return isinstance(other, Unknown)

    def __hash__(self):
        return 0


UNKNOWN = Unknown()


class TFError(Exception):
    def __init__(self, title: str, detail: str = "", where: str = ""):
        super().__init__(title)
        self.title, self.detail, self.where = title, detail, where

    def render(self) -> str:
        out = f"╷\n│ Error: {self.title}\n"
        if self.where:
            out += f"│\n│   on {self.where}\n"
        if self.detail:
            out += "│\n" + "".join(f"│ {ln}\n" for ln in self.detail.split("\n"))
        return out + "╵\n"


# ---------------------------------------------------------------- HCL: tokens
_TOKEN = re.compile(r"""
    (?P<ws>[ \t\r]+) | (?P<nl>\n) |
    (?P<comment>\#[^\n]* | //[^\n]* | /\*.*?\*/) |
    (?P<heredoc><<-?(?P<tag>[A-Za-z_]+)\n) |
    (?P<num>\d+(\.\d+)?) |
    (?P<op>==|!=|<=|>=|&&|\|\||=>|\.\.\.|[{}\[\](),=:.?!<>+\-*/%]) |
    (?P<ident>[A-Za-z_][A-Za-z0-9_-]*) |
    (?P<str>")
""", re.S | re.X)


def tokenize(src: str, fname: str = "main.tf") -> list[tuple]:
    toks, i, line = [], 0, 1
    while i < len(src):
        m = _TOKEN.match(src, i)
        if not m:
            raise TFError("Invalid character", f'This character is not used within the language: "{src[i]}"',
                          f"{fname} line {line}")
        kind = m.lastgroup
        if kind == "tag":
            kind = "heredoc"
        if kind == "ws" or kind == "comment":
            line += m.group(0).count("\n")
            i = m.end()
            continue
        if kind == "nl":
            toks.append(("nl", "\n", line))
            line += 1
            i = m.end()
            continue
        if kind == "heredoc":
            tag = m.group("tag")
            end = re.compile(r"^\s*" + re.escape(tag) + r"\s*$", re.M)
            em = end.search(src, m.end())
            if not em:
                raise TFError("Unterminated template string", f"The heredoc needs a closing {tag} line.",
                              f"{fname} line {line}")
            body = src[m.end():em.start()]
            if m.group(0).startswith("<<-"):
                lines = body.split("\n")
                pad = min((len(x) - len(x.lstrip()) for x in lines if x.strip()), default=0)
                body = "\n".join(x[pad:] for x in lines)
            toks.append(("str", _template_parts(body, fname, line), line))
            line += src[m.start():em.end()].count("\n")
            i = em.end()
            continue
        if kind == "str":
            j, depth, buf = m.end(), 0, []
            while True:
                if j >= len(src) or (src[j] == "\n" and depth == 0):
                    raise TFError("Unterminated template string", "A string needs a closing quote.", f"{fname} line {line}")
                c = src[j]
                if c == "\\" and depth == 0:
                    buf.append({"n": "\n", "t": "\t", '"': '"', "\\": "\\"}.get(src[j + 1], "\\" + src[j + 1]))
                    j += 2
                    continue
                if src.startswith("${", j):
                    depth += 1
                    buf.append("${")
                    j += 2
                    continue
                if c == "}" and depth:
                    depth -= 1
                if c == '"' and depth == 0:
                    break
                buf.append(c)
                j += 1
            toks.append(("str", _template_parts("".join(buf), fname, line), line))
            i = j + 1
            continue
        toks.append((kind, m.group(0), line))
        i = m.end()
    toks.append(("eof", "", line))
    return toks


def _template_parts(s: str, fname: str, line: int) -> list:
    """'a-${var.x}-b' -> ['a-', <expr>, '-b']."""
    parts, i = [], 0
    while True:
        j = s.find("${", i)
        if j < 0:
            parts.append(s[i:])
            break
        parts.append(s[i:j])
        depth, k = 1, j + 2
        while k < len(s) and depth:
            depth += {"{": 1, "}": -1}.get(s[k], 0)
            k += 1
        inner = s[j + 2:k - 1]
        p = Parser(tokenize(inner, fname), fname)
        parts.append(p.expr())
        i = k
    return [x for x in parts if x != ""] or [""]


# ---------------------------------------------------------------- HCL: parser
@dataclass
class Block:
    type: str
    labels: list
    attrs: dict = field(default_factory=dict)      # name -> expression
    blocks: list = field(default_factory=list)
    file: str = ""
    line: int = 0

    def sub(self, t: str) -> list["Block"]:
        return [b for b in self.blocks if b.type == t]


class Parser:
    def __init__(self, toks, fname):
        self.t, self.i, self.fname = toks, 0, fname

    def peek(self, skip_nl=True):
        j = self.i
        while skip_nl and self.t[j][0] == "nl":
            j += 1
        return self.t[j]

    def next(self, skip_nl=True):
        while skip_nl and self.t[self.i][0] == "nl":
            self.i += 1
        tok = self.t[self.i]
        self.i += 1
        return tok

    def expect(self, val):
        tok = self.next()
        if tok[1] != val:
            raise TFError("Invalid expression" if val not in "{}" else "Missing brace",
                          f'Expected "{val}" but found "{tok[1] if tok[0] != "str" else "a string"}".',
                          f"{self.fname} line {tok[2]}")
        return tok

    def body(self, end="eof") -> tuple[dict, list]:
        attrs, blocks = {}, []
        while True:
            tok = self.peek()
            if tok[0] == "eof" or (end == "}" and tok[1] == "}"):
                return attrs, blocks
            name = self.next()
            if name[0] != "ident":
                raise TFError("Argument or block definition required",
                              "An argument or block definition is required here.", f"{self.fname} line {name[2]}")
            nxt = self.peek(skip_nl=False)
            if nxt[1] in ("=", ":"):
                self.next(skip_nl=False)
                if name[1] in attrs:
                    raise TFError("Attribute redefined", f'The argument "{name[1]}" was already set.',
                                  f"{self.fname} line {name[2]}")
                attrs[name[1]] = self.expr()
                continue
            labels = []
            while self.peek()[0] in ("str", "ident") and self.peek()[1] != "{":
                lt = self.next()
                labels.append("".join(p for p in lt[1] if isinstance(p, str)) if lt[0] == "str" else lt[1])
            if self.peek()[1] != "{":
                raise TFError("Invalid block definition" if labels else "Missing equals sign",
                              f'An argument needs "=" after "{name[1]}", or a block needs "{{".',
                              f"{self.fname} line {name[2]}")
            self.expect("{")
            a, b = self.body("}")
            self.expect("}")
            blocks.append(Block(name[1], labels, a, b, self.fname, name[2]))

    # expressions, lowest precedence first
    def expr(self):
        cond = self.or_()
        if self.peek(skip_nl=False)[1] == "?":
            self.next()
            a = self.expr()
            self.expect(":")
            b = self.expr()
            return ("cond", cond, a, b)
        return cond

    def _bin(self, sub, ops):
        left = sub()
        while self.peek(skip_nl=False)[1] in ops:
            op = self.next()[1]
            left = ("bin", op, left, sub())
        return left

    def or_(self):
        return self._bin(self.and_, ("||",))

    def and_(self):
        return self._bin(self.cmp, ("&&",))

    def cmp(self):
        return self._bin(self.add, ("==", "!=", "<", ">", "<=", ">="))

    def add(self):
        return self._bin(self.mul, ("+", "-"))

    def mul(self):
        return self._bin(self.unary, ("*", "/", "%"))

    def unary(self):
        if self.peek()[1] in ("!", "-"):
            op = self.next()[1]
            return ("un", op, self.unary())
        return self.postfix(self.primary())

    def postfix(self, e):
        while True:
            tok = self.peek(skip_nl=False)
            if tok[1] == ".":
                self.next()
                name = self.next()
                if name[0] == "num":
                    e = ("index", e, ("lit", int(name[1])))
                elif name[1] == "*":
                    e = ("splat", e)
                else:
                    e = ("attr", e, name[1])
            elif tok[1] == "[":
                self.next()
                if self.peek()[1] == "*":
                    self.next()
                    self.expect("]")
                    e = ("splat", e)
                else:
                    idx = self.expr()
                    self.expect("]")
                    e = ("index", e, idx)
            else:
                return e

    def primary(self):
        tok = self.next()
        k, v, line = tok
        if k == "num":
            return ("lit", float(v) if "." in v else int(v))
        if k == "str":
            return ("tmpl", v)
        if k == "ident":
            if v in ("true", "false"):
                return ("lit", v == "true")
            if v == "null":
                return ("lit", None)
            if self.peek(skip_nl=False)[1] == "(":
                self.next()
                args = []
                while self.peek()[1] != ")":
                    args.append(self.expr())
                    if self.peek()[1] == ",":
                        self.next()
                self.expect(")")
                return ("call", v, args)
            return ("ref", v)
        if v == "(":
            e = self.expr()
            self.expect(")")
            return e
        if v == "[":
            if self.peek()[0] == "ident" and self.peek()[1] == "for":
                return self._for("]")
            items = []
            while self.peek()[1] != "]":
                items.append(self.expr())
                if self.peek()[1] == ",":
                    self.next()
            self.expect("]")
            return ("list", items)
        if v == "{":
            if self.peek()[0] == "ident" and self.peek()[1] == "for":
                return self._for("}")
            items = []
            while self.peek()[1] != "}":
                kt = self.next()
                key = ("lit", kt[1]) if kt[0] in ("ident", "num") else ("tmpl", kt[1])
                if self.next(skip_nl=False)[1] not in ("=", ":"):
                    raise TFError("Missing key/value separator", "Expected an equals sign (\"=\") to mark the "
                                  "beginning of the attribute value.", f"{self.fname} line {kt[2]}")
                items.append((key, self.expr()))
                if self.peek(skip_nl=False)[1] == ",":
                    self.next()
            self.expect("}")
            return ("map", items)
        raise TFError("Invalid expression", f'Expected the start of an expression, but found "{v}".',
                      f"{self.fname} line {line}")

    def _for(self, close):
        self.next()  # for
        a = self.next()[1]
        b = None
        if self.peek()[1] == ",":
            self.next()
            b = self.next()[1]
        self.next()  # in
        coll = self.expr()
        self.expect(":")
        if close == "}":
            kexpr = self.expr()
            self.expect("=>")
            vexpr = self.expr()
        else:
            kexpr, vexpr = None, self.expr()
        cond = None
        if self.peek()[0] == "ident" and self.peek()[1] == "if":
            self.next()
            cond = self.expr()
        self.expect(close)
        return ("for", close, a, b, coll, kexpr, vexpr, cond)


def parse_hcl(src: str, fname: str = "main.tf") -> list[Block]:
    p = Parser(tokenize(src, fname), fname)
    _, blocks = p.body()
    for b in blocks:
        b.file = b.file or fname
    return blocks


def parse_tfvars(src: str, fname: str) -> dict:
    p = Parser(tokenize(src, fname), fname)
    attrs, _ = p.body()
    return {k: Evaluator({}).eval(v) for k, v in attrs.items()}


# ---------------------------------------------------------------- evaluation
FUNCS = {
    "length": lambda x: len(x), "upper": lambda s: str(s).upper(), "lower": lambda s: str(s).lower(),
    "join": lambda sep, xs: sep.join(map(str, xs)), "concat": lambda *xs: [i for x in xs for i in x],
    "format": lambda f, *a: re.sub(r"%[sdv]", "{}", f).format(*a), "tostring": str,
    "tonumber": lambda x: float(x) if "." in str(x) else int(x), "toset": lambda xs: sorted(set(xs), key=str),
    "tolist": list, "tomap": dict, "merge": lambda *ms: {k: v for m in ms for k, v in m.items()},
    "lookup": lambda m, k, d=None: m.get(k, d), "keys": lambda m: sorted(m), "values": lambda m: [m[k] for k in sorted(m)],
    "min": min, "max": max, "contains": lambda xs, v: v in xs, "range": lambda *a: list(range(*map(int, a))),
    "element": lambda xs, i: xs[int(i) % len(xs)], "coalesce": lambda *a: next((x for x in a if x not in (None, "")), None),
    "replace": lambda s, a, b: str(s).replace(a, b), "trimspace": lambda s: str(s).strip(),
    "split": lambda sep, s: str(s).split(sep), "abs": abs, "ceil": lambda x: -(-x // 1), "floor": lambda x: x // 1,
    "sensitive": lambda x: x, "nonsensitive": lambda x: x,
}


class Evaluator:
    def __init__(self, scope: dict, resolver=None):
        self.scope = scope            # name -> value (var, local, count, each, module, path)
        self.resolver = resolver      # (type, name) -> value of a resource (list/dict for count/for_each)

    def eval(self, e):
        k = e[0]
        if k == "lit":
            return e[1]
        if k == "tmpl":
            vals = [p if isinstance(p, str) else self.eval(p) for p in e[1]]
            if len(vals) == 1 and not isinstance(e[1][0], str):
                return vals[0]
            if any(isinstance(v, Unknown) for v in vals):
                return UNKNOWN
            return "".join(_tostr(v) for v in vals)
        if k == "list":
            return [self.eval(x) for x in e[1]]
        if k == "map":
            return {str(self.eval(a)): self.eval(b) for a, b in e[1]}
        if k == "ref":
            name = e[1]
            if name in self.scope:
                return self.scope[name]
            if name in ("var", "local", "count", "each", "module", "path"):
                raise TFError("Invalid reference", f'"{name}" can only be used as {name}.SOMETHING'
                              + (" inside a resource with count or for_each." if name in ("count", "each") else "."))
            return ("resource-type", name)
        if k == "attr":
            base = self.eval(e[1])
            if isinstance(base, tuple) and base and base[0] == "resource-type":
                if self.resolver is None:
                    raise TFError("Invalid reference", f"Resources can't be referenced here ({base[1]}.{e[2]}).")
                return self.resolver(base[1], e[2])
            return _get(base, e[2], e)
        if k == "index":
            base = self.eval(e[1])
            idx = self.eval(e[2])
            if isinstance(base, Unknown):
                return UNKNOWN
            try:
                return base[int(idx)] if isinstance(base, list) else base[str(idx)]
            except (KeyError, IndexError, ValueError):
                raise TFError("Invalid index", f"The given key does not identify an element in this collection value: {idx!r}.")
        if k == "splat":
            base = self.eval(e[1])
            if isinstance(base, Unknown):
                return UNKNOWN
            return _Splat(base if isinstance(base, list) else list(base.values()) if isinstance(base, dict) else [base])
        if k == "call":
            fn = FUNCS.get(e[1])
            if fn is None:
                raise TFError("Call to unknown function", f'There is no function named "{e[1]}".')
            args = [self.eval(a) for a in e[2]]
            if any(isinstance(a, Unknown) for a in args):
                return UNKNOWN
            try:
                return fn(*args)
            except (TypeError, ValueError, ZeroDivisionError) as ex:
                raise TFError("Invalid function argument", f"{e[1]}(): {ex}")
        if k == "cond":
            c = self.eval(e[1])
            if isinstance(c, Unknown):
                return UNKNOWN
            return self.eval(e[2] if c else e[3])
        if k == "un":
            v = self.eval(e[2])
            return (not v) if e[1] == "!" else -v
        if k == "bin":
            a, b = self.eval(e[2]), self.eval(e[3])
            if isinstance(a, Unknown) or isinstance(b, Unknown):
                return UNKNOWN
            op = e[1]
            try:
                return {"+": lambda: a + b, "-": lambda: a - b, "*": lambda: a * b, "/": lambda: a / b,
                        "%": lambda: a % b, "==": lambda: a == b, "!=": lambda: a != b, "<": lambda: a < b,
                        ">": lambda: a > b, "<=": lambda: a <= b, ">=": lambda: a >= b, "&&": lambda: a and b,
                        "||": lambda: a or b}[op]()
            except TypeError:
                raise TFError("Invalid operand", f"Unsuitable value for the {op} operator.")
        if k == "for":
            _, close, a, b, coll, kexpr, vexpr, cond = e
            c = self.eval(coll)
            items = list(c.items()) if isinstance(c, dict) else list(enumerate(c))
            out = {} if close == "}" else []
            for key, val in items:
                sub = dict(self.scope)
                if b is None:
                    sub[a] = val
                else:
                    sub[a], sub[b] = key, val
                ev = Evaluator(sub, self.resolver)
                if cond is not None and not ev.eval(cond):
                    continue
                if close == "}":
                    out[str(ev.eval(kexpr))] = ev.eval(vexpr)
                else:
                    out.append(ev.eval(vexpr))
            return out
        raise TFError("Invalid expression", repr(e))


class _Splat(list):
    """The result of x[*]: reading an attribute reads it from every element."""


def _get(base, name, e):
    if isinstance(base, Unknown):
        return UNKNOWN
    if isinstance(base, _Splat):
        return _Splat(_get(x, name, e) for x in base)
    if isinstance(base, dict):
        if name not in base:
            raise TFError("Unsupported attribute", f'This object does not have an attribute named "{name}".')
        return base[name]
    raise TFError("Unsupported attribute", f'Can\'t read "{name}" from a {type(base).__name__}.')


def _tostr(v) -> str:
    if isinstance(v, bool):
        return "true" if v else "false"
    if isinstance(v, float) and v.is_integer():
        return str(int(v))
    return str(v)


def _fmt(v) -> str:
    if isinstance(v, Unknown):
        return "(known after apply)"
    if isinstance(v, bool):
        return "true" if v else "false"
    if v is None:
        return "null"
    if isinstance(v, (int, float)):
        return _tostr(v)
    if isinstance(v, str):
        return json.dumps(v)
    if isinstance(v, list):
        return "[" + ", ".join(_fmt(x) for x in v) + "]"
    if isinstance(v, dict):
        return "{" + ", ".join(f"{k} = {_fmt(x)}" for k, x in sorted(v.items())) + "}"
    return str(v)


# ---------------------------------------------------------------- the configuration
@dataclass
class Instance:
    address: str
    type: str
    name: str
    module: str
    attrs: dict
    lifecycle: dict
    deps: set


@dataclass
class Change:
    address: str
    type: str
    action: str           # create | update | replace | delete | noop | read
    before: dict | None
    after: dict | None
    forces: list = field(default_factory=list)
    cbd: bool = False      # create_before_destroy


class Config:
    """A root module (and its child modules) read from a directory of .tf files."""

    def __init__(self, fs, d: str, variables: dict | None = None, module: str = "", inputs: dict | None = None,
                 lenient: bool = False):
        self.fs, self.dir, self.module = fs, d, module
        node = fs.get(d)
        if node is None or not node.is_dir:
            raise TFError("No configuration files", f"There are no .tf files in {d}.")
        files = sorted(n for n, c in node.children.items() if n.endswith(".tf") and not c.is_dir)
        if not files and not module:
            raise TFError("No configuration files",
                          "Apply requires configuration to be present. This directory has no .tf files.")
        self.blocks: list[Block] = []
        for f in files:
            self.blocks.extend(parse_hcl(node.children[f].content, f))
        self.vars_decl = {b.labels[0]: b for b in self.blocks if b.type == "variable" and b.labels}
        self.var_values = {}
        given = dict(variables or {}) if not module else dict(inputs or {})
        for name, b in self.vars_decl.items():
            if name in given:
                self.var_values[name] = _convert(given[name], b)
            elif "default" in b.attrs:
                self.var_values[name] = Evaluator({}).eval(b.attrs["default"])
            elif lenient:
                self.var_values[name] = UNKNOWN
                continue
            else:
                raise TFError("No value for required variable",
                              f'The root module input variable "{name}" is not set, and has no default value. Use a '
                              f'-var or -var-file command line argument to provide a value for this variable.'
                              if not module else f'The module {module} needs the input "{name}".',
                              f"{b.file} line {b.line}")
            for v in b.sub("validation"):
                ok = Evaluator({"var": self.var_values}).eval(v.attrs["condition"])
                if ok is False:
                    msg = Evaluator({}).eval(v.attrs.get("error_message", ("lit", "invalid value")))
                    raise TFError("Invalid value for variable", f"{msg}\n\nThis was checked by the validation rule "
                                  f"at {b.file} line {v.line}.", f"{b.file} line {b.line}")
        for k in given:
            if k not in self.vars_decl and not module:
                pass  # Terraform warns about undeclared -var values; the game lets it pass
        self.locals_expr = {}
        for b in self.blocks:
            if b.type == "locals":
                self.locals_expr.update(b.attrs)
        self.resources = [b for b in self.blocks if b.type == "resource"]
        self.modules = {b.labels[0]: b for b in self.blocks if b.type == "module" and b.labels}
        self.outputs = {b.labels[0]: b for b in self.blocks if b.type == "output" and b.labels}
        self._locals: dict = {}
        self._resolving: set = set()
        self.instances: dict[str, Instance] = {}
        self._by_res: dict[tuple, object] = {}
        self.children: dict[str, Config] = {}
        self.state_lookup = None
        for b in self.resources:
            if len(b.labels) != 2:
                raise TFError("Missing name for resource", 'A resource block needs two labels: the type and a name, '
                              'like resource "isles_server" "web".', f"{b.file} line {b.line}")
            if b.labels[0] not in SCHEMA:
                raise TFError("Invalid resource type", f'The provider isles does not support resource type '
                              f'"{b.labels[0]}".\n(It has: ' + ", ".join(SCHEMA) + ")", f"{b.file} line {b.line}")

    def prefix(self) -> str:
        return f"module.{self.module}." if self.module else ""

    def scope(self) -> dict:
        return {"var": self.var_values, "local": _LazyLocals(self), "module": _LazyModules(self),
                "path": {"module": self.dir, "root": self.dir}}

    def local(self, name):
        if name in self._locals:
            return self._locals[name]
        if name not in self.locals_expr:
            raise TFError("Reference to undeclared local value", f'A local value with the name "{name}" has not been declared.')
        if ("local", name) in self._resolving:
            raise TFError("Cycle", f"local.{name} refers to itself.")
        self._resolving.add(("local", name))
        v = Evaluator(self.scope(), self.resolve).eval(self.locals_expr[name])
        self._resolving.discard(("local", name))
        self._locals[name] = v
        return v

    def resolve(self, rtype: str, name: str):
        """The value of `rtype.name` (expanded, with computed attributes from state or unknown)."""
        key = (rtype, name)
        if key in self._by_res:
            return self._by_res[key]
        b = next((r for r in self.resources if r.labels == [rtype, name]), None)
        if b is None:
            raise TFError("Reference to undeclared resource",
                          f'A managed resource "{rtype}" "{name}" has not been declared in the '
                          f'{"root module" if not self.module else "module " + self.module}.')
        if key in self._resolving:
            raise TFError("Cycle", f"{rtype}.{name} depends on itself.")
        self._resolving.add(key)
        val = self._expand(b)
        self._resolving.discard(key)
        self._by_res[key] = val
        return val

    def _expand(self, b: Block):
        rtype, name = b.labels
        base_scope = self.scope()
        ev = Evaluator(base_scope, self.resolve)
        if "count" in b.attrs and "for_each" in b.attrs:
            raise TFError("Invalid combination of \"count\" and \"for_each\"", "Use one or the other.",
                          f"{b.file} line {b.line}")
        if "count" in b.attrs:
            n = ev.eval(b.attrs["count"])
            if isinstance(n, Unknown):
                raise TFError("Invalid count argument", 'The "count" value depends on resource attributes that '
                              "cannot be determined until apply.", f"{b.file} line {b.line}")
            out = []
            for i in range(int(n)):
                out.append(self._instance(b, f"{self.prefix()}{rtype}.{name}[{i}]", {**base_scope, "count": {"index": i}}))
            return out
        if "for_each" in b.attrs:
            coll = ev.eval(b.attrs["for_each"])
            if isinstance(coll, list):
                if any(not isinstance(x, str) for x in coll):
                    raise TFError("Invalid for_each argument", "for_each needs a map, or a set of strings "
                                  "(wrap a list in toset()).", f"{b.file} line {b.line}")
                coll = {x: x for x in coll}
            out = {}
            for k, v in coll.items():
                out[k] = self._instance(b, f'{self.prefix()}{rtype}.{name}["{k}"]', {**base_scope, "each": {"key": k, "value": v}})
            return out
        return self._instance(b, f"{self.prefix()}{rtype}.{name}", base_scope)

    def _instance(self, b: Block, address: str, scope: dict) -> dict:
        rtype, name = b.labels
        sch = SCHEMA[rtype]
        ev = Evaluator(scope, self.resolve)
        attrs = {}
        for k, e in b.attrs.items():
            if k in ("count", "for_each", "depends_on", "provider"):
                continue
            if k not in sch["args"]:
                raise TFError("Unsupported argument", f'An argument named "{k}" is not expected here.'
                              + (f' ("{k}" is computed: you read it, you don\'t set it.)' if k in sch["computed"] else ""),
                              f"{b.file} line {b.line}")
            attrs[k] = ev.eval(e)
        for k, (kind, req, default, _) in sch["args"].items():
            if k not in attrs or attrs[k] is None:
                if req:
                    raise TFError("Missing required argument", f'The argument "{k}" is required, but no definition '
                                  "was found.", f"{b.file} line {b.line}")
                attrs[k] = copy.deepcopy(default)
            elif kind == "number" and isinstance(attrs[k], str) and re.fullmatch(r"-?\d+(\.\d+)?", attrs[k]):
                attrs[k] = float(attrs[k]) if "." in attrs[k] else int(attrs[k])
            allowed = VALUES.get((rtype, k))
            if allowed and not isinstance(attrs[k], Unknown) and attrs[k] not in allowed:
                raise TFError("Invalid value", f'{rtype}.{k} must be one of: {", ".join(allowed)} (got "{attrs[k]}").',
                              f"{b.file} line {b.line}")
        lc = {}
        for l in b.sub("lifecycle"):
            for k, e in l.attrs.items():
                if k == "ignore_changes":
                    lc[k] = [_refname(x) for x in e[1]] if e[0] == "list" else []
                else:
                    lc[k] = Evaluator({}).eval(e)
        prior = self.state_lookup(address) if self.state_lookup else None
        forced = prior is not None and any(
            sch["args"][k][3] and not isinstance(attrs[k], Unknown) and prior.get(k) != attrs[k]
            for k in sch["args"] if k in attrs and k not in lc.get("ignore_changes", []))
        for c in sch["computed"]:
            attrs[c] = prior[c] if prior is not None and c in prior and not forced else UNKNOWN
        inst = Instance(address, rtype, name, self.module, attrs, lc, set())
        self.instances[address] = inst
        return attrs

    def expand_all(self, state_lookup):
        self.state_lookup = state_lookup
        for b in self.resources:
            self.resolve(*b.labels)
        for name in self.modules:
            self.child(name)
        out = dict(self.instances)
        for ch in self.children.values():
            out.update(ch.all_instances())
        return out

    def all_instances(self):
        out = dict(self.instances)
        for ch in self.children.values():
            out.update(ch.all_instances())
        return out

    def child(self, name: str) -> "Config":
        if name in self.children:
            return self.children[name]
        b = self.modules[name]
        src = Evaluator({}).eval(b.attrs.get("source", ("lit", "")))
        if not str(src).startswith(("./", "../")):
            raise TFError("Module source not supported here", f'The game\'s Terraform only reads local modules '
                          f'(source = "./modules/NAME"), not "{src}".', f"{b.file} line {b.line}")
        inited = getattr(self.fs, "tf_modules", {}).get(self.root_dir(), set())
        if name not in inited and not self.module:
            raise TFError("Module not installed", f'This module is not yet installed. Run "terraform init" to '
                          f'install all modules required by this configuration.', f"{b.file} line {b.line}")
        ev = Evaluator(self.scope(), self.resolve)
        inputs = {k: ev.eval(v) for k, v in b.attrs.items() if k not in ("source", "version", "count", "for_each",
                                                                         "depends_on", "providers")}
        path = posixpath.normpath(posixpath.join(self.dir, src))
        ch = Config(self.fs, path, module=(self.module + "." if self.module else "") + name, inputs=inputs)
        ch._root = self.root_dir()
        ch.expand_all(self.state_lookup)
        self.children[name] = ch
        return ch

    def root_dir(self) -> str:
        return getattr(self, "_root", self.dir)

    def output_values(self) -> dict:
        ev = Evaluator(self.scope(), self.resolve)
        out = {}
        for name, b in self.outputs.items():
            out[name] = (ev.eval(b.attrs["value"]), bool(Evaluator({}).eval(b.attrs.get("sensitive", ("lit", False)))))
        return out


class _LazyLocals(dict):
    def __init__(self, cfg):
        super().__init__()
        self.cfg = cfg

    def __contains__(self, k):
        return k in self.cfg.locals_expr

    def __getitem__(self, k):
        return self.cfg.local(k)

    def get(self, k, d=None):
        return self.cfg.local(k) if k in self.cfg.locals_expr else d


class _LazyModules(dict):
    def __init__(self, cfg):
        super().__init__()
        self.cfg = cfg

    def __contains__(self, k):
        return k in self.cfg.modules

    def __getitem__(self, k):
        if k not in self.cfg.modules:
            raise TFError("Reference to undeclared module", f'No module call named "{k}" is declared.')
        ch = self.cfg.child(k)
        return {n: v for n, (v, _) in ch.output_values().items()}


def _refname(e) -> str:
    if e[0] == "ref":
        return e[1]
    if e[0] == "tmpl":
        return "".join(p for p in e[1] if isinstance(p, str))
    if e[0] == "attr":
        return _refname(e[1]) + "." + e[2]
    return ""


def _convert(v, b: Block):
    t = b.attrs.get("type")
    tname = t[1] if t and t[0] == "ref" else (t[1] if t and t[0] == "call" else None)
    if tname == "number" and isinstance(v, str):
        try:
            return float(v) if "." in v else int(v)
        except ValueError:
            raise TFError("Invalid value for input variable", f'The value "{v}" is not a number.')
    if tname == "bool" and isinstance(v, str):
        return v == "true"
    return v


# ---------------------------------------------------------------- state, cloud and plans
@dataclass
class Workspace:
    dir: str
    state: dict
    path: str

    @property
    def resources(self) -> dict:
        return {r["address"]: r for r in self.state.get("resources", [])}


def _new_state() -> dict:
    return {"version": 4, "terraform_version": "1.9.8", "serial": 0, "lineage": "", "resources": [], "outputs": {}}


def _cloud_id(rtype: str, name: str, salt) -> str:
    return PREFIX[rtype] + "-" + hashlib.sha1(f"{rtype}|{name}|{salt}".encode()).hexdigest()[:8]


def plan_changes(cfg_instances: dict, state_res: dict, destroy=False, targets=None, replace=()) -> list[Change]:
    changes = []
    addrs = sorted(set(cfg_instances) | set(state_res), key=_addr_key)
    for a in addrs:
        if targets and not any(a == t or a.startswith(t + "[") or a.startswith(t + ".") for t in targets):
            continue
        inst = cfg_instances.get(a)
        prior = state_res.get(a)
        if destroy:
            if prior:
                changes.append(Change(a, prior["type"], "delete", prior["attributes"], None))
            continue
        if inst is None:
            changes.append(Change(a, prior["type"], "delete", prior["attributes"], None))
            continue
        if prior is None:
            changes.append(Change(a, inst.type, "create", None, inst.attrs))
            continue
        before = prior["attributes"]
        sch = SCHEMA[inst.type]
        ignore = set(inst.lifecycle.get("ignore_changes", []))
        after = dict(inst.attrs)
        for k in ignore:
            if k in before:
                after[k] = before[k]
        diff = [k for k in sch["args"] if k in after and _norm(after[k]) != _norm(before.get(k))]
        forces = [k for k in diff if sch["args"][k][3]]
        if a in replace:
            forces = forces or ["(-replace)"]
        if forces:
            after = {**after, **{c: UNKNOWN for c in sch["computed"]}}
            changes.append(Change(a, inst.type, "replace", before, after, forces,
                                  bool(inst.lifecycle.get("create_before_destroy"))))
        elif diff:
            after = {**after, **{c: before.get(c) for c in sch["computed"]}}
            changes.append(Change(a, inst.type, "update", before, after))
        else:
            changes.append(Change(a, inst.type, "noop", before, after))
    return changes


def _norm(v):
    if isinstance(v, float) and v.is_integer():
        return int(v)
    return v


def _addr_key(a: str):
    return [int(x) if x.isdigit() else x for x in re.split(r"(\d+)", a)]


def render_plan(changes: list[Change], drift: list[str], sensitive_of) -> str:
    acts = [c for c in changes if c.action != "noop"]
    out = []
    if drift:
        out.append("Note: Objects have changed outside of Terraform\n")
        out.append("Terraform detected the following changes made outside of Terraform since the last "
                   '"terraform apply":\n')
        out.extend(drift)
        out.append("")
    if not acts:
        out.append("No changes. Your infrastructure matches the configuration.\n")
        out.append("Terraform has compared your real infrastructure against your configuration and found no "
                   "differences, so no changes are needed.")
        return "\n".join(out)
    sym = {"create": "+", "update": "~", "delete": "-", "replace": "-/+"}
    names = {"create": "create", "update": "update in-place", "delete": "destroy",
             "replace": "destroy and then create replacement"}
    used = []
    for c in acts:
        key = "+/-" if c.action == "replace" and c.cbd else sym[c.action]
        if key not in used:
            used.append(key)
    legend = {"+": "create", "~": "update in-place", "-": "destroy", "-/+": "destroy and then create replacement",
              "+/-": "create replacement and then destroy"}
    out.append("Terraform used the selected providers to generate the following execution plan. Resource actions "
               "are indicated with the following symbols:")
    out += [f"  {k} {legend[k]}" for k in used]
    out.append("\nTerraform will perform the following actions:\n")
    for c in acts:
        verb = {"create": "will be created", "update": "will be updated in-place", "delete": "will be destroyed",
                "replace": "must be replaced"}[c.action]
        s = "+/-" if c.action == "replace" and c.cbd else sym[c.action]
        rtype = c.type
        rname = c.address.split(".")[-1].split("[")[0]
        out.append(f"  # {c.address} {verb}")
        out.append(f"{s:>3} resource \"{rtype}\" \"{rname}\" {{")
        sens = set(sensitive_of(rtype))
        keys = list(SCHEMA[rtype]["args"]) + SCHEMA[rtype]["computed"]
        for k in keys:
            b = (c.before or {}).get(k)
            a = (c.after or {}).get(k)
            show = lambda v: "(sensitive value)" if k in sens and v is not None and not isinstance(v, Unknown) else _fmt(v)
            if c.action == "create":
                if a is not None and a != {}:
                    out.append(f"      + {k:<20} = {show(a)}")
            elif c.action == "delete":
                if b is not None and b != {}:
                    out.append(f"      - {k:<20} = {show(b)} -> null")
            elif _norm(a) != _norm(b):
                note = "  # forces replacement" if c.action == "replace" and k in c.forces else ""
                out.append(f"      ~ {k:<20} = {show(b)} -> {show(a)}{note}")
        if c.action == "replace" and "(-replace)" in c.forces:
            out.append("        # (replacement requested with -replace)")
        out.append("    }\n")
    add = sum(c.action in ("create", "replace") for c in acts)
    chg = sum(c.action == "update" for c in acts)
    dst = sum(c.action in ("delete", "replace") for c in acts)
    out.append(f"Plan: {add} to add, {chg} to change, {dst} to destroy.")
    return "\n".join(out)


def counts(changes) -> tuple[int, int, int]:
    acts = [c for c in changes if c.action != "noop"]
    return (sum(c.action in ("create", "replace") for c in acts), sum(c.action == "update" for c in acts),
            sum(c.action in ("delete", "replace") for c in acts))


# ---------------------------------------------------------------- the CLI
class TerraformMixin:
    def init_tf(self):
        self.cloud: dict[str, dict] = {}            # id -> {"type", "attrs"}
        self.tf_inited: set[str] = set()
        self.tf_modules: dict[str, set] = {}
        self.tf_locks: dict[str, str] = {}          # dir -> who holds the state lock
        self.tf_salt = 0

    # ----- the cloud -----
    def cloud_find(self, rtype: str, name: str) -> tuple[str, dict] | None:
        for cid, obj in self.cloud.items():
            if obj["type"] == rtype and obj["attrs"].get("name") == name:
                return cid, obj
        return None

    def cloud_create(self, rtype: str, attrs: dict) -> dict:
        self.tf_salt += 1
        cid = _cloud_id(rtype, attrs.get("name", ""), self.tf_salt)
        a = {k: v for k, v in attrs.items() if not isinstance(v, Unknown)}
        a["id"] = cid
        if rtype == "isles_server":
            a["ip"] = f"10.4.{self.tf_salt % 250}.{10 + self.tf_salt % 200}"
        if rtype == "isles_bucket":
            a["url"] = f"https://{a.get('name')}.bucket.isles"
        if rtype == "isles_db":
            a["endpoint"] = f"{a.get('name')}.db.isles:5432"
        if rtype == "isles_dns":
            a["fqdn"] = f"{a.get('name')}.{a.get('zone')}"
        self.cloud[cid] = {"type": rtype, "attrs": a}
        return a

    # ----- files -----
    def _tf_dir(self, opts) -> str:
        return self.abspath(opts.get("chdir", "."))

    def _workspace(self, d: str) -> Workspace:
        path = posixpath.join(d, "terraform.tfstate")
        node = self.get(path)
        state = json.loads(node.content) if node is not None and node.content.strip() else _new_state()
        return Workspace(d, state, path)

    def _save_state(self, ws: Workspace):
        ws.state["serial"] = ws.state.get("serial", 0) + 1
        self._write(ws.path, json.dumps(ws.state, indent=2, default=lambda v: None))

    def _write(self, path: str, content: str):
        node = self.get(path)
        if node is None:
            parent = self.get(posixpath.dirname(path))
            from .shellcore import Node
            parent.children[posixpath.basename(path)] = Node(posixpath.basename(path), False, 0o644, "hero", "hero",
                                                            content)
        else:
            node.content = content

    def _vars(self, d: str, opts) -> dict:
        vals = {}
        node = self.get(d)
        files = sorted(n for n in node.children if n == "terraform.tfvars" or n.endswith(".auto.tfvars"))
        for f in files:
            vals.update(parse_tfvars(node.children[f].content, f))
        for f in opts.get("var-file", []):
            n = self.get(self.abspath(posixpath.join(d, f) if not f.startswith("/") else f))
            if n is None:
                raise TFError("Failed to read variables file", f'Given variables file {f} does not exist.')
            vals.update(parse_tfvars(n.content, f))
        for k in getattr(self, "exported", set()):
            if k.startswith("TF_VAR_"):
                vals.setdefault(k[7:], self.vars.get(k, ""))
        for kv in opts.get("var", []):
            if "=" not in kv:
                raise TFError("Invalid -var option", f'The given -var option "{kv}" is not correctly specified. '
                              "Must be a variable name and value separated by an equals sign, like -var=\"key=value\".")
            k, v = kv.split("=", 1)
            vals[k] = v
        return vals

    # ----- refresh and plan -----
    def _refresh(self, ws: Workspace) -> list[str]:
        """Read every object in state from the cloud; returns the drift notes."""
        notes = []
        keep = []
        for r in ws.state.get("resources", []):
            obj = self.cloud.get(r["attributes"].get("id"))
            if obj is None:
                notes.append(f"  # {r['address']} has been deleted\n  - resource \"{r['type']}\" "
                             f"\"{r['address'].split('.')[-1].split('[')[0]}\" {{\n      - id = {json.dumps(r['attributes'].get('id'))}\n    }}\n")
                continue
            diff = [k for k in obj["attrs"] if _norm(obj["attrs"][k]) != _norm(r["attributes"].get(k))]
            if diff:
                lines = [f"  # {r['address']} has changed", f"  ~ resource \"{r['type']}\" "
                         f"\"{r['address'].split('.')[-1].split('[')[0]}\" {{"]
                for k in diff:
                    lines.append(f"      ~ {k} = {_fmt(r['attributes'].get(k))} -> {_fmt(obj['attrs'][k])}")
                lines.append("    }\n")
                notes.append("\n".join(lines))
                r["attributes"] = dict(obj["attrs"])
            keep.append(r)
        ws.state["resources"] = keep
        return notes

    def tf_plan(self, d: str, opts) -> tuple[list[Change], list[str], Config, Workspace]:
        if d not in self.tf_inited:
            raise TFError("Inconsistent dependency lock file",
                          "The following dependency selections recorded in the lock file are inconsistent with the "
                          "current configuration:\n  - provider registry.terraform.io/isles/isles: required by this "
                          "configuration but no version is selected\n\nTo make the initial dependency selections "
                          'that will initialize the dependency lock file, run:\n  terraform init')
        if d in self.tf_locks and "lock" not in opts:
            who = self.tf_locks[d]
            raise TFError("Error acquiring the state lock",
                          f"Lock Info:\n  ID:        8f2c-41d7\n  Path:      {d}/terraform.tfstate\n"
                          f"  Operation: OperationTypeApply\n  Who:       {who}@lighthouse\n\nTerraform acquires a "
                          "state lock to protect the state from being written by multiple users at the same time. "
                          "Please resolve the issue above and try again. If you're sure no one else is running "
                          "Terraform here, `terraform force-unlock 8f2c-41d7` releases it.")
        ws = self._workspace(d)
        drift = [] if "refresh" in opts and opts["refresh"] == "false" else self._refresh(ws)
        cfg = Config(self, d, self._vars(d, opts))
        st = ws.resources
        insts = cfg.expand_all(lambda a: st[a]["attributes"] if a in st else None)
        targets = opts.get("target", [])
        replace = set(opts.get("replace", []))
        for a in replace:
            if a not in insts:
                raise TFError("Invalid -replace option", f"There's no resource instance {a} in the configuration.")
        if "refresh-only" in opts:
            changes = []
        else:
            changes = plan_changes(insts, st, destroy="destroy" in opts, targets=targets, replace=replace)
        for c in changes:
            if c.action in ("delete", "replace"):
                inst = insts.get(c.address)
                if inst is not None and inst.lifecycle.get("prevent_destroy"):
                    raise TFError("Instance cannot be destroyed",
                                  f"Resource {c.address} has lifecycle.prevent_destroy set, but the plan calls for this "
                                  "resource to be destroyed. To avoid this error and continue with the plan, either "
                                  "disable lifecycle.prevent_destroy or reduce the scope of the plan using the -target "
                                  "flag.")
                if c.before and c.before.get("deletion_protection") is True and c.type == "isles_db":
                    raise TFError(f"deleting {c.address}: deletion protection is on",
                                  "The database has deletion_protection = true: the cloud refuses to delete it. Turn "
                                  "it off first (and apply) if you really mean to delete it.")
        return changes, drift, cfg, ws

    def tf_apply_changes(self, changes: list[Change], ws: Workspace, cfg: Config | None):
        res = {r["address"]: r for r in ws.state.get("resources", [])}
        for c in changes:  # destroy first (create_before_destroy is shown in the plan; the game destroys first)
            if c.action in ("delete", "replace"):
                old = res.pop(c.address, None)
                if old:
                    self.cloud.pop(old["attributes"].get("id"), None)
        known: dict[str, dict] = {a: r["attributes"] for a, r in res.items()}
        pending = [c for c in changes if c.action in ("create", "replace", "update")]
        while pending:
            progress = False
            for c in list(pending):
                attrs = self._resolve_after(c, known, cfg)
                waiting = any(isinstance(v, Unknown) for k, v in attrs.items() if k not in SCHEMA[c.type]["computed"])
                if waiting and len(pending) > 1:
                    continue  # it needs something that hasn't been created yet
                pending.remove(c)
                progress = True
                if c.action in ("create", "replace"):
                    made = self.cloud_create(c.type, attrs)
                    res[c.address] = {"address": c.address, "type": c.type, "attributes": made}
                else:
                    cid = res[c.address]["attributes"]["id"]
                    upd = {k: v for k, v in attrs.items() if not isinstance(v, Unknown)}
                    upd["id"] = cid
                    self.cloud[cid] = {"type": c.type, "attrs": {**self.cloud.get(cid, {"attrs": {}})["attrs"], **upd}}
                    res[c.address] = {"address": c.address, "type": c.type, "attributes": dict(self.cloud[cid]["attrs"])}
                known[c.address] = res[c.address]["attributes"]
            if not progress:
                break
        ws.state["resources"] = sorted(res.values(), key=lambda r: _addr_key(r["address"]))
        self._apply_order = [c.address for c in changes]

    def _resolve_after(self, c: Change, known: dict, cfg: Config | None) -> dict:
        """Values that were unknown at plan time (a new network's id) are known once it exists: plan this
        resource again against everything that exists so far."""
        attrs = dict(c.after or {})
        if cfg is None or not any(isinstance(v, Unknown) for k, v in attrs.items() if k not in SCHEMA[c.type]["computed"]):
            return attrs
        cfg2 = Config(self, cfg.dir, dict(cfg.var_values))
        insts = cfg2.expand_all(lambda a: known.get(a) if a != c.address else None)
        inst = insts.get(c.address)
        if inst:
            for k, v in inst.attrs.items():
                if k not in SCHEMA[c.type]["computed"]:
                    attrs[k] = v
        return attrs

    def cmd_terraform(self, args):
        try:
            return self._terraform(args)
        except TFError as e:
            return Res(e.render(), 1)

    def _terraform(self, args):
        opts, pos = _parse_tfargs(args)
        if not pos or pos[0] in ("-help", "help", "--help"):
            return ("Usage: terraform [global options] <subcommand> [args]\n\nMain commands:\n  init      Prepare your "
                    "working directory\n  validate  Check whether the configuration is valid\n  plan      Show changes "
                    "required by the current configuration\n  apply     Create or update infrastructure\n  destroy   "
                    "Destroy previously-created infrastructure\n\nAll other commands:\n  fmt, force-unlock, import, "
                    "output, refresh, show, state, version")
        sub, rest = pos[0], pos[1:]
        d = self._tf_dir(opts)
        if sub == "version":
            return "Terraform v1.9.8\non linux_amd64\n+ provider registry.terraform.io/isles/isles v2.3.0"
        if sub == "init":
            return self._tf_init(d)
        if sub == "fmt":
            node = self.get(d)
            return "\n".join(n for n in sorted(node.children) if n.endswith(".tf") and "  =" in node.children[n].content)
        if sub == "validate":
            if d not in self.tf_inited:
                raise TFError("Missing required provider", 'This configuration requires provider registry.terraform.io/'
                              'isles/isles, but that provider isn\'t available. You may be able to install it '
                              'automatically by running:\n  terraform init')
            cfg = Config(self, d, lenient=True)
            try:
                cfg.expand_all(lambda a: None)
            except TFError as e:
                if e.title != "Invalid count argument":
                    raise
            return "Success! The configuration is valid."
        if sub == "force-unlock":
            if d not in self.tf_locks:
                raise TFError("Failed to unlock state", "There is no lock to release.")
            if not rest or rest[0] != "8f2c-41d7":
                raise TFError("Failed to unlock state", "The lock ID doesn't match the lock (8f2c-41d7).")
            who = self.tf_locks.pop(d)
            return f"Terraform state has been successfully unlocked!\n\n(It was {who}'s lock. Did you ask {who} first?)"
        if sub == "plan":
            return self._tf_plan_cmd(d, opts)
        if sub in ("apply", "destroy"):
            if sub == "destroy":
                opts["destroy"] = "true"
            return self._tf_apply_cmd(d, opts, rest)
        if sub == "refresh":
            ws = self._workspace(d)
            notes = self._refresh(ws)
            self._save_state(ws)
            return "\n".join(notes) if notes else "(no changes in the real infrastructure)"
        if sub == "output":
            ws = self._workspace(d)
            outs = ws.state.get("outputs", {})
            if rest:
                if rest[0] not in outs:
                    raise TFError("Output \"%s\" not found" % rest[0],
                                  "The output variable requested could not be found in the state file. If you recently "
                                  "added this to your configuration, be sure to run `terraform apply`.")
                o = outs[rest[0]]
                return _tostr(o["value"]) if "raw" in opts else _fmt(o["value"])
            if not outs:
                return "╷\n│ Warning: No outputs found\n╵"
            return "\n".join(f"{k} = {'<sensitive>' if o.get('sensitive') else _fmt(o['value'])}" for k, o in sorted(outs.items()))
        if sub == "show":
            ws = self._workspace(d)
            if not ws.state.get("resources"):
                return "The state file is empty. No resources are represented."
            out = []
            for r in ws.state["resources"]:
                out.append(f"# {r['address']}:\nresource \"{r['type']}\" \"{r['address'].split('.')[-1].split('[')[0]}\" {{")
                sens = set(SCHEMA[r["type"]].get("sensitive", []))
                for k, v in r["attributes"].items():
                    out.append(f"    {k:<20} = {'(sensitive value)' if k in sens else _fmt(v)}")
                out.append("}\n")
            return "\n".join(out)
        if sub == "state":
            return self._tf_state(d, rest, opts)
        if sub == "import":
            return self._tf_import(d, rest, opts)
        if sub == "taint":
            raise TFError("taint is deprecated here", "Use terraform apply -replace=ADDRESS instead.")
        raise TFError(f'Terraform has no command named "{sub}".', "To see all of Terraform's top-level commands, "
                      "run:\n  terraform -help")

    def _tf_init(self, d: str):
        node = self.get(d)
        if node is None or not node.is_dir:
            raise TFError("No such directory", d)
        if not any(n.endswith(".tf") for n in node.children):
            return ("Terraform initialized in an empty directory!\n\nThe directory has no Terraform configuration "
                    "files. You may begin working with Terraform immediately by creating Terraform configuration "
                    "files.")
        blocks = []
        for n in sorted(node.children):
            if n.endswith(".tf"):
                blocks.extend(parse_hcl(node.children[n].content, n))
        mods = {b.labels[0] for b in blocks if b.type == "module" and b.labels}
        out = []
        if mods:
            out.append("Initializing modules...")
            for b in blocks:
                if b.type == "module" and b.labels:
                    src = Evaluator({}).eval(b.attrs.get("source", ("lit", "")))
                    out.append(f"- {b.labels[0]} in {src}")
                    if self.get(posixpath.normpath(posixpath.join(d, str(src)))) is None:
                        raise TFError("Unreadable module directory", f"The directory {src} does not exist or cannot "
                                      "be read.", f"{b.file} line {b.line}")
        backend = next((bb for b in blocks if b.type == "terraform" for bb in b.sub("backend")), None)
        if backend is not None:
            out.append(f'\nInitializing the backend...\n\nSuccessfully configured the backend "{backend.labels[0] if backend.labels else "local"}"! '
                       "Terraform will automatically use this backend unless the backend configuration changes.")
        else:
            out.append("\nInitializing the backend...")
        out.append('\nInitializing provider plugins...\n- Finding isles/isles versions matching "~> 2.3"...\n'
                   "- Installing isles/isles v2.3.0...\n- Installed isles/isles v2.3.0 (signed by the Survey Office)\n\n"
                   "Terraform has created a lock file .terraform.lock.hcl to record the provider selections it made "
                   "above.\n\nTerraform has been successfully initialized!")
        self.tf_inited.add(d)
        self.tf_modules[d] = mods
        if self.get(posixpath.join(d, ".terraform")) is None:
            from .shellcore import Node
            node.children[".terraform"] = Node(".terraform", True, 0o755)
        self._write(posixpath.join(d, ".terraform.lock.hcl"),
                    'provider "registry.terraform.io/isles/isles" {\n  version = "2.3.0"\n}\n')
        return "\n".join(out)

    def _tf_plan_cmd(self, d, opts):
        changes, drift, cfg, ws = self.tf_plan(d, opts)
        text = render_plan(changes, drift, lambda t: SCHEMA[t].get("sensitive", []))
        outs = cfg.output_values()
        old = ws.state.get("outputs") or {}
        moved = [(k, v, sens) for k, (v, sens) in sorted(outs.items())
                 if k not in old or _norm(old[k]["value"]) != _norm(v)]
        if moved and any(c.action != "noop" for c in changes):
            text += "\n\nChanges to Outputs:\n" + "\n".join(
                f"  {'~' if k in old else '+'} {k} = " + ("(sensitive value)" if sens else
                (f"{_fmt(old[k]['value'])} -> " if k in old else "") + _fmt(v)) for k, v, sens in moved)
        if "refresh-only" in opts and drift:
            text += ("\n\nThis is a refresh-only plan, so Terraform will not take any actions to undo these. If you "
                     "were expecting these changes then you can apply this plan to record the updated values in the "
                     "Terraform state without changing any remote objects.")
        if opts.get("out"):
            path = posixpath.join(d, opts["out"]) if not opts["out"].startswith("/") else opts["out"]
            saved = {"serial": ws.state.get("serial", 0), "dir": d, "opts": {k: v for k, v in opts.items() if k != "out"},
                     "summary": counts(changes)}
            self._write(path, "TFPLAN\n" + json.dumps(saved))
            text += f"\n\nSaved the plan to: {opts['out']}\n\nTo perform exactly these actions, run the following " \
                    f"command to apply:\n    terraform apply \"{opts['out']}\""
        elif any(c.action != "noop" for c in changes):
            text += ("\n\n" + "─" * 40 + "\n\nNote: You didn't use the -out option to save this plan, so "
                     "Terraform can't guarantee to take exactly these actions if you run \"terraform apply\" now.")
        return text

    def _tf_apply_cmd(self, d, opts, rest):
        planfile = rest[0] if rest else None
        if planfile:
            node = self.get(posixpath.join(d, planfile) if not planfile.startswith("/") else planfile)
            if node is None or not node.content.startswith("TFPLAN"):
                raise TFError("Failed to load plan file", f'Couldn\'t load the plan "{planfile}": it isn\'t a saved plan '
                              "(make one with terraform plan -out=FILE).")
            saved = json.loads(node.content.split("\n", 1)[1])
            ws = self._workspace(d)
            if ws.state.get("serial", 0) != saved["serial"]:
                raise TFError("Saved plan is stale", "The given plan file can no longer be applied because the state "
                              "was changed by another operation after the plan was created.")
            opts = {**saved["opts"], **{k: v for k, v in opts.items() if k == "chdir"}}
            changes, drift, cfg, ws = self.tf_plan(d, opts)
            if counts(changes) != tuple(saved["summary"]):
                raise TFError("Saved plan is stale", "The real infrastructure changed after the plan was made: plan "
                              "again.")
            auto = True
            shown = ""
        else:
            changes, drift, cfg, ws = self.tf_plan(d, opts)
            shown = render_plan(changes, drift, lambda t: SCHEMA[t].get("sensitive", []))
            auto = "auto-approve" in opts
        acts = [c for c in changes if c.action != "noop"]
        if "refresh-only" in opts:
            if not auto:
                return Res(shown + "\n\nWould you like to update the Terraform state to reflect these detected changes?"
                           "\n  (this terminal can't answer prompts: add -auto-approve)\n\nApply cancelled.\n", 1)
            self._save_state(ws)
            return shown + "\n\nApply complete! Resources: 0 added, 0 changed, 0 destroyed."
        if not acts:
            self._finish_outputs(cfg, ws)
            self._save_state(ws)
            return shown + "\n\nApply complete! Resources: 0 added, 0 changed, 0 destroyed." + self._outputs_text(ws)
        if not auto:
            what = "destroy all remote objects managed by this configuration" if "destroy" in opts else "perform these actions"
            return Res(shown + f"\n\nDo you want to {what}?\n  Terraform will perform the actions described above.\n"
                       "  Only 'yes' will be accepted to approve.\n\n  Enter a value: \n\nApply cancelled.\n"
                       "(This terminal can't answer prompts. Review the plan, then run it again with -auto-approve, "
                       "or save it with terraform plan -out=tfplan and apply that file.)\n", 1)
        self.tf_apply_changes(acts, ws, cfg)
        try:
            self._finish_outputs(cfg, ws, destroyed="destroy" in opts)
        finally:
            self._save_state(ws)  # like Terraform: what was created is recorded, even if something after fails
        add, chg, dst = counts(acts)
        lines = []
        for c in acts:
            if c.action in ("delete", "replace"):
                lines.append(f"{c.address}: Destroying... [id={(c.before or {}).get('id')}]")
                lines.append(f"{c.address}: Destruction complete after 2s")
            if c.action in ("create", "replace"):
                lines.append(f"{c.address}: Creating...")
                rid = next((r["attributes"]["id"] for r in ws.state["resources"] if r["address"] == c.address), "?")
                lines.append(f"{c.address}: Creation complete after 4s [id={rid}]")
            if c.action == "update":
                lines.append(f"{c.address}: Modifying... [id={(c.before or {}).get('id')}]")
                lines.append(f"{c.address}: Modifications complete after 1s")
        verb = "Destroy" if "destroy" in opts else "Apply"
        tail = f"\n\n{verb} complete! Resources: {add} added, {chg} changed, {dst} destroyed." if verb == "Apply" else \
            f"\n\nDestroy complete! Resources: {dst} destroyed."
        return (shown + "\n\n" if shown else "") + "\n".join(lines) + tail + self._outputs_text(ws)

    def _finish_outputs(self, cfg, ws, destroyed=False):
        if destroyed:
            ws.state["outputs"] = {}
            return
        res = {r["address"]: r["attributes"] for r in ws.state.get("resources", [])}
        cfg2 = Config(self, cfg.dir, dict(cfg.var_values))
        cfg2.expand_all(lambda a: res.get(a))
        outs = {}
        for k, (v, s) in cfg2.output_values().items():
            if not isinstance(v, Unknown):
                outs[k] = {"value": v, "sensitive": s}
        ws.state["outputs"] = outs

    def _outputs_text(self, ws) -> str:
        outs = ws.state.get("outputs") or {}
        if not outs:
            return ""
        return "\n\nOutputs:\n\n" + "\n".join(
            f"{k} = {'<sensitive>' if o.get('sensitive') else _fmt(o['value'])}" for k, o in sorted(outs.items()))

    def _tf_state(self, d, rest, opts):
        ws = self._workspace(d)
        sub = rest[0] if rest else ""
        res = ws.resources
        if sub == "list":
            names = sorted(res, key=_addr_key)
            if rest[1:]:
                names = [n for n in names if any(n == p or n.startswith(p + "[") or n.startswith(p + ".") for p in rest[1:])]
            return "\n".join(names)
        if sub == "show":
            if len(rest) < 2 or rest[1] not in res:
                raise TFError("No instance found for the given address!", "This command requires that the address "
                              "references one specific instance. To view the available instances, use \"terraform "
                              "state list\".")
            r = res[rest[1]]
            sens = set(SCHEMA[r["type"]].get("sensitive", []))
            body = "\n".join(f"    {k:<20} = {'(sensitive value)' if k in sens else _fmt(v)}" for k, v in r["attributes"].items())
            return f"# {r['address']}:\nresource \"{r['type']}\" \"{r['address'].split('.')[-1].split('[')[0]}\" {{\n{body}\n}}"
        if sub == "rm":
            gone = [a for a in rest[1:] if a in res]
            if not gone:
                raise TFError("Invalid target address", "No matching objects found.")
            ws.state["resources"] = [r for r in ws.state["resources"] if r["address"] not in gone]
            self._save_state(ws)
            return "\n".join(f"Removed {a}" for a in gone) + f"\nSuccessfully removed {len(gone)} resource instance(s)."
        if sub == "mv":
            if len(rest) < 3 or rest[1] not in res:
                raise TFError("Invalid source address", "Cannot move: the source isn't in the state.")
            if rest[2] in res:
                raise TFError("Invalid target address", f"Cannot move to {rest[2]}: there is already a resource instance "
                              "at that address in the current state.")
            for r in ws.state["resources"]:
                if r["address"] == rest[1]:
                    r["address"] = rest[2]
            self._save_state(ws)
            return f'Move "{rest[1]}" to "{rest[2]}"\nSuccessfully moved 1 object(s).'
        raise TFError("Invalid state command", "Try: terraform state list | show ADDRESS | rm ADDRESS | mv FROM TO")

    def _tf_import(self, d, rest, opts):
        if d not in self.tf_inited:
            raise TFError("Provider not installed", "Run terraform init first.")
        if len(rest) < 2:
            raise TFError("Import requires an address and an ID", "Usage: terraform import ADDRESS ID")
        addr, cid = rest[0], rest[1]
        ws = self._workspace(d)
        if addr in ws.resources:
            raise TFError("Resource already managed by Terraform", f'Terraform is already managing a remote object '
                          f'for {addr}. To import to this address you must first remove the existing object from the '
                          "state.")
        cfg = Config(self, d, self._vars(d, opts))
        insts = cfg.expand_all(lambda a: None)
        if addr not in insts:
            raise TFError("resource address \"%s\" does not exist in the configuration." % addr,
                          f'Before importing this resource, please create its configuration in the root module. For '
                          f'example:\n\nresource "{addr.split(".")[0]}" "{addr.split(".")[-1]}" {{\n  # (resource '
                          "arguments)\n}")
        obj = self.cloud.get(cid)
        if obj is None or obj["type"] != insts[addr].type:
            raise TFError("Cannot import non-existent remote object", f"While attempting to import an existing object "
                          f'to "{addr}", the provider detected that no object exists with the given id ({cid}).')
        ws.state.setdefault("resources", []).append({"address": addr, "type": obj["type"], "attributes": dict(obj["attrs"])})
        self._save_state(ws)
        return (f"{addr}: Importing from ID \"{cid}\"...\n{addr}: Import prepared!\n{addr}: Refreshing state... "
                f"[id={cid}]\n\nImport successful!\n\nThe resources that were imported are shown above. These resources "
                "are now in your Terraform state and will henceforth be managed by Terraform.")

    # ----- the cloud's own CLI: imperative, and invisible to Terraform until it refreshes -----
    def cmd_isles(self, args):
        types = {"server": "isles_server", "bucket": "isles_bucket", "db": "isles_db", "network": "isles_network",
                 "firewall": "isles_firewall", "dns": "isles_dns"}
        if not args or args[0] in ("help", "--help"):
            return ("isles: the Survey Office's cloud console\n\n  isles TYPE list\n  isles TYPE show NAME\n"
                    "  isles TYPE create NAME key=value...\n  isles TYPE set NAME key=value...\n"
                    "  isles TYPE delete NAME\n  isles cost\n\nTYPE is one of: " + ", ".join(types))
        if args[0] == "cost":
            rows = [["RESOURCE", "SIZE", "USD/MONTH"]]
            total = 0.0
            for cid, o in sorted(self.cloud.items(), key=lambda kv: (kv[1]["type"], kv[1]["attrs"].get("name", ""))):
                c = monthly_cost(o["type"], o["attrs"])
                total += c
                rows.append([f"{o['type'][6:]}/{o['attrs'].get('name')}", str(o["attrs"].get("size", "-")), f"{c:.2f}"])
            rows.append(["TOTAL", "", f"{total:.2f}"])
            w = [max(len(r[i]) for r in rows) for i in range(3)]
            return "\n".join("  ".join(r[i].ljust(w[i]) for i in range(3)).rstrip() for r in rows)
        t = types.get(args[0])
        if t is None:
            raise ShellError(f"isles: unknown resource type {args[0]!r} (try: {', '.join(types)})", 1)
        sub = args[1] if len(args) > 1 else "list"
        if sub == "list":
            objs = [o for o in self.cloud.values() if o["type"] == t]
            if not objs:
                return f"(no {args[0]}s)"
            return "\n".join(f"{o['attrs']['id']}  {o['attrs'].get('name')}" + (f"  {o['attrs'].get('size')}"
                             if "size" in o["attrs"] else "") for o in sorted(objs, key=lambda o: o["attrs"].get("name", "")))
        if len(args) < 3:
            raise ShellError(f"isles: {sub} needs a NAME", 1)
        name = args[2]
        hit = self.cloud_find(t, name)
        kv = {}
        for a in args[3:]:
            if "=" not in a:
                raise ShellError(f"isles: expected key=value, got {a!r}", 1)
            k, v = a.split("=", 1)
            if k not in SCHEMA[t]["args"]:
                raise ShellError(f"isles: {args[0]} has no setting {k!r}", 1)
            kind = SCHEMA[t]["args"][k][0]
            kv[k] = (v == "true") if kind == "bool" else (int(v) if kind == "number" and v.isdigit() else v)
        if sub == "show":
            if not hit:
                raise ShellError(f"isles: no {args[0]} named {name}", 1)
            return "\n".join(f"{k}: {_tostr(v)}" for k, v in hit[1]["attrs"].items())
        if sub == "create":
            if hit:
                raise ShellError(f"isles: a {args[0]} named {name} already exists", 1)
            base = {k: copy.deepcopy(dflt) for k, (_, _, dflt, _) in SCHEMA[t]["args"].items()}
            a = self.cloud_create(t, {**base, "name": name, **kv})
            return f"created {a['id']}"
        if sub == "set":
            if not hit:
                raise ShellError(f"isles: no {args[0]} named {name}", 1)
            hit[1]["attrs"].update(kv)
            return f"updated {hit[0]}"
        if sub == "delete":
            if not hit:
                raise ShellError(f"isles: no {args[0]} named {name}", 1)
            del self.cloud[hit[0]]
            return f"deleted {hit[0]}"
        raise ShellError(f"isles: unknown action {sub!r}", 1)


_TF_REPEATED = {"var", "var-file", "target", "replace"}


def _parse_tfargs(args) -> tuple[dict, list]:
    opts, pos = {}, []
    i = 0
    while i < len(args):
        a = args[i]
        if a.startswith("-") and len(a) > 1:
            k, eq, v = a.lstrip("-").partition("=")
            if not eq:
                if k in _TF_REPEATED or k in ("out", "chdir"):
                    if i + 1 < len(args):
                        i += 1
                        v = args[i]
                else:
                    v = "true"
            if k in _TF_REPEATED:
                opts.setdefault(k, []).append(v)
            else:
                opts[k] = v
        else:
            pos.append(a)
        i += 1
    if "chdir" in opts and pos and pos[0] != opts["chdir"]:
        pass
    return opts, pos


# ---------------------------------------------------------------- setup and checks
def setup_tf(fs, spec: dict):
    """`setup: tf:` — a Terraform directory, maybe already applied, maybe drifted.

    tf:
      dir: /home/hero/infra
      init: true                  terraform init has been run
      apply: true                 and the config as written has been applied (state and cloud exist)
      vars: {env: prod}           -var values for that first apply
      after_files: {/home/hero/infra/main.tf: "..."}   files changed after that apply
      cloud: {isles_server: {legacy-web: {size: large, image: tallow-os-1}}}   objects made by hand
      set: {isles_server: {web: {size: large}}}        hand-made changes to applied objects (drift)
      delete: {isles_bucket: [logs]}                   objects deleted by hand
      lock: odo                   someone else holds the state lock
    """
    d = fs.abspath(spec.get("dir", "/home/hero/infra"))
    if spec.get("init", True) or spec.get("apply"):
        fs._tf_init(d)
    if spec.get("apply"):
        opts = {"auto-approve": "true", "var": [f"{k}={v}" for k, v in (spec.get("vars") or {}).items()]}
        res = fs._tf_apply_cmd(d, opts, [])
        if isinstance(res, Res) and res.status:
            raise ValueError("setup apply failed: " + res.text)
    for path, content in (spec.get("after_files") or {}).items():
        fs._write(fs.abspath(path), content)
    for rtype, objs in (spec.get("cloud") or {}).items():
        for name, attrs in objs.items():
            base = {k: copy.deepcopy(dflt) for k, (_, _, dflt, _) in SCHEMA[rtype]["args"].items()}
            fs.cloud_create(rtype, {**base, "name": name, **(attrs or {})})
    for rtype, objs in (spec.get("set") or {}).items():
        for name, attrs in objs.items():
            hit = fs.cloud_find(rtype, name)
            hit[1]["attrs"].update(attrs)
    for rtype, names in (spec.get("delete") or {}).items():
        for name in names:
            hit = fs.cloud_find(rtype, name)
            del fs.cloud[hit[0]]
    if spec.get("lock"):
        fs.tf_locks[d] = spec["lock"]
    fs.tf_initial_ids = {(o["type"], o["attrs"].get("name")): cid for cid, o in fs.cloud.items()}


def check_tf(fs, spec: dict) -> tuple[bool, str]:
    """Check the Terraform directory and the simulated cloud against a challenge's `check: tf:` block.

    tf:
      dir: /home/hero/infra
      inited: true
      clean: true                         a plan now would show no changes
      state: [isles_server.web]           these addresses are in the state
      not_state: [isles_bucket.old]
      cloud: {isles_server: {web: {size: medium}}}   objects that exist, by name, with these settings
      cloud_absent: {isles_bucket: [old-logs]}
      cloud_count: {isles_server: 3}
      kept: [{isles_db: main}]            this object was changed in place, never destroyed and recreated
      replaced: [{isles_server: web-1}]   this object was destroyed and made again (a new id)
      outputs: {web_ip: null}             outputs in the state (null: any value)
      unlocked: true
      file: {path: /home/hero/infra/tfplan, saved_plan: true}
    """
    d = fs.abspath(spec.get("dir", "/home/hero/infra"))
    if spec.get("inited") and d not in fs.tf_inited:
        return False, "terraform init hasn't been run in that directory."
    if spec.get("unlocked") and d in fs.tf_locks:
        return False, "The state is still locked."
    ws = fs._workspace(d)
    for a in spec.get("state", []) or []:
        if a not in ws.resources:
            return False, f"{a} isn't in the Terraform state."
    for a in spec.get("not_state", []) or []:
        if a in ws.resources:
            return False, f"{a} is still in the Terraform state."
    for rtype, objs in (spec.get("cloud") or {}).items():
        for name, attrs in (objs or {}).items():
            hit = fs.cloud_find(rtype, name)
            if hit is None:
                return False, f"There's no {rtype} named {name} in the cloud."
            for k, v in (attrs or {}).items():
                if _norm(hit[1]["attrs"].get(k)) != _norm(v):
                    return False, f"{rtype} {name} has {k} = {_fmt(hit[1]['attrs'].get(k))}, not {_fmt(v)}."
    for rtype, names in (spec.get("cloud_absent") or {}).items():
        for name in names:
            if fs.cloud_find(rtype, name):
                return False, f"The {rtype} {name} still exists."
    for rtype, n in (spec.get("cloud_count") or {}).items():
        have = sum(o["type"] == rtype for o in fs.cloud.values())
        if have != int(n):
            return False, f"There are {have} {rtype} objects, not {n}."
    for item in spec.get("kept", []) or []:
        for rtype, name in item.items():
            was = getattr(fs, "tf_initial_ids", {}).get((rtype, name))
            hit = fs.cloud_find(rtype, name)
            if hit is None or hit[0] != was:
                return False, f"{rtype} {name} was destroyed and recreated (its id changed): its data is gone."
    for item in spec.get("replaced", []) or []:
        for rtype, name in item.items():
            was = getattr(fs, "tf_initial_ids", {}).get((rtype, name))
            hit = fs.cloud_find(rtype, name)
            if hit is None:
                return False, f"There's no {rtype} named {name} any more."
            if hit[0] == was:
                return False, f"{rtype} {name} is the same object as before: it hasn't been rebuilt."
    for k, v in (spec.get("outputs") or {}).items():
        outs = ws.state.get("outputs") or {}
        if k not in outs:
            return False, f"There's no output {k} in the state (apply after adding it)."
        if v is not None and _norm(outs[k]["value"]) != _norm(v):
            return False, f"The output {k} is {_fmt(outs[k]['value'])}, not {_fmt(v)}."
    if spec.get("clean"):
        try:
            changes, drift, _, _ = fs.tf_plan(d, {"lock": "false"} if d in fs.tf_locks else {})
        except TFError as e:
            return False, f"terraform plan fails: {e.title}."
        acts = [c for c in changes if c.action != "noop"]
        if acts:
            add, chg, dst = counts(acts)
            return False, f"A plan still wants to change things ({add} to add, {chg} to change, {dst} to destroy)."
    f = spec.get("file")
    if f:
        node = fs.get(fs.abspath(f["path"]))
        if node is None:
            return False, f"There's no {f['path']}."
        if f.get("saved_plan") and not node.content.startswith("TFPLAN"):
            return False, f"{f['path']} isn't a saved plan."
    return True, ""
