"""Pixel-art character sprites: hand-drawn base templates + per-character parts.

The body, head and hair caps are hand-drawn 16-pixel-wide templates (front,
back and side, with walk frames). Each character's `Design` then layers on its
own hair style, outfit, hat and extras (scarf, glasses, beard, staff...).
Sprites live on a 24x32 grid, are auto-outlined, and drawn at 2x so the pixels
stay chunky (an effective 320x180 screen, like 16-bit consoles).

Palette letters:
  k outline     h/H hair      s/S skin       e eye     w white/shine
  c/C clothes   d/D clothes 2 (pants, apron, shirt)    a/A trim/accent
  x/X hat or scarf color      b/B boots      m/M metal  o/O wood   g glow
"""
from __future__ import annotations

from dataclasses import dataclass, field

import pygame

SCALE = 2
CW, CH = 24, 32          # canvas, in low-res pixels
OX = 4                   # templates are 16 wide, placed at column 4
FEET = 29                # last row of the boots
OUTLINE = (24, 18, 30)


def shade(c, f: float):
    return tuple(max(0, min(255, int(v * f))) for v in c)


@dataclass(frozen=True)
class Design:
    skin: tuple = (246, 206, 170)
    hair: tuple = (120, 72, 40)
    cloth: tuple = (60, 100, 200)
    cloth2: tuple = (70, 60, 80)
    accent: tuple = (235, 200, 80)
    hat_color: tuple = (200, 60, 60)
    boots: tuple = (90, 60, 40)
    glow: tuple = (120, 255, 200)
    hair_style: str = "short"   # short, spiky, long, bob, bald, bun, pigtails, braid
    outfit: str = "tunic"       # tunic, robe, apron, vest, dress, coat, cloak
    hat: str = ""               # wizard, bandana, turban, hood, circlet
    extras: frozenset = field(default_factory=frozenset)  # scarf glasses mustache beard staff sword hammer book lantern pack
    build: str = "normal"       # normal, wide, small

    def palette(self) -> dict:
        return {
            "k": OUTLINE, "h": self.hair, "H": shade(self.hair, 0.7), "j": _lift(self.hair),
            "s": self.skin, "S": shade(self.skin, 0.82), "e": (34, 28, 56), "w": (250, 250, 255),
            "r": (236, 150, 140),
            "c": self.cloth, "C": shade(self.cloth, 0.68), "l": _lift(self.cloth),
            "d": self.cloth2, "D": shade(self.cloth2, 0.7),
            "a": self.accent, "A": shade(self.accent, 0.72), "x": self.hat_color, "X": shade(self.hat_color, 0.68),
            "b": self.boots, "B": shade(self.boots, 0.7), "m": (226, 228, 240), "M": (140, 144, 166),
            "o": (150, 98, 54), "O": (104, 66, 36), "g": self.glow,
        }


def _lift(c):
    return tuple(min(255, int(v + (255 - v) * 0.3)) for v in c)


# ------------------------------------------------------------------ templates (16 wide)
# Heads are 12 rows. Eyes are 2x2, set in from the edges, in the lower half (chibi style).
HEAD_DOWN = [
    "....ssssssss....",
    "..ssssssssssss..",
    ".ssssssssssssss.",
    ".ssssssssssssss.",
    "sssssssssssssSss",
    "sssssssssssssSss",
    "sssssssssssssSSs",
    "sssseesssseessSs",
    "sssseesssseessSs",
    ".srssssssssrsSS.",
    "..SsssssssssSS..",
    "....SSSSSSSS....",
]
HEAD_UP = [
    "....ssssssss....",
    "..ssssssssssss..",
    ".ssssssssssssss.",
    ".ssssssssssssss.",
    "ssssssssssssssss",
    "ssssssssssssssss",
    "ssssssssssssssss",
    "ssssssssssssssss",
    "ssssssssssssssss",
    ".ssssssssssssss.",
    "..SSssssssssSS..",
    "....SSSSSSSS....",
]
HEAD_LEFT = [
    ".....ssssssss...",
    "...ssssssssssss.",
    "..ssssssssssssss",
    ".sssssssssssssss",
    ".sssssssssssssss",
    "ssssssssssssssss",
    "ssssssssssssssss",
    "sseessssssssssSs",
    "sseessssssssssSs",
    ".srsssssssssSSs.",
    "..SsssssssssSS..",
    "....SSSSSSSS....",
]

