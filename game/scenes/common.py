"""Reusable modal scenes (dialogue, choices, lessons, text prompts) and the
script runner that strings them together.

Game events are written as Python generators that yield commands:

    def talk():
        yield ("say", ["Hello!"], "Thessaly")
        pick = yield ("choice", "Learn something?", ["Yes", "No"])
        if pick == 0:
            yield ("lesson", "linux.fs.paths")

Runner pushes the matching scene for each command, waits for it to finish,
then sends the scene's result back into the generator.
"""
from __future__ import annotations

import pygame

from .. import config as C
from ..engine.app import Scene
from ..engine.ui import Fonts, Menu, TextInput, is_cancel, is_confirm, panel, text, text_block, wrap


class Modal(Scene):
    transparent = True

    def __init__(self, app):
        super().__init__(app)
        self.on_done = None

    def finish(self, result=None):
        self.app.pop(self)
        if self.on_done:
            cb, self.on_done = self.on_done, None
            cb(result)


class Runner:
    def __init__(self, app, gen, on_end=None):
        self.app = app
        self.gen = gen
        self.on_end = on_end
        self.send(None)

    def send(self, value=None):
        while True:
            try:
                cmd = self.gen.send(value)
            except StopIteration as stop:
                if self.on_end:
                    self.on_end(stop.value)
                return
            kind = cmd[0]
            if kind == "call":
                value = cmd[1]()
                continue
            scene = build_scene(self.app, cmd)
            scene.on_done = self.send
            self.app.push(scene)
            return


def build_scene(app, cmd):
    kind = cmd[0]
    if kind == "say":
        lines = cmd[1] if isinstance(cmd[1], list) else [cmd[1]]
        return DialogueScene(app, lines, cmd[2] if len(cmd) > 2 else None)
    if kind == "choice":
        return ChoiceScene(app, cmd[1], cmd[2], cmd[3] if len(cmd) > 3 else None)
    if kind == "lesson":
        return LessonScene(app, cmd[1], cmd[2] if len(cmd) > 2 else None)
    if kind == "input":
        return TextPromptScene(app, cmd[1], cmd[2] if len(cmd) > 2 else "")
    if kind == "challenge":
        from .challenge import ChallengeScene
        return ChallengeScene(app, cmd[1], **(cmd[2] if len(cmd) > 2 else {}))
    if kind == "scene":
        return cmd[1]
    raise ValueError(f"unknown script command {kind}")


def run_script(app, gen, on_end=None) -> Runner:
    return Runner(app, gen, on_end)


class DialogueScene(Modal):
    """Bottom-of-screen text box with a typewriter effect."""

    def __init__(self, app, lines: list[str], speaker: str | None = None):
        super().__init__(app)
        self.pages: list[tuple[str | None, list[str]]] = []
        for line in lines:
            sp = speaker
            body = line
            wrapped = wrap(body, Fonts.main, C.W - 60)
            for i in range(0, len(wrapped), 3):
                self.pages.append((sp, wrapped[i:i + 3]))
        self.page = 0
        self.chars = 0.0

    def _page_len(self) -> int:
        return sum(len(s) for s in self.pages[self.page][1])

    def handle(self, e):
        if is_confirm(e) or is_cancel(e):
            if self.chars < self._page_len():
                self.chars = self._page_len()
            else:
                self.page += 1
                self.chars = 0
                self.app.audio.play("blip")
                if self.page >= len(self.pages):
                    self.finish(None)

    def update(self, dt):
        self.chars += dt * 90

    def draw(self, surf):
        if self.page >= len(self.pages):
            return
        speaker, lines = self.pages[self.page]
        r = panel(surf, (12, C.H - 96, C.W - 24, 86), speaker)
        left = int(self.chars)
        y = r.y + 12
        for line in lines:
            shown = line[:max(0, left)]
            left -= len(line)
            text(surf, shown, r.x + 16, y)
            y += 22
        if self.chars >= self._page_len() and int(self.app.time * 2) % 2 == 0:
            text(surf, "▼", r.right - 22, r.bottom - 20, C.ACCENT, Fonts.small)


