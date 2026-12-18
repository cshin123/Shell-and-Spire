"""Draw an incident dashboard: metric graphs on the left, recent changes or logs on the right."""
from __future__ import annotations

import pygame

from .. import config as C
from ..engine.ui import Fonts, text, wrap
from ..learning import incidents

LINE = (120, 200, 255)
WARN = (240, 110, 100)
EVENT = (250, 210, 110)
GRID = (40, 46, 80)


def _fmt(v: float) -> str:
    if v >= 1000:
        return f"{v / 1000:.1f}k"
    if v >= 100:
        return f"{v:.0f}"
    return f"{v:.1f}".rstrip("0").rstrip(".") if v % 1 else f"{v:.0f}"


def draw_dashboard(surf, rect: pygame.Rect, dash: dict, pane: str = "changes"):
    pygame.draw.rect(surf, (12, 14, 30), rect)
    pygame.draw.rect(surf, (70, 76, 120), rect, 1)
    graphs = incidents.series(dash)
    left = pygame.Rect(rect.x + 6, rect.y + 4, int(rect.w * 0.58), rect.h - 8)
    events = dash.get("events") or []
    n = max((len(v) for _, v, _, _ in graphs), default=1)
    gh = (left.h - 14) // max(1, len(graphs))
    for gi, (name, vals, warn, unit) in enumerate(graphs):
        g = pygame.Rect(left.x + 74, left.y + gi * gh + 2, left.w - 78, gh - 6)
        top = max(vals + ([warn * 1.25] if warn else []) + [1e-9])
        pygame.draw.rect(surf, (16, 20, 42), g)
        for k in (1, 2, 3):
            y = g.bottom - g.h * k // 4
            pygame.draw.line(surf, GRID, (g.x, y), (g.right, y))
        text(surf, name, left.x, g.y, C.DIM, Fonts.small, shadow=False)
        last = vals[-1]
        hot = warn is not None and last > warn
        text(surf, _fmt(last) + unit, left.x, g.y + 13, WARN if hot else LINE, Fonts.small, shadow=False)
        if warn:
            wy = g.bottom - int(g.h * warn / top)
            for x in range(g.x, g.right, 6):
                pygame.draw.line(surf, (110, 60, 60), (x, wy), (min(x + 3, g.right), wy))
        for ev_i, ev in enumerate(events):
            ex = g.x + int(g.w * int(ev["at"]) / max(1, n - 1))
            pygame.draw.line(surf, EVENT, (ex, g.y), (ex, g.bottom))
            if gi == 0:
                text(surf, str(ev_i + 1), ex + 2, g.y - 1, EVENT, Fonts.small, shadow=False)
        pts = [(g.x + int(g.w * i / max(1, len(vals) - 1)), g.bottom - int((g.h - 2) * v / top)) for i, v in enumerate(vals)]
        if len(pts) > 1:
            pygame.draw.lines(surf, LINE, False, pts, 2)
    start = dash.get("start", "00:00")
    step = int(dash.get("step", 1))
    gx = left.x + 74
    text(surf, incidents.clock(start, 0, step), gx, left.bottom - 12, C.DIM, Fonts.small, shadow=False)
    end = incidents.clock(start, n - 1, step)
    text(surf, end, left.right - 4 - Fonts.small.size(end)[0], left.bottom - 12, C.DIM, Fonts.small, shadow=False)
    # the right pane: recent changes, or logs
    right = pygame.Rect(left.right + 8, rect.y + 4, rect.right - left.right - 14, rect.h - 8)
    logs = dash.get("logs") or []
    showing_logs = pane == "logs" and logs
    head = "LOGS" if showing_logs else "CHANGES"
    other = ("  (Tab: changes)" if showing_logs else "  (Tab: logs)") if logs else ""
    text(surf, head + other, right.x, right.y, EVENT if not showing_logs else LINE, Fonts.small, shadow=False)
    y = right.y + 15
    if showing_logs:
        for ln in logs:
            for row in wrap(ln, Fonts.small, right.w):
                if y > right.bottom - 12:
                    return
                col = WARN if "ERROR" in ln or "FATAL" in ln or "OOM" in ln else C.TEXT
                text(surf, row, right.x, y, col, Fonts.small, shadow=False)
                y += 13
        return
    if not events:
        text(surf, "(nothing changed)", right.x, y, C.DIM, Fonts.small, shadow=False)
    for i, ev in enumerate(events):
        first = True
        for row in wrap(f"{incidents.clock(start, int(ev['at']), step)} {ev['text']}", Fonts.small, right.w - 14):
            if y > right.bottom - 12:
                return
            if first:
                text(surf, str(i + 1), right.x, y, EVENT, Fonts.small, shadow=False)
            text(surf, row, right.x + 12, y, C.TEXT, Fonts.small, shadow=False)
            y += 13
            first = False
        y += 2
