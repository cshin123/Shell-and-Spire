"""A small multi-line code editor for "write the code" challenges.

Python-friendly: Enter keeps the indent (and adds one after a colon), Tab and
Shift+Tab indent by four spaces, Backspace at an indent removes a whole level.
Ctrl+Z undoes, Ctrl+V pastes. Lines are drawn with numbers and light syntax colors.
"""
from __future__ import annotations

import keyword
import re

import pygame

from .. import config as C
from .ui import Fonts, text

INDENT = "    "
KEYWORDS = set(keyword.kwlist) | {"self"}
BUILTINS = {"len", "range", "enumerate", "max", "min", "sum", "sorted", "dict", "set", "list", "str", "int",
            "abs", "print", "zip", "reversed", "any", "all", "map"}
BASH_KEYWORDS = {"if", "then", "elif", "else", "fi", "for", "in", "do", "done", "while", "until", "case", "esac",
                 "function", "return", "exit", "local", "set", "export", "read", "break", "continue"}
BASH_BUILTINS = {"echo", "printf", "test", "cd", "ls", "cat", "grep", "wc", "cp", "mv", "rm", "find", "sort",
                 "awk", "sed", "cut", "tr", "shift", "true", "false"}
DOCKER_KEYWORDS = {"FROM", "RUN", "COPY", "ADD", "WORKDIR", "USER", "ENV", "ARG", "EXPOSE", "CMD", "ENTRYPOINT",
                   "HEALTHCHECK", "LABEL", "VOLUME", "AS", "SHELL", "STOPSIGNAL", "ONBUILD"}
DOCKER_BUILTINS = {"pip", "npm", "apt", "apk", "useradd", "adduser", "go", "python", "node"}
YAML_KEYWORDS = {"on", "jobs", "steps", "uses", "run", "with", "name", "needs", "env", "strategy", "matrix", "if",
                 "services", "volumes", "ports", "image", "build", "depends_on", "permissions", "branches", "push",
                 "pull_request", "schedule", "cron", "tags", "paths", "secrets", "environment", "concurrency"}
YAML_BUILTINS = {"true", "false", "null", "main"}
LANG_WORDS = {"python": (KEYWORDS, BUILTINS), "bash": (BASH_KEYWORDS, BASH_BUILTINS),
              "dockerfile": (DOCKER_KEYWORDS, DOCKER_BUILTINS), "yaml": (YAML_KEYWORDS, YAML_BUILTINS),
              "toml": (set(), {"true", "false"}), "text": (set(), set()),
              "hcl": ({"resource", "variable", "output", "locals", "module", "provider", "terraform", "data",
                       "lifecycle", "for", "in", "if"},
                      {"true", "false", "null", "var", "local", "count", "each", "string", "number", "bool", "list",
                       "map", "toset", "length", "merge"}),
              "json": (set(), {"true", "false", "null"})}
TOKEN = re.compile(r"(#.*$)|(\"[^\"]*\"?|'[^']*'?)|([A-Za-z_]\w*)|(\d+)|(\s+)|(.)")

COL_KEYWORD = (240, 150, 210)
COL_BUILTIN = (130, 210, 250)
COL_STRING = (240, 210, 130)
COL_NUMBER = (250, 170, 110)
COL_COMMENT = (120, 140, 130)


