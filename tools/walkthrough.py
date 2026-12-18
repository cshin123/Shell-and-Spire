"""Record a narrated-by-captions code walkthrough: real source on the left,
the real game running on the right, a live view of the scene stack, and the
game's own generative music underneath.

    python -m tools.walkthrough walkthrough.mp4

Code is read from the files at record time, so the video always matches the
code. Needs `imageio-ffmpeg` for the bundled ffmpeg.
"""
from __future__ import annotations

import keyword
import os
import random
import re
import subprocess
import sys
import tempfile
import time as _time
import wave

os.environ.setdefault("SDL_VIDEODRIVER", "dummy")
os.environ.setdefault("SDL_AUDIODRIVER", "dummy")
os.environ.setdefault("SHELL_SPIRE_HOME", tempfile.mkdtemp(prefix="ss_walk_"))

import numpy as np  # noqa: E402
import pygame  # noqa: E402

from game import config as C  # noqa: E402
from game import saveio  # noqa: E402
from game.engine import music as composer  # noqa: E402
from game.engine import pixel  # noqa: E402
from game.scenes.battle import BattleScene  # noqa: E402
from game.scenes.challenge import ChallengeScene  # noqa: E402
from game.scenes.common import ChoiceScene, DialogueScene, LessonScene  # noqa: E402
from game.scenes.explore import ExploreScene  # noqa: E402
from game.state import Member  # noqa: E402
from tests.driver import Driver  # noqa: E402

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
FPS = 30
W, H = 1280, 720

NAVY = (20, 24, 61)
PANEL = (13, 16, 48)
BLUE = (58, 68, 196)
PAPER = (244, 241, 232)
MIST = (201, 206, 242)
GOLD = (242, 193, 78)
DIM = (140, 147, 201)
GREEN = (155, 227, 180)
CORAL = (255, 156, 138)

CODE_RECT = pygame.Rect(48, 118, 640, 474)
WIDE_RECT = pygame.Rect(48, 118, 1184, 474)
GAME_RECT = pygame.Rect(712, 118, 520, 293)
SIDE_RECT = pygame.Rect(712, 427, 520, 165)
RIGHT_RECT = pygame.Rect(712, 118, 520, 474)


class Cut(Exception):
    pass


# ---------------------------------------------------------------- fonts
class F:
    @classmethod
    def init(cls):
        cls.code = pygame.font.SysFont("consolas", 17)
        cls.code_b = pygame.font.SysFont("consolas", 17, bold=True)
        cls.eyebrow = pygame.font.SysFont("consolas", 17, bold=True)
        cls.title = pygame.font.SysFont("segoeui", 38, bold=True)
        cls.big = pygame.font.SysFont("segoeui", 64, bold=True)
        cls.text = pygame.font.SysFont("segoeui", 24)
        cls.text_b = pygame.font.SysFont("segoeui", 24, bold=True)
        cls.small = pygame.font.SysFont("segoeui", 19)
        cls.label = pygame.font.SysFont("consolas", 18, bold=True)


def wrap(text: str, font, width: int) -> list[str]:
    out, cur = [], ""
    for w in text.split():
        t = (cur + " " + w).strip()
        if font.size(t)[0] > width and cur:
            out.append(cur)
            cur = w
        else:
            cur = t
    if cur:
        out.append(cur)
    return out


def frame_box(surf, rect, border=PAPER, fill=PANEL, radius=10, width=3):
    pygame.draw.rect(surf, fill, rect, border_radius=radius)
    pygame.draw.rect(surf, border, rect, width, border_radius=radius)


# ---------------------------------------------------------------- code view
PY_KW = set(keyword.kwlist) | {"self", "True", "False", "None"}
TOKEN = re.compile(r"(#.*$)|(\"(?:[^\"\\]|\\.)*\"|'(?:[^'\\]|\\.)*')|(\b\d+(?:\.\d+)?\b)|([A-Za-z_]\w*)|(\s+)|(.)")


def color_spans(line: str, lang: str):
    """Very small highlighter: yields (text, colour) pieces."""
    if lang == "yaml":
        m = re.match(r"^(\s*-?\s*)([\w.]+)(:)(.*)$", line)
        if line.strip().startswith("#"):
            yield line, DIM
        elif m:
            yield m.group(1), MIST
            yield m.group(2), GOLD
            yield m.group(3), MIST
            yield m.group(4), GREEN if '"' in m.group(4) or "[" in m.group(4) else PAPER
        else:
            yield line, PAPER
        return
    prev = ""
    for m in TOKEN.finditer(line):
        com, s, num, word, ws, other = m.groups()
        if com:
            yield com, DIM
        elif s:
            yield s, GREEN
        elif num:
            yield num, CORAL
        elif word:
            if word in PY_KW:
                yield word, GOLD
            elif prev in ("def", "class"):
                yield word, (120, 200, 255)
            else:
                yield word, PAPER
            prev = word
        elif ws:
            yield ws, PAPER
        else:
            yield other, MIST