# Hair caps: '.' leaves the head as is. Rows can start above the head (negative offset).
CAP_DOWN = [
    "....hhhhhhhh....",
    "..hhjjhhhhhhhh..",
    ".hhjjhhhhhhhhHH.",
    ".hhhhhhhhhhhhHH.",
    "hhhhhhhhhhhhhhHH",
    "hhhhhhhhhhhhhHHH",
    "hhh.hhhh.hhhh.HH",
    "hh............HH",
    "hh............HH",
]
CAP_UP = [
    "....hhhhhhhh....",
    "..hhjjhhhhhhhh..",
    ".hhjjhhhhhhhhHH.",
    ".hhhhhhhhhhhhHH.",
    "hhhhhhhhhhhhhhHH",
    "hhhhhhhhhhhhhhHH",
    "hhhhhhhhhhhhhhHH",
    "hhhhhhhhhhhhhHHH",
    "HhhhhhhhhhhhhHHH",
    ".HHhhhhhhhhhHHH.",
    "..HHHhhhhhHHHH..",
]
CAP_LEFT = [
    ".....hhhhhhhh...",
    "...hhjjhhhhhhhh.",
    "..hhjjhhhhhhhhHH",
    ".hhhhhhhhhhhhhHH",
    ".hhhhhhhhhhhhhHH",
    "hhhhhhhhhhhhhhHH",
    "h.hh.hhhhhhhhhHH",
    ".......hsShhhhHH",
    ".......hsShhhhHH",
    "........hhhhhHH.",
    "..........hHH...",
]

# Bodies are 6 rows (neck to hips); legs are 6 rows (thighs to soles).
BODY_DOWN = [
    ".....kSSSSk.....",
    "...kccccccCCk...",
    "..kckccllcCkCk..",
    "..kckcccccCkCk..",
    "..kskaaaaAAkSk..",
    "...kddddddDDk...",
]
BODY_UP = [
    ".....kSSSSk.....",
    "...kccccccCCk...",
    "..kckcccccCkCk..",
    "..kckcccccCkCk..",
    "..kskaaaaAAkSk..",
    "...kddddddDDk...",
]
LEGS_DOWN = [
    [  # standing
        "...kdddkkdDDk...",
        "...kdddkkdDDk...",
        "...kdddkkdDDk...",
        "...kbbbkkbbBk...",
        "..kbbbbkkbbbBk..",
        "..kkkkkk.kkkkk..",
    ],
    [  # left foot lifted
        "...kdddkkdDDk...",
        "...kdddkkdDDk...",
        "...kbbbkkdDDk...",
        "..kbbbBkkbbBk...",
        "..kkkkkkkbbbBk..",
        ".........kkkkk..",
    ],
]
BODY_LEFT = [
    "......kSSk......",
    "....kccccCCk....",
    "....kclcccCk....",
    "....kccccCCk....",
    "....kaaaaAAk....",
    "....kddddDDk....",
]
ARM_LEFT = [  # (rows of (col, letter)) for the near arm: neutral, forward, back
    [(1, 7, "k"), (1, 8, "c"), (1, 9, "C"), (2, 7, "k"), (2, 8, "c"), (2, 9, "C"),
     (3, 7, "k"), (3, 8, "c"), (3, 9, "C"), (4, 8, "s"), (4, 9, "S")],
    [(1, 7, "k"), (1, 8, "c"), (1, 9, "C"), (2, 6, "k"), (2, 7, "c"), (2, 8, "C"),
     (3, 5, "c"), (3, 6, "C"), (3, 4, "k"), (4, 4, "s"), (4, 5, "S")],
    [(1, 7, "k"), (1, 8, "c"), (1, 9, "C"), (2, 8, "k"), (2, 9, "c"), (2, 10, "C"),
     (3, 10, "c"), (3, 11, "C"), (4, 11, "s"), (4, 12, "S")],
]
LEGS_LEFT = [
    [  # standing
        "....kddddDDk....",
        ".....kddDDk.....",
        ".....kddDDk.....",
        ".....kbbbBk.....",
        "....kbbbbbBk....",
        "....kkkkkkkk....",
    ],
    [  # stride
        "....kddddDDk....",
        "...kddk.kDDk....",
        "..kddk...kDDk...",
        "..kbbk...kbBk...",
        ".kbbbk..kbbbBk..",
        ".kkkkk..kkkkkk..",
    ],
]