class CodeEditor:
    def __init__(self, initial: str = "", lang: str = "python"):
        self.lang = lang
        self.lines = initial.split("\n") or [""]
        self.row = len(self.lines) - 1
        self.col = len(self.lines[-1])
        self.top = 0             # first visible line
        self.armed = 0           # ignore the keystroke that opened the editor
        self.blink = 0.0
        self.undo: list[tuple[list[str], int, int]] = []
        self.error_line: int | None = None  # 1-based, highlighted after a failed run

    @property
    def value(self) -> str:
        return "\n".join(self.lines)

    def set_value(self, s: str):
        self._snapshot()
        self.lines = s.split("\n") or [""]
        self.row = len(self.lines) - 1
        self.col = len(self.lines[-1])

    def update(self, dt: float):
        self.armed += 1
        self.blink = (self.blink + dt) % 1.0

    # ----- editing helpers
    def _snapshot(self):
        self.undo.append((self.lines[:], self.row, self.col))
        if len(self.undo) > 200:
            self.undo.pop(0)

    def _insert(self, s: str):
        for i, part in enumerate(s.replace("\r\n", "\n").replace("\t", INDENT).split("\n")):
            if i:
                self._newline(auto_indent=False)
            ln = self.lines[self.row]
            self.lines[self.row] = ln[:self.col] + part + ln[self.col:]
            self.col += len(part)

    def _newline(self, auto_indent: bool = True):
        ln = self.lines[self.row]
        before, after = ln[:self.col], ln[self.col:]
        indent = ""
        if auto_indent:
            indent = re.match(r" *", before).group(0)
            opener = before.rstrip()
            if (opener.endswith(":") if self.lang in ("python", "yaml") else
                    re.search(r"(\bthen|\bdo|\belse|\{)$", opener) is not None if self.lang == "bash" else
                    opener.endswith(("{", "[")) if self.lang in ("hcl", "json") else False):
                indent += INDENT
            after = after.lstrip(" ")
        self.lines[self.row] = before
        self.lines.insert(self.row + 1, indent + after)
        self.row += 1
        self.col = len(indent)

    def _backspace(self):
        ln = self.lines[self.row]
        if self.col == 0:
            if self.row > 0:
                prev = self.lines[self.row - 1]
                self.lines[self.row - 1] = prev + ln
                del self.lines[self.row]
                self.row -= 1
                self.col = len(prev)
            return
        lead = ln[:self.col]
        if lead.strip() == "" and self.col % 4 == 0:
            n = 4
        else:
            n = 1
        self.lines[self.row] = ln[:self.col - n] + ln[self.col:]
        self.col -= n

    def _dedent(self):
        ln = self.lines[self.row]
        n = len(ln) - len(ln.lstrip(" "))
        cut = min(4, n)
        if cut:
            self.lines[self.row] = ln[cut:]
            self.col = max(0, self.col - cut)

    def handle(self, e) -> str | None:
        """Returns 'run' on Ctrl+Enter or F5, else None."""
        if e.type == pygame.TEXTINPUT:
            if self.armed < 2:
                return None
            self._snapshot()
            self._insert(e.text)
            self.error_line = None
            return None
        if e.type != pygame.KEYDOWN:
            return None
        ctrl = e.mod & pygame.KMOD_CTRL
        k = e.key
        if k == pygame.K_F5 or (ctrl and k in (pygame.K_RETURN, pygame.K_KP_ENTER)):
            return "run"
        if ctrl and k == pygame.K_z:
            if self.undo:
                self.lines, self.row, self.col = self.undo.pop()
            return None
        if ctrl and k == pygame.K_v:
            try:
                pasted = pygame.scrap.get_text() or ""
            except Exception:
                pasted = ""
            if pasted:
                self._snapshot()
                self._insert(pasted)
            return None
        if k in (pygame.K_RETURN, pygame.K_KP_ENTER):
            self._snapshot()
            self._newline()
        elif k == pygame.K_BACKSPACE:
            self._snapshot()
            self._backspace()
        elif k == pygame.K_DELETE:
            self._snapshot()
            ln = self.lines[self.row]
            if self.col < len(ln):
                self.lines[self.row] = ln[:self.col] + ln[self.col + 1:]
            elif self.row + 1 < len(self.lines):
                self.lines[self.row] = ln + self.lines.pop(self.row + 1)
        elif k == pygame.K_TAB:
            self._snapshot()
            if e.mod & pygame.KMOD_SHIFT:
                self._dedent()
            else:
                self._insert(" " * (4 - self.col % 4))
        elif k == pygame.K_LEFT:
            if self.col > 0:
                self.col -= 1
            elif self.row > 0:
                self.row -= 1
                self.col = len(self.lines[self.row])
        elif k == pygame.K_RIGHT:
            if self.col < len(self.lines[self.row]):
                self.col += 1
            elif self.row + 1 < len(self.lines):
                self.row += 1
                self.col = 0
        elif k == pygame.K_UP:
            self.row = max(0, self.row - 1)
            self.col = min(self.col, len(self.lines[self.row]))
        elif k == pygame.K_DOWN:
            self.row = min(len(self.lines) - 1, self.row + 1)
            self.col = min(self.col, len(self.lines[self.row]))
        elif k == pygame.K_HOME:
            ln = self.lines[self.row]
            first = len(ln) - len(ln.lstrip(" "))
            self.col = first if self.col != first else 0
        elif k == pygame.K_END:
            self.col = len(self.lines[self.row])
        elif k == pygame.K_PAGEUP:
            self.row = max(0, self.row - 8)
            self.col = min(self.col, len(self.lines[self.row]))
        elif k == pygame.K_PAGEDOWN:
            self.row = min(len(self.lines) - 1, self.row + 8)
            self.col = min(self.col, len(self.lines[self.row]))
        return None

    # ----- drawing
    def draw(self, surf, rect: pygame.Rect, focused: bool = True):
        font = Fonts.mono
        lh = font.get_height() + 1
        pygame.draw.rect(surf, C.TERM_BG, rect)
        pygame.draw.rect(surf, C.DIM if focused else (70, 74, 100), rect, 1)
        rows = max(1, (rect.height - 6) // lh)
        if self.row < self.top:
            self.top = self.row
        elif self.row >= self.top + rows:
            self.top = self.row - rows + 1
        gutter = font.size("99")[0] + 10
        cw = font.size("M")[0]
        max_cols = max(4, (rect.width - gutter - 8) // cw)
        hscroll = max(0, self.col - max_cols + 4)
        for i in range(rows):
            n = self.top + i
            if n >= len(self.lines):
                break
            y = rect.y + 3 + i * lh
            if self.error_line == n + 1:
                pygame.draw.rect(surf, (80, 24, 30), (rect.x + 1, y, rect.width - 2, lh))
            elif n == self.row and focused:
                pygame.draw.rect(surf, (22, 26, 40), (rect.x + 1, y, rect.width - 2, lh))
            text(surf, f"{n + 1:>2}", rect.x + 4, y, (90, 96, 130), font, shadow=False)
            self._draw_line(surf, self.lines[n][hscroll:hscroll + max_cols], rect.x + gutter, y, font)
            if n == self.row and focused and self.blink < 0.6:
                cx = rect.x + gutter + font.size(self.lines[n][hscroll:self.col])[0]
                pygame.draw.rect(surf, C.TEXT, (cx, y + 1, 2, lh - 2))
        if len(self.lines) > rows:  # a scroll marker
            h = max(8, rect.height * rows // len(self.lines))
            yy = rect.y + (rect.height - h) * self.top // max(1, len(self.lines) - rows)
            pygame.draw.rect(surf, (90, 96, 130), (rect.right - 4, yy, 3, h))

    def _draw_line(self, surf, s: str, x: int, y: int, font):
        keywords, builtins = LANG_WORDS.get(self.lang, LANG_WORDS["bash"])
        for m in TOKEN.finditer(s):
            tok = m.group(0)
            if m.group(1):
                col = COL_COMMENT
            elif m.group(2):
                col = COL_STRING
            elif m.group(3):
                col = COL_KEYWORD if tok in keywords else COL_BUILTIN if tok in builtins else C.TERM_TEXT
            elif m.group(4):
                col = COL_NUMBER
            else:
                col = C.TERM_TEXT
            if tok.strip():
                text(surf, tok, x, y, col, font, shadow=False)
            x += font.size(tok)[0]
