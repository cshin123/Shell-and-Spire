"""The Real Forge Trials' hall: read a brief, get the sample app, and have your real work checked."""
from __future__ import annotations

import re
import threading

import pygame

from .. import config as C
from ..engine.ui import Fonts, Menu, is_cancel, is_confirm, panel, text, wrap
from ..learning import trials
from .common import Modal

PASS, FAIL, SKIP = (110, 220, 130), (240, 110, 100), (150, 150, 170)


def brief_text(trial_id: str) -> str:
    """The trial's section of TRIALS.md, as plain text."""
    md = (trials.SAMPLE / "TRIALS.md").read_text(encoding="utf-8")
    n = next((t.brief for t in trials.TRIALS if t.id == trial_id), 1)
    m = re.search(rf"## Trial {n}:.*?(?=\n---|\Z)", md, re.S)
    body = m.group(0) if m else md
    body = re.sub(r"^#+\s*", "", body, flags=re.M)
    body = body.replace("**", "").replace("`", "")
    # join the hard-wrapped lines of a list item, so the game can wrap them to its own width
    out: list[str] = []
    def indent(ln: str) -> int:
        return len(ln) - len(ln.lstrip())

    for line in body.split("\n"):
        word = line.strip()
        joins = (word and out and out[-1].strip() and indent(line) < 7 and indent(out[-1]) < 7
                 and not re.match(r"(- |\d+\. )", word))
        if joins:
            out[-1] = out[-1].rstrip() + " " + word
        else:
            out.append(line)
    return "\n".join(out)


