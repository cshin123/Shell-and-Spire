"""Fonts, text wrapping, panels, menus and text input."""
from __future__ import annotations

import pygame

from .. import config as C

CONFIRM_KEYS = {pygame.K_z, pygame.K_RETURN, pygame.K_SPACE, pygame.K_KP_ENTER}
CANCEL_KEYS = {pygame.K_x, pygame.K_ESCAPE, pygame.K_BACKSPACE}
DIR_KEYS = {
    pygame.K_UP: (0, -1), pygame.K_w: (0, -1),
    pygame.K_DOWN: (0, 1), pygame.K_s: (0, 1),
    pygame.K_LEFT: (-1, 0), pygame.K_a: (-1, 0),
    pygame.K_RIGHT: (1, 0), pygame.K_d: (1, 0),
}


def is_confirm(e) -> bool:
    return e.type == pygame.KEYDOWN and e.key in CONFIRM_KEYS


def is_cancel(e) -> bool:
    return e.type == pygame.KEYDOWN and e.key in CANCEL_KEYS


class Fonts:
    main: pygame.font.Font
    small: pygame.font.Font
    big: pygame.font.Font
    mono: pygame.font.Font

    @classmethod
    def init(cls):
        names = "consolas,dejavusansmono,menlo,couriernew,monospace"
        cls.main = pygame.font.SysFont(names, 16)
        cls.small = pygame.font.SysFont(names, 13)
        cls.big = pygame.font.SysFont(names, 30, bold=True)
        cls.mono = pygame.font.SysFont(names, 15)


def wrap(text: str, font: pygame.font.Font, width: int) -> list[str]:
    """Word-wrap text to a pixel width. Keeps explicit newlines and leading indentation."""
    lines: list[str] = []
    for para in text.split("\n"):
        if para.strip() == "":
            lines.append("")
            continue
        indent = para[: len(para) - len(para.lstrip(" "))]
        words = para.strip().split(" ")
        cur = indent
        for w in words:
            trial = (cur + " " + w) if cur.strip() else indent + w
            if font.size(trial)[0] <= width:
                cur = trial
            else:
                if cur.strip():
                    lines.append(cur)
                # hard-split very long words
                while font.size(indent + w)[0] > width and len(w) > 1:
                    cut = len(w)
                    while cut > 1 and font.size(indent + w[:cut])[0] > width:
                        cut -= 1
                    lines.append(indent + w[:cut])
                    w = w[cut:]
                cur = indent + w
        lines.append(cur)
    return lines


def text(surf, s: str, x: int, y: int, color=C.TEXT, font=None, shadow=True) -> pygame.Rect:
    font = font or Fonts.main
    if shadow:
        surf.blit(font.render(s, False, (0, 0, 0)), (x + 1, y + 1))
    img = font.render(s, False, color)
    return surf.blit(img, (x, y))


def text_block(surf, lines: list[str], x: int, y: int, color=C.TEXT, font=None, line_h: int | None = None) -> int:
    font = font or Fonts.main
    line_h = line_h or font.get_linesize()
    for i, line in enumerate(lines):
        text(surf, line, x, y + i * line_h, color, font)
    return y + len(lines) * line_h


_grad_cache: dict = {}


def _gradient(size, top, bottom) -> pygame.Surface:
    key = (size, top, bottom)
    if key not in _grad_cache:
        w, h = size
        g = pygame.Surface((w, h))
        for y in range(h):
            t = y / max(1, h - 1)
            g.fill(tuple(int(a + (b - a) * t) for a, b in zip(top, bottom)), (0, y, w, 1))
        _grad_cache[key] = g
    return _grad_cache[key]


