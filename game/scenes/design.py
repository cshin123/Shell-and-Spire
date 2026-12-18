"""The design board: the player's side of a system-design puzzle.

Left: the knobs (CDN on/off, load balancer on/off, how many app servers, ...).
Right: the architecture drawn as a pipeline, with live traffic dots. After a
run, each node is coloured by how loaded it was (green → amber → red).
The simulation itself lives in learning/designsim.py.
"""
from __future__ import annotations

import pygame

from .. import config as C
from ..engine.ui import Fonts, text
from ..learning import designsim

ORDER = ["cdn", "lb", "app", "cache", "replicas", "shards"]
MIN = {"app": 1, "replicas": 0, "shards": 1}
GOOD, WARN, BAD = (110, 220, 130), (240, 200, 90), (240, 100, 90)


def util_color(u: float):
    if u >= 1:
        return BAD
    if u > 0.75:
        return WARN
    return GOOD


class DesignBoard:
    def __init__(self, spec: designsim.Spec, audio=None):
        self.spec = spec
        self.design = designsim.Design()
        # only the knobs this puzzle allows (the rest unlock in later tiers)
        self.rows = [k for k in ORDER if k in spec.palette] + ["run"]
        self.index = self.rows.index("app") if "app" in self.rows else 0
        self.audio = audio
        self.last: designsim.Report | None = None
        self.t = 0.0

    def enabled(self, key: str) -> bool:
        return key == "run" or key in self.spec.palette

    def handle(self, e) -> str | None:
        if e.type != pygame.KEYDOWN:
            return None
        key = self.rows[self.index]
        if e.key in (pygame.K_UP, pygame.K_w):
            self._move(-1)
        elif e.key in (pygame.K_DOWN, pygame.K_s):
            self._move(1)
        elif e.key in (pygame.K_LEFT, pygame.K_a):
            self._change(key, -1)
        elif e.key in (pygame.K_RIGHT, pygame.K_d):
            self._change(key, 1)
        elif e.key in (pygame.K_z, pygame.K_RETURN, pygame.K_SPACE):
            if key == "run":
                return "run"
            self._change(key, 1, wrap=True)
        return None

    def _move(self, step: int):
        n = len(self.rows)
        i = self.index
        for _ in range(n):
            i = (i + step) % n
            if self.enabled(self.rows[i]):
                self.index = i
                if self.audio:
                    self.audio.play("blip")
                return

    def _change(self, key: str, step: int, wrap: bool = False):
        if not self.enabled(key) or key == "run":
            return
        d = self.design
        if key in ("cdn", "lb", "cache"):
            setattr(d, key, not getattr(d, key))
        else:  # a number: app servers, replicas, shards
            lo, hi = MIN[key], designsim.MAX[key]
            v = getattr(d, key) + step
            if wrap:
                v = lo if v > hi else hi if v < lo else v
            setattr(d, key, max(lo, min(hi, v)))
        if self.audio:
            self.audio.play("blip")

    def run(self) -> designsim.Report:
        self.last = designsim.evaluate(self.spec, self.design)
        return self.last

    def update(self, dt):
        self.t += dt

    # ----- drawing -----
    def draw(self, surf, area: pygame.Rect):
        d = self.design
        left = pygame.Rect(area.x, area.y, 196, area.h)
        y = left.y
        for i, key in enumerate(self.rows):
            sel = i == self.index
            if key == "run":
                y += 4
                col = C.ACCENT if sel else C.TEXT
                text(surf, ("> " if sel else "  ") + "RUN SIMULATION", left.x, y, col, Fonts.small)
                y += 20
                continue
            label = designsim.LABELS[key]
            if key in ("cdn", "lb", "cache"):
                val = "ON" if getattr(d, key) else "off"
            else:
                val = f"< {getattr(d, key)} >"
            col = C.ACCENT if sel else C.TEXT
            text(surf, ("> " if sel else "  ") + label, left.x, y, col, Fonts.small)
            text(surf, val, left.x + 136, y, GOOD if val == "ON" else col, Fonts.small)
            y += 17
        cost = d.cost()
        text(surf, f"Cost {cost} / budget {self.spec.budget}", left.x, y + 4,
             BAD if cost > self.spec.budget else C.DIM, Fonts.small)
        self._draw_pipeline(surf, pygame.Rect(area.x + 204, area.y, area.w - 204, area.h))

    def _node(self, surf, x, y, w, h, label, util=None, dim=False):
        r = pygame.Rect(x, y, w, h)
        fill = (30, 36, 80) if not dim else (24, 26, 50)
        pygame.draw.rect(surf, fill, r, border_radius=4)
        border = util_color(util) if util is not None else ((90, 96, 140) if dim else C.TEXT)
        pygame.draw.rect(surf, border, r, 2, border_radius=4)
        img = Fonts.small.render(label, True, (120, 124, 160) if dim else C.TEXT)
        surf.blit(img, (r.centerx - img.get_width() // 2, r.centery - img.get_height() // 2))
        if util is not None and util != float("inf"):
            u = Fonts.small.render(f"{min(util, 9.99):.0%}", True, util_color(util))
            surf.blit(u, (r.centerx - u.get_width() // 2, r.bottom + 2))
        return r

    def _draw_pipeline(self, surf, area: pygame.Rect):
        d = self.design
        tiers = {t.name: t for t in self.last.normal.tiers} if self.last else {}
        cy = area.y + 52
        xs = [area.x + 2 + i * 62 for i in range(6)]
        w, h = 54, 24
        nodes = []
        nodes.append(self._node(surf, xs[0], cy - h // 2, w, h, "Users"))
        nodes.append(self._node(surf, xs[1], cy - h // 2, w, h, "CDN", dim=not d.cdn))
        nodes.append(self._node(surf, xs[2], cy - h // 2, w, h, "LB", dim=not d.lb))
        # app servers stacked
        n = d.app
        stack_h = min(96, n * 14)
        top = cy - stack_h // 2
        app_util = tiers["app"].util if "app" in tiers else None
        for i in range(n):
            reachable = d.lb or i == 0
            yy = top + i * (stack_h // max(1, n))
            self._node(surf, xs[3], yy, w, max(10, stack_h // max(1, n) - 2), "app" if n <= 4 else "",
                       util=app_util if reachable and app_util is not None else None, dim=not reachable)
        if app_util is not None:
            u = Fonts.small.render(f"{min(app_util, 9.99):.0%}", True, util_color(app_util))
            surf.blit(u, (xs[3] + w // 2 - u.get_width() // 2, top + stack_h + 2))
        nodes.append(pygame.Rect(xs[3], cy - h // 2, w, h))
        cache_u = tiers["cache"].util if "cache" in tiers else None
        nodes.append(self._node(surf, xs[4], cy - h // 2, w, h, "Cache", util=cache_u, dim=not d.cache))
        db_u = tiers["db"].util if "db" in tiers else None
        label = ("DB" if d.shards == 1 else f"DB×{d.shards}") + (f"+{d.replicas}r" if d.replicas else "")
        nodes.append(self._node(surf, xs[5] - 6, cy - h // 2, w, h, label, util=db_u))
        for a, b in zip(nodes, nodes[1:]):
            pygame.draw.line(surf, (110, 116, 170), (a.right, cy), (b.left, cy), 1)
        # traffic dots: faster and redder when overloaded
        speed = 60
        col = C.BLUE
        if app_util is not None:
            col = util_color(max(app_util, db_u or 0))
        span = nodes[-1].left - nodes[0].right
        for k in range(6):
            p = ((self.t * speed + k * span / 6) % span)
            pygame.draw.circle(surf, col, (int(nodes[0].right + p), cy), 2)
        # results
        y = area.y + 118
        if self.last:
            for line, ok in self.last.checks:
                text(surf, ("PASS " if ok else "FAIL ") + line, area.x, y, GOOD if ok else BAD, Fonts.small)
                y += 16
        else:
            text(surf, "Set the knobs, then run the simulation.", area.x, y, C.DIM, Fonts.small)