class ChoiceScene(Modal):
    def __init__(self, app, prompt: str, options: list[str], speaker: str | None = None,
                 enabled: list[bool] | None = None, cancellable: bool = True):
        super().__init__(app)
        self.prompt_lines = wrap(prompt, Fonts.main, C.W - 60) if prompt else []
        self.speaker = speaker
        self.menu = Menu(options, enabled, cancellable=cancellable, visible=7)
        self.menu.audio = app.audio

    def handle(self, e):
        r = self.menu.handle(e)
        if r is None:
            return
        if r[0] == "select":
            self.app.audio.play("confirm")
            self.finish(r[1])
        else:
            self.finish(None)

    def draw(self, surf):
        rows = min(len(self.menu.items), self.menu.visible)
        h = 24 + len(self.prompt_lines) * 22 + rows * 22 + 10
        r = panel(surf, (12, C.H - h - 10, C.W - 24, h), self.speaker)
        y = text_block(surf, self.prompt_lines, r.x + 16, r.y + 12, line_h=22)
        self.menu.draw(surf, r.x + 24, y + 4, r.width - 48)


class LessonScene(Modal):
    """A scrollable lesson page for one concept."""
    transparent = False

    def __init__(self, app, concept_id: str, intro: str | None = None):
        super().__init__(app)
        c = app.content.concepts[concept_id]
        self.title = c.name
        self.intro = intro
        body = (intro + "\n\n" if intro else "") + c.lesson
        self.lines = wrap(body, Fonts.mono, C.W - 70)
        self.scroll = 0
        self.rows = 14

    def handle(self, e):
        if e.type == pygame.KEYDOWN:
            if e.key in (pygame.K_DOWN, pygame.K_s):
                self.scroll = min(max(0, len(self.lines) - self.rows), self.scroll + 1)
            elif e.key in (pygame.K_UP, pygame.K_w):
                self.scroll = max(0, self.scroll - 1)
            elif e.key == pygame.K_PAGEDOWN:
                self.scroll = min(max(0, len(self.lines) - self.rows), self.scroll + self.rows)
            elif e.key == pygame.K_PAGEUP:
                self.scroll = max(0, self.scroll - self.rows)
            elif is_confirm(e) or is_cancel(e):
                if is_confirm(e) and self.scroll + self.rows < len(self.lines):
                    self.scroll = min(len(self.lines) - self.rows, self.scroll + self.rows)
                else:
                    self.app.audio.play("blip")
                    self.finish(None)

    def draw(self, surf):
        surf.fill(C.PANEL_DARK)
        r = panel(surf, (12, 14, C.W - 24, C.H - 28), "Codex · Lesson")
        text(surf, self.title, r.x + 18, r.y + 12, C.ACCENT, Fonts.big)
        y = r.y + 54
        for line in self.lines[self.scroll:self.scroll + self.rows]:
            text(surf, line, r.x + 18, y, C.TEXT, Fonts.mono, shadow=False)
            y += 18
        more = self.scroll + self.rows < len(self.lines)
        hint = "↓/Z: more   Esc: close" if more else "Z/Esc: close   ↑: scroll up"
        text(surf, hint, r.x + 18, r.bottom - 22, C.DIM, Fonts.small)


class TextPromptScene(Modal):
    def __init__(self, app, prompt: str, initial: str = ""):
        super().__init__(app)
        self.prompt = prompt
        self.input = TextInput(initial, max_len=200)

    def update(self, dt):
        self.input.update(dt)

    def handle(self, e):
        r = self.input.handle(e)
        if r == "submit":
            self.finish(self.input.value.strip())
        elif r == "cancel":
            self.finish(None)

    def draw(self, surf):
        lines = wrap(self.prompt, Fonts.main, C.W - 60)
        h = 70 + len(lines) * 22
        r = panel(surf, (12, C.H - h - 10, C.W - 24, h))
        y = text_block(surf, lines, r.x + 16, r.y + 12, line_h=22)
        box = pygame.Rect(r.x + 16, y + 6, r.width - 32, 26)
        pygame.draw.rect(surf, C.TERM_BG, box)
        pygame.draw.rect(surf, C.DIM, box, 1)
        self.input.draw(surf, box.x + 6, box.y + 5, "", C.TERM_TEXT, width=box.width)
        text(surf, "Enter: OK   Esc: cancel", r.right - 200, r.bottom - 18, C.DIM, Fonts.small)
