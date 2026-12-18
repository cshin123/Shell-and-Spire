"""Bust portraits (for concept art and dialogue), painted from a character's Design.

Drawn on a 48x48 low-res canvas with shapes, outlined, then scaled up with hard
edges so they share the game's pixel look.
"""
from __future__ import annotations

import pygame

from .art import outlined
from .pixel import Design, shade

S = 48  # low-res canvas


def _e(s, col, rect):
    pygame.draw.ellipse(s, col, pygame.Rect(rect))


def _r(s, col, rect):
    s.fill(col, pygame.Rect(rect))


def _poly(s, col, pts):
    pygame.draw.polygon(s, col, pts)


def _hair_back(s, d: Design):
    h, H = d.hair, shade(d.hair, 0.68)
    st = d.hair_style
    if st == "long":
        _r(s, H, (10, 16, 28, 30))
        _e(s, h, (10, 6, 28, 30))
        _r(s, h, (10, 20, 8, 24))
    elif st == "bob":
        _e(s, H, (10, 7, 28, 28))
        _r(s, h, (10, 18, 7, 14))
        _r(s, H, (31, 18, 7, 14))
    elif st == "braid":
        _e(s, H, (11, 6, 26, 26))
    elif st == "pigtails":
        for x in (4, 34):
            _e(s, h, (x, 18, 10, 14))
            _e(s, H, (x + 3, 24, 6, 8))
            _r(s, d.hat_color, (x + 3, 17, 4, 3))


def _face(s, d: Design):
    sk, SK = d.skin, shade(d.skin, 0.82)
    _r(s, SK, (20, 30, 8, 9))           # neck
    _e(s, sk, (11, 21, 5, 7))           # ears
    _e(s, SK, (32, 21, 5, 7))
    _e(s, SK, (13, 8, 22, 28))          # face shadow
    _e(s, sk, (13, 8, 20, 27))          # face light
    # eyes
    iris = shade(d.hair, 0.5) if d.hair_style != "bald" else (60, 90, 130)
    for x in (17, 26):
        _r(s, (250, 250, 255), (x, 21, 5, 4))
        _r(s, iris, (x + 1, 21, 3, 4))
        _r(s, (20, 16, 30), (x + 2, 22, 1, 2))
        s.set_at((x + 1, 21), (255, 255, 255))
        _r(s, shade(d.hair, 0.55), (x - 1, 19, 6, 1))   # brow
    _r(s, SK, (23, 26, 2, 2))           # nose
    _r(s, shade(d.skin, 0.62), (21, 31, 6, 1))           # mouth
    _r(s, (240, 150, 140) if d.build != "wide" else SK, (15, 27, 3, 1))  # blush
    _r(s, (240, 150, 140) if d.build != "wide" else SK, (30, 27, 3, 1))


def _hair_front(s, d: Design):
    h, H = d.hair, shade(d.hair, 0.68)
    st = d.hair_style
    if st == "bald":
        s.set_at((19, 11), (255, 255, 255))
        _r(s, (255, 255, 255), (18, 12, 3, 1))
        _r(s, h, (11, 17, 3, 6))
        _r(s, H, (34, 17, 3, 6))
        return
    _e(s, h, (11, 5, 26, 16))
    _r(s, H, (28, 8, 8, 10))
    if st == "spiky":
        for pts in ([(12, 12), (8, 2), (18, 8)], [(16, 8), (17, -2), (24, 6)], [(22, 6), (28, -3), (30, 7)],
                    [(28, 8), (38, 0), (36, 13)], [(33, 12), (42, 10), (36, 19)], [(13, 14), (5, 12), (12, 20)]):
            _poly(s, h, pts)
        for x in (15, 20, 25, 30):
            _poly(s, h if x < 28 else H, [(x - 3, 14), (x + 3, 14), (x, 20)])
    elif st in ("long", "bob", "braid"):
        _poly(s, h, [(12, 18), (14, 10), (30, 9), (36, 18), (30, 13), (24, 16), (20, 13)])
    elif st == "pigtails":
        _r(s, h, (13, 12, 22, 4))
        for x in (16, 22, 28):
            _poly(s, h, [(x - 3, 15), (x + 3, 15), (x, 18)])
    elif st == "bun":
        _e(s, h, (17, -1, 14, 10))
        _e(s, H, (24, 1, 6, 6))
    else:  # short
        _poly(s, h, [(12, 18), (14, 10), (34, 10), (36, 16), (28, 13), (20, 15)])
    if st == "braid":
        for i in range(5):
            _e(s, h if i % 2 == 0 else H, (32, 26 + i * 4, 6, 5))
        _r(s, d.hat_color, (33, 46, 4, 2))


def _clothes(s, d: Design):
    c, C = d.cloth, shade(d.cloth, 0.66)
    _e(s, c, (4, 36, 40, 24))
    _r(s, C, (30, 40, 14, 8))
    o = d.outfit
    if o in ("tunic", "dress"):
        _poly(s, d.accent, [(19, 37), (24, 44), (29, 37), (27, 37), (24, 41), (21, 37)])
    elif o == "vest":
        _poly(s, d.cloth2, [(18, 37), (30, 37), (27, 48), (21, 48)])
        s.set_at((24, 42), d.accent)
        s.set_at((24, 45), d.accent)
    elif o == "apron":
        _r(s, (245, 245, 240), (17, 40, 14, 8))
        _r(s, d.accent, (17, 40, 14, 1))
    elif o == "coat":
        _poly(s, d.cloth2, [(20, 37), (28, 37), (24, 48)])
        _poly(s, d.accent, [(16, 37), (20, 37), (22, 44)])
        _poly(s, d.accent, [(32, 37), (28, 37), (26, 44)])
    elif o == "robe":
        _poly(s, d.accent, [(18, 37), (24, 46), (30, 37), (28, 37), (24, 43), (20, 37)])
        _r(s, d.accent, (23, 44, 2, 4))
    elif o == "cloak":
        _e(s, C, (2, 38, 44, 22))
        _e(s, c, (4, 37, 36, 20))
        _e(s, d.accent, (21, 38, 6, 5))
        _e(s, d.glow, (22, 39, 4, 3))