def window(surf, rect, top=C.WIN_TOP, bottom=C.WIN_BOTTOM) -> pygame.Rect:
    """A classic blue gradient window with a light double border."""
    rect = pygame.Rect(rect)
    inner = rect.inflate(-4, -4)
    key = ("body", inner.size, top, bottom)
    g = _grad_cache.get(key)
    if g is None:
        mask = pygame.Surface(inner.size, pygame.SRCALPHA)
        pygame.draw.rect(mask, (255, 255, 255, 255), mask.get_rect(), border_radius=5)
        g = _gradient(inner.size, top, bottom).copy()
        g.blit(mask, (0, 0), special_flags=pygame.BLEND_RGBA_MIN)
        g.set_colorkey((0, 0, 0))
        _grad_cache[key] = g
    pygame.draw.rect(surf, (20, 20, 40), rect, border_radius=7)
    surf.blit(g, inner)
    pygame.draw.rect(surf, (236, 236, 246), rect.inflate(-2, -2), 2, border_radius=6)
    pygame.draw.rect(surf, (140, 140, 170), rect.inflate(-6, -6), 1, border_radius=4)
    return rect


def tab(surf, x: int, y: int, label: str) -> None:
    """A small name tab, as under a speaker's dialogue window."""
    w = Fonts.small.size(label)[0] + 18
    window(surf, (x, y, w, 20))
    text(surf, label, x + 9, y + 3, C.TEXT, Fonts.small)


def panel(surf, rect, title: str | None = None, color=None) -> pygame.Rect:
    rect = window(surf, rect)
    if title:
        tab(surf, rect.x + 10, rect.y - 12, title)
    return rect


def bar(surf, rect, frac: float, color, back=(40, 40, 60)):
    rect = pygame.Rect(rect)
    pygame.draw.rect(surf, back, rect)
    inner = rect.copy()
    inner.width = max(0, int(rect.width * max(0.0, min(1.0, frac))))
    pygame.draw.rect(surf, color, inner)
    pygame.draw.rect(surf, (0, 0, 0), rect, 1)


def cursor(surf, x: int, cy: int, size: int = 6):
    """A white pointer arrow (drawn, so it never depends on the font)."""
    pts = [(x, cy - size), (x + size + 3, cy), (x, cy + size)]
    pygame.draw.polygon(surf, (20, 14, 30), [(px + 1, py + 1) for px, py in pts])
    pygame.draw.polygon(surf, (250, 250, 255), pts)
    pygame.draw.polygon(surf, (20, 14, 30), pts, 1)


