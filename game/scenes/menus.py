"""Pause menu, status, items, the Codex (lessons), the Atlas (skill dashboard) and options."""
from __future__ import annotations

import math
import time
from pathlib import Path

import pygame

from .. import config as C
from .. import saveio
from ..config import MASTERY_COLORS
from ..engine.ui import Fonts, Menu, bar, is_cancel, is_confirm, panel, text, wrap
from ..learning import session, srs
from ..state import xp_to_next
from .common import LessonScene, Modal, run_script
from .events import _fmt_wait, try_save


class PauseMenu(Modal):
    ITEMS = ["Status", "Items", "Codex", "Atlas of Mastery", "Save", "Options", "Quit to title"]

    def __init__(self, app, explore):
        super().__init__(app)
        self.explore = explore
        self.menu = Menu(self.ITEMS)
        self.menu.audio = app.audio
        self.note = ""

    def handle(self, e):
        r = self.menu.handle(e)
        if not r:
            return
        if r[0] == "cancel":
            self.finish()
            return
        i = r[1]
        if i == 0:
            self.app.push(StatusScene(self.app))
        elif i == 1:
            self.app.push(ItemsScene(self.app))
        elif i == 2:
            self.app.push(CodexScene(self.app))
        elif i == 3:
            self.app.push(AtlasScene(self.app))
        elif i == 4:
            self.note = try_save(self.app)
        elif i == 5:
            self.app.push(OptionsScene(self.app))
        elif i == 6:
            def script():
                pick = yield ("choice", "Return to the title? Unsaved progress since your last save will be lost.",
                              ["Save and quit", "Quit without saving", "Cancel"])
                if pick == 0:
                    try_save(self.app)
                if pick in (0, 1):
                    from .title import TitleScene
                    self.app.state = None
                    self.app.replace_all(TitleScene(self.app))
            run_script(self.app, script())

    def draw(self, surf):
        r = panel(surf, (C.W - 220, 50, 208, 200), "Menu")
        self.menu.draw(surf, r.x + 12, r.y + 14, r.width - 20)
        if self.note:
            lines = wrap(self.note, Fonts.small, 400)
            pr = panel(surf, (12, C.H - 30 - 16 * len(lines), 420, 16 * len(lines) + 12))
            for i, line in enumerate(lines):
                text(surf, line, pr.x + 8, pr.y + 6 + i * 16, C.GOOD, Fonts.small)


class StatusScene(Modal):
    transparent = False

    def handle(self, e):
        if is_confirm(e) or is_cancel(e):
            self.finish()

    def draw(self, surf):
        st = self.app.state
        r = panel(surf, (12, 12, C.W - 24, C.H - 24), "Status")
        text(surf, st.name, r.x + 18, r.y + 14, C.ACCENT, Fonts.big)
        text(surf, f"Level {st.level}    XP {st.xp}/{xp_to_next(st.level)}    Gold {st.gold}", r.x + 18, r.y + 54)
        content = self.app.content
        stats = "   ".join(f"{reg.stat} {session.discipline_points(st, content, reg.id)}"
                           for reg in content.regions.values())
        text(surf, stats, r.x + 18, r.y + 76, C.BLUE)
        hours = st.playtime / 3600
        text(surf, f"(from mastery; each boosts damage in its land)    Play time {hours:.1f} h    "
                   f"Streak {st.streak()} day(s)", r.x + 18, r.y + 98, C.DIM, Fonts.small)
        y = r.y + 124
        for m in st.party:
            text(surf, m.name, r.x + 18, y)
            text(surf, f"HP {m.hp}/{m.max_hp}", r.x + 160, y, C.DIM)
            bar(surf, (r.x + 260, y + 6, 120, 8), m.hp / m.max_hp, C.GOOD)
            text(surf, f"FP {m.fp}/{m.max_fp}", r.x + 400, y, C.DIM)
            bar(surf, (r.x + 490, y + 6, 80, 8), m.fp / max(1, m.max_fp), C.BLUE)
            y += 30 if len(st.party) <= 5 else 24
        text(surf, "Z/Esc: back", r.x + 18, r.bottom - 24, C.DIM, Fonts.small)


