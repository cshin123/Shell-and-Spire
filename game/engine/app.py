"""The main loop and the scene stack.

Scenes are stacked: the top one gets input. Scenes marked `transparent` (like
dialogue boxes and menus) draw on top of the scene below them.
"""
from __future__ import annotations

import asyncio

import pygame

from .. import config as C
from ..learning.content import load_content
from ..saveio import Settings
from .audio import Audio
from .ui import Fonts


class Scene:
    transparent = False

    def __init__(self, app: "App"):
        self.app = app

    def handle(self, e):
        pass

    def update(self, dt: float):
        pass

    def draw(self, surf):
        pass

    def resume(self):
        """Called when this scene becomes the top scene again."""


class App:
    def __init__(self, headless: bool = False):
        pygame.init()
        flags = 0 if headless else (pygame.SCALED | pygame.RESIZABLE)
        self.screen = pygame.display.set_mode((C.W, C.H), flags)
        pygame.display.set_caption(C.TITLE)
        Fonts.init()
        self.clock = pygame.time.Clock()
        self.stack: list[Scene] = []
        self.running = True
        self.content = load_content(C.CONTENT_DIR)
        self.settings = Settings()
        self.audio = Audio()
        self.state = None  # GameState once a game is started or loaded
        self.time = 0.0

    # ----- scene stack -----
    @property
    def top(self) -> Scene | None:
        return self.stack[-1] if self.stack else None

    def push(self, scene: Scene):
        self.stack.append(scene)

    def pop(self, scene: Scene | None = None):
        if scene is not None and scene in self.stack:
            self.stack.remove(scene)
        elif self.stack:
            self.stack.pop()
        if self.stack:
            self.stack[-1].resume()

    def replace_all(self, scene: Scene):
        self.stack = [scene]

    # ----- loop -----
    def step(self, dt: float, events=None):
        self.time += dt
        if self.state is not None:
            self.state.playtime += dt
        for e in (pygame.event.get() if events is None else events):
            if e.type == pygame.QUIT:
                self.running = False
            elif e.type == pygame.KEYDOWN and e.key == pygame.K_m and (e.mod & pygame.KMOD_CTRL):
                self.audio.set_enabled(not self.audio.enabled)
                if self.state:
                    self.state.sound = self.audio.enabled
            elif self.top:
                self.top.handle(e)
        if self.top:
            self.top.update(dt)
        self.audio.update()
        self.draw()

    def draw(self):
        self.screen.fill(C.BG)
        start = len(self.stack) - 1
        while start > 0 and self.stack[start].transparent:
            start -= 1
        for scene in self.stack[max(0, start):]:
            scene.draw(self.screen)
        pygame.display.flip()

    async def run(self):
        while self.running and self.stack:
            dt = self.clock.tick(C.FPS) / 1000.0
            self.step(min(dt, 0.1))
            await asyncio.sleep(0)  # lets the browser build (pygbag) breathe
        pygame.quit()