class TrialScene(Modal):
    transparent = False

    def __init__(self, app, speaker: str = "Forgemaster Hale"):
        super().__init__(app)
        self.speaker = speaker
        self.mode = "list"
        self.trial: trials.Trial | None = None
        self.lines: list[tuple[str, tuple]] = []
        self.scroll = 0
        self.note = ""
        self.results: list[trials.Check] = []
        self.thread: threading.Thread | None = None
        self.bg: threading.Thread | None = None  # the last check started (it may still run after you leave it)
        self.t = 0.0
        self._list_menu()

    # ----- menus
    def _done(self, t: trials.Trial) -> bool:
        return self.app.state.has(f"trial_{t.id}_done")

    def _open(self, t: trials.Trial) -> bool:
        return not t.requires or self.app.state.has(t.requires)

    def _list_menu(self, index: int = 0):
        items = [("✓ " if self._done(t) else "  ") + t.name + ("" if self._open(t) else "  (locked)")
                 for t in trials.TRIALS] + ["Leave"]
        self.menu = Menu(items, index=index)
        self.menu.audio = self.app.audio

    def _trial_menu(self, index: int = 0):
        have = (trials.workspace() / "app.py").exists()
        items = ["Read the brief", "Open the folder" if have else "Copy Tallow Scales to a folder",
                 "Check my work", "Back"]
        busy = self.bg is not None and self.bg.is_alive()
        self.menu = Menu(items, enabled=[True, True, have and not busy, True], index=index)
        self.menu.audio = self.app.audio

    # ----- events
    def update(self, dt):
        self.t += dt
        if self.mode == "checking" and self.thread and not self.thread.is_alive():
            self.thread = None
            self._finish_check()

    def handle(self, e):
        if self.mode in ("brief", "results", "checking"):
            if e.type != pygame.KEYDOWN:
                return
            rows = self._rows()
            if e.key in (pygame.K_DOWN, pygame.K_s):
                self.scroll = min(max(0, len(self.lines) - rows), self.scroll + 1)
            elif e.key in (pygame.K_UP, pygame.K_w):
                self.scroll = max(0, self.scroll - 1)
            elif e.key == pygame.K_PAGEDOWN:
                self.scroll = min(max(0, len(self.lines) - rows), self.scroll + rows)
            elif e.key == pygame.K_PAGEUP:
                self.scroll = max(0, self.scroll - rows)
            elif (is_confirm(e) or is_cancel(e)) and self.mode != "checking":
                self.app.audio.play("blip")
                self.mode = "trial"
                self._trial_menu(2 if self.results else 0)
            elif is_cancel(e):  # leave while it runs: the check carries on, its result is dropped
                self.mode = "trial"
                self.thread = None
                self._trial_menu(2)
            return
        r = self.menu.handle(e)
        if r is None:
            return
        kind, i = r
        if self.mode == "list":
            if kind == "cancel" or i == len(trials.TRIALS):
                self.finish(None)
                return
            if not self._open(trials.TRIALS[i]):
                self.app.audio.play("deny")
                self.note = trials.TRIALS[i].locked_line
                return
            self.trial = trials.TRIALS[i]
            self.mode = "trial"
            self.note = ""
            self.results = []
            self._trial_menu()
            return
        # one trial
        if kind == "cancel" or i == 3:
            self.mode = "list"
            self._list_menu(trials.TRIALS.index(self.trial))
            return
        if i == 0:
            self._show_lines([(ln, C.TEXT) for ln in self._wrap(brief_text(self.trial.id))], "brief")
        elif i == 1:
            ws = trials.workspace()
            if (ws / "app.py").exists():
                ok = trials.open_folder(ws)
                self.note = "Opened the folder." if ok else f"The folder is {ws}"
            else:
                try:
                    ws, copied = trials.make_workspace(ws)
                    self.note = f"Copied {len(copied)} files. The app is waiting in the folder below."
                    self.app.audio.play("item")
                except OSError as ex:
                    self.note = f"Couldn't make the folder: {ex}"
            self._trial_menu(1)
        elif i == 2:
            self._start_check()

    # ----- checking
    def _start_check(self):
        self.results = []
        self.mode = "checking"
        self._show_lines([], "checking")
        folder = trials.workspace()
        checker = trials.CHECKERS[self.trial.id]
        box = self.results

        def work():
            try:
                checker(folder, report=box.append)
            except Exception as ex:  # a check must never take the game down
                box.append(trials.Check("The checker itself", "fail", f"It broke: {ex}"))

        self.thread = threading.Thread(target=work, daemon=True)
        self.thread.start()
        self.bg = self.thread

    def _finish_check(self):
        res = self.results
        passed = sum(c.ok for c in res)
        all_ok = bool(res) and passed == len(res)
        lines = [(f"{passed} of {len(res)} checks pass.", PASS if all_ok else C.ACCENT), ("", C.TEXT)]
        lines += self._result_lines(res)
        st = self.app.state
        flag = f"trial_{self.trial.id}_done"
        if all_ok and not st.has(flag):
            st.set(flag)
            st.gold += self.trial.reward_gold
            st.add_item(self.trial.reward_item, 1)
            item = self.app.content.items[self.trial.reward_item].name
            self.app.audio.play("levelup")
            lines = [(f"{self.speaker}: \"That's real work, shipped for real. The Forge remembers.\"", C.ACCENT),
                     (f"Trial passed! +{self.trial.reward_gold} gold, {item} ×1.", PASS), ("", C.TEXT)] + lines
        elif all_ok:
            lines.insert(0, ("Passed again. It still ships.", PASS))
        self.mode = "results"
        self._show_lines(lines, "results")

    def _result_lines(self, res) -> list[tuple[str, tuple]]:
        out = []
        for c in res:
            tag, col = {"pass": ("PASS", PASS), "fail": ("FAIL", FAIL)}.get(c.status, ("skip", SKIP))
            out.append((f"{tag}  {c.label}", col))
            if c.detail and c.status == "fail":
                out += [("      " + ln, C.DIM) for ln in self._wrap(c.detail, indent=6)]
        return out

    # ----- drawing
    def _wrap(self, s: str, indent: int = 0) -> list[str]:
        out = []
        for para in s.split("\n"):
            if not para.strip():
                out.append("")
                continue
            lead = para[:len(para) - len(para.lstrip())]
            pad = " " * (len(lead) + (2 if para.strip().startswith(("- ", "1.", "2.", "3.", "4.")) else 0))
            rows = wrap(para.strip(), Fonts.small, C.W - 80 - (indent + len(pad)) * 6)
            out += [lead + rows[0]] + [pad + r for r in rows[1:]]
        return out

    def _show_lines(self, lines, mode):
        self.lines = lines
        self.scroll = 0
        self.mode = mode

    def _rows(self) -> int:
        return 14

    def draw(self, surf):
        surf.fill(C.PANEL_DARK)
        r = panel(surf, (12, 14, C.W - 24, C.H - 28), "The Real Forge Trials")
        x = r.x + 18
        if self.mode == "list":
            text(surf, f"{self.speaker}: \"The isles taught you with ghosts of tools.", x, r.y + 12, C.ACCENT,
                 Fonts.small)
            text(surf, "These are the real ones. Do them on your own machine; I'll check your work.\"",
                 x + 12, r.y + 28, C.ACCENT, Fonts.small)
            self.menu.draw(surf, x + 6, r.y + 60, 300)
            if self.note:
                for k, ln in enumerate(wrap(self.note, Fonts.small, r.width - 40)[:2]):
                    text(surf, ln, x, r.bottom - 34 + k * 14, C.ACCENT, Fonts.small)
            y = r.y + 150
            for t in trials.TRIALS:
                col = PASS if self._done(t) else (C.TEXT if self._open(t) else C.DIM)
                text(surf, t.name + ("  (passed)" if self._done(t) else ""), x, y, col, Fonts.small)
                y += 15
                for ln in wrap(t.blurb, Fonts.small, r.width - 40)[:2]:
                    text(surf, ln, x + 10, y, C.DIM, Fonts.small)
                    y += 14
                y += 6
            return
        if self.mode == "trial":
            text(surf, self.trial.name + ("  ✓ passed" if self._done(self.trial) else ""), x, r.y + 10,
                 C.ACCENT, Fonts.big)
            y = r.y + 46
            for ln in wrap(self.trial.blurb, Fonts.small, r.width - 40):
                text(surf, ln, x, y, C.TEXT, Fonts.small)
                y += 15
            self.menu.draw(surf, x + 6, y + 10, 300)
            y += 10 + 4 * 22 + 8
            text(surf, "Folder:", x, y, C.DIM, Fonts.small)
            for ln in wrap(str(trials.workspace()), Fonts.small, r.width - 90):
                text(surf, ln, x + 56, y, C.BLUE, Fonts.small)
                y += 15
            if self.note:
                text(surf, self.note, x, y + 4, C.ACCENT, Fonts.small)
            text(surf, f"Reward: {self.trial.reward_gold} gold and a rare find.", x, r.bottom - 24, C.DIM, Fonts.small)
            return
        title = {"brief": self.trial.name + ": the brief", "checking": "Checking your work…",
                 "results": self.trial.name + ": the checks"}[self.mode]
        text(surf, title, x, r.y + 10, C.ACCENT, Fonts.main)
        lines = self.lines
        if self.mode == "checking":
            lines = self._result_lines(self.results)
            dots = "." * (1 + int(self.t * 2) % 3)
            slow = "  (a first docker build can take a few minutes)" if self.trial.id == "forge_crate" else ""
            lines = lines + [(f"working{dots}{slow}", C.DIM)]
            self.scroll = max(0, len(lines) - self._rows())
        y = r.y + 36
        for s, col in lines[self.scroll:self.scroll + self._rows()]:
            text(surf, s, x, y, col, Fonts.small, shadow=False)
            y += 16
        more = self.scroll + self._rows() < len(lines)
        hint = ("Esc: leave it running" if self.mode == "checking" else
                ("↓: more   " if more else "") + "Z/Esc: back")
        text(surf, hint, x, r.bottom - 22, C.DIM, Fonts.small)