class Grid:
    def __init__(self):
        self.g = [["." for _ in range(CW)] for _ in range(CH)]

    def px(self, x, y, ch):
        if 0 <= x < CW and 0 <= y < CH:
            self.g[y][x] = ch

    def rect(self, x, y, w, h, ch):
        for yy in range(y, y + h):
            for xx in range(x, x + w):
                self.px(xx, yy, ch)

    def hline(self, x0, x1, y, ch):
        for x in range(x0, x1 + 1):
            self.px(x, y, ch)

    def vline(self, x, y0, y1, ch):
        for y in range(y0, y1 + 1):
            self.px(x, y, ch)

    def get(self, x, y):
        return self.g[y][x] if 0 <= x < CW and 0 <= y < CH else "."

    def stamp(self, rows, x0, y0, mirror=False):
        for dy, row in enumerate(rows):
            if mirror:
                row = row[::-1]
            for dx, ch in enumerate(row):
                if ch != ".":
                    self.px(x0 + dx, y0 + dy, ch)

    def outline(self):
        add = []
        for y in range(CH):
            for x in range(CW):
                if self.g[y][x] == "." and any(
                        self.get(x + dx, y + dy) not in ".k" for dx, dy in ((1, 0), (-1, 0), (0, 1), (0, -1))):
                    add.append((x, y))
        for x, y in add:
            self.g[y][x] = "k"

    def mirror(self):
        self.g = [row[::-1] for row in self.g]


def _rows(d: Design):
    """(head top, body top, leg top) rows for the build."""
    if d.build == "small":
        return 9, 21, 27
    return 6, 18, 24


# ------------------------------------------------------------------ hair
def _hair(g: Grid, d: Design, facing: str, hy: int):
    st = d.hair_style
    X = OX
    if st == "bald":
        if facing == "up":
            g.hline(X + 1, X + 14, hy + 7, "h")
            g.hline(X + 2, X + 13, hy + 8, "H")
        elif facing == "left":
            g.rect(X + 10, hy + 6, 4, 3, "h")
            g.px(X + 13, hy + 6, "H")
            g.px(X + 8, hy + 7, "s")
            g.px(X + 8, hy + 8, "S")
        else:
            g.rect(X, hy + 5, 2, 4, "h")
            g.rect(X + 14, hy + 5, 2, 4, "H")
        g.hline(X + 4, X + 6, hy + 1, "w")
        g.px(X + 3, hy + 2, "w")
        return
    cap = {"down": CAP_DOWN, "up": CAP_UP, "left": CAP_LEFT}[facing]
    g.stamp(cap, X, hy)
    if facing == "down":
        if st in ("bob", "long", "braid", "pigtails"):  # straight bangs
            g.hline(X + 2, X + 13, hy + 6, "h")
            g.px(X + 13, hy + 6, "H")
            for x in (X + 5, X + 10):
                g.px(x, hy + 7, "h")
        if st == "spiky":
            for x in (X + 3, X + 7, X + 11):
                g.px(x, hy + 7, "h")
    if st == "spiky":
        if facing in ("down", "up"):
            for bx in (1, 5, 9, 12):
                g.hline(X + bx, X + bx + 2, hy, "h")
                g.hline(X + bx, X + bx + 2, hy - 1, "h" if bx < 12 else "H")
                g.hline(X + bx + 1, X + bx + 2, hy - 2, "h" if bx < 9 else "H")
                g.px(X + bx + 2, hy - 3, "j" if bx < 9 else "H")
            g.px(X - 1, hy + 3, "h")
            g.px(X + 16, hy + 3, "H")
        else:
            for bx in (3, 7, 11):
                g.hline(X + bx, X + bx + 3, hy, "h")
                g.hline(X + bx + 1, X + bx + 3, hy - 1, "h")
                g.hline(X + bx + 2, X + bx + 3, hy - 2, "j")
                g.px(X + bx + 3, hy - 3, "h")
            g.rect(X + 16, hy + 1, 2, 2, "H")
            g.px(X + 18, hy + 1, "H")
            g.rect(X + 16, hy + 4, 1, 2, "H")
            g.px(X + 17, hy + 4, "H")
    if st == "long":
        if facing == "down":
            g.rect(X - 1, hy + 4, 2, 11, "h")
            g.rect(X + 15, hy + 4, 2, 11, "H")
        elif facing == "up":
            g.rect(X, hy + 9, 16, 6, "h")
            g.rect(X + 12, hy + 9, 4, 6, "H")
            g.hline(X + 1, X + 14, hy + 15, "H")
        else:
            g.rect(X + 9, hy + 9, 6, 6, "h")
            g.rect(X + 13, hy + 9, 2, 6, "H")
    if st == "bob":
        if facing == "down":
            g.rect(X - 1, hy + 5, 2, 6, "h")
            g.rect(X + 15, hy + 5, 2, 6, "H")
        elif facing == "up":
            g.rect(X, hy + 9, 16, 2, "h")
        else:
            g.rect(X + 8, hy + 9, 7, 2, "h")
    if st == "bun":
        top = {"down": (5, -3), "up": (5, -3), "left": (10, -2)}[facing]
        g.rect(X + top[0], hy + top[1], 6, 3, "h")
        g.hline(X + top[0] + 4, X + top[0] + 5, hy + top[1], "H")
        g.hline(X + top[0], X + top[0] + 5, hy + top[1] + 3, "x")
    if st == "pigtails":
        if facing in ("down", "up"):
            g.rect(X - 3, hy + 5, 3, 6, "h")
            g.rect(X + 16, hy + 5, 3, 6, "H")
            g.px(X - 1, hy + 5, "x")
            g.px(X + 16, hy + 5, "x")
        else:
            g.rect(X + 15, hy + 5, 3, 6, "H")
            g.px(X + 15, hy + 5, "x")
    if st == "braid":
        if facing == "up":
            for i in range(7):
                g.rect(X + 7, hy + 10 + i, 2, 1, "h" if i % 2 else "H")
            g.hline(X + 7, X + 8, hy + 17, "x")
        elif facing == "down":
            for i in range(6):
                g.rect(X + 14, hy + 8 + i, 2, 1, "H" if i % 2 else "h")
            g.hline(X + 14, X + 15, hy + 14, "x")
        else:
            for i in range(7):
                g.rect(X + 12, hy + 10 + i, 2, 1, "h" if i % 2 else "H")
            g.hline(X + 12, X + 13, hy + 17, "x")


