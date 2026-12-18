"""Parse a line (or a whole script) of bash into a small command tree.

The simulated shell covers the subset the Rootlands teaches:
  pipelines        a | b | c          lists      a ; b   a && b   a || b   a &
  redirections     > >> < 2> 2>> 2>&1 &> >&2
  compound         if/elif/else/fi, for/in/do/done, while/until, { ...; }, name() { ...; }
  quoting          '...'  "..."  \\x          comments  # to end of line

Words keep their quoting as segments, so expansion ($VAR, globs) can happen
later, at run time: a loop's body sees the loop variable's current value.
"""
from __future__ import annotations

from dataclasses import dataclass, field

KEYWORDS = {"if", "then", "elif", "else", "fi", "for", "in", "do", "done", "while", "until", "{", "}", "!"}
REDIR_OPS = {">", ">>", "<", "2>", "2>>", "2>&1", "&>", ">&2", "1>&2", "1>", "1>>", "<<<"}


class ParseError(Exception):
    def __init__(self, msg: str, line: int = 0):
        super().__init__(msg)
        self.line = line


@dataclass
class Word:
    """A word as typed: segments of (text, kind). kind is u (unquoted), d ("double"), s ('single' or \\escaped)."""
    segs: list[tuple[str, str]]
    line: int = 0

    @property
    def plain(self) -> str | None:
        """The text if the word is one unquoted run (so it can be a keyword), else None."""
        if len(self.segs) == 1 and self.segs[0][1] == "u":
            return self.segs[0][0]
        return None

    def raw(self) -> str:
        return "".join(t for t, _ in self.segs)


@dataclass
class Op:
    text: str
    line: int = 0


@dataclass
class Simple:
    assigns: list[tuple[str, Word]]
    words: list[Word]
    redirs: list[tuple[str, Word | None]]
    line: int = 0


@dataclass
class Pipeline:
    cmds: list
    negate: bool = False


@dataclass
class AndOr:
    first: Pipeline
    rest: list[tuple[str, Pipeline]] = field(default_factory=list)  # ("&&" | "||", pipeline)


@dataclass
class Seq:
    items: list[tuple[AndOr, bool]] = field(default_factory=list)  # (command, run in background?)


@dataclass
class If:
    clauses: list[tuple[Seq, Seq]]
    orelse: Seq | None
    redirs: list = field(default_factory=list)
    line: int = 0


@dataclass
class For:
    var: str
    words: list[Word] | None
    body: Seq
    redirs: list = field(default_factory=list)
    line: int = 0


@dataclass
class While:
    cond: Seq
    body: Seq
    until: bool = False
    redirs: list = field(default_factory=list)
    line: int = 0


@dataclass
class Group:
    body: Seq
    redirs: list = field(default_factory=list)
    line: int = 0


@dataclass
class FuncDef:
    name: str
    body: Group
    line: int = 0


# ---------------------------------------------------------------- tokenizer
def _scan_dollar(s: str, i: int) -> int:
    """s[i] == '$'. Return the index just past the $-expression (for $(...), $((...)), ${...})."""
    if s.startswith("$((", i):
        depth, j = 0, i + 1
        while j < len(s):
            if s[j] == "(":
                depth += 1
            elif s[j] == ")":
                depth -= 1
                if depth == 0:
                    return j + 1
            j += 1
        raise ParseError("unexpected end: missing '))'")
    if s.startswith("$(", i):
        depth, j = 0, i + 1
        while j < len(s):
            c = s[j]
            if c == "'":
                k = s.find("'", j + 1)
                if k < 0:
                    raise ParseError("unexpected end: missing '")
                j = k
            elif c == "(":
                depth += 1
            elif c == ")":
                depth -= 1
                if depth == 0:
                    return j + 1
            j += 1
        raise ParseError("unexpected end: missing ')'")
    if s.startswith("${", i):
        k = s.find("}", i)
        if k < 0:
            raise ParseError("bad substitution: missing '}'")
        return k + 1
    return i + 1