class CodeView:
    def __init__(self, rel: str, start: str, count: int, lang: str = "py", skip: int = 0):
        self.rel = rel
        with open(os.path.join(ROOT, rel), encoding="utf-8") as fh:
            lines = fh.read().split("\n")
        idx = [i for i, ln in enumerate(lines) if start in ln][skip]
        self.first = idx + 1  # 1-based line number
        self.lines = lines[idx: idx + count]
        self.lang = lang
        self.hl: tuple[int, int] | None = None
        self.band_y = None
        self.band_h = None
        self.scroll = 0.0

    def find(self, pat: str, after: int = 0) -> int:
        for i in range(after, len(self.lines)):
            if pat in self.lines[i]:
                return i
        raise KeyError(f"{pat!r} not in {self.rel} snippet")

    def mark(self, a: str | None, b: str | None = None):
        if a is None:
            self.hl = None
            return
        i = self.find(a)
        j = self.find(b, i) if b else i
        self.hl = (i, j)

    def draw(self, surf, rect: pygame.Rect):
        frame_box(surf, rect, border=BLUE)
        tab = F.label.render(self.rel, True, GOLD)
        pygame.draw.rect(surf, BLUE, (rect.x, rect.y, tab.get_width() + 28, 30), border_top_left_radius=10,
                         border_bottom_right_radius=10)
        surf.blit(tab, (rect.x + 14, rect.y + 5))
        lh = 23
        top = rect.y + 42
        visible = (rect.h - 54) // lh
        # scroll so the highlight sits in view
        target = 0.0
        if self.hl and len(self.lines) > visible:
            mid = (self.hl[0] + self.hl[1]) / 2
            target = max(0.0, min(len(self.lines) - visible, mid - visible / 2 + 0.5))
        self.scroll += (target - self.scroll) * 0.18
        clip = surf.get_clip()
        surf.set_clip(pygame.Rect(rect.x + 3, top - 4, rect.w - 6, visible * lh + 8))
        if self.hl:
            ty = top + (self.hl[0] - self.scroll) * lh - 2
            th = (self.hl[1] - self.hl[0] + 1) * lh + 2
            if self.band_y is None:
                self.band_y, self.band_h = ty, th
            self.band_y += (ty - self.band_y) * 0.25
            self.band_h += (th - self.band_h) * 0.25
            band = pygame.Surface((rect.w - 10, int(self.band_h)), pygame.SRCALPHA)
            band.fill((242, 193, 78, 46))
            surf.blit(band, (rect.x + 5, int(self.band_y)))
            pygame.draw.rect(surf, GOLD, (rect.x + 5, int(self.band_y), 4, int(self.band_h)))
        else:
            self.band_y = None
        gutter = 46
        maxw = rect.w - gutter - 24
        for i, ln in enumerate(self.lines):
            y = top + (i - self.scroll) * lh
            if y < top - lh or y > top + visible * lh:
                continue
            n = F.code.render(str(self.first + i), True, (86, 92, 150))
            surf.blit(n, (rect.x + gutter - 8 - n.get_width(), y))
            x = rect.x + gutter + 4
            for text, col in color_spans(ln, self.lang):
                img = F.code.render(text, True, col)
                if x + img.get_width() > rect.x + gutter + 4 + maxw:
                    surf.blit(F.code.render("…", True, DIM), (x, y))
                    break
                surf.blit(img, (x, y))
                x += img.get_width()
        surf.set_clip(clip)