# ------------------------------------------------------------------ hats
def _hat(g: Grid, d: Design, facing: str, hy: int):
    X = OX
    side = facing == "left"
    if d.hat == "wizard":
        g.rect(X - 3, hy + 3, 22, 2, "x")
        g.hline(X - 3, X + 18, hy + 4, "X")
        cone = [(2, 12, 0), (3, 11, -1), (4, 10, -2), (5, 9, -3), (5, 9, -4), (6, 8, -5), (7, 8, -6)]
        shift = 1 if side else 0
        for i, (a, b, dy) in enumerate(cone):
            off = i // 2 + shift if side else 0
            g.hline(X + a + off, X + b + off, hy + dy + 2, "x")
            g.px(X + b + off, hy + dy + 2, "X")
        g.px(X + 9 + (4 if side else 0), hy - 5, "x")
        g.px(X + 10 + (4 if side else 0), hy - 5, "X")
        g.hline(X + 2, X + 12, hy + 2, "a")
        if facing == "down":
            g.px(X + 7, hy + 2, "g")
    elif d.hat == "bandana":
        g.stamp(["....xxxxxxxx....", "..xxxxxxxxxxxx..", ".xxxwxxxxxxwxXX.", ".xxxxxxxxxxxxXX.",
                 "xxxxxxxxxxxxxXXX"], X, hy)
        if facing == "up":
            g.rect(X + 7, hy + 5, 2, 2, "x")
            g.px(X + 6, hy + 7, "x")
            g.px(X + 9, hy + 7, "X")
        if side:
            g.rect(X + 15, hy + 4, 2, 2, "x")
            g.px(X + 17, hy + 6, "X")
    elif d.hat == "turban":
        g.stamp(["...xxxxxxxxxx...", ".xxwwwwwwwwwwxx.", "xxxxxxxxxxxxxXXX", "xXXXXXXXXXXXXXXX",
                 "xxxxxxxxxxxxxXXX"], X, hy - 1)
        if facing == "down":
            g.rect(X + 7, hy + 1, 2, 2, "g")
            g.px(X + 7, hy + 1, "w")
        if side:
            g.rect(X, hy + 1, 2, 2, "g")
    elif d.hat == "hood":
        g.stamp([".....xxxxxx.....", "...xxxxxxxxxx...", "..xxxxxxxxxxXX..", ".xxx........XXX.",
                 ".xx..........XX.", ".xx..........XX.", ".xx..........XX.", ".xx..........XX.",
                 ".xx..........XX."], X, hy - 1)
    elif d.hat == "circlet":
        if side:
            g.hline(X + 1, X + 14, hy + 4, "a")
            g.px(X + 1, hy + 4, "g")
        else:
            g.hline(X, X + 15, hy + 4, "a")
            if facing == "down":
                g.hline(X + 7, X + 8, hy + 4, "g")
                g.px(X + 7, hy + 3, "g")
                g.px(X + 1, hy + 3, "l")
                g.px(X + 14, hy + 3, "l")


