"""The pipeline board: build a delivery pipeline and run a week of changes through it.

Top: the stages in order, as boxes on a conveyor. Left: the palette of stages
and the release settings. After a run, each change is drawn as a crate that
either stops at the stage that caught it, or rides off the end of the belt to
users (red if it hurt them). The simulation lives in learning/shipsim.py.
"""
from __future__ import annotations

import pygame

from .. import config as C
from ..engine.ui import Fonts, text
from ..learning import shipsim

GOOD, WARN, BAD = (110, 220, 130), (240, 200, 90), (240, 100, 90)
SHORT = {"checkout": "Checkout", "lint": "Lint", "unit": "Unit", "secret_scan": "Secrets", "integration": "Integr.",
         "build": "Build", "scan": "Scan", "push": "Push", "deploy_staging": "Staging", "smoke": "Smoke",
         "e2e": "E2E", "approval": "Approve", "deploy_prod": "PROD"}


def fit(s: str, width: int) -> str:
    """Cut s to fit width pixels in the small font, with an ellipsis."""
    if Fonts.small.size(s)[0] <= width:
        return s
    while s and Fonts.small.size(s + "…")[0] > width:
        s = s[:-1]
    return s + "…"


class PipelineBoard:
    def __init__(self, spec: shipsim.Spec, audio=None):
        self.spec = spec
        self.pipe = shipsim.Pipeline()
        self.pipe.stages = [s for s in self.pipe.stages if s in spec.palette]
        if self.pipe.strategy not in spec.strategies:
            self.pipe.strategy = spec.strategies[0]
        self.audio = audio
        self.last: shipsim.Report | None = None
        self.t = 0.0
        # rows: each palette stage (toggle in/out), move-left/right for the cursor stage, release, run
        self.rows = [("stage", s) for s in spec.palette] + [("strategy", None)]
        if "canary" in spec.strategies:
            self.rows += [("percent", None), ("watch", None)]
        self.rows += [("rollback", None), ("quarantine", None), ("run", None)]
        self.index = 1 if len(self.rows) > 1 else 0

    def _blip(self):
        if self.audio:
            self.audio.play("blip")

    def handle(self, e) -> str | None:
        if e.type != pygame.KEYDOWN:
            return None
        kind, key = self.rows[self.index]
        if e.key in (pygame.K_UP, pygame.K_w):
            self.index = (self.index - 1) % len(self.rows)
            self._blip()
        elif e.key in (pygame.K_DOWN, pygame.K_s):
            self.index = (self.index + 1) % len(self.rows)
            self._blip()
        elif e.key in (pygame.K_LEFT, pygame.K_a, pygame.K_RIGHT, pygame.K_d):
            step = -1 if e.key in (pygame.K_LEFT, pygame.K_a) else 1
            if kind == "stage":
                self._shift(key, step)
            else:
                self._change(kind, step)
        elif e.key in (pygame.K_z, pygame.K_RETURN, pygame.K_SPACE):
            if kind == "run":
                return "run"
            if kind == "stage":
                self._toggle(key)
            else:
                self._change(kind, 1)
        return None

    def _toggle(self, s: str):
        st = self.pipe.stages
        if s in st:
            st.remove(s)
        else:  # add it after the last stage it depends on, before production
            pos = len(st)
            if "deploy_prod" in st and s != "deploy_prod":
                pos = st.index("deploy_prod")
            if s == "checkout":
                pos = 0
            st.insert(pos, s)
        self._blip()

    def _shift(self, s: str, step: int):
        st = self.pipe.stages
        if s not in st:
            return
        i = st.index(s)
        j = max(0, min(len(st) - 1, i + step))
        st[i], st[j] = st[j], st[i]
        self._blip()

    def _change(self, kind: str, step: int):
        p = self.pipe
        if kind == "strategy":
            opts = self.spec.strategies
            p.strategy = opts[(opts.index(p.strategy) + step) % len(opts)]
        elif kind == "percent":
            opts = shipsim.CANARY_PERCENTS
            p.canary_percent = opts[(opts.index(p.canary_percent) + step) % len(opts)]
        elif kind == "watch":
            opts = shipsim.WATCH_MINUTES
            p.canary_watch = opts[(opts.index(p.canary_watch) + step) % len(opts)]
        elif kind == "rollback":
            p.rollback = "auto" if p.rollback == "manual" else "manual"
        elif kind == "quarantine":
            p.quarantine = not p.quarantine
        self._blip()

    def run(self) -> shipsim.Report:
        self.last = shipsim.evaluate(self.spec, self.pipe)
        return self.last

    def update(self, dt):
        self.t += dt

    # ----- drawing -----
    def draw(self, surf, area: pygame.Rect):
        p = self.pipe
        left = pygame.Rect(area.x, area.y, 210, area.h)
        # rows scroll when the list is taller than the area: keep the cursor in view
        heights = [15 if k == "stage" else 21 if k == "run" else 19 if k == "strategy" else 15 for k, _ in self.rows]
        total = sum(heights)
        first = 0
        if total > area.h:
            above = sum(heights[:self.index])
            while first < self.index and above - sum(heights[:first]) + heights[self.index] > area.h - 16:
                first += 1
            while first and sum(heights[first:]) < area.h - 16:  # don't leave a gap below
                first -= 1
        y = left.y
        if first:
            text(surf, "▲", left.right - 12, left.y - 2, C.DIM, Fonts.small)
        for i, (kind, key) in enumerate(self.rows):
            if i < first:
                continue
            if y + heights[i] > left.bottom + 2:
                text(surf, "▼", left.right - 12, left.bottom - 12, C.DIM, Fonts.small)
                break
            sel = i == self.index
            col = C.ACCENT if sel else C.TEXT
            cur = "> " if sel else "  "
            if kind == "stage":
                on = key in p.stages
                label = shipsim.STAGES[key][0]
                text(surf, cur + ("[x] " if on else "[ ] ") + label, left.x, y, col if on or sel else C.DIM, Fonts.small)
                if on:
                    text(surf, f"#{p.stages.index(key) + 1}", left.right - 22, y, GOOD, Fonts.small)
                y += 15
                continue
            if kind == "strategy":
                y += 4
            if kind == "run":
                y += 4
                text(surf, cur + "RUN THE WEEK", left.x, y, col, Fonts.small)
                y += 17
                continue
            label, val = {
                "strategy": ("Release", shipsim.STRATEGY_LABELS[p.strategy]),
                "percent": ("Canary size", f"{p.canary_percent}%"),
                "watch": ("Canary watch", f"{p.canary_watch} min"),
                "rollback": ("Rollback", "automatic" if p.rollback == "auto" else "manual"),
                "quarantine": ("Flaky tests", "quarantined" if p.quarantine else "block"),
            }[kind]
            dim = kind in ("percent", "watch") and p.strategy != "canary"
            text(surf, cur + label, left.x, y, C.DIM if dim else col, Fonts.small)
            text(surf, f"< {val} >", left.x + 108, y, C.DIM if dim else col, Fonts.small)
            y += 15
        self._draw_belt(surf, pygame.Rect(area.x + 218, area.y, area.w - 218, area.h))

    def _draw_belt(self, surf, area: pygame.Rect):
        p = self.pipe
        bw, bh, gap = 58, 22, 4
        per_row = max(1, (area.w - 4) // (bw + gap))
        boxes = {}
        rows = max(1, -(-len(p.stages) // per_row))
        for i, s in enumerate(p.stages):
            row, col = divmod(i, per_row)
            r = pygame.Rect(area.x + col * (bw + gap), area.y + 4 + row * (bh + 10), bw, bh)
            boxes[s] = r
            pygame.draw.rect(surf, (44, 40, 70), r, border_radius=3)
            pygame.draw.rect(surf, (150, 140, 110), r, 1, border_radius=3)
            img = Fonts.small.render(SHORT.get(s, s), True, C.TEXT)
            surf.blit(img, (r.centerx - img.get_width() // 2, r.centery - img.get_height() // 2))
        for row in range(rows):  # the belt under each row, moving
            y = area.y + 4 + row * (bh + 10) + bh + 2
            pygame.draw.rect(surf, (52, 48, 44), (area.x, y, area.w - 4, 4))
            off = int(self.t * 30) % 10
            for k in range(off, area.w - 6, 10):
                pygame.draw.line(surf, (110, 100, 84), (area.x + k, y), (area.x + k - 3, y + 3))
        y = area.y + 4 + rows * (bh + 10) + 4
        width = area.w - 4
        if not self.last:
            text(surf, fit(f"Lead time about {self._lead()} min. This week's changes:", width), area.x, y, C.DIM,
                 Fonts.small)
            y += 16
            for ch in self.spec.changes[:6]:
                text(surf, fit("  - " + ch["name"], width), area.x, y, C.DIM, Fonts.small)
                y += 14
            return
        rep = self.last
        text(surf, fit(f"Lead {rep.lead_time} min    Harm {rep.blast:.0f} (% users × min)", width), area.x, y,
             C.BLUE, Fonts.small)
        y += 16
        for j in rep.journeys[:6]:
            if j.caught_at and j.caught_at in boxes:
                b = boxes[j.caught_at]
                pygame.draw.rect(surf, WARN, (b.right - 8, b.y + 2, 6, 6))
            col = BAD if j.reached_users or j.false_block else (WARN if j.caught_at else GOOD)
            if j.problem in ("vulnerable_dep", "leaked_secret") and not j.caught_at:
                col = BAD
            text(surf, fit(f"{j.change}: {j.note}", width), area.x, y, col, Fonts.small)
            y += 14
        y += 4
        for line, ok in rep.checks:
            text(surf, fit(("PASS " if ok else "FAIL ") + line, width), area.x, y, GOOD if ok else BAD, Fonts.small)
            y += 14

    def _lead(self) -> int:
        p = self.pipe
        rel = {"canary": p.canary_watch + 5, "rolling": 20, "blue_green": 6, "all_at_once": 2}[p.strategy]
        return sum(shipsim.STAGES[s][1] for s in p.stages) + rel
