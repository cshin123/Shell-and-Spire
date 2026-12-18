"""Types shared by the simulated shell's modules: files, errors, streams."""
from __future__ import annotations

from dataclasses import dataclass, field


class ShellError(Exception):
    """An error message the shell prints to stderr, such as "No such file or directory"."""

    def __init__(self, msg: str, code: int = 1):
        super().__init__(msg)
        self.code = code


class ExitShell(Exception):
    """`exit N`, or `set -e` stopping a script."""

    def __init__(self, code: int):
        self.code = code


class ReturnFunc(Exception):
    def __init__(self, code: int):
        self.code = code


class LoopControl(Exception):
    def __init__(self, kind: str, n: int = 1):
        self.kind, self.n = kind, n


class TooLong(Exception):
    """A loop or script ran far longer than any lesson needs."""


@dataclass
class Res:
    """A command's result when it needs exact text (no added newline) or a non-zero status."""
    text: str = ""
    status: int = 0


_CLOCK = __import__("itertools").count(1)


@dataclass
class Node:
    name: str
    is_dir: bool
    mode: int  # permission bits, e.g. 0o755
    owner: str = "hero"
    group: str = "hero"
    content: str = ""
    children: dict[str, "Node"] = field(default_factory=dict)
    age: float = 0.0  # days since last modified (for find -mtime)
    stamp: int = 0  # a clock tick, bumped on every write (make compares these)
    target: str = ""  # a symbolic link's target ("" = not a link)
    bulk: int = 0  # a size in bytes standing in for content we don't store (big logs, disk images)

    def __setattr__(self, name, value):
        if name == "content" and "bulk" in self.__dict__ and not str(value).startswith(self.__dict__.get("content", "")):
            object.__setattr__(self, "bulk", 0)  # truncated or rewritten: the stand-in bytes go too (appends keep them)
        object.__setattr__(self, name, value)
        if name == "content":  # any write makes the file "new"
            object.__setattr__(self, "stamp", next(_CLOCK))
            object.__setattr__(self, "age", 0.0)

    def newer_than(self, other: "Node") -> bool:
        return (-self.age, self.stamp) > (-other.age, other.stamp)

    def copy(self) -> "Node":
        n = Node(self.name, self.is_dir, self.mode, self.owner, self.group, self.content, age=self.age,
                 target=self.target, bulk=self.bulk)
        object.__setattr__(n, "stamp", self.stamp)
        n.children = {k: v.copy() for k, v in self.children.items()}
        return n

    @property
    def size(self) -> int:
        if self.target:
            return len(self.target)
        return 4096 if self.is_dir else max(self.bulk, len(self.content.encode()))


def mode_string(node: Node) -> str:
    """0o754 on a file -> '-rwxr-xr--'."""
    if node.target:
        return "lrwxrwxrwx"
    kind = "d" if node.is_dir else "-"
    out = []
    for shift in (6, 3, 0):
        bits = (node.mode >> shift) & 7
        out.append(("r" if bits & 4 else "-") + ("w" if bits & 2 else "-") + ("x" if bits & 1 else "-"))
    s = kind + "".join(out)
    if node.mode & 0o1000:  # sticky
        s = s[:-1] + ("t" if s[-1] == "x" else "T")
    if node.mode & 0o4000:  # setuid
        s = s[:3] + ("s" if s[3] == "x" else "S") + s[4:]
    if node.mode & 0o2000:  # setgid
        s = s[:6] + ("s" if s[6] == "x" else "S") + s[7:]
    return s


def parse_octal(text: str) -> int:
    """'644' -> 0o644. Accepts 3 or 4 octal digits."""
    if not (3 <= len(text) <= 4) or any(c not in "01234567" for c in text):
        raise ValueError(text)
    return int(text, 8)


# ---------------------------------------------------------------- streams
class InStream:
    """Text a command reads: from a pipe, a < file, or a here-string."""

    def __init__(self, text: str):
        self.text = text
        self.pos = 0

    def read_all(self) -> str:
        s = self.text[self.pos:]
        self.pos = len(self.text)
        return s

    def readline(self) -> str | None:
        if self.pos >= len(self.text):
            return None
        k = self.text.find("\n", self.pos)
        if k < 0:
            s, self.pos = self.text[self.pos:], len(self.text)
        else:
            s, self.pos = self.text[self.pos:k], k + 1
        return s


class Sink:
    def __init__(self):
        self.parts: list[str] = []

    def write(self, s: str):
        if s:
            self.parts.append(s)

    def text(self) -> str:
        return "".join(self.parts)


class NullSink(Sink):
    def write(self, s: str):
        pass


class FileSink(Sink):
    """Collects a command's output, then writes it to a file when the command ends."""

    def __init__(self, node: Node):
        super().__init__()
        self.node = node

    def flush(self):
        self.node.content += self.text()
        self.parts = []