# ------------------------------------------------------------------ face extras
def _face(g: Grid, d: Design, facing: str, hy: int):
    X = OX
    ex = d.extras
    if facing == "down":
        g.px(X + 4, hy + 7, "w")   # eye shine
        g.px(X + 10, hy + 7, "w")
        if "glasses" in ex:
            for x0 in (X + 3, X + 9):
                g.hline(x0, x0 + 3, hy + 6, "M")
                g.px(x0, hy + 7, "M")
                g.px(x0 + 3, hy + 7, "M")
                g.px(x0, hy + 8, "M")
                g.px(x0 + 3, hy + 8, "M")
                g.hline(x0, x0 + 3, hy + 9, "M")
        if "mustache" in ex:
            g.hline(X + 5, X + 10, hy + 9, "h")
            g.px(X + 4, hy + 10, "h")
            g.px(X + 11, hy + 10, "H")
        if "beard" in ex:
            g.stamp(["....hhhhhhhh....", "..hhhhsSshhhhh..", "..hhhhhhhhhhHh..", "...hhhhhhhhHh...",
                     ".....hhhhhHH....", "......hhhH......"], X, hy + 8)
    elif facing == "left":
        g.px(X + 2, hy + 7, "w")
        if "glasses" in ex:
            g.hline(X + 1, X + 4, hy + 6, "M")
            g.px(X + 4, hy + 7, "M")
            g.hline(X + 1, X + 4, hy + 9, "M")
            g.hline(X + 5, X + 8, hy + 7, "M")
        if "mustache" in ex:
            g.hline(X, X + 4, hy + 9, "h")
        if "beard" in ex:
            g.stamp(["...hhhh.", "..hhhhh.", "..hhhH..", "...hH..."], X, hy + 9)


