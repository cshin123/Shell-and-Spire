"""Pixel art drawn in code, in a 16-bit console style.

Tiles are drawn at 16x16 and enemies/objects at half size, then outlined and
scaled 2x with hard edges, so everything shares the same chunky pixel grid
(an effective 320x180 screen). Everything is drawn once and cached.
"""
from __future__ import annotations

import math
import random

import pygame

from ..config import TILE
from . import kenney

_cache: dict = {}

SOLID = set("T~FRHd# ")
LO = TILE // 2  # low-res tile size (16)
OUTLINE = (24, 18, 30)


def _rng(*key) -> random.Random:
    return random.Random(sum(hash(k) if not isinstance(k, str) else sum(map(ord, k)) * 31 for k in key) & 0xFFFFFFFF)


def outlined(img: pygame.Surface, color=OUTLINE) -> pygame.Surface:
    """Add a 1px dark outline around the opaque pixels (low-res)."""
    m = pygame.mask.from_surface(img)
    edge = m.to_surface(setcolor=color + (255,), unsetcolor=(0, 0, 0, 0))
    out = pygame.Surface((img.get_width() + 2, img.get_height() + 2), pygame.SRCALPHA)
    for dx, dy in ((0, 1), (2, 1), (1, 0), (1, 2)):
        out.blit(edge, (dx, dy))
    out.blit(img, (1, 1))
    return out