class Menu:
    """A vertical list menu. handle() returns ('select', index), ('cancel', None) or None."""

    def __init__(self, items: list[str], enabled: list[bool] | None = None, index: int = 0,
                 cancellable: bool = True, visible: int = 9):
        self.items = items
        self.enabled = enabled or [True] * len(items)
        self.index = min(index, max(0, len(items) - 1))
        self.cancellable = cancellable
        self.visible = visible
        self.scroll = 0
        self.audio = None

    def handle(self, e):
        if e.type != pygame.KEYDOWN or not self.items:
            if is_cancel(e) and self.cancellable:
                return ("cancel", None)
            return None
        if e.key in (pygame.K_UP, pygame.K_w):
            self.index = (self.index - 1) % len(self.items)
            self._blip()
        elif e.key in (pygame.K_DOWN, pygame.K_s):
            self.index = (self.index + 1) % len(self.items)
            self._blip()
        elif is_confirm(e):
            if self.enabled[self.index]:
                return ("select", self.index)
            if self.audio:
                self.audio.play("deny")
        elif is_cancel(e) and self.cancellable:
            return ("cancel", None)
        elif pygame.K_1 <= e.key <= pygame.K_9:
            i = e.key - pygame.K_1
            if i < len(self.items) and self.enabled[i]:
                self.index = i
                return ("select", i)
        return None

    def _blip(self):
        if self.audio:
            self.audio.play("blip")

    def draw(self, surf, x: int, y: int, width: int, font=None, line_h: int = 22):
        font = font or Fonts.main
        if self.index < self.scroll:
            self.scroll = self.index
        if self.index >= self.scroll + self.visible:
            self.scroll = self.index - self.visible + 1
        shown = self.items[self.scroll:self.scroll + self.visible]
        for i, item in enumerate(shown):
            idx = self.scroll + i
            yy = y + i * line_h
            color = C.TEXT if self.enabled[idx] else C.DIM
            if idx == self.index:
                pygame.draw.rect(surf, (40, 46, 150), (x - 4, yy - 2, width, line_h - 2), border_radius=3)
                cursor(surf, x, yy + font.get_height() // 2 - 1)
            label = item
            while font.size(label)[0] > width - 26 and len(label) > 4:
                label = label[:-2]
            if label != item:
                label = label[:-1] + "…"
            text(surf, label, x + 16, yy, color, font)
        if self.scroll > 0:
            text(surf, "▲", x + width - 20, y - 4, C.DIM, Fonts.small)
        if self.scroll + self.visible < len(self.items):
            text(surf, "▼", x + width - 20, y + self.visible * line_h - 14, C.DIM, Fonts.small)


class TextInput:
    """Single-line text input that ignores the keystroke that opened it."""

    def __init__(self, initial: str = "", max_len: int = 120, history: list[str] | None = None):
        self.value = initial
        self.cursor = len(initial)
        self.max_len = max_len
        self.armed = 0  # number of update ticks seen; text is ignored until armed
        self.history = history if history is not None else []
        self.hist_i = len(self.history)
        self.blink = 0.0

    def update(self, dt: float):
        self.armed += 1
        self.blink = (self.blink + dt) % 1.0

    def handle(self, e):
        """Returns 'submit', 'cancel' or None."""
        if e.type == pygame.TEXTINPUT:
            if self.armed < 2:
                return None
            if len(self.value) + len(e.text) <= self.max_len:
                self.value = self.value[:self.cursor] + e.text + self.value[self.cursor:]
                self.cursor += len(e.text)
            return None
        if e.type != pygame.KEYDOWN:
            return None
        if e.key in (pygame.K_RETURN, pygame.K_KP_ENTER):
            if self.value.strip():
                self.history.append(self.value)
            return "submit"
        if e.key == pygame.K_ESCAPE:
            return "cancel"
        if e.key == pygame.K_BACKSPACE and self.cursor > 0:
            self.value = self.value[:self.cursor - 1] + self.value[self.cursor:]
            self.cursor -= 1
        elif e.key == pygame.K_DELETE:
            self.value = self.value[:self.cursor] + self.value[self.cursor + 1:]
        elif e.key == pygame.K_LEFT:
            self.cursor = max(0, self.cursor - 1)
        elif e.key == pygame.K_RIGHT:
            self.cursor = min(len(self.value), self.cursor + 1)
        elif e.key == pygame.K_HOME:
            self.cursor = 0
        elif e.key == pygame.K_END:
            self.cursor = len(self.value)
        elif e.key == pygame.K_UP and self.history:
            self.hist_i = max(0, self.hist_i - 1)
            self.value = self.history[self.hist_i]
            self.cursor = len(self.value)
        elif e.key == pygame.K_DOWN and self.history:
            self.hist_i = min(len(self.history), self.hist_i + 1)
            self.value = self.history[self.hist_i] if self.hist_i < len(self.history) else ""
            self.cursor = len(self.value)
        elif e.key == pygame.K_v and (e.mod & pygame.KMOD_CTRL):
            try:
                pasted = pygame.scrap.get_text() or ""
            except Exception:
                pasted = ""
            pasted = pasted.replace("\n", " ")[: self.max_len - len(self.value)]
            self.value = self.value[:self.cursor] + pasted + self.value[self.cursor:]
            self.cursor += len(pasted)
        return None

    def draw(self, surf, x: int, y: int, prefix: str = "", color=C.TEXT, font=None, width: int = 600):
        font = font or Fonts.mono
        shown = prefix + self.value
        pre_cursor = prefix + self.value[:self.cursor]
        # scroll horizontally if too long
        offset = 0
        while font.size(pre_cursor[offset:])[0] > width - 12 and offset < len(pre_cursor):
            offset += 1
        text(surf, shown[offset:], x, y, color, font, shadow=False)
        if self.blink < 0.6:
            cx = x + font.size(pre_cursor[offset:])[0]
            pygame.draw.rect(surf, color, (cx, y + 2, 2, font.get_height() - 3))