class ItemsScene(Modal):
    transparent = False

    def __init__(self, app):
        super().__init__(app)
        self.note = ""
        self._build()

    def _build(self):
        inv = self.app.state.inventory
        self.ids = sorted(inv)
        items = self.app.content.items
        self.menu = Menu([f"{items[i].name} ×{inv[i]}" for i in self.ids] or ["(empty)"],
                         [items[i].effect in ("heal", "focus") for i in self.ids] or [False])
        self.menu.audio = self.app.audio

    def handle(self, e):
        r = self.menu.handle(e)
        if not r:
            return
        if r[0] == "cancel":
            self.finish()
            return
        item = self.app.content.items[self.ids[r[1]]]
        st = self.app.state
        target = min(st.party, key=lambda m: (m.hp / m.max_hp) if item.effect == "heal" else (m.fp / max(1, m.max_fp)))
        if not st.use_item(item.id):
            return
        if item.effect == "heal":
            target.hp = min(target.max_hp, target.hp + item.amount)
            self.note = f"{target.name} recovers HP."
        else:
            target.fp = min(target.max_fp, target.fp + item.amount)
            self.note = f"{target.name} recovers Focus."
        self.app.audio.play("heal")
        self._build()

    def draw(self, surf):
        r = panel(surf, (12, 12, C.W - 24, C.H - 24), "Items")
        self.menu.draw(surf, r.x + 16, r.y + 16, 280)
        if self.ids:
            item = self.app.content.items[self.ids[min(self.menu.index, len(self.ids) - 1)]]
            for i, line in enumerate(wrap(item.description, Fonts.main, 280)):
                text(surf, line, r.x + 320, r.y + 16 + i * 20, C.DIM)
        if self.note:
            text(surf, self.note, r.x + 320, r.y + 90, C.GOOD)
        text(surf, "Potions and tonics go to whoever needs them most. Z: use   Esc: back", r.x + 16,
             r.bottom - 24, C.DIM, Fonts.small)


class CodexScene(Modal):
    """Every lesson you've unlocked, by tier."""
    transparent = False

    def __init__(self, app):
        super().__init__(app)
        st = app.state
        self.ids = [c for c in app.content.concepts if srs.mastery(st.cards.get(c)) != "Unseen"]
        labels = []
        for cid in self.ids:
            c = app.content.concepts[cid]
            labels.append(f"{c.name}  [{srs.mastery(st.cards.get(cid))}]")
        self.menu = Menu(labels or ["(No lessons yet. Meet creatures in the Hollow.)"], [True] * len(labels) or [False],
                         visible=12)
        self.menu.audio = app.audio

    def handle(self, e):
        r = self.menu.handle(e)
        if not r:
            return
        if r[0] == "cancel":
            self.finish()
        elif self.ids:
            self.app.push(LessonScene(self.app, self.ids[r[1]]))

    def draw(self, surf):
        r = panel(surf, (12, 12, C.W - 24, C.H - 24), "The Codex")
        self.menu.draw(surf, r.x + 16, r.y + 16, 330, line_h=22)
        if self.ids:
            c = self.app.content.concepts[self.ids[self.menu.index]]
            for i, line in enumerate(wrap(c.summary, Fonts.main, 240)):
                text(surf, line, r.x + 360, r.y + 16 + i * 20, C.DIM)
        text(surf, "Z: read lesson   Esc: back", r.x + 16, r.bottom - 24, C.DIM, Fonts.small)


class AtlasScene(Modal):
    """The skill dashboard: mastery of every concept, what's due, accuracy, gate progress."""
    transparent = False

    def __init__(self, app):
        super().__init__(app)
        self.scroll = 0

    def handle(self, e):
        if e.type == pygame.KEYDOWN and e.key in (pygame.K_DOWN, pygame.K_s):
            self.scroll += 1
        elif e.type == pygame.KEYDOWN and e.key in (pygame.K_UP, pygame.K_w):
            self.scroll = max(0, self.scroll - 1)
        elif is_confirm(e) or is_cancel(e):
            self.finish()

    def draw(self, surf):
        st = self.app.state
        content = self.app.content
        now = time.time()
        r = panel(surf, (12, 12, C.W - 24, C.H - 24), "Atlas of Mastery")
        due = session.due_concepts(st, content, now)
        acc_all = [c.correct / c.attempts for c in st.cards.values() if c.attempts]
        sc = "  ".join(f"{reg.stat} {session.discipline_points(st, content, reg.id)}" for reg in content.regions.values())
        text(surf, f"{sc}    Due: {len(due)}    Streak: {st.streak()}d    "
                   f"Answers: {sum(c.attempts for c in st.cards.values())}", r.x + 16, r.y + 12, C.ACCENT)
        rows = []
        for region in content.regions.values():
            for tier in region.tiers:
                fam = session.familiar_count(st, tier.concepts)
                rows.append(("tier", f"{region.name} · {tier.name}   ({fam}/{len(tier.concepts)} Familiar+)"))
                for cid in tier.concepts:
                    rows.append(("concept", cid))
        gates = [(o["name"].removeprefix("The "), o["tiers"], f"cleared_{o['id']}")
                 for m in content.maps.values() for o in m.get("objects", []) if o["type"] == "gate"]
        for label, tiers, flag in gates:
            if not all(t in content.tiers for t in tiers):
                continue
            group = [c for t in tiers for c in content.tiers[t].concepts]
            need = math.ceil(0.8 * len(group))
            gate = "OPEN" if st.has(flag) else f"{session.familiar_count(st, group)}/{need} needed"
            rows.append(("tier", f"{label}: {gate}"))
        visible = 12
        self.scroll = min(self.scroll, max(0, len(rows) - visible))
        y = r.y + 40
        for kind, val in rows[self.scroll:self.scroll + visible]:
            if kind == "tier":
                text(surf, val, r.x + 16, y, C.BLUE)
            else:
                card = st.cards.get(val)
                m = srs.mastery(card)
                name = content.concepts[val].name
                pygame.draw.rect(surf, MASTERY_COLORS[m], (r.x + 24, y + 4, 12, 12))
                text(surf, name, r.x + 44, y, C.TEXT, Fonts.small)
                text(surf, m, r.x + 330, y, MASTERY_COLORS[m], Fonts.small)
                acc = srs.accuracy(card)
                if acc is not None:
                    text(surf, f"{acc * 100:.0f}% of {card.attempts}", r.x + 415, y, C.DIM, Fonts.small)
                if card and card.first_seen:
                    when = "DUE" if srs.is_due(card, now) else _fmt_wait(card.due - now)
                    text(surf, when, r.x + 500, y, C.BAD if when == "DUE" else C.DIM, Fonts.small)
            y += 20
        legend_x = r.x + 16
        for m in srs.MASTERY_LEVELS:
            pygame.draw.rect(surf, MASTERY_COLORS[m], (legend_x, r.bottom - 22, 10, 10))
            text(surf, m, legend_x + 14, r.bottom - 26, C.DIM, Fonts.small)
            legend_x += 20 + Fonts.small.size(m)[0] + 10
        text(surf, "↑↓ scroll   Esc: back", r.right - 150, r.bottom - 26, C.DIM, Fonts.small)


