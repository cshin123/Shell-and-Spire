"""Render character concept-art sheets from the in-game designs.

    python -m tools.concept_art <out_dir>

Writes cast_sheet.png (everyone), one card per character, and a lineup poster.
"""
from __future__ import annotations

import os
import random
import sys

os.environ.setdefault("SDL_VIDEODRIVER", "dummy")

import pygame  # noqa: E402

pygame.init()
pygame.display.set_mode((1, 1))

from game.engine import pixel  # noqa: E402
from game.engine.portrait import portrait  # noqa: E402
from game.engine.ui import window, wrap  # noqa: E402

BIOS = {
    "hero": ("The Warden", "Player character  ·  Warden in training",
             "A young apprentice of Rootholm, sent into the Hollow to mend the Lattice where the "
             "Sundering tore it. Quick to act, still learning to think first. The red scarf was a "
             "parting gift from Thessaly; the short sword is mostly for show. Every command learned "
             "makes the Warden stronger."),
    "maren": ("Maren", "Companion  ·  Root-mage",
              "Hears the old incantations humming inside the stones. The living gem on Maren's staff "
              "glows brighter when a command is right, and dims at a careless one. Dry humor, endless "
              "patience, and the only one who can coax rune doors and rubble out of the way."),
    "thessaly": ("Thessaly", "Mentor  ·  Eldest of the Wardens",
                 "Old enough to remember the world before the Sundering. Thessaly's lantern holds the "
                 "Codex of everything you've learned and the Atlas of what you've mastered. Speaks "
                 "softly, assigns homework anyway."),
    "hollis": ("Hollis", "Innkeeper  ·  Rest & save",
               "Keeps the hearth lit and the beds warm for ten gold a night. Writes every traveler's "
               "journey into a thick ledger, which is how your progress is saved. Has opinions about "
               "soup, and about people who skip breakfast."),
    "ivo": ("Ivo", "Traveling merchant",
            "Has carried the same enormous pack over three mountain passes and refuses to say what's "
            "at the bottom. Sells potions, tonics, hint scrolls, lenses and echoes. The gem in the "
            "turban is real, probably."),
    "wren": ("Wren", "Archivist  ·  Quest giver",
             "Keeper of Rootholm's records and the expedition logs. Wren needs only the first lines of "
             "a log (the rest is terrible poetry) and teaches you to read files without reading all "
             "of them. Ink on every finger, never without the red tome."),
    "bram": ("Bram", "Quarry hand  ·  Quest giver",
             "Strong enough to split stone with one swing, tired enough of doing the same chores to "
             "want them written down once and run forever. Bram's quest is your first taste of "
             "scripting: make a file the Lattice will let you execute."),
    "pell": ("Pell", "Villager",
             "The youngest in Rootholm and the loudest. Pell's gran says the creatures in the Hollow are "
             "made of forgotten words, and if you know the word they fall apart. Pell believes "
             "every bit of it. (So should you.)"),
}

NAME_FONT = pygame.font.SysFont("georgia,timesnewroman,serif", 36, bold=True)
TITLE_FONT = pygame.font.SysFont("georgia,timesnewroman,serif", 64, bold=True)
BODY = pygame.font.SysFont("consolas,dejavusansmono,monospace", 17)
SMALL = pygame.font.SysFont("consolas,dejavusansmono,monospace", 14)
CARD_W, CARD_H = 960, 350


