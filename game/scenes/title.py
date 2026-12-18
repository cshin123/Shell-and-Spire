"""Title screen, new game (prologue + name) and continue."""
from __future__ import annotations

import math
import random
import time

import pygame

from .. import config as C
from .. import saveio
from ..engine.app import Scene
from ..engine import pixel
from ..engine.ui import Fonts, Menu, text, window
from ..state import GameState
from .common import run_script


class TitleScene(Scene):
    def __init__(self, app):
        super().__init__(app)
        self.meta = saveio.peek(app.settings)
        has_save = bool(self.meta and "error" not in self.meta)
        self.menu = Menu(["Continue", "New Game", "Quit"], [has_save, True, True],
                         index=0 if has_save else 1, cancellable=False)
        self.menu.audio = app.audio
        rng = random.Random(7)
        self.stars = [(rng.randrange(C.W), rng.randrange(C.H), rng.random()) for _ in range(90)]
        self.busy = False

    def resume(self):
        self.app.audio.play_music("title")

    def update(self, dt):
        if self.app.audio.current != "title" and not self.busy:
            self.app.audio.play_music("title")

    def handle(self, e):
        if self.busy:
            return
        r = self.menu.handle(e)
        if not r or r[0] != "select":
            return
        if r[1] == 0:
            self.app.state = saveio.load(self.app.settings)
            self.enter_world()
        elif r[1] == 1:
            self.busy = True
            run_script(self.app, self.new_game(), lambda _: setattr(self, "busy", False))
        else:
            self.app.running = False

    def new_game(self):
        if self.meta and "error" not in self.meta:
            pick = yield ("choice", "Start a new journey? Your existing save is replaced the next time you save.",
                          ["Start anew", "Cancel"])
            if pick != 0:
                return
        story = self.app.content.story
        yield ("say", story.get("prologue", []), None)
        name = yield ("input", story.get("name_prompt", "Your name?"), "")
        start = self.app.content.maps["rootholm"]["start"]
        self.app.state = GameState.new((name or "Initiate")[:16], "rootholm", start["x"], start["y"])
        self.app.state.facing = start.get("facing", "up")
        self.app.state.device_id = self.app.settings.device_id
        yield ("call", self.enter_world)
        yield ("say", ["You arrive in Rootholm as the sun sets. An old woman in violet robes waits in the square.",
                       "(Arrow keys / WASD to move. Z or Enter to talk. Esc for the menu.)"], None)

    def enter_world(self):
        from .explore import ExploreScene
        st = self.app.state
        st.note_play_day()
        self.app.audio.set_enabled(st.sound)
        self.app.replace_all(ExploreScene(self.app))

    def _backdrop(self) -> pygame.Surface:
        """A pale painted sky with sweeping ink-wash strokes: the roots of the Lattice."""
        if getattr(self, "_bg", None) is None:
            bg = pygame.Surface((C.W // 2, C.H // 2))
            w, h = bg.get_size()
            for y in range(h):
                t = y / h
                bg.fill((int(250 - 20 * t), int(248 - 30 * t), int(255 - 10 * t)), (0, y, w, 1))
            rng = random.Random(11)
            ink = [(150, 90, 170), (118, 70, 150), (190, 150, 210), (96, 150, 200)]
            for i in range(9):
                # a brush stroke: a thick wavy band that thins toward its tip
                y0 = rng.randrange(10, h - 20)
                amp = rng.randrange(6, 22)
                phase = rng.random() * 6
                thick = rng.randrange(3, 9)
                col = ink[i % len(ink)]
                x_start = rng.randrange(-40, w // 2)
                length = rng.randrange(w // 2, w + 60)
                for x in range(x_start, min(w, x_start + length)):
                    u = (x - x_start) / length
                    y = y0 + amp * math.sin(u * 5 + phase) - 30 * u * (i % 2)
                    r = max(1, int(thick * (1 - u) + 1))
                    pygame.draw.circle(bg, col, (x, int(y)), r)
            # pale wash over the strokes so the title reads clearly
            wash = pygame.Surface((w, h), pygame.SRCALPHA)
            wash.fill((255, 255, 255, 110))
            bg.blit(wash, (0, 0))
            self._bg = pygame.transform.scale(bg, (C.W, C.H))
        return self._bg

    def draw(self, surf):
        surf.blit(self._backdrop(), (0, 0))
        # title in dark ink, with a soft offset shadow
        if getattr(self, "_font", None) is None:
            self._font = pygame.font.SysFont("georgia,timesnewroman,serif", 56, bold=True)
        font = self._font
        for dx, dy, col in ((3, 3, (180, 160, 200)), (0, 0, (30, 22, 40))):
            img = font.render(C.TITLE.upper(), True, col)
            surf.blit(img, ((C.W - img.get_width()) // 2 + dx, 52 + dy))
        rule_y = 52 + font.get_height() + 2
        pygame.draw.line(surf, (30, 22, 40), (120, rule_y), (C.W - 120, rule_y), 2)
        sub = "A Warden's journey through Linux, design, algorithms and DevOps"
        img = Fonts.small.render(sub, False, (60, 44, 80))
        surf.blit(img, ((C.W - img.get_width()) // 2, rule_y + 6))
        # the party, lined up
        lineup = list(pixel.CAST.values())
        x0 = C.W // 2 - (len(lineup) * 52) // 2
        for i, pal in enumerate(lineup):
            surf.blit(pixel.character(pal, "down", 0), (x0 + i * 52 + 2, 152))
        # menu
        r = window(surf, (C.W // 2 - 90, 222, 180, 78))
        self.menu.draw(surf, r.x + 14, r.y + 8, r.width - 24, line_h=21)
        if self.meta and "error" not in self.meta:
            when = time.strftime("%Y-%m-%d %H:%M", time.localtime(self.meta["saved_at"])) if self.meta["saved_at"] else "?"
            info = f"{self.meta['name']}  Lv {self.meta['level']}  saved {when}"
            if self.meta.get("from_other_device"):
                info += "  (from another device)"
            img = Fonts.small.render(info, False, (60, 44, 80))
            surf.blit(img, ((C.W - img.get_width()) // 2, 306))
        elif self.meta:
            text(surf, self.meta["error"], 20, 306, C.BAD, Fonts.small)
        img = Fonts.small.render("Z/Enter: select   Ctrl+M: sound", False, (90, 70, 110))
        surf.blit(img, (10, C.H - 18))