def _hat(s, d: Design):
    x, X = d.hat_color, shade(d.hat_color, 0.68)
    if d.hat == "wizard":
        _poly(s, x, [(14, 9), (30, -2), (40, -6), (34, 9)])
        _poly(s, X, [(28, 9), (34, 2), (40, -6), (35, 9)])
        _e(s, x, (4, 6, 40, 8))
        _e(s, X, (4, 10, 40, 4))
        _r(s, d.accent, (14, 7, 21, 2))
        _r(s, d.glow, (22, 6, 3, 3))
    elif d.hat == "turban":
        _e(s, x, (10, 1, 28, 15))
        _e(s, X, (12, 8, 24, 8))
        _poly(s, (250, 245, 230), [(12, 6), (36, 4), (34, 8), (14, 10)])
        _e(s, d.glow, (21, 6, 6, 6))
        s.set_at((22, 7), (255, 255, 255))
    elif d.hat == "bandana":
        _e(s, x, (11, 5, 26, 13))
        _r(s, X, (12, 13, 24, 3))
        _poly(s, x, [(35, 13), (43, 12), (40, 18)])
        _poly(s, X, [(35, 14), (42, 20), (37, 21)])
        for px, py in ((16, 8), (24, 7), (30, 10)):
            s.set_at((px, py), (240, 240, 250))
    elif d.hat == "hood":
        _e(s, x, (7, 2, 34, 36))
    elif d.hat == "circlet":
        _r(s, d.accent, (13, 14, 22, 2))
        _e(s, d.glow, (21, 12, 6, 5))
        s.set_at((22, 13), (255, 255, 255))
        for lx in (14, 32):  # little leaves
            _e(s, (110, 190, 90), (lx - 2, 12, 5, 3))


def _extras(s, d: Design):
    ex = d.extras
    if "glasses" in ex:
        for x in (16, 25):
            pygame.draw.rect(s, (60, 50, 60), (x, 20, 7, 6), 1)
        _r(s, (60, 50, 60), (23, 22, 2, 1))
        s.set_at((17, 21), (255, 255, 255))
        s.set_at((26, 21), (255, 255, 255))
    if "mustache" in ex:
        _e(s, d.hair, (16, 27, 8, 4))
        _e(s, shade(d.hair, 0.8), (24, 27, 8, 4))
    if "beard" in ex:
        _poly(s, d.hair, [(14, 25), (17, 33), (24, 40), (31, 33), (34, 25), (30, 30), (18, 30)])
        _r(s, shade(d.skin, 0.62), (21, 31, 6, 1))
        _e(s, shade(d.hair, 0.8), (18, 27, 12, 4))
    if "scarf" in ex:
        _e(s, d.hat_color, (13, 34, 22, 7))
        _poly(s, shade(d.hat_color, 0.68), [(30, 38), (40, 46), (34, 48), (28, 41)])
    if "pack" in ex:
        _r(s, (104, 66, 36), (12, 38, 3, 10))
        _r(s, (104, 66, 36), (33, 38, 3, 10))
        _e(s, (150, 98, 54), (36, 30, 12, 14))
    if "staff" in ex:
        _r(s, (150, 98, 54), (43, 14, 3, 34))
        _e(s, d.glow, (41, 8, 7, 7))
        s.set_at((43, 10), (255, 255, 255))
    if "lantern" in ex:
        _r(s, (140, 144, 166), (4, 34, 1, 3))
        _r(s, d.accent, (1, 37, 8, 2))
        _r(s, d.glow, (2, 39, 6, 6))
        _r(s, d.accent, (1, 45, 8, 2))
    if "hammer" in ex:
        _r(s, (150, 98, 54), (42, 22, 3, 26))
        _r(s, (200, 204, 220), (37, 17, 13, 7))
        _r(s, (140, 144, 166), (37, 22, 13, 2))
    if "book" in ex:
        _r(s, d.hat_color, (6, 39, 12, 9))
        _r(s, (250, 245, 230), (7, 46, 10, 2))
        _r(s, d.accent, (11, 39, 2, 9))
    if "sword" in ex:
        _r(s, (226, 228, 240), (40, 26, 3, 22))
        _r(s, d.accent, (37, 36, 9, 2))
        _r(s, (104, 66, 36), (40, 38, 3, 4))


def portrait(d: Design, scale: int = 4, background=None) -> pygame.Surface:
    s = pygame.Surface((S, S), pygame.SRCALPHA)
    _hair_back(s, d)
    if d.hat == "hood":
        _hat(s, d)
    _clothes(s, d)
    _face(s, d)
    _hair_front(s, d)
    if d.hat != "hood":
        _hat(s, d)
    _extras(s, d)
    s = outlined(s)
    out = pygame.Surface(s.get_size(), pygame.SRCALPHA)
    if background:
        top, bot = background
        for y in range(out.get_height()):
            t = y / out.get_height()
            out.fill(tuple(int(a + (b - a) * t) for a, b in zip(top, bot)), (0, y, out.get_width(), 1))
    out.blit(s, (0, 0))
    return pygame.transform.scale(out, (out.get_width() * scale, out.get_height() * scale))