def big_sprite(d, facing, frame, k=3):
    img = pixel.character(d, facing, frame)
    return pygame.transform.scale(img, (img.get_width() * k // 2, img.get_height() * k // 2))


def card(cid: str) -> pygame.Surface:
    d = pixel.CAST[cid]
    name, role, bio = BIOS[cid]
    s = pygame.Surface((CARD_W, CARD_H), pygame.SRCALPHA)
    window(s, (0, 0, CARD_W, CARD_H))
    # portrait in a gold frame
    bg = (pixel.shade(d.cloth, 0.55), pixel.shade(d.cloth, 0.2))
    p = portrait(d, 4, bg)
    pygame.draw.rect(s, (24, 18, 30), (18, 18, p.get_width() + 12, p.get_height() + 12))
    pygame.draw.rect(s, (232, 196, 84), (20, 20, p.get_width() + 8, p.get_height() + 8), 3)
    s.blit(p, (24, 24))
    # palette swatches
    cols = [d.skin, d.hair, d.cloth, d.cloth2, d.accent, d.hat_color, d.boots, d.glow]
    for i, c in enumerate(cols):
        r = pygame.Rect(24 + i * 26, 268, 22, 22)
        pygame.draw.rect(s, c, r)
        pygame.draw.rect(s, (236, 236, 246), r, 1)
    s.blit(SMALL.render("palette", True, (176, 180, 210)), (24, 296))
    # name, role, bio
    x = 260
    s.blit(NAME_FONT.render(name, True, (24, 18, 30)), (x + 2, 18))
    s.blit(NAME_FONT.render(name, True, (255, 255, 255)), (x, 16))
    s.blit(BODY.render(role, True, (255, 226, 130)), (x + 2, 62))
    for i, line in enumerate(wrap(bio, BODY, CARD_W - x - 24)[:5]):
        s.blit(BODY.render(line, True, (236, 238, 250)), (x, 92 + i * 21))
    # turnaround + walk cycle on a little patch of grass
    gy = 206
    pygame.draw.rect(s, (70, 146, 60), (x, gy + 84, CARD_W - x - 22, 10), border_radius=4)
    s.blit(SMALL.render("turnaround", True, (176, 180, 210)), (x, gy + 98))
    for i, f in enumerate(["down", "left", "up", "right"]):
        s.blit(big_sprite(d, f, 0), (x - 10 + i * 74, gy - 8))
    wx = x + 330
    s.blit(SMALL.render("walk cycle", True, (176, 180, 210)), (wx, gy + 98))
    for i in range(4):
        s.blit(big_sprite(d, "left", i), (wx - 10 + i * 74, gy - 8))
    return s


def ink_background(w, h, seed=11):
    bg = pygame.Surface((w // 4, h // 4))
    bw, bh = bg.get_size()
    for y in range(bh):
        t = y / bh
        bg.fill((int(250 - 20 * t), int(248 - 30 * t), int(255 - 10 * t)), (0, y, bw, 1))
    rng = random.Random(seed)
    ink = [(150, 90, 170), (118, 70, 150), (190, 150, 210), (96, 150, 200)]
    import math
    for i in range(14):
        y0, amp, ph, th = rng.randrange(0, bh), rng.randrange(6, 30), rng.random() * 6, rng.randrange(3, 10)
        x0, ln = rng.randrange(-60, bw // 2), rng.randrange(bw // 2, bw + 80)
        for xx in range(x0, min(bw, x0 + ln)):
            u = (xx - x0) / ln
            pygame.draw.circle(bg, ink[i % 4], (xx, int(y0 + amp * math.sin(u * 5 + ph))), max(1, int(th * (1 - u) + 1)))
    wash = pygame.Surface((bw, bh), pygame.SRCALPHA)
    wash.fill((255, 255, 255, 120))
    bg.blit(wash, (0, 0))
    return pygame.transform.scale(bg, (w, h))


def header(surf, text, y):
    for dx, col in ((3, (180, 160, 200)), (0, (30, 22, 40))):
        img = TITLE_FONT.render(text, True, col)
        surf.blit(img, ((surf.get_width() - img.get_width()) // 2 + dx, y + dx))


def main(out: str):
    os.makedirs(out, exist_ok=True)
    ids = list(pixel.CAST)
    # individual cards
    for cid in ids:
        pygame.image.save(card(cid), os.path.join(out, f"concept_{cid}.png"))
    # full cast sheet: 2 columns
    pad = 20
    w = 2 * CARD_W + 3 * pad
    rows = (len(ids) + 1) // 2
    h = 140 + rows * (CARD_H + pad) + pad
    sheet = ink_background(w, h)
    header(sheet, "SHELL & SPIRE  ·  The Cast", 36)
    for i, cid in enumerate(ids):
        sheet.blit(card(cid), (pad + (i % 2) * (CARD_W + pad), 140 + (i // 2) * (CARD_H + pad)))
    pygame.image.save(sheet, os.path.join(out, "cast_sheet.png"))
    # lineup poster: portraits over the ink wash, names beneath
    pw, ph = 1600, 600
    poster = ink_background(pw, ph, seed=4)
    header(poster, "SHELL & SPIRE", 40)
    sub = BODY.render("A Warden's journey through Linux and systems design", True, (60, 44, 80))
    poster.blit(sub, ((pw - sub.get_width()) // 2, 120))
    n = len(ids)
    for i, cid in enumerate(ids):
        d = pixel.CAST[cid]
        p = portrait(d, 3, (pixel.shade(d.cloth, 0.55), pixel.shade(d.cloth, 0.2)))
        x = (pw - n * 190) // 2 + i * 190 + (190 - p.get_width()) // 2
        y = 190 + (20 if i % 2 else 0)
        pygame.draw.rect(poster, (24, 18, 30), (x - 5, y - 5, p.get_width() + 10, p.get_height() + 10))
        pygame.draw.rect(poster, (232, 196, 84), (x - 3, y - 3, p.get_width() + 6, p.get_height() + 6), 2)
        poster.blit(p, (x, y))
        spr = big_sprite(d, "down", 0, 4)
        sy = 190 + 20 + p.get_height() + 24
        poster.blit(spr, (x + p.get_width() // 2 - spr.get_width() // 2, sy))
        nm = BODY.render(BIOS[cid][0], True, (30, 22, 40))
        poster.blit(nm, (x + p.get_width() // 2 - nm.get_width() // 2, sy + spr.get_height() + 4))
    pygame.image.save(poster, os.path.join(out, "cast_poster.png"))
    print("wrote", out)


if __name__ == "__main__":
    main(sys.argv[1] if len(sys.argv) > 1 else "concept_art")