# ---------------------------------------------------------------- the recorder
class Walk(Driver):
    def __init__(self, pipe):
        self.pipe = pipe
        self.recording = False
        self.frames = 0
        self.sub = 0
        self.every = 2           # game ticks per video frame (raise to fast-forward)
        self.eyebrow = ""
        self.title = ""
        self.chapter = 0
        self.code: CodeView | None = None
        self.layout = "split"    # split | wide | right | card
        self.side = "stack"      # what fills the panel under the game: stack | none
        self.right = None        # callable(surf, rect, t) for custom right panels
        self.card = None         # callable(surf, t) for full-frame cards
        self.caption = ""
        self.caption_t = 0
        self.fade = 0
        self.fade_i = 0
        self.local = 0           # frames since the chapter started
        self.music_samples = None
        super().__init__()

    # game clock -> video frames
    def tick(self, frames: int = 1, events=None):
        for i in range(frames):
            self.app.step(1 / 60, events if i == 0 and events else [])
            self.sub += 1
            if self.recording and self.sub % self.every == 0:
                self.write_frame()

    @property
    def t(self):
        return self.frames / FPS

    def write_frame(self):
        surf = pygame.Surface((W, H))
        surf.fill(NAVY)
        self.local += 1
        if self.layout == "card" and self.card:
            self.card(surf, self.local / FPS)
        else:
            self.draw_header(surf)
            if self.layout == "split":
                if self.code:
                    self.code.draw(surf, CODE_RECT)
                self.draw_game(surf, GAME_RECT)
                if self.side == "stack":
                    self.draw_stack(surf, SIDE_RECT)
                elif callable(self.side):
                    self.side(surf, SIDE_RECT, self.local / FPS)
            elif self.layout == "wide":
                if self.code:
                    self.code.draw(surf, WIDE_RECT)
            elif self.layout == "right":
                if self.code:
                    self.code.draw(surf, CODE_RECT)
                if self.right:
                    self.right(surf, RIGHT_RECT, self.local / FPS)
        self.draw_caption(surf)
        if self.fade:
            self.fade_i += 1
            k = min(1.0, self.fade_i / abs(self.fade))
            dark = 1 - k if self.fade > 0 else k
            veil = pygame.Surface((W, H))
            veil.fill(NAVY)
            veil.set_alpha(int(255 * dark))
            surf.blit(veil, (0, 0))
            if self.fade_i >= abs(self.fade) and self.fade > 0:
                self.fade = 0
        self.pipe.write(pygame.image.tobytes(surf, "RGB"))
        self.frames += 1

    def draw_header(self, surf):
        eb = F.eyebrow.render(self.eyebrow.upper(), True, GOLD)
        surf.blit(eb, (48, 28))
        if self.chapter:
            n = F.eyebrow.render(f"{self.chapter:02d} / {CHAPTERS:02d}", True, DIM)
            surf.blit(n, (W - 48 - n.get_width(), 28))
        surf.blit(F.title.render(self.title, True, PAPER), (46, 46))

    def draw_game(self, surf, rect):
        img = pygame.transform.smoothscale(self.app.screen, rect.size)
        surf.blit(img, rect.topleft)
        pygame.draw.rect(surf, PAPER, rect.inflate(6, 6), 3, border_radius=6)

    def draw_stack(self, surf, rect):
        frame_box(surf, rect, border=BLUE)
        surf.blit(F.label.render("app.stack  (live)", True, GOLD), (rect.x + 16, rect.y + 10))
        names = [type(s).__name__ for s in reversed(self.app.stack)]
        y = rect.y + 40
        for i, name in enumerate(names[:4]):
            scene = self.app.stack[-1 - i]
            col = PAPER if i == 0 else MIST
            r = pygame.Rect(rect.x + 16, y, rect.w - 32, 26)
            pygame.draw.rect(surf, (36, 44, 130) if i == 0 else (26, 30, 80), r, border_radius=5)
            if i == 0:
                pygame.draw.rect(surf, GOLD, r, 2, border_radius=5)
            surf.blit(F.code_b.render(name, True, col), (r.x + 10, r.y + 3))
            tag = "top: gets input" if i == 0 else ("transparent" if scene.transparent else "opaque")
            ti = F.code.render(tag, True, GOLD if i == 0 else DIM)
            surf.blit(ti, (r.right - 10 - ti.get_width(), r.y + 3))
            y += 30

    def draw_caption(self, surf):
        if not self.caption:
            return
        self.caption_t += 1
        a = min(1.0, self.caption_t / 8)
        lines = wrap(self.caption, F.text, 1100)
        layer = pygame.Surface((W, 112), pygame.SRCALPHA)
        y = 56 - len(lines) * 16
        for ln in lines:
            img = F.text.render(ln, True, PAPER)
            layer.blit(img, ((W - img.get_width()) // 2, y))
            y += 32
        layer.set_alpha(int(255 * a))
        surf.blit(layer, (0, 606))

    # ---- direction helpers
    def chapter_start(self, n: int, eyebrow: str, title: str, layout="split", code=None, side="stack"):
        self.chapter, self.eyebrow, self.title = n, eyebrow, title
        self.layout, self.code, self.side = layout, code, side
        self.right = None
        self.caption = ""
        self.local = 0
        self.recording = True
        self.fade, self.fade_i = 10, 0

    def fade_out(self, seconds=0.4):
        self.fade, self.fade_i = -int(seconds * FPS), 0
        self.hold(seconds)
        self.fade = 0
        self.caption = ""

    def hold(self, seconds: float):
        self.tick(int(seconds * 60))

    def say(self, text: str, seconds: float = 0.0, mark: str | None = None, to: str | None = None):
        self.caption, self.caption_t = text, 0
        if self.code is not None and mark is not False:
            if mark:
                self.code.mark(mark, to)
        if seconds:
            self.hold(seconds)

    def walk(self, path: str):
        ex = self.explore()
        ex.grace = 10 ** 6
        st = self.app.state
        for ch in path:
            dx, dy = {"U": (0, -1), "D": (0, 1), "L": (-1, 0), "R": (1, 0)}[ch]
            st.facing = {(0, -1): "up", (0, 1): "down", (-1, 0): "left", (1, 0): "right"}[(dx, dy)]
            if ex.map.walkable(st.x + dx, st.y + dy, st):
                ex.moving = (dx, dy, 0.0)
                while ex.moving:
                    self.tick(1)
            else:
                self.tick(6)

    def slow_type(self, s: str, frames: int = 6):
        for ch in s:
            self.tick(frames, [pygame.event.Event(pygame.TEXTINPUT, text=ch)])

    def press(self, key, after: float = 0.0):
        self.key(key)
        if after:
            self.hold(after)


CHAPTERS = 12


# ---------------------------------------------------------------- custom panels
def architecture_card(d: Walk):
    boxes = [  # (label, sub, rect, kind)
        ("main.py -> App", "async loop, scene stack, audio", (440, 128, 400, 74), "gold"),
        ("Scenes", "Title, Explore, Battle, Challenge, Dialogue, Menus", (140, 246, 1000, 74), "blue"),
        ("Learning core", "shell, srs, session, judge", (60, 372, 360, 74), "blue"),
        ("World & state", "world, state, saveio", (460, 372, 360, 74), "blue"),
        ("Presentation", "ui, art, pixel, audio, music", (860, 372, 360, 74), "blue"),
        ("content/*.yaml", "concepts, challenges, maps", (60, 496, 360, 74), "paper"),
        ("Save file (JSON)", "in a cloud-synced folder", (460, 496, 360, 74), "paper"),
        ("pygame window", "640x360, scaled 2x", (860, 496, 360, 74), "paper"),
    ]
    arrows = [((640, 202), (640, 246), 1), ((640, 320), (640, 372), 2), ((240, 346), (240, 372), 2),
              ((1040, 346), (1040, 372), 2), ((240, 446), (240, 496), 5), ((640, 446), (640, 496), 6),
              ((1040, 446), (1040, 496), 7)]
    shown = {"n": 0, "focus": None}

    def draw(surf, t):
        d.draw_header(surf)
        n = shown["n"]
        pygame.draw.line(surf, PAPER, (240, 346), (1040, 346), 3) if n > 2 else None
        for (a, b, need) in arrows:
            if n > need:
                pygame.draw.line(surf, PAPER, a, b, 3)
                pygame.draw.polygon(surf, PAPER, [(b[0] - 7, b[1] - 10), (b[0] + 7, b[1] - 10), b])
        for i, (label, sub, r, kind) in enumerate(boxes):
            if i >= n:
                continue
            rect = pygame.Rect(r)
            fill = {"gold": GOLD, "blue": (40, 48, 160), "paper": PAPER}[kind]
            ink = (27, 30, 51) if kind != "blue" else PAPER
            border = GOLD if shown["focus"] is not None and i in shown["focus"] else (PAPER if kind == "blue" else (27, 30, 51))
            pygame.draw.rect(surf, fill, rect, border_radius=12)
            pygame.draw.rect(surf, border, rect, 4 if border == GOLD else 3, border_radius=12)
            a = F.text_b.render(label, True, ink)
            surf.blit(a, (rect.centerx - a.get_width() // 2, rect.y + 8))
            s = F.small.render(sub, True, ink if kind != "blue" else MIST)
            surf.blit(s, (rect.centerx - s.get_width() // 2, rect.y + 42))

    return draw, shown


def terminal_panel(lines_fn, title="terminal"):
    def draw(surf, rect, t):
        frame_box(surf, rect, border=BLUE, fill=(8, 10, 28))
        surf.blit(F.label.render(title, True, GOLD), (rect.x + 16, rect.y + 10))
        y = rect.y + 44
        for text, col in lines_fn(t):
            for piece in (wrap_code(text, rect.w - 32) if text else [""]):
                surf.blit(F.code.render(piece, True, col), (rect.x + 16, y))
                y += 23
                if y > rect.bottom - 30:
                    return
    return draw


def wrap_code(s: str, width: int) -> list[str]:
    """Word-wrap terminal text; only breaks inside a word that is wider than the panel."""
    out = []
    indent = s[: len(s) - len(s.lstrip(" "))]
    for line in (indent + ln for ln in wrap(s, F.code, width - F.code.size(indent)[0])):
        while F.code.size(line)[0] > width:
            n = max(1, int(len(line) * width / F.code.size(line)[0]))
            out.append(line[:n])
            line = line[n:]
        out.append(line)
    return out or [""]


def wrap_chars(s: str, n: int) -> list[str]:
    return [s[i:i + n] for i in range(0, max(1, len(s)), n)] or [""]


def typed(s: str, t: float, start: float, cps: float = 14) -> str:
    k = int(max(0.0, t - start) * cps)
    return s[:k]


def sprite_panel(order):
    def draw(surf, rect, t):
        frame_box(surf, rect, border=BLUE)
        surf.blit(F.label.render("pixel.character(design, facing, frame)", True, GOLD), (rect.x + 16, rect.y + 10))
        facings = ["down", "left", "up", "right"]
        idx = int(t / 2.2) % len(order)
        cid = order[idx]
        d = pixel.CAST[cid]
        frame = int(t * 4) % 4
        x0 = rect.x + 24
        for i, f in enumerate(facings):
            spr = pixel.character(d, f, frame)
            big = pygame.transform.scale(spr, (spr.get_width() * 2, spr.get_height() * 2))
            surf.blit(big, (x0 + i * 122, rect.y + 70))
            lab = F.code.render(f, True, DIM)
            surf.blit(lab, (x0 + i * 122 + 48 - lab.get_width() // 2, rect.y + 206))
        name = F.text_b.render(cid.capitalize(), True, PAPER)
        surf.blit(name, (rect.x + 24, rect.y + 250))
        meta = f'hair_style="{d.hair_style}", outfit="{d.outfit}"'
        surf.blit(F.code.render(meta, True, MIST), (rect.x + 24, rect.y + 290))
        hat = f'hat="{d.hat}", extras={sorted(d.extras)}'
        for k, piece in enumerate(wrap_chars(hat, 44)):
            surf.blit(F.code.render(piece, True, MIST), (rect.x + 24, rect.y + 316 + 23 * k))
        # palette chips
        for k, col in enumerate([d.skin, d.hair, d.cloth, d.cloth2, d.accent, d.hat_color, d.boots]):
            pygame.draw.rect(surf, col, (rect.x + 24 + k * 44, rect.y + 400, 36, 36), border_radius=6)
            pygame.draw.rect(surf, PAPER, (rect.x + 24 + k * 44, rect.y + 400, 36, 36), 2, border_radius=6)
    return draw


def scope_panel(samples, rate, start_frame_ref):
    def draw(surf, rect, t):
        frame_box(surf, rect, border=BLUE, fill=(8, 10, 28))
        surf.blit(F.label.render("the music you are hearing, live", True, GOLD), (rect.x + 16, rect.y + 10))
        now = start_frame_ref() / FPS
        i0 = int(now * rate)
        win = samples[i0:i0 + 2048]
        if len(win) < 2:
            return
        peak = max(1e-6, float(np.max(np.abs(samples))))
        mid = rect.y + 150
        pts = [(rect.x + 16 + k * (rect.w - 32) / (len(win) - 1), mid - win[k] / peak * 90) for k in range(0, len(win), 4)]
        pygame.draw.lines(surf, GREEN, False, pts, 2)
        # level meter over the last ~second
        seg = samples[max(0, i0 - rate): i0 + 1]
        bars = 40
        if len(seg) > bars:
            chunks = np.array_split(np.abs(seg), bars)
            for k, c in enumerate(chunks):
                h = int(min(1.0, float(c.mean()) / peak * 1.8) * 150)
                pygame.draw.rect(surf, GOLD if k == bars - 1 else BLUE,
                                 (rect.x + 16 + k * ((rect.w - 32) / bars), rect.bottom - 24 - h, (rect.w - 32) / bars - 3, h))
    return draw


# ---------------------------------------------------------------- the script
def record(out_path: str):
    import imageio_ffmpeg
    ffmpeg = imageio_ffmpeg.get_ffmpeg_exe()
    silent = out_path + ".video.mp4"
    proc = subprocess.Popen(
        [ffmpeg, "-y", "-loglevel", "error", "-f", "rawvideo", "-pix_fmt", "rgb24", "-s", f"{W}x{H}",
         "-r", str(FPS), "-i", "-", "-c:v", "libx264", "-preset", "slow", "-crf", "20", "-pix_fmt", "yuv420p",
         silent], stdin=subprocess.PIPE)
    F.init()
    random.seed(11)

    # the bed: the game's own composer, a calm town piece (composed before recording so
    # the music chapter can draw the real waveform in sync)
    print("composing the soundtrack...")
    a, b = composer.compose("town", 21, 150.0), composer.compose("title", 5, 150.0)
    xf = int(3 * composer.RATE)  # crossfade the two pieces
    ramp = np.linspace(0, 1, xf)
    bed = np.concatenate([a[:-xf], a[-xf:] * (1 - ramp) + b[:xf] * ramp, b[xf:]])
    rate = composer.RATE

    d = Walk(proc.stdin)
    d.music_samples = bed

    # ---------------- 0. cold open
    def title_card(surf, t):
        surf.blit(pygame.transform.smoothscale(d.app.screen, (W, H)), (0, 0))
        veil = pygame.Surface((W, H), pygame.SRCALPHA)
        veil.fill((20, 24, 61, 236))
        surf.blit(veil, (0, 0))
        eb = F.eyebrow.render("A CODE TOUR", True, GOLD)
        surf.blit(eb, (W // 2 - eb.get_width() // 2, 230))
        tt = F.big.render("How Shell & Spire works", True, PAPER)
        surf.blit(tt, (W // 2 - tt.get_width() // 2, 262))
        sub = F.text.render("Python + pygame-ce   ·   about 9,200 lines   ·   12 short chapters", True, MIST)
        surf.blit(sub, (W // 2 - sub.get_width() // 2, 360))

    d.layout, d.card = "card", title_card
    d.recording = True
    d.fade, d.fade_i = 24, 0
    d.hold(2.0)
    d.say("Real code from the project, next to the real game running.", 3.4)
    d.fade_out(0.5)

    # ---------------- 1. architecture
    draw_arch, shown = architecture_card(d)
    d.chapter_start(1, "Overview", "Architecture at a glance", layout="card")
    d.card = draw_arch
    d.say("Everything starts in main.py, which creates one App.")
    shown["n"], shown["focus"] = 1, {0}
    d.hold(3.2)
    d.say("The App runs the loop and owns a stack of scenes: title, map, battle, menus.")
    shown["n"], shown["focus"] = 2, {1}
    d.hold(3.6)
    d.say("Scenes lean on three parts: the learning core, the world and saves, and drawing and sound.")
    shown["n"], shown["focus"] = 5, {2, 3, 4}
    d.hold(4.4)
    d.say("Underneath, only three things last: the YAML content, the save file and the window.")
    shown["n"], shown["focus"] = 8, {5, 6, 7}
    d.hold(4.2)
    d.say("The learning code never imports pygame, so it can be tested on its own.")
    shown["focus"] = {2}
    d.hold(3.6)
    d.fade_out()

    # start a game off-camera and set the scene
    d.recording = False
    d.layout, d.card = "split", None
    d.key(pygame.K_RETURN)
    d.advance_until(lambda: isinstance(d.top, ExploreScene) and len(d.app.stack) == 1)
    st = d.app.state
    st.party.append(Member("maren", "Maren", 34, 34, 14, 14, [50, 130, 80]))
    st.set("maren_joined")
    d.teleport("rootholm", 14, 14, "up")
    d.tick(2)

    # ---------------- 2. the loop
    code = CodeView("game/engine/app.py", "def step(self", 33)
    d.chapter_start(2, "Engine  ·  game/engine/app.py", "One loop, sixty times a second", code=code)
    d.say("The whole game is one loop. Here it is, in app.py.", 3.0, "async def run", "await asyncio.sleep")
    d.say("Each pass measures the time since the last frame, capped at a tenth of a second.", 4.0,
          "dt = self.clock", "self.step(min")
    d.say("Key presses go only to the scene on top of the stack.", 3.0, "for e in (pygame", "self.top.handle(e)")
    d.walk("UUL")
    d.say("Then that scene updates, and the music player checks its queue.", 3.4, "self.top.update(dt)", "self.audio.update()")
    d.walk("RR")
    d.say("draw() skips down past see-through scenes, then paints upward.", 4.0, "def draw", "pygame.display.flip")
    d.say("The await lets a future browser build share the thread.", 3.2, "await asyncio.sleep")
    d.fade_out()

    # ---------------- 3. the scene stack
    d.recording = False
    d.teleport("rootholm", 15, 13, "up")
    d.tick(2)
    code = CodeView("game/engine/app.py", "# ----- scene stack", 18)
    d.chapter_start(3, "Engine  ·  the scene stack", "Every screen is a scene on a stack", code=code)
    d.say("Every screen is a Scene. The App keeps them in a list, used as a stack.", 3.6, "def top", "return self.stack[-1]")
    d.say("Talking to Thessaly pushes a DialogueScene on top of the map. Watch the live stack.", 0.6, "def push", "self.stack.append")
    d.walk("U")
    d.interact()
    d.hold(3.8)
    d.say("The map is still there underneath, frozen exactly where you left it.", 3.6, "def push", "self.stack.append")
    for _ in range(3):
        d.press(pygame.K_z, 0.5)
    d.say("Each answer pops a scene; the one below gets resume() and carries on.", 0, "def pop", "self.stack[-1].resume()")
    d.advance_until(lambda: isinstance(d.top, ChoiceScene), limit=40)
    d.hold(1.6)
    d.top.menu.index = len(d.top.menu.items) - 1
    d.press(pygame.K_RETURN, 1.0)
    d.advance_until(lambda: isinstance(d.top, ExploreScene), limit=40)
    d.hold(1.6)
    d.fade_out()

    # ---------------- 4. generator scripts
    d.recording = False
    d.teleport("rootholm", 6, 8, "up")
    d.tick(2)
    code = CodeView("game/scenes/events.py", "def npc_script", 22)
    d.chapter_start(4, "Engine  ·  scenes/events.py + common.py", "Story events are generators", code=code)
    d.say("Story events are Python generators. This one runs every villager.", 3.4, "def npc_script", "action =")
    d.walk("U")
    d.say("Each yield hands over a command: say these lines, or offer this choice.", 0, 'pick = yield ("choice"', "[\"Rest")
    d.interact()
    d.advance_until(lambda: isinstance(d.top, ChoiceScene), limit=10)
    d.hold(3.4)
    d.code = CodeView("game/scenes/common.py", "class Runner", 22)
    d.say("The Runner turns the command into a scene and pushes it.", 3.8, "scene = build_scene", "self.app.push(scene)")
    d.say("When the scene finishes, its result is sent back into the generator.", 3.8, "cmd = self.gen.send(value)")
    d.top.menu.index = 1
    d.press(pygame.K_RETURN, 0.4)
    d.say("So a quest reads top to bottom, like a script, with no callbacks.", 3.4, "def send", "return")
    d.advance_until(lambda: isinstance(d.top, ExploreScene), limit=20)
    d.hold(0.8)
    d.fade_out()

    # ---------------- 5. the fake shell
    d.recording = False
    d.teleport("rootholm", 8, 13, "up")
    d.tick(2)
    d.interact()
    d.advance_until(lambda: isinstance(d.top, ChallengeScene) and d.top.mode == "answer", limit=60)
    d.tick(3)
    code = CodeView("game/learning/shell.py", "def judge_line", 22)
    d.chapter_start(5, "Learning core  ·  game/learning/shell.py", "A Linux shell with no Linux underneath", code=code)
    d.say("Shell challenges run in a fake Linux: a file system made of Python dicts.", 3.6, "def judge_line", '"""')
    ch = d.top.ch
    d.say("What you type really runs, against that file system.", 0, "output, ok = fs.run(line)")
    d.slow_type(ch.data["accepted_examples"][0])
    d.hold(0.6)
    d.key(pygame.K_RETURN)
    d.hold(1.4)
    d.say("Then the world is checked, not your words. Any command that gets there counts.", 4.2,
          "passed, reason = check_state", 'return "correct"')
    d.say("Looking around with ls or cat is a free peek, never a wrong answer.", 3.8, "if not is_output_check(check) and first")
    d.say("Anything else is wrong, with the reason shown so you can learn from it.", 3.4, "if not ok and not reason", 'return "wrong"')
    d.fade_out()

    # ---------------- 6. spaced repetition
    d.recording = False
    d.advance_until(lambda: isinstance(d.top, ExploreScene), limit=60)
    for i, cid in enumerate(d.app.content.concepts):
        card = st.card(cid)
        card.first_seen = card.first_seen or 1.0
        card.graduated = i % 5 != 4
        card.interval_days = [30.0, 12.0, 5.0, 2.0, 0.0][i % 5]
        card.due = _time.time() + card.interval_days * 86400
    d.key(pygame.K_ESCAPE)
    d.top.menu.index = 3
    d.key(pygame.K_RETURN)
    code = CodeView("game/learning/srs.py", "def review", 56)
    d.chapter_start(6, "Learning core  ·  game/learning/srs.py", "Spaced repetition decides what comes back", code=code)
    d.say("Each concept has one card, scheduled like Anki, with a simplified SM-2.", 3.8, "def review", "raise ValueError")
    d.say("A wrong answer: the ease drops and the card comes back in one minute.", 4.2, 'if grade == "again"', "return")
    d.say("Right while learning: one minute, then ten, then it graduates to days.", 4.0, "if card.step > len", "card.due = now + LEARNING_STEPS")
    d.say("After that, every good answer multiplies the gap by the ease.", 3.8, 'if grade == "hard"', "card.due = now + card.interval_days")
    d.say("The gap sets your level. This Atlas screen is drawn straight from it.", 4.2, "def mastery", 'return "Mastered"')
    d.fade_out()
    d.recording = False
    d.key(pygame.K_ESCAPE)
    d.key(pygame.K_ESCAPE)

    # ---------------- 7. content as data
    out = subprocess.run([sys.executable, "-m", "tools.validate_content"], cwd=ROOT, capture_output=True, text=True)
    report = [ln for ln in out.stdout.splitlines() if ln.strip() and not ln.startswith("pygame")]
    code = CodeView("content/regions/linux/tiers/01_foundations/challenges.yaml", "- id: linux.nav.pwd_cd.001", 13, lang="yaml")
    d.chapter_start(7, "Learning core  ·  content/  +  tools/validate_content.py", "Lessons are data, and the data is checked",
                    layout="right", code=code)
    cmd = "$ python -m tools.validate_content"
    t_cmd = 4.0

    def term_lines(t):
        rows = [("# every challenge is plain YAML", DIM), ("", PAPER), (typed(cmd, t, t_cmd), PAPER)]
        if t > t_cmd + len(cmd) / 14 + 0.6:
            rows += [(ln, GREEN if "OK" in ln else MIST) for ln in report]
            rows += [("", PAPER), ("38 rules, including: every accepted", DIM),
                     ("example is run through the real", DIM), ("shell judge and must pass.", DIM)]
        return rows

    d.right = terminal_panel(term_lines)
    d.say("Lessons and challenges are YAML, not code. Here is one shell challenge.", 3.6, "- id:", "type: shell")
    d.say("It sets up a world, then says what must be true once you're done.", 4.0, "setup:", "cwd: /var/log")
    d.say("The validator runs every accepted example through the real shell judge.", 4.4, "accepted_examples")
    d.say("It also checks maps, quests and links, so broken content never reaches the game.", 4.4, None)
    d.code.hl = None
    d.fade_out()

    # ---------------- 8. battle
    d.recording = False
    d.teleport("hollow_1", 5, 13, "up")
    d.tick(2)
    code = CodeView("game/scenes/battle.py", "def flow(self)", 27)
    d.chapter_start(8, "World  ·  game/scenes/battle.py", "Battles are generators too", code=code)
    d.say("A battle is a generator as well. flow() is the whole fight.", 2.0, "def flow", "while True")
    d.walk("UU")
    ex = d.explore()
    ex.grace = 0
    ex.start_encounter()
    if isinstance(d.top, BattleScene):
        d.top.foes = d.top.foes[:1]
        d.top.foes[0].hp = 3
    d.hold(1.4)
    d.press(pygame.K_z, 0.6)
    d.say("Your turn first. Attack asks a question about a concept that's due.", 0, "acted = yield from self.hero_turn()")
    d.press(pygame.K_RETURN, 0.5)
    d.press(pygame.K_RETURN, 0.3)
    d.advance_until(lambda: isinstance(d.top, ChallengeScene) and d.top.mode == "answer", limit=20)
    d.hold(2.0)
    d.code = CodeView("game/scenes/battle.py", "def power(self", 8)
    d.say("Right first try hits hardest. A hint or a retry cuts the damage.", 0, "if not result.correct_first", "p *= 0.8")
    if isinstance(d.top, ChallengeScene):
        d.answer(True)
    d.hold(2.6)
    d.code = CodeView("game/scenes/battle.py", "def flow(self)", 27)
    d.say("Then the foes act, and some cast riddles you answer to block.", 0, "yield from self.enemy_turn()")
    while not isinstance(d.top, ExploreScene) and d.local / FPS < 26:
        top = d.top
        if isinstance(top, ChallengeScene):
            if top.mode == "answer":
                d.hold(1.0)
                d.answer(True)
                d.hold(0.8)
            else:
                d.press(pygame.K_RETURN, 0.2)
        else:
            d.hold(0.5)
            d.key(pygame.K_z)
    d.hold(0.8)
    d.fade_out()

    # ---------------- 9. saves
    d.recording = False
    d.advance_until(lambda: isinstance(d.top, ExploreScene), limit=60)
    d.teleport("rootholm", 14, 14, "up")
    d.tick(2)
    save_code = saveio.export_code(st)
    code = CodeView("game/saveio.py", "def save(state", 17)
    d.chapter_start(9, "World  ·  game/saveio.py", "Saves that survive crashes and travel", layout="right", code=code)

    def save_lines(t):
        rows = [("save/", GOLD), ("  save.json", PAPER), ("  backups/", GOLD)]
        rows += [("    save-<date>-<time>.json", MIST), ("    ... the newest five are kept", DIM)]
        if t > 9.5:
            rows += [("", PAPER), ("export_code(state):", GOLD), (save_code[:46 * 7] + "…", GREEN)]
        return rows

    d.right = terminal_panel(save_lines, "where it lands")
    d.say("Saving writes JSON to a temp file, then swaps it in. A crash can't corrupt it.", 4.6, "tmp = path.with_suffix", "tmp.replace(path)")
    d.say("Before that, the old save is copied into backups, five deep.", 4.4, "if path.exists():", "old.unlink()")
    d.code = CodeView("game/saveio.py", "def export_code", 9)
    d.say("And a save code is that same JSON, zipped and base64-encoded, to paste anywhere.", 5.0, "raw = json.dumps", 'return "SSv1:"')
    d.fade_out()

    # ---------------- 10. sprites
    code = CodeView("game/engine/pixel.py", "HEAD_DOWN = [", 14)
    d.chapter_start(10, "Art  ·  game/engine/pixel.py", "Every sprite is built from text", layout="right", code=code)
    d.right = sprite_panel(["hero", "maren", "thessaly", "hollis", "ivo", "wren", "bram", "pell"])
    d.say("Sprites start as hand-drawn text. Each letter is a colour: s is skin, e an eye.", 4.6, "HEAD_DOWN", "]")
    d.code = CodeView("game/engine/pixel.py", "MAREN = Design(", 4)
    d.say("Each character is a Design: colours, hair, outfit, hat and extras.", 4.6, "MAREN", 'hair_style="braid"')
    d.say("Parts are layered on a shared body, outlined, then mirrored for facing right.", 4.6, None)
    d.say("No image files ship with the game. All of this is drawn when it starts.", 4.0, None)
    d.fade_out()

    # ---------------- 11. music
    code = CodeView("game/engine/music.py", "MOODS = {", 22)
    d.chapter_start(11, "Audio  ·  game/engine/music.py", "The soundtrack is composed while you play", layout="right", code=code)
    d.right = scope_panel(bed, rate, lambda: d.frames)
    d.say("There are no music files. Every song is composed from a Mood.", 4.0, "MOODS = {", '"town"')
    d.say("Battle: a minor key, 138 beats a minute, with drums and echo.", 4.2, '"battle"', "drums=True")
    d.say("A new seed means a new piece, composed on a background thread as you play.", 4.4, None)
    d.say("The music under this whole video came from this same code.", 4.0, None)
    d.fade_out()

    # ---------------- 12. testing: the driver plays, fast
    code = CodeView("tests/driver.py", "class Driver", 84)
    d.chapter_start(12, "Testing  ·  tests/driver.py", "A robot plays the game", code=code)
    from game.scenes.title import TitleScene
    d.app.replace_all(TitleScene(d.app))
    d.tick(2)
    d.say("The tests start the real game with no window and send it key presses.", 3.0, "def key", "self.tick(frames)")
    d.every = 6  # 3x speed
    d.key(pygame.K_RETURN)
    d.say("It answers each challenge from the content itself.", 0, "def answer", 'assert ch_scene.mode == "feedback"')
    d.advance_until(lambda: isinstance(d.top, ExploreScene) and len(d.app.stack) == 1 or d.local / FPS > 9, limit=400)
    d.teleport("rootholm", 8, 13, "up")
    d.interact()
    d.advance_until(lambda: isinstance(d.top, ExploreScene) and len(d.app.stack) == 1 or d.local / FPS > 13, limit=200)
    d.every = 2
    d.say("So the play-through proves every quest can be finished. And it recorded this video.", 4.4, "def advance_until", "return cond()")
    d.fade_out()

    # ---------------- outro
    def outro(surf, t):
        eb = F.eyebrow.render("RUN IT, BREAK IT, READ IT", True, GOLD)
        surf.blit(eb, (W // 2 - eb.get_width() // 2, 120))
        cmds = [("python main.py", "# play"), ("python -m pytest", "# 22 tests"),
                ("python -m tools.validate_content", "# check the YAML"),
                ("python -m tools.walkthrough out.mp4", "# record this video")]
        box = pygame.Rect(240, 170, 800, 220)
        frame_box(surf, box, border=BLUE)
        for i, (c, note) in enumerate(cmds):
            if t > 0.4 + i * 0.5:
                surf.blit(F.code_b.render(c, True, PAPER), (box.x + 32, box.y + 32 + i * 42))
                n = F.code.render(note, True, DIM)
                surf.blit(n, (box.right - 32 - n.get_width(), box.y + 32 + i * 42))
        rd = F.text.render("Reading order: app.py  →  common.py  →  shell.py  →  srs.py  →  battle.py", True, MIST)
        surf.blit(rd, (W // 2 - rd.get_width() // 2, 430))

    d.chapter, d.layout, d.card = 0, "card", outro
    d.local = 0
    d.fade, d.fade_i = 12, 0
    d.say("The slide deck goes deeper. Start with app.py, and happy reading.", 5.2)
    d.fade_out(1.0)
    d.recording = False

    proc.stdin.close()
    proc.wait()
    total = d.frames / FPS
    print(f"video: {d.frames} frames, {total:.1f}s")

    # soundtrack: the bed, trimmed to length, with gentle fades
    n = int(total * rate)
    mix = bed[:n].astype(np.float64)
    if len(mix) < n:
        mix = np.pad(mix, (0, n - len(mix)))
    mix = mix / max(1e-6, np.max(np.abs(mix))) * 0.6
    fi, fo = int(1.5 * rate), int(2.5 * rate)
    mix[:fi] *= np.linspace(0, 1, fi)
    mix[-fo:] *= np.linspace(1, 0, fo)
    wav_path = out_path + ".wav"
    with wave.open(wav_path, "wb") as wf:
        wf.setnchannels(1)
        wf.setsampwidth(2)
        wf.setframerate(rate)
        wf.writeframes((mix * 32767).astype("<i2").tobytes())
    subprocess.run([ffmpeg, "-y", "-loglevel", "error", "-i", silent, "-i", wav_path, "-c:v", "copy",
                    "-c:a", "aac", "-b:a", "160k", "-ar", "44100", "-shortest", "-movflags", "+faststart", out_path],
                   check=True)
    os.remove(silent)
    os.remove(wav_path)
    print("wrote", out_path, f"{os.path.getsize(out_path) / 1e6:.1f} MB")


if __name__ == "__main__":
    pygame.init()
    record(sys.argv[1] if len(sys.argv) > 1 else "walkthrough.mp4")