# ------------------------------------------------------------------ outfits
def _outfit(g: Grid, d: Design, facing: str, by: int, ly: int):
    X = OX
    o = d.outfit
    front = facing == "down"
    side = facing == "left"
    if o == "vest":
        if front:
            g.rect(X + 6, by + 1, 4, 3, "d")
            g.px(X + 7, by + 2, "a")
        elif side:
            g.rect(X + 5, by + 1, 2, 3, "d")
    if o == "apron":
        if front:
            g.rect(X + 5, by + 2, 6, 7, "w")
            g.vline(X + 10, by + 2, by + 8, "m")
            g.hline(X + 5, X + 10, by + 4, "a")
        elif side:
            g.rect(X + 3, by + 2, 2, 7, "w")
        else:
            g.hline(X + 5, X + 10, by + 4, "w")
            g.rect(X + 7, by + 4, 2, 2, "w")
    if o in ("robe", "coat", "dress", "cloak"):
        bottom = {"robe": FEET - 1, "coat": ly + 3, "dress": ly + 2, "cloak": ly + 3}[o]
        for i, y in enumerate(range(by + 5, bottom + 1)):
            flare = min(2, i // 2)
            a, b = (X + 4 - flare, X + 11 + flare) if not side else (X + 4 - flare, X + 11 + flare // 2)
            g.hline(a, b, y, "c")
            g.hline(b - 1, b, y, "C")
            g.px(a - 1, y, "k")
            g.px(b + 1, y, "k")
        g.hline(X + 2, X + 13 if not side else X + 12, bottom, "a" if o != "cloak" else "C")
        if o == "coat" and front:
            g.vline(X + 7, by + 5, bottom, "k")
            g.rect(X + 7, bottom - 1, 2, 2, "d")
        if o == "robe" and front:
            g.vline(X + 7, by + 1, bottom, "a")
        if o == "dress":
            g.hline(X + 4, X + 11, by + 5, "a")
        if o == "cloak":
            if facing == "up":
                g.rect(X + 2, by + 1, 12, bottom - by, "c")
                g.rect(X + 11, by + 1, 3, bottom - by, "C")
                g.hline(X + 3, X + 12, by + 1, "l")
            elif front:
                g.rect(X + 2, by + 1, 2, bottom - by, "c")
                g.rect(X + 12, by + 1, 2, bottom - by, "C")
                g.hline(X + 4, X + 11, by + 1, "a")
                g.hline(X + 7, X + 8, by + 2, "g")
            else:
                g.rect(X + 6, by + 1, 7, bottom - by, "c")
                g.rect(X + 10, by + 1, 3, bottom - by, "C")
    if o == "tunic" and front:
        g.px(X + 7, by + 1, "a")
        g.px(X + 8, by + 1, "a")
        g.px(X + 7, by + 2, "A")


# ------------------------------------------------------------------ held items and gear
def _gear(g: Grid, d: Design, facing: str, by: int, ly: int, behind: bool):
    """Items behind the body (behind=True) or in front of it."""
    X = OX
    ex = d.extras
    side = facing == "left"
    up = facing == "up"
    # what's behind depends on the facing
    if "pack" in ex and ((behind and not up) or (not behind and up)):
        if up:
            g.rect(X + 3, by - 1, 10, 9, "o")
            g.rect(X + 3, by + 2, 10, 2, "O")
            g.hline(X + 3, X + 12, by - 1, "O")
            g.rect(X + 7, by + 5, 2, 1, "a")
        elif side:
            g.rect(X + 10, by - 1, 5, 9, "o")
            g.vline(X + 14, by - 1, by + 7, "O")
            g.hline(X + 10, X + 14, by - 1, "O")
        else:
            g.rect(X + 2, by - 1, 12, 3, "o")
            g.hline(X + 2, X + 13, by - 1, "O")
    if "pack" in ex and not behind and not up:
        if not side:
            g.vline(X + 5, by + 1, by + 4, "O")
            g.vline(X + 10, by + 1, by + 4, "O")
    if "staff" in ex and behind == (not side and not up):
        sx = {"down": X - 2, "up": X + 16, "left": X - 3}[facing]
        g.vline(sx, by - 9, FEET, "o")
        g.vline(sx + 1, by - 9, FEET, "O")
        g.rect(sx - 1, by - 12, 4, 3, "g")
        g.px(sx, by - 12, "w")
        g.px(sx - 1, by - 9, "o")
        g.px(sx + 2, by - 9, "O")
    if "sword" in ex:
        if facing == "down" and not behind:
            g.vline(X + 13, by + 3, by + 9, "m")
            g.vline(X + 14, by + 3, by + 9, "M")
            g.hline(X + 12, X + 15, by + 3, "a")
            g.px(X + 13, by + 2, "O")
        elif up and not behind:
            g.vline(X + 2, by + 3, by + 9, "M")
            g.hline(X + 1, X + 4, by + 3, "a")
        elif side and behind:
            g.vline(X + 11, by + 4, by + 10, "M")
            g.hline(X + 10, X + 12, by + 4, "a")
    if "lantern" in ex and not behind:
        lx = {"down": X - 1, "up": X + 14, "left": X + 3}[facing]
        g.vline(lx + 1, by + 4, by + 5, "M")
        g.rect(lx, by + 6, 3, 4, "g")
        g.hline(lx, lx + 2, by + 6, "A")
        g.hline(lx, lx + 2, by + 9, "A")
    if "hammer" in ex and behind == (up or side):
        hx = {"down": X + 14, "up": X + 1, "left": X + 12}[facing]
        g.vline(hx, by - 3, by + 5, "o")
        g.rect(hx - 2, by - 6, 5, 3, "m")
        g.hline(hx - 2, hx + 2, by - 4, "M")
    if "book" in ex and not behind:
        if facing == "down":
            g.rect(X + 5, by + 2, 5, 4, "x")
            g.hline(X + 5, X + 9, by + 5, "w")
            g.vline(X + 7, by + 2, by + 5, "X")
        elif side:
            g.rect(X + 3, by + 2, 3, 4, "x")
    if "scarf" in ex and not behind:
        if facing == "down":
            g.hline(X + 5, X + 10, by, "x")
            g.hline(X + 4, X + 11, by + 1, "x")
            g.rect(X + 10, by + 1, 2, 3, "X")
        elif up:
            g.hline(X + 4, X + 11, by + 1, "x")
            g.rect(X + 7, by + 1, 2, 4, "x")
            g.vline(X + 8, by + 2, by + 4, "X")
        else:
            g.hline(X + 5, X + 10, by + 1, "x")
            g.hline(X + 6, X + 9, by, "x")
    if "scarf" in ex and behind and side:
        g.rect(X + 11, by, 4, 2, "x")
        g.rect(X + 13, by + 2, 2, 2, "X")


# ------------------------------------------------------------------ assembly
def _draw(d: Design, facing: str, frame: int) -> Grid:
    g = Grid()
    hy, by, ly = _rows(d)
    side = facing == "left"
    walking = frame % 2 == 1
    _gear(g, d, facing, by, ly, behind=True)
    if side and "scarf" in d.extras and walking:
        g.rect(OX + 14, by, 2, 2, "x")  # scarf tail flutters
    # legs
    if side:
        legs = LEGS_LEFT[1 if walking else 0]
        mirror = False
    else:
        legs = LEGS_DOWN[1 if walking else 0]
        mirror = frame % 4 == 3
    if d.build == "small":
        legs = legs[3:]
    g.stamp(legs, OX, ly, mirror)
    # torso (+ wide build widens it by a pixel each side)
    body = BODY_LEFT if side else (BODY_UP if facing == "up" else BODY_DOWN)
    g.stamp(body, OX, by)
    if d.build == "wide" and not side:
        for y in range(by + 1, by + 5):
            g.px(OX + 1, y, g.get(OX + 2, y) if y < by + 4 else "k")
            g.px(OX + 14, y, "k")
        g.hline(OX + 2, OX + 13, by + 1, "c")
        g.hline(OX + 12, OX + 13, by + 1, "C")
    if side:
        arm = ARM_LEFT[0 if not walking else (1 if frame % 4 == 1 else 2)]
        for row, col, ch in arm:
            g.px(OX + col, by + row, ch)
    # arms swing on the front view too
    if not side and walking:
        lift = -1 if frame % 4 == 1 else 1
        for x, base in ((OX + 3, "c"), (OX + 12, "C")):
            hand = by + 4
            g.px(x, hand + lift if lift > 0 else hand, g.get(x, hand))
        lift = 0
    _outfit(g, d, facing, by, ly)
    # head
    head = {"down": HEAD_DOWN, "up": HEAD_UP, "left": HEAD_LEFT}[facing]
    if d.hat == "hood" and facing != "up":
        _hat_hood_back(g, d, facing, hy)
    g.stamp(head, OX, hy)
    _hair(g, d, facing, hy)
    _face(g, d, facing, hy)
    _hat(g, d, facing, hy)
    _gear(g, d, facing, by, ly, behind=False)
    return g


def _hat_hood_back(g: Grid, d: Design, facing: str, hy: int):
    g.rect(OX, hy + 2, 16, 12, "X")


_cache: dict = {}


def character(design: Design, facing: str = "down", frame: int = 0, tint=None) -> pygame.Surface:
    """A 48x64 sprite (24x32 pixels at 2x); feet at the bottom center. Use `anchor` to place it."""
    frame %= 4
    key = (design, facing, frame, tint)
    if key in _cache:
        return _cache[key]
    g = _draw(design, "left" if facing == "right" else facing, frame)
    g.outline()
    if facing == "right":
        g.mirror()
    pal = design.palette()
    img = pygame.Surface((CW, CH), pygame.SRCALPHA)
    for y, row in enumerate(g.g):
        for x, ch in enumerate(row):
            if ch != ".":
                col = pal[ch]
                if tint:
                    col = tuple(min(255, int(a * 0.5 + b * 0.5)) for a, b in zip(col, tint))
                img.set_at((x, y), col)
    img = pygame.transform.scale(img, (CW * SCALE, CH * SCALE))
    _cache[key] = img
    return img


def anchor(x: float, y: float) -> tuple[int, int]:
    """Top-left blit position for a sprite standing on the 32px tile whose top-left is (x, y)."""
    return int(x) - 8, int(y) - 32


# ------------------------------------------------------------------ the cast
# Every character is original to Shell & Spire.
HERO = Design(  # the Warden: spiky chestnut hair, blue tunic, red scarf, short sword
    skin=(246, 206, 170), hair=(130, 78, 40), cloth=(52, 92, 196), cloth2=(70, 62, 84),
    accent=(232, 196, 84), hat_color=(214, 58, 56), boots=(104, 66, 40),
    hair_style="spiky", outfit="tunic", extras=frozenset({"scarf", "sword"}))
MAREN = Design(  # root-mage: teal braid, forest-green cloak, staff with a living gem
    skin=(238, 198, 160), hair=(46, 150, 140), cloth=(56, 128, 76), cloth2=(98, 76, 52),
    accent=(214, 180, 96), hat_color=(204, 230, 120), boots=(84, 58, 40), glow=(140, 255, 190),
    hair_style="braid", outfit="cloak", hat="circlet", extras=frozenset({"staff"}))
THESSALY = Design(  # the mentor: white hair, violet robe, tall star hat, lantern
    skin=(236, 206, 182), hair=(238, 238, 246), cloth=(108, 72, 172), cloth2=(70, 50, 100),
    accent=(240, 206, 110), hat_color=(64, 48, 120), boots=(70, 50, 90), glow=(255, 226, 130),
    hair_style="long", outfit="robe", hat="wizard", extras=frozenset({"lantern"}))

ILIAS = Design(  # the Exiled Architect: silver-streaked dark hair, slate coat, glasses, a book of blueprints
    skin=(214, 170, 134), hair=(58, 54, 70), cloth=(70, 96, 132), cloth2=(212, 196, 150),
    accent=(110, 200, 240), hat_color=(70, 96, 132), boots=(60, 50, 56), glow=(120, 210, 255),
    hair_style="short", outfit="coat", extras=frozenset({"glasses", "book", "beard"}))

SEFA = Design(  # the Cipher-Reader: dark braid under a sand-gold hood, teal scholar's robe, a book of procedures
    skin=(168, 116, 80), hair=(34, 28, 36), cloth=(40, 128, 128), cloth2=(222, 196, 140),
    accent=(240, 200, 90), hat_color=(214, 176, 104), boots=(96, 64, 40), glow=(255, 214, 120),
    hair_style="braid", outfit="robe", hat="hood", extras=frozenset({"book", "scarf"}))

BRYN = Design(  # the Forgewright: a copper bun, soot on her cheeks, a leather apron, goggles and a hammer
    skin=(226, 176, 136), hair=(184, 92, 44), cloth=(120, 84, 56), cloth2=(70, 70, 82),
    accent=(240, 160, 60), hat_color=(120, 84, 56), boots=(70, 50, 40), glow=(255, 170, 70),
    hair_style="bun", outfit="apron", extras=frozenset({"glasses", "hammer"}))

CAST: dict[str, Design] = {
    "bryn": BRYN,
    "hero": HERO,
    "sefa": SEFA,
    "maren": MAREN,
    "ilias": ILIAS,
    "thessaly_echo": THESSALY,
    "thessaly": THESSALY,
    "hollis": Design(  # innkeeper: bald, big mustache, apron over a rust shirt, broad
        skin=(232, 186, 146), hair=(110, 84, 64), cloth=(170, 82, 52), cloth2=(84, 66, 58),
        accent=(200, 170, 120), boots=(80, 54, 38), hair_style="bald", outfit="apron",
        extras=frozenset({"mustache"}), build="wide"),
    "ivo": Design(  # merchant: turban with a gem, green vest, huge backpack
        skin=(206, 158, 116), hair=(122, 84, 56), cloth=(46, 130, 92), cloth2=(236, 220, 180),
        accent=(240, 200, 80), hat_color=(232, 160, 60), boots=(120, 70, 40), glow=(80, 200, 255),
        hair_style="short", outfit="vest", hat="turban", extras=frozenset({"pack", "beard"})),
    "wren": Design(  # archivist: auburn bob, glasses, long ochre coat, a red tome
        skin=(244, 218, 190), hair=(170, 72, 44), cloth=(176, 136, 70), cloth2=(70, 70, 90),
        accent=(230, 210, 150), hat_color=(170, 40, 50), boots=(70, 50, 40),
        hair_style="bob", outfit="coat", extras=frozenset({"glasses", "book"})),
    "bram": Design(  # quarry hand: bandana, grey work vest over a dark shirt, hammer, broad
        skin=(196, 146, 108), hair=(40, 34, 30), cloth=(110, 112, 124), cloth2=(150, 60, 50),
        accent=(200, 180, 120), hat_color=(60, 90, 170), boots=(70, 50, 36),
        hair_style="short", outfit="vest", hat="bandana", extras=frozenset({"hammer"}), build="wide"),
    "pell": Design(  # village kid: blonde pigtails with ribbons, orange dress, small
        skin=(252, 222, 186), hair=(240, 200, 90), cloth=(236, 128, 64), cloth2=(240, 236, 220),
        accent=(250, 240, 220), hat_color=(220, 70, 110), boots=(150, 70, 60),
        hair_style="pigtails", outfit="dress", build="small"),
}

_HAIR = [(70, 50, 30), (180, 120, 60), (40, 40, 50), (200, 170, 90), (150, 60, 40), (120, 120, 130)]
_STYLES = ["short", "bob", "spiky", "long", "bun"]
_OUTFITS = ["tunic", "vest", "coat", "dress", "apron"]


def design_for(npc: dict) -> Design:
    """The NPC's own design, or a varied one generated from its id and colors."""
    if npc.get("id") in CAST:
        return CAST[npc["id"]]
    if npc.get("look") in CAST:  # e.g. Merchant Ivo travelling to the Spire
        return CAST[npc["look"]]
    seed = sum(map(ord, npc.get("id", "x")))
    cloth = tuple(npc.get("robe", (120, 90, 60)))
    return Design(skin=tuple(npc.get("color", (240, 205, 170))), hair=_HAIR[seed % len(_HAIR)],
                  cloth=cloth, cloth2=shade(cloth, 0.5), hair_style=_STYLES[seed % len(_STYLES)],
                  outfit=_OUTFITS[(seed // 3) % len(_OUTFITS)])


def npc_palette(npc: dict) -> Design:  # backwards-compatible name
    return design_for(npc)