def tokenize(src: str) -> list:
    toks: list = []
    i, n, line = 0, len(src), 1
    segs: list[tuple[str, str]] = []
    buf: list[str] = []
    start_line = 1

    def flush_buf():
        if buf:
            segs.append(("".join(buf), "u"))
            buf.clear()

    def end_word():
        flush_buf()
        if segs:
            toks.append(Word(list(segs), start_line))
            segs.clear()

    while i < n:
        c = src[i]
        if not segs and not buf:
            start_line = line
        if c == "\\" and i + 1 < n:
            if src[i + 1] == "\n":  # line continuation
                i += 2
                line += 1
                continue
            flush_buf()
            segs.append((src[i + 1], "s"))
            i += 2
            continue
        if c in " \t\r":
            end_word()
            i += 1
            continue
        if c == "#" and not segs and not buf:
            while i < n and src[i] != "\n":
                i += 1
            continue
        if c == "'":
            k = src.find("'", i + 1)
            if k < 0:
                raise ParseError("unexpected EOF while looking for matching `''", line)
            flush_buf()
            segs.append((src[i + 1:k], "s"))
            line += src.count("\n", i, k)
            i = k + 1
            continue
        if c == '"':
            flush_buf()
            j = i + 1
            out = []
            while True:
                if j >= n:
                    raise ParseError("unexpected EOF while looking for matching `\"'", line)
                d = src[j]
                if d == '"':
                    break
                if d == "\\" and j + 1 < n and src[j + 1] in '"\\$`':
                    out.append("\\" + src[j + 1])  # kept escaped; expansion unescapes
                    j += 2
                    continue
                if d == "$":
                    k = _scan_dollar(src, j)
                    out.append(src[j:k])
                    j = k
                    continue
                if d == "\n":
                    line += 1
                out.append(d)
                j += 1
            segs.append(("".join(out), "d"))
            i = j + 1
            continue
        if c == "$":
            k = _scan_dollar(src, i)
            buf.append(src[i:k])
            i = k
            continue
        if c == "\n":
            end_word()
            toks.append(Op("\n", line))
            line += 1
            i += 1
            continue
        # operators
        if c in "|&;<>()":
            # 2> 2>> 2>&1 1> 1>&2 written right after a lone digit
            if c == ">" and not segs and len(buf) == 1 and buf[0] in ("1", "2"):
                fd = buf.pop()
                for op in (fd + ">&1", fd + ">&2", fd + ">>", fd + ">"):
                    if src.startswith(op[1:], i):
                        if op in ("2>&2", "1>&1"):
                            continue
                        toks.append(Op(op, line))
                        i += len(op) - 1
                        break
                continue
            end_word()
            for op in ("<<<", "&&", "||", ";;", ">>", "&>", ">&2", "|", "&", ";", "<", ">", "(", ")"):
                if src.startswith(op, i):
                    toks.append(Op(op, line))
                    i += len(op)
                    break
            continue
        buf.append(c)
        i += 1
    end_word()
    return toks