def pixelize(img: pygame.Surface, outline: bool = True) -> pygame.Surface:
    """Draw-big -> shrink to the pixel grid -> outline -> scale back up 2x."""
    w, h = img.get_size()
    small = pygame.transform.scale(img, (w // 2, h // 2))
    if outline:
        small = outlined(small)
    return pygame.transform.scale(small, (small.get_width() * 2, small.get_height() * 2))


def _px(s, x, y, c):
    if 0 <= x < LO and 0 <= y < LO:
        s.set_at((x, y), c)


# ------------------------------------------------------------------ tiles
GRASS = (92, 172, 76)
GRASS_D = (70, 146, 60)
GRASS_L = (132, 206, 98)


def _grass(s, r):
    s.fill(GRASS)
    for _ in range(10):
        x, y = r.randrange(LO), r.randrange(LO)
        _px(s, x, y, GRASS_D)
    for _ in range(3):  # little tufts
        x, y = r.randrange(1, LO - 2), r.randrange(2, LO - 1)
        _px(s, x, y, GRASS_L)
        _px(s, x + 2, y, GRASS_L)
        _px(s, x + 1, y + 1, GRASS_D)


def _mountain(s, r, snow: bool):
    s.fill((168, 136, 80))
    for i, (cx, top) in enumerate(((4, 2), (12, 4))):
        light = (222, 192, 120)
        dark = (128, 92, 52)
        for y in range(top, LO):
            half = (y - top) * 0.75 + 0.5
            for x in range(int(cx - half), int(cx + half) + 1):
                _px(s, x, y, light if x <= cx else dark)
            _px(s, int(cx - half), y, OUTLINE)
            _px(s, int(cx + half) + 1, y, OUTLINE)
        if snow:
            for y in range(top, top + 3):
                for x in range(cx - (y - top), cx + (y - top) + 1):
                    _px(s, x, y, (246, 246, 255))
        _px(s, cx, top - 1, OUTLINE)


def _bricks(s, r):
    s.fill((62, 52, 74))
    for row in range(4):
        y = row * 4
        off = 0 if row % 2 == 0 else 4
        pygame.draw.line(s, (34, 28, 44), (0, y), (LO, y))
        for x in range(off, LO + 8, 8):
            pygame.draw.line(s, (34, 28, 44), (x, y), (x, y + 3))
            pygame.draw.line(s, (90, 78, 104), (x + 1, y + 1), (x + 6, y + 1))
    for _ in range(4):
        _px(s, r.randrange(LO), r.randrange(LO), (52, 44, 62))


def _slabs(s, r):
    base = (168, 152, 112)  # warm sandstone, so floors stand out from the dark walls
    s.fill(base)
    for row in range(2):
        y = row * 8
        off = 0 if row == 0 else r.choice([3, 5])
        pygame.draw.line(s, (126, 112, 80), (0, y), (LO, y))
        for x in (off, off + 8):
            pygame.draw.line(s, (126, 112, 80), (x % LO, y), (x % LO, y + 7))
        pygame.draw.line(s, (190, 176, 134), (0, y + 1), (LO, y + 1))
    for _ in range(5):
        _px(s, r.randrange(LO), r.randrange(LO), (150, 136, 100))


def _marble(s, r):
    """Pale tower stone, in big blocks: the Spire's walls."""
    s.fill((206, 208, 222))
    for row in range(2):
        y = row * 8
        off = 0 if row == 0 else 8
        pygame.draw.line(s, (150, 154, 180), (0, y), (LO, y))
        pygame.draw.line(s, (150, 154, 180), (off % LO, y), (off % LO, y + 7))
        pygame.draw.line(s, (236, 238, 248), (0, y + 1), (LO, y + 1))
    for _ in range(3):
        x, y = r.randrange(LO), r.randrange(LO)
        _px(s, x, y, (176, 180, 204))
    if r.random() < 0.35:  # a lit window slit
        x = r.choice([3, 11])
        s.fill((40, 44, 70), (x, 3, 2, 4))
        s.fill((250, 214, 120), (x, 4, 2, 2))


def _cobbles(s, r, base=(150, 146, 160)):
    s.fill(base)
    dark = tuple(max(0, v - 34) for v in base)
    light = tuple(min(255, v + 26) for v in base)
    for y in range(0, LO, 4):
        off = (y // 4) % 2 * 2
        for x in range(-off, LO, 4):
            s.fill(dark, (x, y + 3, 4, 1))
            s.fill(dark, (x + 3, y, 1, 4))
            _px(s, x + 1, y + 1, light)


def _hall_floor(s, r):
    """Polished checkered tiles with a blue inlay: the Gatehouse."""
    for y in range(0, LO, 8):
        for x in range(0, LO, 8):
            dark = ((x + y) // 8) % 2
            s.fill((96, 108, 150) if dark else (178, 184, 210), (x, y, 8, 8))
    s.fill((230, 232, 246), (0, 0, LO, 1))
    _px(s, 7, 7, (120, 210, 255))
    _px(s, 8, 8, (120, 210, 255))


def _hall_wall(s, r):
    s.fill((58, 66, 104))
    for row in range(4):
        y = row * 4
        off = 0 if row % 2 == 0 else 4
        pygame.draw.line(s, (36, 40, 70), (0, y), (LO, y))
        for x in range(off, LO + 8, 8):
            pygame.draw.line(s, (36, 40, 70), (x, y), (x, y + 3))
            pygame.draw.line(s, (88, 98, 140), (x + 1, y + 1), (x + 6, y + 1))
    if r.random() < 0.3:  # a glowing lattice rune
        _px(s, 7, 6, (120, 210, 255))
        _px(s, 8, 7, (120, 210, 255))
        _px(s, 7, 8, (120, 210, 255))


def _bookshelf(s, r):
    """The Archive: dark wood shelves packed with ledger spines."""
    s.fill((70, 44, 30))
    for y in (0, 7, 15):
        s.fill((46, 28, 20), (0, y, LO, 1))
    for shelf_y in (1, 8):
        x = 1
        while x < LO - 1:
            w = r.choice([1, 2, 2])
            col = r.choice([(150, 60, 50), (60, 90, 140), (170, 140, 70), (70, 120, 80), (200, 190, 160)])
            h = r.choice([5, 6, 6])
            s.fill(col, (x, shelf_y + 6 - h, w, h))
            x += w + (1 if r.random() < 0.3 else 0)
    s.fill((96, 64, 42), (0, 0, 1, LO))
    s.fill((96, 64, 42), (LO - 1, 0, 1, LO))


def _planks(s, r):
    s.fill((138, 100, 66))
    for y in range(0, LO, 4):
        s.fill((112, 78, 50), (0, y + 3, LO, 1))
        off = r.randrange(0, 12)
        s.fill((112, 78, 50), (off, y, 1, 3))
    for _ in range(4):
        _px(s, r.randrange(LO), r.randrange(LO), (156, 118, 80))


def _crystal(s, r):
    """The Mirror Halls: pale glassy walls with diagonal glints."""
    s.fill((150, 176, 210))
    for i in range(0, LO, 8):
        pygame.draw.line(s, (196, 220, 246), (i, 0), (i + 8, 8))
        pygame.draw.line(s, (120, 146, 190), (i + 4, 8), (i + 12, 16))
    s.fill((110, 130, 176), (0, LO - 1, LO, 1))
    if r.random() < 0.35:
        _px(s, r.randrange(2, LO - 2), r.randrange(2, LO - 2), (255, 255, 255))


def _gloss_floor(s, r):
    s.fill((44, 40, 82))
    for y in range(0, LO, 8):
        for x in range(0, LO, 8):
            if (x + y) // 8 % 2:
                s.fill((52, 48, 96), (x, y, 8, 8))
    pygame.draw.line(s, (90, 90, 150), (2, 3), (6, 3))
    if r.random() < 0.4:
        _px(s, r.randrange(LO), r.randrange(LO), (150, 170, 230))


SPIRE_THEMES = ("spire", "spire_hall", "archive", "mirror")


DESERT_THEMES = ("desert", "bazaar", "colonnade", "caravan", "hourglass")
ROOT_THEMES = ("channels", "barrows", "scriptorium", "keep")


def _root_wall(s, r, theme: str):
    """Walls of the deeper Rootlands."""
    if theme == "channels":  # wet blue-grey stone with moss and drips
        _bricks(s, r)
        arr = pygame.PixelArray(s)
        arr.replace((62, 52, 74), (52, 70, 82))
        arr.replace((34, 28, 44), (28, 40, 50))
        arr.replace((90, 78, 104), (80, 104, 116))
        del arr
        for _ in range(2):
            x = r.randrange(LO)
            s.fill((70, 120, 70), (x, 0, 2, r.randint(2, 6)))
        if r.random() < 0.5:
            _px(s, r.randrange(LO), r.randrange(4, LO), (140, 200, 230))
    elif theme == "barrows":  # packed earth with roots and old bones
        s.fill((86, 64, 46))
        for _ in range(10):
            _px(s, r.randrange(LO), r.randrange(LO), (66, 48, 34))
        for _ in range(4):
            _px(s, r.randrange(LO), r.randrange(LO), (110, 84, 60))
        if r.random() < 0.5:
            y = r.randrange(3, 13)
            s.fill((220, 214, 196), (r.randrange(2, 10), y, 5, 2))
            _px(s, 1, 1, (60, 44, 30))
        x = r.randrange(LO)
        pygame.draw.line(s, (54, 38, 26), (x, 0), (x + r.randint(-3, 3), r.randint(4, 10)))
    elif theme == "scriptorium":  # pale shelves of scrolls, lit by candles
        s.fill((120, 92, 64))
        for y in (0, 7, 15):
            s.fill((84, 60, 40), (0, y, LO, 1))
        for shelf_y in (2, 9):
            for x in range(1, LO - 1, 3):
                col = r.choice([(236, 224, 190), (226, 210, 170), (246, 238, 212)])
                pygame.draw.circle(s, col, (x + 1, shelf_y + 3), 1)
                s.fill(col, (x, shelf_y + 2, 2, 3))
        if r.random() < 0.25:
            s.fill((240, 236, 220), (7, 3, 2, 4))
            _px(s, 7, 2, (255, 200, 80))
    else:  # keep: dark iron-banded blocks
        s.fill((58, 60, 70))
        for y in (0, 8):
            s.fill((36, 38, 46), (0, y, LO, 1))
            off = 0 if y == 0 else 5
            for x in range(off, LO, 10):
                s.fill((36, 38, 46), (x, y, 1, 8))
        s.fill((96, 84, 70), (0, 12, LO, 2))
        for x in (3, 12):
            _px(s, x, 12, (170, 150, 110))
        for _ in range(3):
            _px(s, r.randrange(LO), r.randrange(LO), (76, 78, 90))


def _root_floor(s, r, theme: str):
    if theme == "channels":  # slick slate with puddles
        s.fill((96, 110, 120))
        s.fill((80, 92, 102), (0, 7, LO, 1))
        s.fill((80, 92, 102), (r.choice([4, 9]), 0, 1, 7))
        if r.random() < 0.4:
            pygame.draw.ellipse(s, (70, 110, 140), (r.randrange(1, 8), r.randrange(8, 12), 7, 3))
            _px(s, 4, 9, (170, 210, 240))
        for _ in range(3):
            _px(s, r.randrange(LO), r.randrange(LO), (110, 124, 134))
    elif theme == "barrows":  # trodden ochre dirt
        s.fill((150, 118, 76))
        for _ in range(8):
            _px(s, r.randrange(LO), r.randrange(LO), r.choice([(130, 100, 64), (166, 134, 90)]))
        if r.random() < 0.15:
            s.fill((226, 220, 200), (r.randrange(2, 12), r.randrange(2, 12), 3, 1))
    elif theme == "scriptorium":  # cream tiles with a red border line
        s.fill((222, 206, 168))
        s.fill((196, 178, 138), (0, 0, LO, 1))
        s.fill((196, 178, 138), (0, 0, 1, LO))
        s.fill((196, 178, 138), (8, 0, 1, LO))
        s.fill((196, 178, 138), (0, 8, LO, 1))
        if r.random() < 0.1:
            _px(s, r.randrange(2, 14), r.randrange(2, 14), (60, 50, 70))
    else:  # keep: grey flagstones with a faint rune glow
        s.fill((132, 134, 144))
        s.fill((104, 106, 118), (0, 0, LO, 1))
        s.fill((104, 106, 118), (0, 0, 1, LO))
        s.fill((104, 106, 118), (8, 8, LO, 1))
        s.fill((104, 106, 118), (8, 0, 1, LO))
        if r.random() < 0.15:
            _px(s, 4, 4, (120, 220, 200))
            _px(s, 5, 4, (90, 180, 170))


FORGE_THEMES = ("docks", "works", "yards", "foundry", "slip", "charts", "hive", "lighthouse", "reef")


def _forge_wall(s, r, theme: str):
    """Walls of the Forge Isles."""
    if theme == "docks":  # dark tarred pilings, a rope, a barnacle or two
        s.fill((64, 50, 40))
        for x in range(0, LO, 4):
            s.fill((84, 66, 50), (x, 0, 3, LO))
            s.fill((40, 30, 24), (x + 3, 0, 1, LO))
        s.fill((150, 130, 90), (0, r.choice([4, 9]), LO, 1))
        for _ in range(2):
            _px(s, r.randrange(LO), r.randrange(10, LO), (200, 200, 190))
    elif theme == "works":  # sooty brick with a brass pressure gauge now and then
        _bricks(s, r)
        arr = pygame.PixelArray(s)
        arr.replace((62, 52, 74), (96, 60, 48))
        arr.replace((34, 28, 44), (52, 32, 28))
        arr.replace((90, 78, 104), (130, 84, 64))
        del arr
        if r.random() < 0.25:
            pygame.draw.circle(s, (200, 160, 70), (8, 8), 4)
            pygame.draw.circle(s, (240, 236, 220), (8, 8), 3)
            pygame.draw.line(s, (180, 40, 40), (8, 8), (10, 6))
    elif theme == "yards":  # a stacked shipping crate: ribbed panels in one of four paints
        col = r.choice([(176, 70, 52), (52, 110, 160), (60, 140, 90), (210, 160, 60)])
        s.fill(col)
        dark = tuple(int(v * 0.7) for v in col)
        for x in range(1, LO, 3):
            s.fill(dark, (x, 1, 1, LO - 2))
        s.fill(OUTLINE, (0, 0, LO, 1))
        s.fill(OUTLINE, (0, LO - 1, LO, 1))
        s.fill(dark, (0, 7, LO, 1))
        if r.random() < 0.3:
            s.fill((240, 240, 230), (5, 3, 6, 3))
    elif theme == "slip":  # a half-built hull: curved oak ribs against the dark
        s.fill((44, 34, 30))
        for x in (2, 8, 13):
            s.fill((150, 104, 62), (x, 0, 2, LO))
            _px(s, x + 1, r.randrange(LO), (184, 136, 86))
        s.fill((110, 76, 46), (0, 11, LO, 2))
    elif theme == "charts":  # shelves of rolled charts
        s.fill((96, 64, 40))
        for y in (0, 8):
            s.fill((70, 46, 28), (0, y + 7, LO, 1))
            for x in range(1, LO - 1, 3):
                col = r.choice([(232, 218, 180), (214, 196, 150), (196, 176, 130)])
                s.fill(col, (x, y + 2, 2, 5))
                _px(s, x, y + 4, (150, 60, 50))
    elif theme == "hive":  # wax honeycomb: hexagonal cells
        s.fill((150, 104, 30))
        for cy in (3, 11):
            for cx in ((3, 11) if cy == 3 else (-1, 7, 15)):
                pts = [(cx - 3, cy), (cx - 1, cy - 3), (cx + 2, cy - 3), (cx + 4, cy), (cx + 2, cy + 3), (cx - 1, cy + 3)]
                pygame.draw.polygon(s, (226, 170, 50), pts)
                pygame.draw.polygon(s, (110, 72, 20), pts, 1)
    elif theme == "lighthouse":  # whitewashed stone with a red band
        s.fill((214, 212, 204))
        s.fill((186, 184, 176), (0, 0, LO, 1))
        s.fill((186, 184, 176), (r.choice([0, 8]), 0, 1, LO))
        s.fill((176, 50, 44), (0, 6, LO, 4))
        s.fill((140, 34, 30), (0, 9, LO, 1))
    elif theme == "reef":  # a sea-wall of coral-grown blocks
        s.fill((84, 96, 104))
        s.fill((64, 74, 82), (0, 7, LO, 1))
        s.fill((64, 74, 82), (r.choice([4, 10]), 0, 1, 7))
        for _ in range(3):
            _px(s, r.randrange(LO), r.randrange(8, LO), r.choice([(230, 110, 120), (250, 170, 120), (150, 220, 200)]))
    else:  # foundry: riveted iron plates with a glowing seam
        s.fill((70, 72, 82))
        s.fill((50, 52, 60), (0, 0, LO, 1))
        s.fill((50, 52, 60), (0, 0, 1, LO))
        for x, y in ((2, 2), (13, 2), (2, 13), (13, 13)):
            _px(s, x, y, (130, 134, 146))
        if r.random() < 0.35:
            y = r.randrange(5, 11)
            s.fill((240, 120, 40), (0, y, LO, 1))
            s.fill((255, 200, 90), (r.randrange(LO - 4), y, 3, 1))


def _forge_floor(s, r, theme: str):
    if theme == "docks":  # weathered planks
        s.fill((150, 112, 70))
        for y in range(0, LO, 4):
            s.fill((112, 82, 50), (0, y + 3, LO, 1))
            _px(s, r.randrange(LO), y + 1, (170, 132, 88))
        if r.random() < 0.15:
            _px(s, r.randrange(2, 14), r.randrange(2, 14), (60, 50, 40))
    elif theme == "works":  # stone tiles with chalked tallies
        s.fill((168, 160, 150))
        s.fill((140, 132, 124), (0, 0, LO, 1))
        s.fill((140, 132, 124), (0, 0, 1, LO))
        if r.random() < 0.2:
            x = r.randrange(2, 9)
            for k in range(4):
                s.fill((236, 236, 230), (x + k * 2, 6, 1, 4))
    elif theme == "yards":  # concrete with painted yellow lane lines
        s.fill((150, 150, 146))
        for _ in range(5):
            _px(s, r.randrange(LO), r.randrange(LO), (134, 134, 130))
        if r.random() < 0.25:
            s.fill((230, 190, 60), (0, 7, LO, 2))
    elif theme == "slip":  # the greased slipway: long planks running down to the water
        s.fill((126, 94, 60))
        for x in range(0, LO, 5):
            s.fill((96, 70, 44), (x + 4, 0, 1, LO))
        if r.random() < 0.15:
            s.fill((60, 50, 40), (r.randrange(1, 12), r.randrange(2, 14), 3, 1))
    elif theme == "charts":  # a chart-room floor of parchment-coloured tiles with grid lines
        s.fill((222, 206, 166))
        s.fill((196, 178, 136), (0, 0, LO, 1))
        s.fill((196, 178, 136), (0, 0, 1, LO))
        if r.random() < 0.2:
            pygame.draw.line(s, (120, 110, 160), (r.randrange(2, 8), 12), (r.randrange(8, 14), 4))
    elif theme == "hive":  # waxed floor with a drip of honey
        s.fill((196, 150, 70))
        s.fill((176, 130, 54), (0, 0, LO, 1))
        s.fill((176, 130, 54), (0, 0, 1, LO))
        if r.random() < 0.18:
            pygame.draw.circle(s, (236, 180, 50), (r.randrange(4, 12), r.randrange(4, 12)), 2)
    elif theme == "lighthouse":  # worn grey stone, a beam of light now and then
        s.fill((124, 128, 136))
        s.fill((104, 108, 116), (0, 0, LO, 1))
        s.fill((104, 108, 116), (0, 0, 1, LO))
        if r.random() < 0.12:
            s.fill((240, 230, 160), (r.randrange(0, 10), 7, 6, 2))
    elif theme == "reef":  # wet sand with shells and tide pools
        s.fill((206, 190, 150))
        for _ in range(3):
            _px(s, r.randrange(LO), r.randrange(LO), (186, 170, 130))
        if r.random() < 0.15:
            pygame.draw.ellipse(s, (90, 150, 180), (r.randrange(1, 8), r.randrange(3, 10), 7, 4))
        elif r.random() < 0.1:
            _px(s, r.randrange(2, 14), r.randrange(2, 14), (240, 220, 230))
    else:  # foundry: a steel grating over a dim orange glow
        s.fill((96, 60, 40))
        for x in range(0, LO, 4):
            s.fill((60, 60, 68), (x, 0, 1, LO))
        for y in range(0, LO, 4):
            s.fill((60, 60, 68), (0, y, LO, 1))
        if r.random() < 0.2:
            _px(s, r.randrange(1, 15), r.randrange(1, 15), (250, 170, 70))


def _sand(s, r):
    s.fill((226, 196, 132))
    for _ in range(3):  # wind ripples
        y = r.randrange(2, LO - 2)
        x = r.randrange(0, 8)
        s.fill((206, 174, 112), (x, y, 6, 1))
        s.fill((240, 214, 156), (x + 1, y - 1, 4, 1))
    for _ in range(5):
        _px(s, r.randrange(LO), r.randrange(LO), (196, 164, 104))


def _sandstone(s, r, glyphs: bool = False):
    s.fill((206, 160, 100))
    for y in range(0, LO, 5):
        s.fill((156, 108, 62), (0, y + 4, LO, 1))
        off = 0 if (y // 5) % 2 == 0 else 5
        for x in range(off, LO, 10):
            s.fill((156, 108, 62), (x, y, 1, 4))
            s.fill((220, 176, 116), (x + 1, y, 7, 1))
    s.fill((120, 80, 46), (0, LO - 2, LO, 2))  # a shadowed foot, so walls read as walls
    if glyphs and r.random() < 0.5:
        gx, gy = r.randrange(2, 11), r.randrange(1, 10)
        col = (90, 200, 220)
        for dx, dy in r.sample([(0, 0), (1, 0), (2, 0), (0, 1), (2, 1), (1, 2), (0, 3), (2, 3)], 5):
            _px(s, gx + dx, gy + dy, col)


def _mosaic(s, r):
    """The Bazaar's floor: worn terracotta tiles with a teal-and-gold diamond inlay."""
    s.fill((128, 66, 48))
    s.fill((104, 52, 38), (0, 0, LO, 1))
    s.fill((104, 52, 38), (0, 0, 1, LO))
    s.fill((104, 52, 38), (8, 0, 1, LO))
    s.fill((104, 52, 38), (0, 8, LO, 1))
    pygame.draw.polygon(s, (60, 150, 150), [(8, 3), (13, 8), (8, 13), (3, 8)])
    pygame.draw.polygon(s, (224, 184, 90), [(8, 5), (11, 8), (8, 11), (5, 8)])
    if r.random() < 0.4:
        _px(s, r.randrange(LO), r.randrange(LO), (150, 84, 60))


def _column(s, r):
    s.fill((216, 196, 150))
    s.fill((236, 220, 180), (3, 0, 4, LO))
    s.fill((176, 152, 108), (11, 0, 3, LO))
    for x in (5, 9):
        s.fill((196, 174, 128), (x, 0, 1, LO))
    s.fill((150, 126, 86), (0, 0, LO, 2))
    s.fill((150, 126, 86), (0, LO - 2, LO, 2))


def _crates(s, r):
    """The Caravan Road's walls: crates and bales stacked on top of each other, the top one lashed."""
    s.fill((120, 82, 50))
    for y0, h in ((0, 7), (7, 9)):
        x = -r.randrange(0, 6)
        while x < LO:
            w = r.randint(6, 9)
            col = r.choice([(176, 120, 70), (160, 108, 62), (190, 150, 96), (150, 70, 56)])
            s.fill(col, (x, y0, w - 1, h - 1))
            s.fill(tuple(max(0, v - 40) for v in col), (x, y0 + h - 2, w - 1, 1))
            if col != (150, 70, 56):  # planks on a crate; bales of red cloth stay plain
                s.fill(tuple(max(0, v - 30) for v in col), (x + w // 2 - 1, y0, 1, h - 1))
            x += w
    s.fill((80, 54, 32), (0, LO - 2, LO, 2))
    if r.random() < 0.4:  # a rope across the top crate
        pygame.draw.line(s, (220, 200, 150), (0, 2), (LO, 4))


def _road(s, r):
    """Packed sand with two wagon ruts running along it."""
    s.fill((214, 180, 120))
    for y in (4, 11):
        s.fill((190, 154, 98), (0, y, LO, 2))
        s.fill((232, 204, 150), (0, y - 1, LO, 1))
    for _ in range(4):
        _px(s, r.randrange(LO), r.randrange(LO), (180, 146, 92))
    if r.random() < 0.15:  # a hoof-print
        s.fill((176, 140, 88), (r.randrange(2, 12), r.randrange(6, 10), 2, 1))


def _hourglass_wall(s, r):
    """Buried sandstone with an hourglass carved in, half full of real sand."""
    _sandstone(s, r)
    if r.random() < 0.45:
        pygame.draw.polygon(s, (120, 80, 46), [(4, 2), (12, 2), (8, 7), (12, 12), (4, 12), (8, 7)], 1)
        pygame.draw.polygon(s, (240, 214, 140), [(6, 10), (10, 10), (8, 8)])
        s.fill((240, 214, 140), (8, 7, 1, 2))


def _hourglass_floor(s, r):
    """Dark flagstones with streams of sand crossing them."""
    s.fill((96, 76, 62))
    for y in range(0, LO, 8):
        s.fill((74, 58, 46), (0, y, LO, 1))
        s.fill((74, 58, 46), (0 if (y // 8) % 2 else 8, y, 1, 8))
    if r.random() < 0.5:
        x = r.randrange(2, 12)
        for i in range(LO):
            _px(s, x + (i // 5) % 2, i, (232, 204, 140))


def _desert_tile(ch: str, theme: str, variant: int, frame: int, r) -> pygame.Surface | None:
    """Tiles of the Cipher Wastes, or None to use the ordinary tile."""
    s = pygame.Surface((LO, LO), pygame.SRCALPHA)
    if ch in ",":
        _sand(s, r)
    elif ch == "f":  # a little cactus
        _sand(s, r)
        s.fill((60, 140, 70), (7, 4, 3, 10))
        s.fill((60, 140, 70), (4, 7, 2, 4))
        s.fill((60, 140, 70), (11, 6, 2, 4))
        s.fill((96, 180, 96), (8, 5, 1, 8))
        _px(s, 8, 3, (240, 120, 150))
    elif ch == "T":  # a date palm
        _sand(s, r)
        trunk = pygame.Surface((LO, LO), pygame.SRCALPHA)
        for i in range(8):
            trunk.fill((140, 96, 52) if i % 2 else (116, 78, 42), (7 + (i > 5), 6 + i, 3, 1))
        for dx, dy, l in [(-6, 2, 6), (6, 1, 6), (-4, -2, 5), (4, -3, 5), (0, -4, 3)]:
            pygame.draw.line(trunk, (54, 140, 70), (8, 6), (8 + dx, 6 + dy), 2)
            _px(trunk, 8 + dx, 6 + dy + 1, (36, 104, 52))
        trunk.fill((150, 70, 40), (7, 7, 3, 2))
        s.blit(outlined(trunk), (0, 0))
    elif ch == "=":
        s.fill((214, 190, 140))
        for y in range(0, LO, 4):
            off = 0 if (y // 4) % 2 == 0 else 3
            for x in range(off, LO, 6):
                s.fill((190, 164, 116), (x, y + 3, 6, 1))
                s.fill((190, 164, 116), (x, y, 1, 3))
    elif ch == "#":
        if theme == "colonnade":
            _column(s, r)
        elif theme == "caravan":
            _crates(s, r)
        elif theme == "hourglass":
            _hourglass_wall(s, r)
        else:
            _sandstone(s, r, glyphs=theme == "bazaar")
    elif ch == "C":
        _sandstone(s, r)
        pygame.draw.ellipse(s, OUTLINE, (3, 5, 10, 14))
        pygame.draw.ellipse(s, (30, 20, 14), (4, 6, 8, 12))
    elif ch in ".<>":
        if theme == "colonnade":
            s.fill((228, 212, 170))
            for y in range(0, LO, 8):
                s.fill((206, 188, 144), (0, y, LO, 1))
                s.fill((206, 188, 144), (0 if (y // 8) % 2 else 8, y, 1, 8))
        elif theme == "bazaar":
            _mosaic(s, r)
        elif theme == "caravan":
            _road(s, r)
        elif theme == "hourglass":
            _hourglass_floor(s, r)
        else:
            _sand(s, r)
        if ch in "<>":
            for i in range(4):
                shade = 90 + i * 26 if ch == "<" else 170 - i * 26
                s.fill((shade + 20, shade, shade - 30), (2, 2 + i * 3, 12, 3))
                s.fill(OUTLINE, (2, 4 + i * 3, 12, 1))
    elif ch == "R" and theme == "desert":  # flat adobe roofs with a little dome
        s.fill((214, 160, 110))
        s.fill((190, 136, 92), (0, LO - 2, LO, 2))
        if variant % 3 == 0:
            pygame.draw.circle(s, (236, 236, 240), (8, 9), 5)
            pygame.draw.circle(s, (190, 196, 214), (9, 10), 3)
            s.fill((214, 160, 110), (0, 12, LO, 4))
    else:
        return None
    return s


# Places that borrow another theme's tiles and recolour them: (base theme, wall tint, floor tint).
THEME_ALIAS = {
    "guild": ("archive", (255, 214, 150), (250, 220, 170)),      # the Messenger Guild: warm lamplit shelves of letters
    "council": ("mirror", (200, 170, 255), (215, 195, 255)),     # the Council of Nodes: violet crystal
    "bulwark": ("spire_hall", (170, 196, 190), (176, 190, 186)),  # the Bulwark: cold grey-green rampart stone
    # the last Rootlands halls normally use Kenney tiles; these are the fallbacks without the sheets
    "towers": ("keep", (180, 205, 230), (170, 200, 220)),
    "strata": ("barrows", (210, 160, 120), (200, 150, 110)),
    "kernel": ("keep", (220, 130, 150), (210, 120, 130)),
}
SPIRE_THEMES = SPIRE_THEMES + tuple(THEME_ALIAS)


def _tile_lo(ch: str, theme: str, variant: int, frame: int) -> pygame.Surface:
    if theme in THEME_ALIAS:
        base, wall, floor = THEME_ALIAS[theme]
        s = _tile_lo(ch, base, variant, frame).copy()
        tint = wall if ch in "#C" else floor if ch in ".<>" else None
        if tint:
            s.fill((*tint, 255), special_flags=pygame.BLEND_RGBA_MULT)
        return s
    r = _rng(ch, theme, variant)
    if theme in DESERT_THEMES:
        d = _desert_tile(ch, theme, variant, frame, r)
        if d is not None:
            return d
    s = pygame.Surface((LO, LO), pygame.SRCALPHA)
    if ch in ",fTF" or (ch == "C" and False):
        _grass(s, r)
    if ch == "f":
        for _ in range(3):
            x, y = r.randrange(2, LO - 2), r.randrange(2, LO - 2)
            col = r.choice([(240, 96, 120), (250, 224, 96), (250, 250, 255), (176, 130, 240)])
            for dx, dy in ((0, -1), (-1, 0), (1, 0), (0, 1)):
                _px(s, x + dx, y + dy, col)
            _px(s, x, y, (250, 220, 120))
    elif ch == "T":
        canopy = pygame.Surface((LO, LO), pygame.SRCALPHA)
        pygame.draw.circle(canopy, (34, 112, 52), (8, 7), 7)
        pygame.draw.circle(canopy, (56, 146, 66), (7, 6), 5)
        pygame.draw.circle(canopy, (96, 186, 90), (6, 4), 2)
        canopy.fill((110, 74, 40), (7, 12, 3, 4))
        canopy.fill((80, 52, 30), (9, 12, 1, 4))
        s.blit(outlined(canopy), (-1, -1))
    elif ch == "F":
        for y in (6, 11):
            s.fill((150, 104, 58), (0, y, LO, 2))
            s.fill(OUTLINE, (0, y + 2, LO, 1))
        for x in (2, 12):
            s.fill((128, 86, 46), (x, 3, 3, 12))
            s.fill(OUTLINE, (x + 3, 3, 1, 12))
    elif ch == "=" and theme in SPIRE_THEMES:
        _cobbles(s, r, (196, 176, 136))
    elif ch == "=":
        s.fill((208, 182, 122))
        for _ in range(8):
            _px(s, r.randrange(LO), r.randrange(LO), (186, 158, 104))
        for _ in range(2):
            x, y = r.randrange(1, LO - 2), r.randrange(1, LO - 2)
            s.fill((160, 150, 140), (x, y, 2, 1))
            _px(s, x, y + 1, (120, 110, 100))
    elif ch == "~":
        s.fill((52, 100, 208))
        for i in range(4):
            y = 2 + i * 4
            x = (variant * 5 + i * 7 + frame * 2) % LO
            s.fill((96, 152, 240), (x, y, 5, 1))
            s.fill((96, 152, 240), ((x + 9) % LO, y + 2, 3, 1))
        if (variant + frame) % 3 == 0:
            _px(s, (variant * 3 + 5) % LO, (variant * 7) % LO, (250, 250, 255))
    elif ch == "R":
        s.fill((178, 70, 54))
        for y in range(0, LO, 4):
            s.fill((128, 44, 36), (0, y + 3, LO, 1))
            off = 0 if (y // 4) % 2 == 0 else 4
            for x in range(off, LO, 8):
                s.fill((210, 104, 80), (x + 1, y, 5, 1))
                s.fill((128, 44, 36), (x, y, 1, 3))
    elif ch in "Hd" and theme in SPIRE_THEMES:
        s.fill((196, 200, 218))  # Spire townhouses: pale stone, slate trim
        for y in (0, 7, 15):
            s.fill((70, 84, 120), (0, y, LO, 1))
        for x in (0, 8):
            s.fill((150, 156, 184), (x, 0, 1, LO))
        if ch == "H" and variant % 2:
            s.fill((40, 44, 70), (3, 2, 3, 4))
            s.fill((250, 214, 120), (3, 3, 3, 2))
        if ch == "d":
            s.fill((60, 84, 130), (4, 4, 8, 12))
            s.fill(OUTLINE, (3, 3, 10, 1))
            s.fill(OUTLINE, (3, 3, 1, 13))
            s.fill(OUTLINE, (12, 3, 1, 13))
            s.fill((90, 120, 170), (5, 5, 2, 10))
            _px(s, 10, 10, (250, 210, 90))
    elif ch in "Hd":
        s.fill((226, 206, 160))
        for y in (0, 7, 15):
            s.fill((120, 82, 50), (0, y, LO, 1))
        for x in (0, 8):
            s.fill((150, 104, 64), (x, 0, 1, LO))
        if ch == "d":
            s.fill((118, 74, 40), (4, 4, 8, 12))
            s.fill(OUTLINE, (3, 3, 10, 1))
            s.fill(OUTLINE, (3, 3, 1, 13))
            s.fill(OUTLINE, (12, 3, 1, 13))
            s.fill((150, 100, 56), (5, 5, 2, 10))
            _px(s, 10, 10, (250, 210, 90))
    elif ch in "#C" and theme in FORGE_THEMES:
        _forge_wall(s, r, theme)
        if ch == "C":
            pygame.draw.ellipse(s, OUTLINE, (3, 5, 10, 14))
            pygame.draw.ellipse(s, (8, 6, 12), (4, 6, 8, 12))
    elif ch in ".<>" and theme in FORGE_THEMES:
        _forge_floor(s, r, theme)
        if ch in "<>":
            for i in range(4):
                shade = 70 + i * 26 if ch == "<" else 160 - i * 26
                s.fill((shade, shade - 8, shade + 10), (2, 2 + i * 3, 12, 3))
                s.fill(OUTLINE, (2, 4 + i * 3, 12, 1))
    elif ch in "#C" and theme in ROOT_THEMES:
        _root_wall(s, r, theme)
        if ch == "C":
            pygame.draw.ellipse(s, OUTLINE, (3, 5, 10, 14))
            pygame.draw.ellipse(s, (8, 6, 12), (4, 6, 8, 12))
    elif ch in ".<>" and theme in ROOT_THEMES:
        _root_floor(s, r, theme)
        if ch in "<>":
            for i in range(4):
                shade = 70 + i * 26 if ch == "<" else 160 - i * 26
                s.fill((shade, shade - 8, shade + 10), (2, 2 + i * 3, 12, 3))
                s.fill(OUTLINE, (2, 4 + i * 3, 12, 1))
    elif ch in "#C":
        if theme == "cave":
            _bricks(s, r)
        elif theme == "spire":
            _marble(s, r)
        elif theme == "spire_hall":
            _hall_wall(s, r)
        elif theme == "archive":
            _bookshelf(s, r)
        elif theme == "mirror":
            _crystal(s, r)
        else:
            _mountain(s, r, snow=variant == 0)
        if ch == "C":
            pygame.draw.ellipse(s, OUTLINE, (3, 5, 10, 14))
            pygame.draw.ellipse(s, (8, 6, 12), (4, 6, 8, 12))
    elif ch in ".<>":
        if theme == "cave":
            _slabs(s, r)
        elif theme == "spire":
            _cobbles(s, r)
        elif theme == "spire_hall":
            _hall_floor(s, r)
        elif theme == "archive":
            _planks(s, r)
        elif theme == "mirror":
            _gloss_floor(s, r)
        else:
            s.fill((196, 170, 116))
            for _ in range(6):
                _px(s, r.randrange(LO), r.randrange(LO), (176, 150, 100))
        if ch in "<>":
            for i in range(4):
                shade = 70 + i * 26 if ch == "<" else 160 - i * 26
                s.fill((shade, shade - 8, shade + 10), (2, 2 + i * 3, 12, 3))
                s.fill(OUTLINE, (2, 4 + i * 3, 12, 1))
    elif ch == " ":
        s.fill((0, 0, 0))
    return s


def tile(ch: str, theme: str, x: int, y: int, frame: int = 0, around: str = "") -> pygame.Surface:
    """One map cell. `around` is the north, east, south and west neighbours, for path edges, roofs and wall faces."""
    stack = kenney.layers(ch, theme, x, y, around)
    if stack is not None:
        key = ("kenney", stack)
        if key not in _cache:
            _cache[key] = kenney.compose(stack, TILE)
        return _cache[key]
    variant = (x * 7 + y * 13) % 5
    key = ("tile", ch, theme, variant, frame % 4 if ch == "~" else 0)
    if key not in _cache:
        _cache[key] = pygame.transform.scale(_tile_lo(ch, theme, variant, frame), (TILE, TILE))
    return _cache[key]


# ------------------------------------------------------------------ objects
def _obj_raw(kind: str, state: str, frame: int) -> pygame.Surface:
    s = pygame.Surface((TILE, TILE), pygame.SRCALPHA)
    if kind == "chest":
        pygame.draw.rect(s, (150, 96, 44), (4, 12, 24, 16))
        pygame.draw.rect(s, (110, 66, 30), (4, 22, 24, 6))
        if state == "open":
            pygame.draw.rect(s, (40, 24, 14), (6, 8, 20, 6))
        else:
            pygame.draw.rect(s, (180, 118, 56), (4, 6, 24, 8))
            pygame.draw.rect(s, (230, 190, 80), (4, 12, 24, 2))
            s.fill((250, 214, 90), (14, 14, 4, 6))
    elif kind == "sign":
        pygame.draw.rect(s, (110, 74, 40), (14, 16, 4, 14))
        pygame.draw.rect(s, (182, 134, 76), (4, 6, 24, 12))
        for yy in (10, 14):
            pygame.draw.line(s, (120, 84, 44), (8, yy), (24, yy), 2)
    elif kind == "board":
        pygame.draw.rect(s, (110, 74, 40), (4, 18, 4, 14))
        pygame.draw.rect(s, (110, 74, 40), (24, 18, 4, 14))
        pygame.draw.rect(s, (160, 112, 60), (0, 2, 32, 20))
        for i, col in enumerate([(244, 238, 214), (232, 222, 192), (246, 242, 222)]):
            s.fill(col, (4 + i * 9, 5 + (i % 2) * 3, 7, 10))
    elif kind == "savepoint":
        glow = 140 + int(70 * math.sin(frame * 0.8))
        pygame.draw.polygon(s, (90, 210, min(255, glow + 40)), [(16, 2), (26, 16), (16, 30), (6, 16)])
        pygame.draw.polygon(s, (220, 250, 255), [(16, 4), (21, 14), (16, 16)])
    elif kind == "rune_door":
        s.fill((104, 98, 120))
        pygame.draw.rect(s, (80, 74, 96), (0, 0, 32, 32), 4)
        for (x, y) in [(10, 8), (20, 12), (11, 20), (21, 24)]:
            pygame.draw.circle(s, (120, 226, 255), (x, y), 3)
    elif kind == "rubble":
        for (x, y, r) in [(9, 22, 8), (21, 20, 9), (15, 11, 7), (25, 9, 5), (6, 9, 5)]:
            pygame.draw.circle(s, (130, 120, 126), (x, y), r)
            pygame.draw.circle(s, (160, 150, 156), (x - 2, y - 2), r // 2)
    elif kind == "waystone":
        glow = 150 + int(60 * math.sin(frame * 0.8))
        pygame.draw.polygon(s, (120, 118, 140), [(9, 30), (11, 6), (16, 2), (21, 6), (23, 30)])
        pygame.draw.polygon(s, (150, 148, 172), [(11, 30), (12, 7), (16, 3), (16, 30)])
        for y in (10, 16, 22):
            s.fill((140, min(255, glow + 60), 255), (14, y, 4, 2))
    elif kind == "aqueduct":
        s.fill((52, 100, 208), (0, 22, 32, 10))  # water spilling below
        for x in (4, 14, 24):
            s.fill((96, 152, 240), (x, 25, 4, 1))
        pygame.draw.rect(s, (196, 198, 214), (0, 6, 11, 14))
        pygame.draw.rect(s, (196, 198, 214), (21, 6, 11, 14))
        pygame.draw.polygon(s, (196, 198, 214), [(11, 6), (14, 9), (11, 13)])
        pygame.draw.polygon(s, (196, 198, 214), [(21, 6), (18, 10), (21, 14)])
        s.fill((150, 152, 176), (0, 18, 11, 2))
        s.fill((150, 152, 176), (21, 18, 11, 2))
        for x in (13, 17):
            s.fill((140, 190, 250), (x, 12, 2, 12))
    elif kind == "glyph_lock":
        glow = 150 + int(70 * math.sin(frame * 0.8))
        pygame.draw.rect(s, (150, 104, 60), (2, 2, 28, 28), border_radius=4)
        pygame.draw.rect(s, (200, 160, 80), (4, 4, 24, 24), border_radius=4)
        pygame.draw.circle(s, (120, 80, 40), (16, 16), 10)
        pygame.draw.circle(s, (230, 196, 100), (16, 16), 8)
        for i in range(8):
            a = i * math.pi / 4 + frame * 0.2
            pygame.draw.circle(s, (60, min(255, glow + 40), 230), (int(16 + 6 * math.cos(a)), int(16 + 6 * math.sin(a))), 1)
        s.fill((60, 40, 20), (15, 13, 3, 7))
    elif kind == "broken_mirror":
        pygame.draw.rect(s, (110, 90, 70), (4, 26, 24, 4))
        for pts, col in [([(6, 26), (10, 8), (15, 26)], (170, 200, 240)), ([(15, 26), (18, 4), (24, 26)], (200, 224, 250)),
                         ([(2, 30), (6, 22), (9, 30)], (150, 180, 230)), ([(22, 30), (27, 20), (30, 30)], (180, 210, 245))]:
            pygame.draw.polygon(s, col, pts)
            pygame.draw.line(s, (255, 255, 255), pts[0], pts[1])
    elif kind == "conveyor":  # a jammed conveyor: a stuck belt with a crate wedged across it
        pygame.draw.rect(s, (40, 40, 46), (0, 14, 32, 12), border_radius=5)
        pygame.draw.rect(s, (80, 80, 92), (1, 15, 30, 10), border_radius=4)
        for x in range(4, 30, 6):
            pygame.draw.line(s, (120, 120, 132), (x, 16), (x - 2, 24))
        for x in (5, 27):
            pygame.draw.circle(s, (150, 150, 164), (x, 20), 3)
        pygame.draw.polygon(s, (176, 110, 60), [(8, 4), (24, 8), (22, 18), (6, 14)])
        pygame.draw.line(s, (120, 70, 36), (8, 9), (23, 13))
        if state != "lit":
            pygame.draw.circle(s, (240, 60, 40), (28, 6), 3)
    elif kind == "wagons":  # a wagon-train jammed nose to tail, hitches tangled
        for i, x in enumerate((0, 11, 22)):
            pygame.draw.rect(s, (150, 100, 56), (x, 10 + (i % 2) * 2, 10, 12))
            pygame.draw.rect(s, (236, 224, 196), (x + 1, 5 + (i % 2) * 2, 8, 7), border_radius=3)
            for wx in (x + 2, x + 8):
                pygame.draw.circle(s, (70, 50, 30), (wx, 25), 3)
        pygame.draw.line(s, (220, 200, 150), (9, 15), (12, 19))   # hitches, crossed the wrong way
        pygame.draw.line(s, (220, 200, 150), (20, 19), (23, 15))
        pygame.draw.line(s, (220, 200, 150), (30, 14), (4, 8))
        if state != "lit":
            pygame.draw.circle(s, (240, 60, 40), (28, 4), 3)
    elif kind == "hourglass":  # a giant hourglass, its sand stopped half-way
        pygame.draw.rect(s, (120, 84, 50), (4, 1, 24, 4))
        pygame.draw.rect(s, (120, 84, 50), (4, 27, 24, 4))
        for x in (5, 26):
            s.fill((150, 110, 66), (x, 5, 2, 22))
        pygame.draw.polygon(s, (190, 220, 236), [(8, 5), (24, 5), (17, 16), (24, 27), (8, 27), (15, 16)])
        pygame.draw.polygon(s, (230, 196, 110), [(11, 9), (21, 9), (16, 15)])
        pygame.draw.polygon(s, (230, 196, 110), [(10, 26), (22, 26), (16, 21)])
        if state == "lit":
            s.fill((230, 196, 110), (16, 15, 1, 6))
        else:
            pygame.draw.circle(s, (240, 60, 40), (28, 8), 3)
    elif kind == "hull":  # a hull stuck half-way down the slipway, propped on blocks
        s.fill((100, 76, 50), (0, 26, 32, 6))
        pygame.draw.polygon(s, (130, 86, 50), [(2, 12), (30, 8), (27, 22), (6, 25)])
        for x in range(6, 28, 5):
            pygame.draw.line(s, (96, 62, 34), (x, 11), (x - 1, 23))
        s.fill((80, 80, 90), (8, 24, 4, 4))
        s.fill((80, 80, 90), (22, 23, 4, 4))
        if state != "lit":
            pygame.draw.circle(s, (240, 60, 40), (28, 5), 3)
    elif kind == "chart_table":  # a table of charts that disagree with the coast
        s.fill((110, 74, 44), (2, 14, 28, 4))
        s.fill((90, 60, 36), (4, 18, 3, 12))
        s.fill((90, 60, 36), (25, 18, 3, 12))
        pygame.draw.polygon(s, (232, 218, 180), [(3, 14), (16, 4), (29, 14)])
        pygame.draw.line(s, (60, 110, 170), (8, 12), (16, 7))
        pygame.draw.line(s, (200, 60, 50), (14, 13), (22, 8))
    elif kind == "hive_cell":  # a sealed cell of the Hive, humming
        pts = [(4, 16), (10, 4), (22, 4), (28, 16), (22, 28), (10, 28)]
        pygame.draw.polygon(s, (226, 170, 50), pts)
        pygame.draw.polygon(s, (110, 72, 20), pts, 2)
        pygame.draw.polygon(s, (200, 140, 40), [(10, 16), (13, 10), (19, 10), (22, 16), (19, 22), (13, 22)])
        if state != "lit":
            pygame.draw.circle(s, (240, 60, 40), (16, 16), 3)
        else:
            pygame.draw.circle(s, (120, 230, 140), (16, 16), 3)
    elif kind == "dark_lamp":  # a lighthouse lens gone dark
        s.fill((150, 150, 160), (11, 22, 10, 8))
        pygame.draw.rect(s, (90, 96, 110), (8, 6, 16, 16), border_radius=3)
        lit = state == "lit"
        pygame.draw.circle(s, (255, 230, 120) if lit else (60, 64, 80), (16, 14), 6)
        if lit:
            for dx in (-12, 12):
                pygame.draw.line(s, (255, 240, 170), (16, 14), (16 + dx, 10), 2)
    elif kind == "portcullis":  # a barred sea-gate, its chains rusted
        s.fill((70, 74, 80), (0, 0, 32, 4))
        for x in range(3, 32, 6):
            s.fill((110, 116, 124), (x, 4, 3, 28 if state != "lit" else 6))
        if state != "lit":
            s.fill((110, 116, 124), (0, 14, 32, 2))
            s.fill((110, 116, 124), (0, 24, 32, 2))
            pygame.draw.circle(s, (240, 60, 40), (28, 7), 3)
    elif kind == "ferry":  # a grounded ferry, tilted on the mud, its sail slack
        s.fill((96, 76, 54), (0, 26, 32, 6))
        pygame.draw.polygon(s, (140, 96, 56), [(2, 18), (30, 22), (26, 30), (6, 28)])
        pygame.draw.line(s, (90, 60, 34), (4, 22), (28, 25), 2)
        pygame.draw.line(s, (80, 60, 40), (16, 20), (14, 2), 2)
        pygame.draw.polygon(s, (230, 224, 206), [(15, 4), (26, 12), (15, 16)])
        s.fill((52, 100, 208), (0, 30, 6, 2))
    elif kind == "signal_mast":  # a lattice radio mast, its lamp dark
        lit = state == "lit"
        for x0, x1 in ((8, 14), (24, 18)):
            pygame.draw.line(s, (130, 136, 150), (x0, 30), (x1, 6), 2)
        for y in (12, 18, 24):
            pygame.draw.line(s, (110, 116, 130), (10 + (30 - y) // 5, y), (22 - (30 - y) // 5, y))
        pygame.draw.circle(s, (255, 220, 110) if lit else (60, 60, 76), (16, 5), 4)
        if lit:
            for r_ in (8, 12):
                pygame.draw.arc(s, (255, 240, 170), (16 - r_, 5 - r_, r_ * 2, r_ * 2), -0.6, 0.6)
                pygame.draw.arc(s, (255, 240, 170), (16 - r_, 5 - r_, r_ * 2, r_ * 2), 2.5, 3.7)
        else:
            pygame.draw.circle(s, (240, 60, 40), (27, 26), 3)
    elif kind == "mine_cart":  # an ore cart jammed on the rails, overflowing
        s.fill((90, 70, 54), (0, 28, 32, 2))
        for x in range(2, 32, 6):
            s.fill((70, 52, 40), (x, 26, 3, 6))
        pygame.draw.polygon(s, (110, 110, 122), [(4, 12), (28, 12), (25, 24), (7, 24)])
        pygame.draw.polygon(s, (80, 80, 92), [(4, 12), (28, 12), (25, 24), (7, 24)], 2)
        for (x, y, r_) in [(10, 10, 4), (16, 8, 5), (22, 10, 4), (13, 5, 3)]:
            pygame.draw.circle(s, (150, 120, 90), (x, y), r_)
        for x in (10, 22):
            pygame.draw.circle(s, (50, 50, 60), (x, 25), 3)
        if state != "lit":
            pygame.draw.circle(s, (240, 60, 40), (28, 5), 3)
    elif kind == "furnace":  # the kernel furnace: a riveted door, its fire choked
        lit = state == "lit"
        pygame.draw.rect(s, (80, 70, 76), (3, 3, 26, 27), border_radius=4)
        pygame.draw.rect(s, (120, 104, 110), (5, 5, 22, 23), border_radius=3)
        for (x, y) in [(7, 7), (25, 7), (7, 26), (25, 26)]:
            pygame.draw.circle(s, (160, 150, 150), (x, y), 1)
        pygame.draw.rect(s, (255, 150, 50) if lit else (50, 30, 30), (10, 14, 12, 9), border_radius=2)
        if lit:
            pygame.draw.polygon(s, (255, 230, 120), [(12, 22), (16, 15), (20, 22)])
        else:
            pygame.draw.circle(s, (240, 60, 40), (16, 10), 2)
    elif kind == "letter_heap":  # a drift of undelivered letters, sealed with red wax
        for (x, y, w, h, col) in [(2, 20, 12, 8, (240, 232, 210)), (12, 22, 14, 8, (228, 218, 196)),
                                  (18, 14, 12, 8, (246, 238, 218)), (6, 12, 12, 8, (236, 226, 204)),
                                  (12, 6, 12, 8, (244, 236, 214))]:
            pygame.draw.rect(s, col, (x, y, w, h))
            pygame.draw.line(s, (170, 160, 140), (x, y), (x + w // 2, y + h // 2))
            pygame.draw.line(s, (170, 160, 140), (x + w - 1, y), (x + w // 2, y + h // 2))
        if state != "lit":
            for (x, y) in [(8, 24), (24, 18), (18, 10)]:
                pygame.draw.circle(s, (190, 40, 40), (x, y), 2)
    elif kind == "council_table":  # a round council table, split down the middle
        lit = state == "lit"
        gap = 0 if lit else 3
        pygame.draw.ellipse(s, (110, 76, 140), (2 - gap, 8, 28, 16))
        pygame.draw.ellipse(s, (170, 130, 210), (4 - gap, 9, 24, 12))
        if not lit:
            s.fill((0, 0, 0, 0), (14, 6, 4, 22))
            pygame.draw.circle(s, (240, 60, 40), (28, 5), 3)
        for x in (8, 24):
            s.fill((90, 60, 110), (x, 22, 3, 8))
        for i, x in enumerate((7, 12, 20, 25)):
            pygame.draw.circle(s, (250, 230, 140) if lit or i < 2 else (120, 120, 140), (x, 14), 2)
    elif kind == "breach":  # a breach in the rampart, blocks tumbled into the gap
        lit = state == "lit"
        s.fill((150, 160, 158), (0, 0, 32, 8))
        s.fill((150, 160, 158), (0, 0, 8, 32))
        s.fill((150, 160, 158), (24, 0, 8, 32))
        for x in range(0, 32, 8):
            s.fill((110, 120, 118), (x, 7, 8, 1))
        if lit:
            s.fill((150, 160, 158), (8, 8, 16, 24))
            for y in (14, 21, 28):
                s.fill((110, 120, 118), (8, y, 16, 1))
        else:
            for (x, y, r_) in [(12, 26, 5), (20, 24, 5), (16, 17, 4)]:
                pygame.draw.circle(s, (130, 140, 138), (x, y), r_)
            pygame.draw.circle(s, (240, 60, 40), (16, 4), 3)
    elif kind == "gate":
        s.fill((96, 68, 50))
        pygame.draw.rect(s, (210, 176, 84), (0, 0, 32, 32), 4)
        pygame.draw.line(s, (210, 176, 84), (16, 0), (16, 32), 2)
        for i in range(6):
            s.fill((252, 224, 120) if state == "lit" else (60, 50, 40), (6 + (i % 2) * 16, 6 + (i // 2) * 8, 4, 4))
    return s


def obj(kind: str, state: str = "", frame: int = 0) -> pygame.Surface:
    stack = kenney.obj(kind, state)
    if stack is not None:
        key = ("kenney", stack)
        if key not in _cache:
            _cache[key] = kenney.compose(stack, TILE)
        return _cache[key]
    key = ("obj", kind, state, frame % 4 if kind in ("savepoint", "waystone") else 0)
    if key not in _cache:
        img = pixelize(_obj_raw(kind, state, frame), outline=kind not in ("rune_door", "gate"))
        _cache[key] = img
    return _cache[key]


# ------------------------------------------------------------------ enemies
def _enemy_raw(shape: str, color, size: int, frame: int) -> pygame.Surface:
    s = pygame.Surface((size, size), pygame.SRCALPHA)
    c = tuple(color)
    dark = tuple(max(0, v - 60) for v in c)
    light = tuple(min(255, v + 60) for v in c)
    k = size / 96
    bob = 2 * (frame % 2)

    def P(x, y):
        return int(x * k), int((y + bob) * k)

    def R(v):
        return max(1, int(v * k))

    if shape == "wisp":
        pygame.draw.circle(s, c, P(48, 44), R(24))
        pygame.draw.polygon(s, c, [P(28, 52), P(68, 52), P(48, 90)])
        pygame.draw.circle(s, light, P(40, 36), R(9))
        pygame.draw.circle(s, (250, 250, 255), P(38, 33), R(3))
        for ex in (40, 56):
            pygame.draw.circle(s, (20, 20, 40), P(ex, 46), R(4))
    elif shape == "mite":
        for i in range(3):
            for side in (-1, 1):
                pygame.draw.line(s, dark, P(48 + side * 14, 54 + i * 8), P(48 + side * 36, 64 + i * 10), R(5))
        pygame.draw.ellipse(s, c, (*P(18, 36), R(60), R(42)))
        pygame.draw.ellipse(s, dark, (*P(24, 58), R(48), R(18)))
        pygame.draw.circle(s, c, P(48, 34), R(16))
        pygame.draw.circle(s, light, P(42, 28), R(6))
        pygame.draw.circle(s, (250, 240, 120), P(41, 34), R(4))
        pygame.draw.circle(s, (250, 240, 120), P(55, 34), R(4))
        pygame.draw.line(s, dark, P(42, 20), P(34, 6), R(4))
        pygame.draw.line(s, dark, P(54, 20), P(62, 6), R(4))
    elif shape == "leech":
        for i in range(6):
            x = 18 + i * 12
            y = 62 + int(10 * math.sin(i * 0.9 + frame))
            pygame.draw.circle(s, c if i % 2 else light, P(x, y - bob), R(14 - i))
        pygame.draw.circle(s, (30, 10, 30), P(13, 62), R(5))
        pygame.draw.circle(s, (250, 250, 250), P(22, 53), R(3))
    elif shape == "gargoyle":
        pygame.draw.polygon(s, dark, [P(6, 26), P(30, 44), P(28, 72)])
        pygame.draw.polygon(s, dark, [P(90, 26), P(66, 44), P(68, 72)])
        pygame.draw.rect(s, c, (*P(26, 34), R(44), R(50)), border_radius=R(8))
        pygame.draw.rect(s, dark, (*P(48, 34), R(22), R(50)), border_radius=R(8))
        pygame.draw.rect(s, c, (*P(30, 12), R(36), R(28)), border_radius=R(6))
        pygame.draw.polygon(s, light, [P(32, 14), P(24, 0), P(40, 12)])
        pygame.draw.polygon(s, light, [P(64, 14), P(72, 0), P(56, 12)])
        pygame.draw.rect(s, (252, 70, 40), (*P(36, 22), R(8), R(6)))
        pygame.draw.rect(s, (252, 70, 40), (*P(52, 22), R(8), R(6)))
        pygame.draw.line(s, dark, P(38, 34), P(58, 34), R(3))
        pygame.draw.rect(s, dark, (*P(30, 82), R(12), R(12)))
        pygame.draw.rect(s, dark, (*P(54, 82), R(12), R(12)))
    elif shape == "shade":
        pts = [P(48, 8), P(76, 30), P(80, 88), P(68, 78), P(58, 90), P(48, 80), P(38, 90), P(28, 78), P(16, 88), P(20, 30)]
        pygame.draw.polygon(s, c, pts)
        pygame.draw.polygon(s, dark, [P(48, 40), P(76, 30), P(80, 88), P(58, 90)])
        pygame.draw.ellipse(s, (232, 232, 255), (*P(34, 30), R(10), R(14)))
        pygame.draw.ellipse(s, (232, 232, 255), (*P(52, 30), R(10), R(14)))
    elif shape == "courier":  # a hooded runner with a satchel of undelivered requests
        pygame.draw.line(s, dark, P(40, 70), P(30, 92), R(7))
        pygame.draw.line(s, dark, P(56, 70), P(68, 90), R(7))
        pygame.draw.polygon(s, c, [P(48, 14), P(70, 34), P(66, 76), P(30, 76), P(26, 34)])
        pygame.draw.polygon(s, dark, [P(48, 14), P(70, 34), P(66, 76), P(52, 76)])
        pygame.draw.ellipse(s, (30, 24, 40), (*P(36, 26), R(24), R(18)))
        pygame.draw.circle(s, (250, 240, 140), P(43, 35), R(3))
        pygame.draw.circle(s, (250, 240, 140), P(53, 35), R(3))
        pygame.draw.rect(s, light, (*P(58, 50), R(22), R(18)), border_radius=R(3))
        pygame.draw.line(s, dark, P(58, 50), P(40, 30), R(3))
        for i in range(3):  # envelopes fluttering out
            pygame.draw.rect(s, (246, 242, 226), (*P(76 + i * 4, 30 - i * 10 + bob * 2), R(10), R(7)))
    elif shape == "golem":  # one huge monolithic block with a single glowing core
        pygame.draw.rect(s, dark, (*P(10, 40), R(16), R(38)), border_radius=R(4))
        pygame.draw.rect(s, dark, (*P(70, 40), R(16), R(38)), border_radius=R(4))
        pygame.draw.rect(s, c, (*P(22, 20), R(52), R(66)), border_radius=R(4))
        pygame.draw.rect(s, light, (*P(24, 22), R(20), R(10)))
        pygame.draw.rect(s, dark, (*P(52, 20), R(22), R(66)), border_radius=R(4))
        pygame.draw.rect(s, c, (*P(34, 4), R(28), R(20)), border_radius=R(3))
        pygame.draw.rect(s, (40, 40, 60), (*P(38, 10), R(20), R(5)))
        pygame.draw.rect(s, (255, 120, 80), (*P(40, 11), R(5), R(3)))
        pygame.draw.circle(s, (255, 170, 80), P(48, 52), R(8))
        pygame.draw.circle(s, (255, 240, 180), P(48, 52), R(3))
        for y in (36, 68):
            pygame.draw.line(s, (40, 40, 60), P(26, y), P(70, y), R(2))
        pygame.draw.rect(s, dark, (*P(26, 84), R(16), R(10)))
        pygame.draw.rect(s, dark, (*P(54, 84), R(16), R(10)))
    elif shape == "tide":  # a cresting wave made of a thousand tiny travelers
        pygame.draw.polygon(s, dark, [P(4, 92), P(14, 56), P(36, 30), P(64, 14), P(88, 22), P(92, 92)])
        pygame.draw.polygon(s, c, [P(10, 92), P(20, 60), P(40, 38), P(64, 24), P(84, 30), P(72, 42),
                                  P(66, 56), P(80, 92)])
        pygame.draw.polygon(s, light, [P(64, 24), P(84, 30), P(72, 42), P(70, 32)])
        for i in range(14):  # the crowd: little heads
            x = 18 + (i * 37) % 64
            y = 50 + (i * 23) % 40
            pygame.draw.circle(s, (246, 232, 210), P(x, y - (bob if i % 2 else 0)), R(3))
        pygame.draw.circle(s, (250, 250, 255), P(58, 36), R(5))
        pygame.draw.circle(s, (20, 30, 60), P(59, 36), R(2))
        for x in range(6, 92, 12):
            pygame.draw.circle(s, (230, 244, 255), P(x, 90), R(4))
    elif shape == "scarab":  # a sand-beetle rolling its endless loop of a ball
        pygame.draw.circle(s, (210, 180, 120), P(22, 62), R(16))
        pygame.draw.circle(s, (180, 150, 96), P(22, 62), R(16), R(2))
        pygame.draw.arc(s, (240, 214, 160), (*P(12, 52), R(20), R(20)), 0.5, 2.6, R(2))
        for lx in (44, 56, 68):
            pygame.draw.line(s, dark, P(lx, 70), P(lx - 6, 86), R(3))
            pygame.draw.line(s, dark, P(lx + 4, 70), P(lx + 10, 86), R(3))
        pygame.draw.ellipse(s, dark, (*P(36, 40), R(48), R(36)))
        pygame.draw.ellipse(s, c, (*P(38, 38), R(44), R(32)))
        pygame.draw.line(s, dark, P(60, 40), P(60, 70), R(2))
        pygame.draw.ellipse(s, light, (*P(44, 42), R(12), R(8)))
        pygame.draw.circle(s, dark, P(84, 56), R(10))
        pygame.draw.circle(s, (250, 220, 120), P(88, 52), R(3))
        pygame.draw.line(s, dark, P(88, 48), P(94, 38), R(2))
    elif shape == "djinn":  # a smoke-tailed spirit holding a glowing ledger of keys
        pygame.draw.polygon(s, dark, [P(36, 60), P(60, 60), P(56, 80), P(66, 92), P(40, 86), P(48, 74)])
        pygame.draw.polygon(s, c, [P(38, 60), P(58, 60), P(52, 76), P(60, 88), P(44, 82), P(50, 72)])
        pygame.draw.ellipse(s, c, (*P(28, 26), R(40), R(40)))
        pygame.draw.ellipse(s, light, (*P(32, 30), R(16), R(12)))
        pygame.draw.circle(s, (240, 210, 170), P(48, 22), R(12))
        pygame.draw.polygon(s, (230, 190, 70), [P(36, 14), P(48, 2), P(60, 14)])
        pygame.draw.circle(s, (230, 60, 80), P(48, 10), R(3))
        for ex in (44, 52):
            pygame.draw.circle(s, (30, 20, 40), P(ex, 22), R(2))
        for side in (-1, 1):
            pygame.draw.line(s, c, P(48 + side * 18, 40), P(48 + side * 36, 30 - bob), R(5))
        pygame.draw.rect(s, (250, 230, 150), (*P(72, 18), R(16), R(20)))
        for ly in (22, 27, 32):
            pygame.draw.line(s, (120, 90, 180), P(75, ly), P(85, ly), R(1))
    elif shape == "serpent":  # one long body, a head at each end
        pts = [P(10 + i * 8, 64 + int(14 * math.sin(i * 0.9 + frame))) for i in range(11)]
        pygame.draw.lines(s, dark, False, pts, R(16))
        pygame.draw.lines(s, c, False, pts, R(12))
        for i in range(1, 10, 2):
            pygame.draw.circle(s, light, pts[i], R(3))
        for (hx, hy), d in ((pts[0], -1), (pts[-1], 1)):
            pygame.draw.circle(s, c, (hx, hy - R(14)), R(11))
            pygame.draw.circle(s, (250, 230, 90), (hx + d * R(4), hy - R(16)), R(3))
            pygame.draw.line(s, (220, 60, 60), (hx + d * R(10), hy - R(10)), (hx + d * R(18), hy - R(8)), R(2))
    elif shape == "engine":  # the Mirage Engine: a brass clockwork tower in a heat-shimmer
        for i in range(5):
            pygame.draw.line(s, (250, 230, 180), P(6 + i * 20, 94), P(10 + i * 20 + bob * 2, 80), R(1))
        pygame.draw.rect(s, dark, (*P(18, 30), R(60), R(62)), border_radius=R(4))
        pygame.draw.rect(s, c, (*P(22, 34), R(52), R(54)), border_radius=R(4))
        pygame.draw.polygon(s, c, [P(18, 30), P(48, 6), P(78, 30)])
        pygame.draw.polygon(s, light, [P(28, 28), P(48, 12), P(52, 16), P(34, 30)])
        for (gx, gy, gr) in [(36, 52, 11), (62, 48, 8), (54, 72, 10)]:
            pygame.draw.circle(s, dark, P(gx, gy), R(gr))
            pygame.draw.circle(s, light, P(gx, gy), R(gr - 3))
            for t in range(6):
                a = t * math.pi / 3 + frame * 0.4
                pygame.draw.circle(s, dark, (int((gx + gr * math.cos(a)) * k), int((gy + gr * math.sin(a) + bob) * k)), R(2))
            pygame.draw.circle(s, dark, P(gx, gy), R(2))
        pygame.draw.circle(s, (120, 230, 255), P(48, 22), R(5))
        pygame.draw.circle(s, (255, 255, 255), P(47, 21), R(2))
    elif shape == "eel":  # a pipe-eel: a long body flowing out of one pipe and into another
        pygame.draw.rect(s, (90, 96, 110), (*P(2, 54), R(18), R(22)))
        pygame.draw.rect(s, (90, 96, 110), (*P(76, 30), R(18), R(22)))
        pygame.draw.rect(s, (130, 136, 150), (*P(2, 54), R(18), R(4)))
        pygame.draw.rect(s, (130, 136, 150), (*P(76, 30), R(18), R(4)))
        pts = [P(16 + i * 7, 62 - i * 2 + int(10 * math.sin(i * 0.8 + frame))) for i in range(10)]
        pygame.draw.lines(s, dark, False, pts, R(14))
        pygame.draw.lines(s, c, False, pts, R(10))
        for i in range(1, 9, 2):
            pygame.draw.circle(s, light, pts[i], R(2))
        hx, hy = pts[5]
        pygame.draw.circle(s, c, (hx, hy - R(10)), R(10))
        pygame.draw.circle(s, (250, 250, 160), (hx + R(4), hy - R(12)), R(3))
        pygame.draw.circle(s, (20, 20, 30), (hx + R(5), hy - R(12)), R(1))
    elif shape == "spider":  # a regex-spider: eight legs, a body marked with ^ and $
        for side in (-1, 1):
            for i in range(4):
                a = (i - 1.5) * 0.45
                x1, y1 = 48 + side * 14, 52
                x2 = 48 + side * int(34 + 6 * math.cos(a))
                y2 = 52 + int(24 * math.sin(a)) - 14
                pygame.draw.line(s, dark, P(x1, y1), P(x2, y2), R(4))
                pygame.draw.line(s, dark, P(x2, y2), P(x2 + side * 6, y2 + 26), R(4))
        pygame.draw.ellipse(s, c, (*P(30, 44), R(36), R(34)))
        pygame.draw.circle(s, c, P(48, 38), R(13))
        pygame.draw.line(s, light, P(40, 62), P(44, 56), R(2))
        pygame.draw.line(s, light, P(44, 56), P(48, 62), R(2))
        pygame.draw.arc(s, light, (*P(52, 54), R(8), R(10)), 0, 6.2, R(2))
        for ex in (42, 48, 54):
            pygame.draw.circle(s, (255, 60, 60), P(ex, 36), R(2))
    elif shape == "ghoul":  # a hunched barrow-ghoul with long arms
        pygame.draw.polygon(s, dark, [P(30, 90), P(36, 50), P(60, 50), P(66, 90)])
        pygame.draw.ellipse(s, c, (*P(28, 34), R(40), R(46)))
        pygame.draw.circle(s, c, P(52, 30), R(14))
        pygame.draw.circle(s, light, P(48, 26), R(5))
        pygame.draw.circle(s, (180, 255, 140), P(48, 30), R(3))
        pygame.draw.circle(s, (180, 255, 140), P(58, 30), R(3))
        for side in (-1, 1):
            pygame.draw.line(s, c, P(48 + side * 18, 48), P(48 + side * 30, 78 - bob), R(6))
            for f in (-3, 0, 3):
                pygame.draw.line(s, dark, P(48 + side * 30, 78 - bob), P(48 + side * 30 + f, 86 - bob), R(2))
        pygame.draw.line(s, (40, 30, 30), P(48, 38), P(58, 38), R(2))
    elif shape == "candle":  # a living candle, dripping wax, its flame an eye
        pygame.draw.rect(s, c, (*P(34, 34), R(28), R(56)), border_radius=R(4))
        pygame.draw.rect(s, dark, (*P(52, 34), R(10), R(56)), border_radius=R(4))
        for dx, dl in ((36, 14), (46, 22), (56, 10)):
            pygame.draw.rect(s, light, (*P(dx, 34), R(5), R(dl)), border_radius=R(2))
        pygame.draw.line(s, (40, 30, 30), P(48, 34), P(48, 26), R(2))
        pygame.draw.ellipse(s, (255, 170, 60), (*P(38, 6 - bob), R(20), R(24)))
        pygame.draw.ellipse(s, (255, 240, 170), (*P(42, 12 - bob), R(12), R(14)))
        pygame.draw.circle(s, (30, 20, 20), P(48, 19 - bob), R(3))
        pygame.draw.ellipse(s, (120, 90, 70), (*P(26, 86), R(44), R(8)))
    elif shape == "hydra":  # the Hydra of Forks: one body, a fork of heads on long necks
        pygame.draw.ellipse(s, dark, (*P(20, 56), R(56), R(36)))
        pygame.draw.ellipse(s, c, (*P(22, 54), R(52), R(32)))
        for i, (hx, hy) in enumerate([(14, 18), (34, 6), (60, 6), (82, 18), (48, 26)]):
            nx = 30 + i * 9
            pygame.draw.line(s, dark, P(nx, 62), P(hx, hy + 10 - (bob if i % 2 else 0)), R(8))
            pygame.draw.line(s, c, P(nx, 62), P(hx, hy + 10 - (bob if i % 2 else 0)), R(5))
            pygame.draw.circle(s, c, P(hx, hy + 6 - (bob if i % 2 else 0)), R(8))
            pygame.draw.circle(s, (255, 230, 90), P(hx + 3, hy + 4 - (bob if i % 2 else 0)), R(2))
        pygame.draw.ellipse(s, light, (*P(30, 58), R(16), R(8)))
        for x in (28, 62):
            pygame.draw.rect(s, dark, (*P(x, 84), R(8), R(10)))
    elif shape == "daemon":  # the Unwaking Daemon: an iron bell-shaped titan with a sleeping eye
        pygame.draw.polygon(s, dark, [P(16, 90), P(26, 30), P(48, 10), P(70, 30), P(80, 90)])
        pygame.draw.polygon(s, c, [P(20, 88), P(30, 32), P(48, 14), P(66, 32), P(76, 88)])
        pygame.draw.polygon(s, light, [P(30, 34), P(48, 16), P(46, 26), P(34, 40)])
        for y in (46, 66):
            pygame.draw.line(s, (60, 56, 66), P(24, y), P(72, y), R(3))
            for x in (28, 40, 56, 68):
                pygame.draw.circle(s, (200, 180, 120), P(x, y), R(2))
        pygame.draw.ellipse(s, (30, 30, 40), (*P(36, 30), R(24), R(12)))
        if frame % 2:
            pygame.draw.ellipse(s, (120, 220, 200), (*P(40, 32), R(16), R(8)))
            pygame.draw.circle(s, (20, 40, 40), P(48, 36), R(3))
        else:
            pygame.draw.line(s, (120, 220, 200), P(38, 36), P(58, 36), R(2))
        for t in range(3):
            pygame.draw.line(s, (120, 220, 200), P(18 - t * 4, 70 + t * 6), P(10 - t * 4, 66 + t * 6), R(2))
            pygame.draw.line(s, (120, 220, 200), P(78 + t * 4, 70 + t * 6), P(86 + t * 4, 66 + t * 6), R(2))
    elif shape == "shard":  # a ledger split into four floating, disagreeing slabs
        for i, (x, y) in enumerate([(14, 20), (52, 12), (20, 56), (58, 50)]):
            yy = y + (bob * 2 if i % 2 else -bob)
            pygame.draw.rect(s, dark, (*P(x + 3, yy + 3), R(28), R(30)), border_radius=R(3))
            pygame.draw.rect(s, c, (*P(x, yy), R(28), R(30)), border_radius=R(3))
            for ly in range(6, 26, 6):
                pygame.draw.line(s, dark, P(x + 4, yy + ly), P(x + 24, yy + ly), R(2))
            pygame.draw.circle(s, (250, 90, 70), P(x + 14, yy + 4), R(3))
        pygame.draw.line(s, light, P(42, 34), P(52, 30), R(2))
        pygame.draw.line(s, light, P(42, 70), P(58, 66), R(2))
    elif shape == "mirror":  # a framed mirror with a wraith looking out of the past
        pygame.draw.ellipse(s, (120, 90, 60), (*P(16, 4), R(64), R(88)))
        pygame.draw.ellipse(s, c, (*P(22, 10), R(52), R(76)))
        pygame.draw.ellipse(s, light, (*P(28, 16), R(20), R(40)))
        pygame.draw.ellipse(s, (60, 60, 100), (*P(36, 30), R(24), R(30)))
        pygame.draw.circle(s, (250, 250, 255), P(42, 42), R(3))
        pygame.draw.circle(s, (250, 250, 255), P(54, 42), R(3))
        pygame.draw.line(s, (255, 255, 255), P(30, 70), P(44, 56), R(2))
        pygame.draw.rect(s, (120, 90, 60), (*P(40, 88), R(16), R(8)))
    elif shape == "abridger":  # a tall scribe-lord with an endless scroll and a giant quill
        pygame.draw.polygon(s, dark, [P(48, 6), P(80, 92), P(16, 92)])
        pygame.draw.polygon(s, c, [P(48, 6), P(70, 92), P(26, 92)])
        pygame.draw.circle(s, (240, 220, 190), P(48, 22), R(9))
        pygame.draw.polygon(s, dark, [P(36, 22), P(48, 2), P(60, 22), P(48, 16)])
        pygame.draw.circle(s, (40, 20, 30), P(44, 23), R(2))
        pygame.draw.circle(s, (40, 20, 30), P(52, 23), R(2))
        for i in range(5):  # the scroll unrolling across the floor
            pygame.draw.rect(s, (246, 236, 206), (*P(4 + i * 6, 60 + i * 6 - bob), R(30), R(6)))
            pygame.draw.line(s, (150, 130, 100), P(8 + i * 6, 62 + i * 6 - bob), P(30 + i * 6, 62 + i * 6 - bob), R(1))
        pygame.draw.line(s, (250, 250, 255), P(70, 30), P(90, 4), R(4))
        pygame.draw.polygon(s, (250, 250, 255), [P(86, 2), P(94, 10), P(84, 20)])
        pygame.draw.line(s, (60, 40, 60), P(70, 30), P(64, 40), R(3))
    elif shape == "bird":  # a merge-gull: wings up, a chip in each foot
        wing = -6 if frame % 2 else 4
        pygame.draw.polygon(s, dark, [P(46, 46), P(8, 24 + wing), P(20, 50)])
        pygame.draw.polygon(s, dark, [P(50, 46), P(88, 24 + wing), P(76, 50)])
        pygame.draw.ellipse(s, c, (*P(30, 36), R(38), R(30)))
        pygame.draw.circle(s, c, P(66, 34), R(11))
        pygame.draw.polygon(s, (240, 180, 60), [P(74, 32), P(90, 36), P(74, 40)])
        pygame.draw.circle(s, (20, 20, 20), P(68, 31), R(2))
        pygame.draw.line(s, (240, 180, 60), P(42, 64), P(38, 80), R(2))
        pygame.draw.line(s, (240, 180, 60), P(54, 64), P(58, 80), R(2))
        pygame.draw.rect(s, (230, 70, 70), (*P(30, 80), R(10), R(6)))
        pygame.draw.rect(s, (70, 170, 230), (*P(54, 80), R(10), R(6)))
    elif shape == "crab":  # a stash-crab: a wide shell piled with scraps of paper
        pygame.draw.ellipse(s, dark, (*P(16, 42), R(64), R(38)))
        pygame.draw.ellipse(s, c, (*P(18, 40), R(60), R(34)))
        for i in range(3):
            pygame.draw.rect(s, (240, 232, 200), (*P(30 + i * 12, 30 - i * 3), R(14), R(10)))
            pygame.draw.line(s, (120, 110, 90), P(32 + i * 12, 34 - i * 3), P(42 + i * 12, 34 - i * 3), R(1))
        for side in (-1, 1):
            cx = 48 + side * 36
            pygame.draw.circle(s, c, P(cx, 40 - bob), R(9))
            pygame.draw.line(s, dark, P(cx - 4, 34 - bob), P(cx + 4, 46 - bob), R(2))
            for k in range(3):
                pygame.draw.line(s, dark, P(48 + side * 18, 66 + k * 4), P(48 + side * 34, 74 + k * 6), R(3))
        for x in (40, 56):
            pygame.draw.line(s, dark, P(x, 42), P(x, 30), R(2))
            pygame.draw.circle(s, (20, 20, 20), P(x, 28), R(3))
    elif shape == "knight":  # the Force-Pusher: a shoving knight behind a tower shield
        pygame.draw.rect(s, dark, (*P(34, 20), R(30), R(60)), border_radius=R(4))
        pygame.draw.rect(s, c, (*P(36, 22), R(26), R(56)), border_radius=R(4))
        pygame.draw.circle(s, (160, 164, 180), P(49, 16), R(10))
        pygame.draw.line(s, (20, 20, 30), P(42, 16), P(56, 16), R(2))
        pygame.draw.rect(s, (90, 96, 120), (*P(14 + bob, 26), R(22), R(54)), border_radius=R(3))
        pygame.draw.rect(s, (200, 200, 220), (*P(16 + bob, 28), R(18), R(50)), border_radius=R(3))
        pygame.draw.polygon(s, (220, 60, 60), [P(20 + bob, 46), P(30 + bob, 54), P(20 + bob, 62)])
        for x in (40, 54):
            pygame.draw.rect(s, dark, (*P(x, 78), R(8), R(14)))
    elif shape == "imp":  # a drift-imp holding a swapped-out version tag
        pygame.draw.ellipse(s, c, (*P(30, 36), R(36), R(40)))
        pygame.draw.circle(s, c, P(48, 30), R(14))
        pygame.draw.polygon(s, dark, [P(36, 22), P(32, 6), P(42, 18)])
        pygame.draw.polygon(s, dark, [P(60, 22), P(64, 6), P(54, 18)])
        pygame.draw.circle(s, (255, 240, 120), P(43, 29), R(3))
        pygame.draw.circle(s, (255, 240, 120), P(54, 29), R(3))
        pygame.draw.arc(s, dark, (*P(40, 30), R(16), R(10)), 3.4, 6.0, R(2))
        pygame.draw.rect(s, (246, 236, 206), (*P(64, 44 - bob), R(26), R(12)))
        pygame.draw.line(s, (200, 60, 60), P(66, 50 - bob), P(86, 50 - bob), R(2))
        for x in (38, 54):
            pygame.draw.line(s, dark, P(x, 74), P(x - 2, 90), R(4))
    elif shape == "whale":  # the bloat-whale: a huge round body stuffed with layers
        pygame.draw.ellipse(s, dark, (*P(6, 26), R(80), R(58)))
        pygame.draw.ellipse(s, c, (*P(8, 24), R(76), R(54)))
        for i in range(4):
            pygame.draw.line(s, light, P(22, 40 + i * 9), P(70, 40 + i * 9), R(2))
        pygame.draw.polygon(s, c, [P(80, 48), P(94, 30 + bob), P(94, 66 - bob)])
        pygame.draw.circle(s, (20, 20, 30), P(24, 40), R(4))
        pygame.draw.arc(s, dark, (*P(10, 50), R(24), R(12)), 3.4, 6.0, R(2))
        for k in range(3):
            pygame.draw.circle(s, (180, 220, 250), P(30 + k * 6, 16 - k * 5 - bob), R(2 + k))
    elif shape == "rat":  # the root-rat, wearing a tiny crown
        pygame.draw.ellipse(s, c, (*P(22, 46), R(52), R(34)))
        pygame.draw.circle(s, c, P(28, 50), R(14))
        pygame.draw.circle(s, light, P(22, 38), R(6))
        pygame.draw.circle(s, (240, 60, 60), P(22, 50), R(3))
        pygame.draw.circle(s, (250, 170, 170), P(14, 56), R(3))
        pygame.draw.line(s, (220, 160, 160), P(72, 64), P(92, 50 - bob * 2), R(3))
        pygame.draw.polygon(s, (240, 200, 60), [P(20, 36), P(22, 26), P(28, 32), P(32, 24), P(36, 32), P(38, 36)])
        for x in (34, 60):
            pygame.draw.line(s, dark, P(x, 78), P(x, 88), R(4))
    elif shape == "mimic":  # a crate that's really a mouth, stencilled LATEST
        pygame.draw.rect(s, dark, (*P(14, 40), R(68), R(46)))
        pygame.draw.rect(s, c, (*P(16, 42), R(64), R(42)))
        for x in range(20, 80, 10):
            pygame.draw.line(s, dark, P(x, 44), P(x, 82), R(1))
        lid = 10 if frame % 2 else 4
        pygame.draw.polygon(s, c, [P(14, 40), P(82, 40), P(78, 40 - lid * 2), P(18, 40 - lid * 2)])
        for x in range(20, 78, 8):
            pygame.draw.polygon(s, (250, 250, 240), [P(x, 40), P(x + 4, 40), P(x + 2, 46)])
        pygame.draw.circle(s, (240, 220, 80), P(36, 30 - lid), R(4))
        pygame.draw.circle(s, (240, 220, 80), P(60, 30 - lid), R(4))
        pygame.draw.rect(s, (250, 250, 240), (*P(30, 60), R(36), R(10)))
        pygame.draw.line(s, dark, P(34, 65), P(62, 65), R(2))
    elif shape == "conveyor":  # the Broken Conveyor: a jammed belt-titan, a red lamp for a head
        pygame.draw.rect(s, dark, (*P(8, 58), R(80), R(20)), border_radius=R(10))
        pygame.draw.rect(s, (60, 60, 68), (*P(10, 60), R(76), R(16)), border_radius=R(8))
        for i in range(6):
            x = 14 + ((i * 13 + frame * 3) % 70)
            pygame.draw.line(s, (120, 120, 130), P(x, 62), P(x - 3, 74), R(2))
        for x in (18, 78):
            pygame.draw.circle(s, (150, 150, 160), P(x, 68), R(6))
        pygame.draw.rect(s, dark, (*P(30, 18), R(36), R(42)))
        pygame.draw.rect(s, c, (*P(32, 20), R(32), R(38)))
        pygame.draw.circle(s, (40, 20, 20), P(48, 14), R(10))
        pygame.draw.circle(s, (255, 70, 50) if frame % 2 else (170, 40, 30), P(48, 14), R(7))
        for i, col in enumerate([(176, 70, 52), (52, 110, 160), (210, 160, 60)]):
            pygame.draw.rect(s, col, (*P(14 + i * 26, 46 - (i % 2) * 6 - bob), R(14), R(12)))
        pygame.draw.line(s, (250, 200, 60), P(64, 30), P(86, 12), R(3))
        pygame.draw.circle(s, (250, 200, 60), P(88, 10), R(4))
        pygame.draw.line(s, light, P(36, 26), P(36, 50), R(2))
    elif shape == "stacker":  # a crate-golem: a tower of crates, only the top one has an eye
        for i in range(4):
            w = 40 - i * 4
            x, y = 48 - w // 2 + (bob if i == 3 else 0), 76 - i * 16
            pygame.draw.rect(s, dark, (*P(x - 2, y - 2), R(w + 4), R(16)))
            pygame.draw.rect(s, c if i % 2 == 0 else light, (*P(x, y), R(w), R(12)))
            pygame.draw.line(s, dark, P(x + w // 2, y), P(x + w // 2, y + 12), R(2))
        pygame.draw.circle(s, (250, 230, 120), P(48, 34), R(4))
        pygame.draw.circle(s, (40, 20, 10), P(49, 34), R(2))
        for side in (-1, 1):
            pygame.draw.line(s, dark, P(48 + side * 20, 62), P(48 + side * 34, 50 - bob), R(4))
    elif shape == "camel":  # a queue-camel: humped, haughty, with a numbered ticket in its mouth
        pygame.draw.ellipse(s, dark, (*P(16, 42), R(60), R(30)))
        pygame.draw.ellipse(s, c, (*P(18, 44), R(56), R(26)))
        for hx in (32, 52):
            pygame.draw.ellipse(s, c, (*P(hx - 10, 30), R(20), R(22)))
        pygame.draw.ellipse(s, light, (*P(26, 34), R(10), R(8)))
        for lx in (24, 34, 58, 66):
            pygame.draw.line(s, dark, P(lx, 68), P(lx, 90), R(4))
        pygame.draw.line(s, c, P(72, 52), P(80, 24), R(8))
        pygame.draw.ellipse(s, c, (*P(74, 16), R(18), R(12)))
        pygame.draw.circle(s, (20, 14, 10), P(84, 20), R(2))
        pygame.draw.rect(s, (240, 236, 220), (*P(90, 22), R(8), R(6)))
        pygame.draw.line(s, (180, 60, 50), P(91, 25), P(96, 25), R(1))
    elif shape == "hourglass":  # a sand-sentinel: an hourglass with arms, halving its own sand
        pygame.draw.rect(s, dark, (*P(24, 10), R(48), R(8)))
        pygame.draw.rect(s, dark, (*P(24, 82), R(48), R(8)))
        for x in (26, 66):
            pygame.draw.rect(s, (130, 90, 52), (*P(x, 18), R(4), R(64)))
        pygame.draw.polygon(s, (180, 214, 232), [P(32, 18), P(64, 18), P(51, 50), P(64, 82), P(32, 82), P(45, 50)])
        top = 12 - (frame % 2) * 2
        pygame.draw.polygon(s, c, [P(38, 34 - top), P(58, 34 - top), P(48, 48)])
        pygame.draw.polygon(s, c, [P(36, 80), P(60, 80), P(48, 66 - top)])
        pygame.draw.line(s, c, P(48, 48), P(48, 78), R(1))
        for side in (-1, 1):
            pygame.draw.line(s, dark, P(48 + side * 22, 50), P(48 + side * 40, 38 + bob), R(4))
        pygame.draw.circle(s, (90, 210, 230), P(48, 14), R(3))
    elif shape == "oracle":  # the Oracle's Ledger: a vast open book with an eye in its spine and pages in a storm
        for i in range(6):  # loose pages, whirling
            a = i * math.pi / 3 + frame * 0.5
            x, y = 48 + 40 * math.cos(a), 46 + 26 * math.sin(a)
            pygame.draw.rect(s, (240, 232, 206), (*P(int(x) - 4, int(y) - 3), R(9), R(7)))
            pygame.draw.line(s, (150, 120, 90), P(int(x) - 2, int(y)), P(int(x) + 3, int(y)))
        pygame.draw.polygon(s, dark, [P(10, 34), P(48, 26), P(86, 34), P(86, 76), P(48, 70), P(10, 76)])
        pygame.draw.polygon(s, (244, 236, 210), [P(14, 36), P(46, 30), P(46, 68), P(14, 72)])
        pygame.draw.polygon(s, (232, 222, 192), [P(50, 30), P(82, 36), P(82, 72), P(50, 68)])
        for k in range(5):  # columns of arrivals, out of order
            y = 38 + k * 6
            pygame.draw.line(s, (120, 100, 70), P(18, y + 1), P(18 + 6 + (k * 7) % 20, y), R(1))
            pygame.draw.line(s, (120, 100, 70), P(54, y), P(54 + 6 + (k * 11) % 20, y + 1), R(1))
        pygame.draw.rect(s, c, (*P(44, 26), R(8), R(46)))
        pygame.draw.ellipse(s, (250, 246, 230), (*P(41, 40), R(14), R(10)))
        pygame.draw.circle(s, (200, 60, 40) if frame % 2 else (240, 120, 40), P(48, 45), R(3))
        pygame.draw.circle(s, (20, 10, 10), P(48, 45), R(1))
    elif shape == "fleet":  # the Burning Fleet: three hulls lashed together, sails alight
        for i, (x, y, w) in enumerate([(6, 58, 40), (50, 60, 40), (24, 48, 48)]):
            pygame.draw.polygon(s, dark, [P(x, y), P(x + w, y), P(x + w - 6, y + 16), P(x + 6, y + 16)])
            pygame.draw.polygon(s, c, [P(x + 2, y + 1), P(x + w - 2, y + 1), P(x + w - 7, y + 13), P(x + 7, y + 13)])
            mx = x + w // 2
            pygame.draw.line(s, (60, 40, 30), P(mx, y), P(mx, y - 34 + i * 4), R(2))
            pygame.draw.polygon(s, (230, 220, 200), [P(mx + 1, y - 32 + i * 4), P(mx + 14, y - 20 + i * 4),
                                                     P(mx + 1, y - 10 + i * 4)])
            for k in range(3):  # flames licking up the sail
                fx = mx + 3 + k * 4
                fy = y - 14 + i * 4 - ((frame + k + i) % 3) * 2
                pygame.draw.polygon(s, (255, 120, 40), [P(fx - 3, fy + 8), P(fx, fy - 2), P(fx + 3, fy + 8)])
                pygame.draw.polygon(s, (255, 220, 90), [P(fx - 1, fy + 8), P(fx, fy + 3), P(fx + 1, fy + 8)])
        for x in range(4, 92, 9):  # the sea at the waterline
            pygame.draw.line(s, (90, 150, 200), P(x, 78), P(x + 5, 78), R(2))
        pygame.draw.circle(s, (255, 70, 50) if frame % 2 else (170, 40, 30), P(48, 40), R(4))
    elif shape == "reaper":  # the Oom Reaper: a hooded harvester with a scythe and a ledger of pages it took
        pygame.draw.polygon(s, dark, [P(26, 88), P(34, 30), P(48, 12), P(62, 30), P(70, 88)])
        pygame.draw.polygon(s, c, [P(30, 86), P(37, 32), P(48, 16), P(59, 32), P(66, 86)])
        pygame.draw.ellipse(s, (14, 10, 18), (*P(38, 26), R(20), R(22)))
        glow = (120, 255, 160) if frame % 2 else (70, 190, 110)
        pygame.draw.circle(s, glow, P(44, 36), R(3))
        pygame.draw.circle(s, glow, P(52, 36), R(3))
        pygame.draw.line(s, (110, 84, 60), P(76, 90), P(80, 18 + bob), R(3))
        pygame.draw.arc(s, (220, 226, 236), (*P(50, 8 + bob), R(44), R(30)), 0.2, 2.6, R(4))
        for i in range(4):  # pages of memory it has reaped, drifting around it
            x, y = 12 + i * 6, 40 + ((i * 9 + frame * 3) % 30)
            pygame.draw.rect(s, (230, 236, 220), (*P(x, y), R(9), R(7)))
            pygame.draw.line(s, (120, 180, 130), P(x + 1, y + 3), P(x + 7, y + 3))
    elif shape == "cascade":  # the Cascade: a tower of failing servers toppling into one another
        for i in range(5):
            x, y = 10 + i * 15, 64 - i * 10
            tilt = (4 - i) * 3 + (bob if i == 4 else 0)
            pts = [P(x, y), P(x + 20, y - 4 + tilt // 3), P(x + 22, y + 22), P(x + 2, y + 26)]
            pygame.draw.polygon(s, dark, pts)
            pygame.draw.polygon(s, c, [P(x + 2, y + 2), P(x + 18, y - 1 + tilt // 3), P(x + 20, y + 20), P(x + 3, y + 23)])
            for k in range(3):
                lamp = (255, 70, 50) if (i + k + frame) % 3 == 0 else (250, 200, 60) if i < 3 else (90, 220, 120)
                pygame.draw.circle(s, lamp, P(x + 6 + k * 5, y + 8), R(2))
        for x in range(8, 90, 12):  # sparks where they strike
            pygame.draw.line(s, (255, 230, 120), P(x, 86), P(x + 4, 80 - (x + frame * 5) % 8), R(1))
    else:
        pygame.draw.ellipse(s, c, (*P(14, 30), R(68), R(56)))
        pygame.draw.circle(s, (20, 20, 20), P(38, 54), R(5))
        pygame.draw.circle(s, (20, 20, 20), P(58, 54), R(5))
    return s


def enemy(shape: str, color, size: int = 96, frame: int = 0) -> pygame.Surface:
    key = ("enemy", shape, tuple(color), size, frame % 2)
    if key not in _cache:
        _cache[key] = pixelize(_enemy_raw(shape, color, size, frame))
    return _cache[key]
