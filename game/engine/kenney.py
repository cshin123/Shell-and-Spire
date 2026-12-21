"""Map tiles from Kenney's Tiny Town and Tiny Dungeon packs (CC0, www.kenney.nl).

The sheets live in content/art/kenney/: 12 x 11 grids of 16x16 tiles, read by
index (row * 12 + column). `layers()` picks the tiles for one map cell, or
returns None so art.py falls back to the tiles drawn in code: desert, Spire
and Forge interiors keep their own look, and water stays animated in code.
"""
from __future__ import annotations

import pygame

from ..config import CONTENT_DIR

ART = CONTENT_DIR / "art" / "kenney"
TOWN, DUNGEON = "tiny_town", "tiny_dungeon"

# Tiny Town
GRASS, GRASS_TUFT, FLOWERS = 0, 1, 2
TREES = (4, 16, 28, 16, 4, 28)
PATH_9 = 12  # top-left of the 3x3 dirt-path block: 12 13 14 / 24 25 26 / 36 37 38
ROOF_TOP, ROOF = 52, 64  # left, middle, right
WALL_L, WALL, WALL_R, WINDOW, DOOR = 72, 73, 75, 84, 85
FENCE, SIGN, STONE = 45, 83, 126
# Tiny Dungeon
FLOOR = (48, 48, 48, 49, 48, 50, 48, 51, 48, 48)
WALL_TOP, WALL_FACE, DOORWAY, LADDER, PIT = 0, 40, 45, 18, 43
CHEST, CHEST_OPEN = 90, 91

DUNGEON_THEMES = ("cave", "keep", "barrows", "towers", "strata", "kernel")
# Tiny Dungeon has one sandy floor, so each dungeon tints it to keep its own feel
FLOOR_TINT = {"keep": (150, 160, 190), "barrows": (135, 100, 78), "towers": (140, 176, 196),
              "strata": (176, 128, 96), "kernel": (190, 110, 120)}
WALL_TINT = {"towers": (170, 196, 220), "strata": (190, 140, 110), "kernel": (200, 120, 140)}
NO_OUTDOOR = ("desert", "bazaar", "colonnade", "caravan", "hourglass")  # the Wastes keep their sand and palms
NO_STREETS = ("spire", "spire_hall", "archive", "mirror", "guild", "council", "bulwark")  # the Spire keeps its cobbles and townhouses

_sheets: dict[str, pygame.Surface | None] = {}
PATHLIKE = set("=CdD<> ")  # off-map counts as path, so roads run off the edge cleanly


def sheet(name: str) -> pygame.Surface | None:
    if name not in _sheets:
        path = ART / f"{name}.png"
        try:
            img = pygame.image.load(str(path))
            _sheets[name] = img.convert_alpha() if pygame.display.get_surface() else img
        except (FileNotFoundError, pygame.error):
            _sheets[name] = None
    return _sheets[name]


def available() -> bool:
    return sheet(TOWN) is not None and sheet(DUNGEON) is not None


def cell(name: str, index: int) -> pygame.Surface:
    s = sheet(name)
    return s.subsurface(((index % 12) * 16, (index // 12) * 16, 16, 16))


def _noise(x: int, y: int) -> int:
    return ((x * 73856093) ^ (y * 19349663)) % 10


def _path(n: str, e: str, s: str, w: str) -> int:
    top, bot, left, right = n not in PATHLIKE, s not in PATHLIKE, w not in PATHLIKE, e not in PATHLIKE
    if top and bot:
        top = bot = False
    if left and right:
        left = right = False
    row = 0 if top else 2 if bot else 1
    col = 0 if left else 2 if right else 1
    return PATH_9 + row * 12 + col


def layers(ch: str, theme: str, x: int, y: int, around: str) -> tuple | None:
    """The (sheet, index) tiles to stack for one cell, bottom first; None to use the code-drawn tile."""
    if not available():
        return None
    n, e, s, w = (around + "    ")[:4]
    grass = ((TOWN, GRASS_TUFT if _noise(x, y) < 2 else GRASS),)
    if theme in DUNGEON_THEMES:
        wt = WALL_TINT.get(theme)
        if ch == "#":
            return ((DUNGEON, WALL_FACE if s not in "#C " else WALL_TOP) + ((wt,) if wt else ()),)
        if ch == "C":
            return ((DUNGEON, WALL_FACE) + ((wt,) if wt else ()), (DUNGEON, DOORWAY))
        if ch in ".<>":
            tint = FLOOR_TINT.get(theme)
            base = ((DUNGEON, FLOOR[_noise(x, y)], tint),)
            if ch == "<":
                return base + ((DUNGEON, LADDER),)
            if ch == ">":
                return ((DUNGEON, PIT, tint),)
            return base
        return None
    if theme in NO_OUTDOOR:
        return None
    if ch == ",":
        return grass
    if ch == "f":
        return ((TOWN, FLOWERS),)
    if ch == "T":
        return grass + ((TOWN, TREES[(x * 7 + y * 3) % len(TREES)]),)
    if ch == "F":
        return grass + ((TOWN, FENCE),)
    if theme in NO_STREETS:
        return None
    if ch == "=":
        return ((TOWN, _path(n, e, s, w)),)
    if ch == "R":
        left, right = w != "R", e != "R"
        return ((TOWN, (ROOF_TOP if n != "R" else ROOF) + (0 if left else 2 if right else 1)),)
    if ch in "Hd":
        if ch == "d":
            return ((TOWN, DOOR),)
        left, right = w not in "Hd", e not in "Hd"
        return ((TOWN, WALL_L if left else WALL_R if right else WINDOW if (x + y) % 2 else WALL),)
    if theme == "town" and ch == "#":
        return ((TOWN, STONE),)
    if theme == "town" and ch == "C":
        return ((TOWN, STONE), (DUNGEON, DOORWAY))
    return None


def obj(kind: str, state: str) -> tuple | None:
    if not available():
        return None
    if kind == "chest":
        return ((DUNGEON, CHEST_OPEN if state == "open" else CHEST),)
    if kind == "sign":
        return ((TOWN, SIGN),)
    return None


def compose(stack: tuple, size: int) -> pygame.Surface:
    lo = pygame.Surface((16, 16), pygame.SRCALPHA)
    for name, index, *tint in stack:
        img = cell(name, index)
        if tint and tint[0]:
            img = img.copy()
            img.fill(tint[0], special_flags=pygame.BLEND_RGB_MULT)
            img.fill((40, 40, 40), special_flags=pygame.BLEND_RGB_ADD)
        lo.blit(img, (0, 0))
    return pygame.transform.scale(lo, (size, size))