# ---------------------------------------------------------------- parser
class Parser:
    def __init__(self, toks: list):
        self.toks = toks
        self.i = 0

    def peek(self, k: int = 0):
        j = self.i + k
        return self.toks[j] if j < len(self.toks) else None

    def next(self):
        t = self.peek()
        self.i += 1
        return t

    def at_word(self, *names) -> bool:
        t = self.peek()
        return isinstance(t, Word) and t.plain in names

    def at_op(self, *ops) -> bool:
        t = self.peek()
        return isinstance(t, Op) and t.text in ops

    def line(self) -> int:
        t = self.peek()
        return t.line if t is not None else (self.toks[-1].line if self.toks else 0)

    def expect_word(self, name: str):
        self.skip_newlines()
        if not self.at_word(name):
            t = self.peek()
            got = "end of input" if t is None else (t.text if isinstance(t, Op) else t.raw())
            got = "newline" if got == "\n" else got
            raise ParseError(f"syntax error near `{got}': expected `{name}'", self.line())
        self.next()

    def skip_newlines(self):
        while self.at_op("\n", ";"):
            self.next()

    def parse(self) -> Seq:
        seq = self.seq(set())
        if self.peek() is not None:
            t = self.peek()
            got = t.text if isinstance(t, Op) else t.raw()
            raise ParseError(f"syntax error near unexpected token `{got}'", self.line())
        return seq

    def seq(self, stop: set[str]) -> Seq:
        seq = Seq()
        while True:
            while self.at_op("\n", ";"):
                self.next()
            t = self.peek()
            if t is None or (isinstance(t, Word) and t.plain in stop) or self.at_op(")", ";;"):
                return seq
            cmd = self.and_or()
            bg = False
            if self.at_op("&"):
                self.next()
                bg = True
            elif self.at_op(";", "\n"):
                self.next()
            elif self.peek() is not None and not (isinstance(self.peek(), Word) and self.peek().plain in stop):
                if not self.at_op(")"):
                    t = self.peek()
                    got = t.text if isinstance(t, Op) else t.raw()
                    raise ParseError(f"syntax error near unexpected token `{got}'", self.line())
            seq.items.append((cmd, bg))

    def and_or(self) -> AndOr:
        node = AndOr(self.pipeline())
        while self.at_op("&&", "||"):
            op = self.next().text
            while self.at_op("\n"):
                self.next()
            node.rest.append((op, self.pipeline()))
        return node

    def pipeline(self) -> Pipeline:
        neg = False
        if self.at_word("!"):
            self.next()
            neg = True
        cmds = [self.command()]
        while self.at_op("|"):
            self.next()
            while self.at_op("\n"):
                self.next()
            cmds.append(self.command())
        return Pipeline(cmds, neg)

    def redirs(self) -> list:
        out = []
        while self.at_op(*REDIR_OPS):
            op = self.next().text
            if op in ("2>&1", ">&2", "1>&2"):
                out.append((op, None))
                continue
            t = self.next()
            if not isinstance(t, Word):
                raise ParseError("syntax error near unexpected token `newline'", self.line())
            out.append((op, t))
        return out

    def command(self):
        t = self.peek()
        line = self.line()
        if t is None or isinstance(t, Op) and t.text not in REDIR_OPS:
            got = "newline" if t is None or t.text == "\n" else t.text
            raise ParseError(f"syntax error near unexpected token `{got}'", line)
        if isinstance(t, Word):
            kw = t.plain
            if kw == "if":
                self.next()
                clauses = []
                cond = self.seq({"then"})
                self.expect_word("then")
                body = self.seq({"elif", "else", "fi"})
                clauses.append((cond, body))
                orelse = None
                while True:
                    if self.at_word("elif"):
                        self.next()
                        cond = self.seq({"then"})
                        self.expect_word("then")
                        clauses.append((cond, self.seq({"elif", "else", "fi"})))
                        continue
                    if self.at_word("else"):
                        self.next()
                        orelse = self.seq({"fi"})
                    self.expect_word("fi")
                    break
                return If(clauses, orelse, self.redirs(), line)
            if kw == "for":
                self.next()
                v = self.next()
                if not isinstance(v, Word) or not v.plain or not v.plain.isidentifier():
                    raise ParseError("syntax error: `for' needs a variable name", line)
                words = None
                if self.at_word("in"):
                    self.next()
                    words = []
                    while isinstance(self.peek(), Word) and self.peek().plain != "do":
                        words.append(self.next())
                self.skip_newlines()
                self.expect_word("do")
                body = self.seq({"done"})
                self.expect_word("done")
                return For(v.plain, words, body, self.redirs(), line)
            if kw in ("while", "until"):
                self.next()
                cond = self.seq({"do"})
                self.expect_word("do")
                body = self.seq({"done"})
                self.expect_word("done")
                return While(cond, body, kw == "until", self.redirs(), line)
            if kw == "{":
                self.next()
                body = self.seq({"}"})
                self.expect_word("}")
                return Group(body, self.redirs(), line)
            if kw == "[[":  # inside [[ ]], && || < > ( ) are test operators, not shell ones
                words = [self.next()]
                while True:
                    t = self.peek()
                    if t is None or (isinstance(t, Op) and t.text in ("\n", ";")):
                        raise ParseError("syntax error: `[[' needs a closing `]]'", line)
                    self.next()
                    words.append(t if isinstance(t, Word) else Word([(t.text, "s")], t.line))
                    if isinstance(t, Word) and t.plain == "]]":
                        break
                return Simple([], words, self.redirs(), line)
            if kw in ("then", "elif", "else", "fi", "do", "done", "}", "in"):
                raise ParseError(f"syntax error near unexpected token `{kw}'", line)
            # name() { ... }
            nxt, nxt2 = self.peek(1), self.peek(2)
            if kw and isinstance(nxt, Op) and nxt.text == "(" and isinstance(nxt2, Op) and nxt2.text == ")":
                self.next(), self.next(), self.next()
                self.skip_newlines()
                if not self.at_word("{"):
                    raise ParseError("syntax error: a function body starts with {", line)
                body = self.command()
                return FuncDef(kw, body, line)
            if kw == "function":
                self.next()
                name = self.next()
                if self.at_op("("):
                    self.next()
                    if not self.at_op(")"):
                        raise ParseError("syntax error near `('", line)
                    self.next()
                self.skip_newlines()
                return FuncDef(name.raw(), self.command(), line)
        # a simple command
        assigns: list[tuple[str, Word]] = []
        words: list[Word] = []
        redirs: list = []
        while True:
            t = self.peek()
            if isinstance(t, Op) and t.text in REDIR_OPS:
                redirs += self.redirs()
                continue
            if not isinstance(t, Word):
                break
            if not words and t.segs and t.segs[0][1] == "u" and "=" in t.segs[0][0]:
                name, _, rest = t.segs[0][0].partition("=")
                if name.isidentifier():
                    self.next()
                    assigns.append((name, Word(([(rest, "u")] if rest else []) + t.segs[1:], t.line)))
                    continue
            words.append(self.next())
        if not words and not assigns and not redirs:
            got = self.peek().text if isinstance(self.peek(), Op) else "newline"
            raise ParseError(f"syntax error near unexpected token `{got}'", line)
        return Simple(assigns, words, redirs, line)


def parse(src: str) -> Seq:
    return Parser(tokenize(src)).parse()