class OptionsScene(Modal):
    transparent = False

    def __init__(self, app):
        super().__init__(app)
        self.note = ""
        self._build()

    def _build(self):
        st = self.app.state
        self.menu = Menu([
            f"Encounter rate: {st.encounter_rate}",
            f"Sound: {'On' if self.app.audio.enabled else 'Off'}   (Ctrl+M anywhere)",
            f"Save folder: {self.app.settings.save_dir}",
            "Copy save code to clipboard (for another device)",
            "Load save code from clipboard",
            "Back",
        ], index=getattr(self, "menu", None).index if hasattr(self, "menu") else 0)
        self.menu.audio = self.app.audio

    def handle(self, e):
        r = self.menu.handle(e)
        if not r:
            return
        st = self.app.state
        if r[0] == "cancel" or r[1] == 5:
            self.finish()
            return
        i = r[1]
        if i == 0:
            order = list(C.ENCOUNTER_RATES)
            st.encounter_rate = order[(order.index(st.encounter_rate) + 1) % len(order)]
        elif i == 1:
            self.app.audio.set_enabled(not self.app.audio.enabled)
            st.sound = self.app.audio.enabled
        elif i == 2:
            def script():
                value = yield ("input", "Save folder. Point it at a Google Drive / Dropbox / OneDrive / Syncthing "
                                        "folder to sync between devices:", str(self.app.settings.save_dir))
                if value:
                    try:
                        Path(value).expanduser().mkdir(parents=True, exist_ok=True)
                        self.app.settings.save_dir = value
                        self.note = try_save(self.app)
                    except OSError as err:
                        self.note = f"Can't use that folder: {err}"
                self._build()
            run_script(self.app, script())
        elif i == 3:
            code = saveio.export_code(st)
            path = self.app.settings.save_dir / "save_code.txt"
            try:
                path.parent.mkdir(parents=True, exist_ok=True)
                path.write_text(code, encoding="utf-8")
            except OSError:
                pass
            try:
                pygame.scrap.put_text(code)
                self.note = f"Save code copied ({len(code)} chars). Also written to {path}"
            except Exception:
                self.note = f"Clipboard unavailable. Save code written to {path}"
        elif i == 4:
            try:
                code = pygame.scrap.get_text() or ""
                new = saveio.import_code(code)
            except Exception as err:
                self.note = f"No valid save code on the clipboard ({type(err).__name__})."
            else:
                def script():
                    pick = yield ("choice", f"Load the save for {new.name} (level {new.level})? "
                                            "Your current progress will be replaced.", ["Load it", "Cancel"])
                    if pick == 0:
                        from .explore import ExploreScene
                        self.app.state = new
                        try_save(self.app)
                        self.app.replace_all(ExploreScene(self.app))
                run_script(self.app, script())
        self._build()

    def draw(self, surf):
        r = panel(surf, (12, 12, C.W - 24, C.H - 24), "Options")
        self.menu.draw(surf, r.x + 16, r.y + 16, r.width - 32)
        if self.note:
            for i, line in enumerate(wrap(self.note, Fonts.small, r.width - 32)):
                text(surf, line, r.x + 16, r.y + 170 + i * 16, C.GOOD, Fonts.small)
        tips = ("Sync tip: on desktop, set the save folder to a synced cloud folder. On a phone (browser build), "
                "use save codes to move your progress.")
        for i, line in enumerate(wrap(tips, Fonts.small, r.width - 32)):
            text(surf, line, r.x + 16, r.bottom - 50 + i * 16, C.DIM, Fonts.small)
