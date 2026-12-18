"""The challenge screen: where every question in the game is asked and answered.

Flow: (first meeting with a concept -> lesson) -> answer -> if wrong: damage,
explanation, one retry -> result recorded in spaced repetition.
"""
from __future__ import annotations

import random
from dataclasses import dataclass

import pygame

from .. import config as C
import threading

from ..engine.editor import CodeEditor
from ..engine.ui import Fonts, Menu, TextInput, is_confirm, panel, text, wrap
from ..learning import coderun, designsim, judge, session, srs
from ..learning.content import Challenge


def tolerance_note(ch: Challenge) -> str:
    """What an estimate accepts, in words: the same bounds the judge uses."""
    tol = float(ch.data.get("tolerance", 0.5))
    if tol == 0:
        return "Exact answer."
    if tol < 0.01:
        lo, hi = judge.estimate_bounds(ch)
        return f"{lo:.4g} to {hi:.4g} counts."
    return f"Within {tol:.0%} counts."
from ..learning.shell import build_fs, is_multi_step, judge_line
from .common import LessonScene, Modal
from .dashboard import draw_dashboard

TYPE_LABELS = {"mc": "Choose", "multi": "Choose all that apply", "fill": "Fill in", "order": "Put in order", "shell": "Shell",
               "estimate": "Estimate", "design": "Design", "trace": "Trace", "complexity": "Complexity",
               "fix": "Fix the line", "parsons": "Arrange the code", "code": "Write the code", "config": "Write the config",
               "pipeline": "Build the pipeline"}
SHELL_HISTORY: list[str] = []


@dataclass
class ChallengeResult:
    challenge_id: str
    concept: str
    correct_first: bool
    correct: bool
    used_hint: bool
    attempts: int


class ChallengeScene(Modal):
    transparent = True

    def __init__(self, app, challenge: Challenge, title: str = "", allow_retry: bool = True,
                 on_wrong=None, record: bool = True, intro_lesson: bool = True):
        super().__init__(app)
        self.ch = challenge
        self.concept = app.content.concepts[challenge.concept]
        self.title = title
        self.allow_retry = allow_retry
        self.on_wrong = on_wrong  # callable(attempt) -> message like "You take 6 damage!"
        self.record = record
        self.intro_pending = intro_lesson and srs.mastery(app.state.cards.get(challenge.concept)) == "Unseen"
        self.attempts = 0
        self.used_hint = False
        self.show_hint = False
        self.mode = "answer"  # answer | feedback
        self.feedback: list[tuple[str, tuple]] = []
        self.feedback_scroll = 0
        self.correct = False
        self.correct_first = False
        self.removed: set[str] = set()
        self.flash = ""
        self._setup_input()

    # ----- setup -----
    def _setup_input(self):
        t = self.ch.type
        if t == "mc":
            opts = list(self.ch.data["options"])
            random.shuffle(opts)
            self.options = [o for o in opts if o not in self.removed]
            self.menu = Menu([f"{chr(65 + i)}) {o}" for i, o in enumerate(self.options)], cancellable=False)
            self.menu.audio = self.app.audio
        elif t == "multi":
            self.options = list(self.ch.data["options"])
            random.shuffle(self.options)
            self.picked: set[str] = set()
            self._multi_menu(0)
        elif t in ("fill", "estimate", "trace", "complexity"):
            self.input = TextInput("", 60)
        elif t == "fix":
            self.code_lines = self.ch.code.split("\n")
            self.fix_line = None
            self.menu = Menu([f"{i + 1:>2}  {ln}" for i, ln in enumerate(self.code_lines)], cancellable=False,
                             visible=12)
            self.menu.audio = self.app.audio
        elif t == "parsons":
            want, distractors = judge.parsons_lines(self.ch)
            self.remaining = want + distractors
            random.shuffle(self.remaining)
            self.chosen = []
            self._parsons_menu()
        elif t in ("code", "config"):
            if t == "config":
                from ..learning.configcheck import ConfigProblem
                self.problem = ConfigProblem.from_challenge(self.ch)
            elif self.ch.data.get("script"):
                from ..learning.scripts import SCRIPTS
                self.problem = SCRIPTS[self.ch.data["script"]]
            else:
                from ..learning.problems import PROBLEMS
                self.problem = PROBLEMS[self.ch.data["problem"]]
            if getattr(self, "editor", None) is None:
                self.editor = CodeEditor(self.problem.starter, getattr(self.problem, "lang", "python"))
            self.runs = 0
            self.verdict = None
            self.running = None  # a thread while the runner works
            self.show_problem = False
            self.prompt_scroll = 0
        elif t == "pipeline":
            from ..learning import shipsim
            from .pipeline import PipelineBoard
            if getattr(self, "board", None) is None:
                self.board = PipelineBoard(shipsim.Spec.from_dict(self.ch.data["spec"]), self.app.audio)
        elif t == "design":
            from .design import DesignBoard
            if getattr(self, "board", None) is None:  # a retry keeps your design so you can adjust it
                self.board = DesignBoard(designsim.Spec.from_dict(self.ch.data["spec"]), self.app.audio)
        elif t == "order":
            self.remaining = list(self.ch.data["items"])
            random.shuffle(self.remaining)
            if self.remaining == list(self.ch.data["items"]) and len(self.remaining) > 1:
                self.remaining.reverse()
            self.chosen: list[str] = []
            self.menu = Menu(self.remaining[:], cancellable=False)
            self.menu.audio = self.app.audio
        elif t == "shell":
            self.fs = build_fs(self.ch.data.get("setup"))
            if self.ch.concept.startswith("ops."):
                self.fs.host = "tallow"  # the Forge Isles' machines
            self.term: list[tuple[str, tuple]] = []
            self.input = TextInput("", 240, SHELL_HISTORY)

    def _parsons_menu(self):
        self.menu = Menu([ln.replace("    ", "  ") for ln in self.remaining], cancellable=False, visible=6)
        self.menu.audio = self.app.audio

    def _start_run(self):
        code = self.editor.value
        box: dict = {}

        def work():
            try:
                judge_fn = getattr(self.problem, "judge", None)
                box["verdict"] = judge_fn(code) if judge_fn else coderun.run(self.problem, code)
            except Exception as ex:  # never let a runner problem crash the game
                box["verdict"] = coderun.Verdict(False, "The runner failed: " + str(ex))
        th = threading.Thread(target=work, daemon=True)
        th.start()
        self.running = (th, box)
        self.flash = "Running your " + ("script…" if getattr(self.problem, "lang", "") == "bash" else
                                        "checks…" if self.ch.type == "config" else "code…")

    def _finish_run(self, v: "coderun.Verdict"):
        self.running = None
        self.runs += 1
        self.verdict = v
        self.flash = ""
        self.editor.error_line = v.line
        if v.passed:
            self.correct_first = self.runs == 1
            self.attempts = 0
            details = [(v.summary, C.GOOD)]
            if self.runs > 1:
                details.append((f"Passed on run {self.runs}.", C.DIM))
            self._judge(True, "", "", details=details + [("", C.TEXT), ("A model solution:", C.ACCENT)] +
                        [(ln, C.TERM_TEXT) for ln in self.problem.solution.rstrip().split("\n")])
            self.correct_first = self.runs == 1
            return
        self.app.audio.play("wrong")
        if self.runs == 1 and self.on_wrong:
            msg = self.on_wrong(1)
            if msg:
                self.flash = msg

    def _give_up(self):
        self.attempts = 2  # no retry: the answer is shown
        self.runs = max(self.runs, 1)
        self._judge(False, "(gave up)", "", details=[("A model solution:", C.ACCENT)] +
                    [(ln, C.TERM_TEXT) for ln in self.problem.solution.rstrip().split("\n")])

    def _multi_menu(self, index: int):
        items = [("[x] " if o in self.picked else "[ ] ") + o for o in self.options] + ["SUBMIT"]
        self.menu = Menu(items, cancellable=False, index=index)
        self.menu.audio = self.app.audio

    def _prompt_str(self) -> str:
        return f"{self.fs.user}@{self.fs.host}:{self.fs.display_cwd()}$ "

    # ----- scene -----
    def update(self, dt):
        if self.intro_pending:
            self.intro_pending = False
            srs.mark_seen(self.app.state.card(self.ch.concept), _now())
            scene = LessonScene(self.app, self.ch.concept,
                                "Thessaly's voice echoes in your mind: \"A new piece of the old tongue. Learn it, then answer.\"")
            self.app.push(scene)
            return
        if hasattr(self, "input"):
            self.input.update(dt)
        if self.ch.type in ("code", "config") and self.mode == "answer":
            self.editor.update(dt)
            if self.running and not self.running[0].is_alive():
                self._finish_run(self.running[1]["verdict"])
        if getattr(self, "board", None) is not None:
            self.board.update(dt)

    def handle(self, e):
        if self.mode == "feedback":
            if e.type == pygame.KEYDOWN and e.key in (pygame.K_DOWN, pygame.K_s):
                self.feedback_scroll += 1
            elif e.type == pygame.KEYDOWN and e.key in (pygame.K_UP, pygame.K_w):
                self.feedback_scroll = max(0, self.feedback_scroll - 1)
            elif is_confirm(e):
                self._after_feedback()
            return
        if e.type == pygame.KEYDOWN and e.key == pygame.K_F1:
            self._use_hint()
            return
        if self.ch.type in ("code", "config"):
            self._handle_code(e)
            return
        if e.type == pygame.KEYDOWN and e.key == pygame.K_F2:
            self._use_lens()
            return
        t = self.ch.type
        if t == "mc" and self.ch.data.get("dashboard") and e.type == pygame.KEYDOWN and e.key == pygame.K_TAB:
            self.dash_pane = "changes" if getattr(self, "dash_pane", "changes") == "logs" else "logs"
            return
        if t == "mc":
            r = self.menu.handle(e)
            if r and r[0] == "select":
                chosen = self.options[r[1]]
                ok, why = judge.check_mc(self.ch, chosen)
                self._judge(ok, chosen, why)
        elif t == "multi":
            r = self.menu.handle(e)
            if r and r[0] == "select":
                if r[1] == len(self.options):
                    if self.picked:
                        ok, why = judge.check_multi(self.ch, self.picked)
                        self._judge(ok, "; ".join(o for o in self.options if o in self.picked), why)
                    else:
                        self.flash = "Pick at least one, then SUBMIT."
                else:
                    self.picked ^= {self.options[r[1]]}
                    self._multi_menu(r[1])
        elif t == "fill":
            if self.input.handle(e) == "submit" and self.input.value.strip():
                ok, why = judge.check_fill(self.ch, self.input.value)
                self._judge(ok, self.input.value.strip(), why)
        elif t == "estimate":
            if self.input.handle(e) == "submit" and self.input.value.strip():
                ok, why = judge.check_estimate(self.ch, self.input.value)
                self._judge(ok, self.input.value.strip(), why)
        elif t == "trace":
            if self.input.handle(e) == "submit" and self.input.value.strip():
                ok, why = judge.check_fill(self.ch, self.input.value)
                self._judge(ok, self.input.value.strip(), why)
        elif t == "complexity":
            if self.input.handle(e) == "submit" and self.input.value.strip():
                ok, why = judge.check_complexity(self.ch, self.input.value)
                self._judge(ok, self.input.value.strip(), why)
        elif t == "fix":
            if self.fix_line is not None and e.type == pygame.KEYDOWN and e.key in (pygame.K_BACKSPACE,
                                                                                    pygame.K_ESCAPE):
                self.fix_line = None
                self.menu = Menu([f"{i + 1:>2}  {ln}" for i, ln in enumerate(self.code_lines)],
                                 cancellable=False, visible=12)
                self.menu.audio = self.app.audio
                return
            r = self.menu.handle(e)
            if r and r[0] == "select":
                if self.fix_line is None:
                    self.fix_line = r[1] + 1
                    self.fixes = list(self.ch.data["fixes"])
                    random.shuffle(self.fixes)
                    self.menu = Menu(self.fixes, cancellable=False)
                    self.menu.audio = self.app.audio
                else:
                    fix = self.fixes[r[1]]
                    ok, why = judge.check_fix(self.ch, self.fix_line, fix)
                    self._judge(ok, f"line {self.fix_line}: {fix}", why)
        elif t == "parsons":
            if e.type == pygame.KEYDOWN and e.key == pygame.K_BACKSPACE and self.chosen:
                self.remaining.append(self.chosen.pop())
                self._parsons_menu()
                return
            r = self.menu.handle(e)
            if r and r[0] == "select":
                self.chosen.append(self.remaining.pop(r[1]))
                want, _ = judge.parsons_lines(self.ch)
                if len(self.chosen) == len(want):
                    ok, why = judge.check_parsons(self.ch, self.chosen)
                    self._judge(ok, "your arrangement", why)
                else:
                    self._parsons_menu()
        elif t in ("design", "pipeline"):
            if self.board.handle(e) == "run":
                self.submit_design()
        elif t == "order":
            if e.type == pygame.KEYDOWN and e.key == pygame.K_BACKSPACE and self.chosen:
                self.remaining.append(self.chosen.pop())
                self.menu = Menu(self.remaining[:], cancellable=False)
                self.menu.audio = self.app.audio
                return
            r = self.menu.handle(e)
            if r and r[0] == "select":
                self.chosen.append(self.remaining.pop(r[1]))
                if not self.remaining:
                    ok, why = judge.check_order(self.ch, self.chosen)
                    self._judge(ok, " → ".join(self.chosen), why)
                else:
                    self.menu = Menu(self.remaining[:], cancellable=False)
                    self.menu.audio = self.app.audio
        elif t == "shell":
            if e.type == pygame.KEYDOWN and is_multi_step(self.ch.data.get("check", {})):
                if e.key == pygame.K_F4:  # give up: show the answer
                    self._judge(False, "(gave up)", "")
                    return
                if e.key == pygame.K_F5:  # start the puzzle over
                    self.fs = build_fs(self.ch.data.get("setup"))
                    if self.ch.concept.startswith("ops."):
                        self.fs.host = "tallow"
                    self.term = [("(the puzzle is back as it started)", C.BLUE)]
                    self.app.audio.play("blip")
                    return
            if self.input.handle(e) == "submit":
                line = self.input.value.strip()
                self.input.value = ""
                self.input.cursor = 0
                if not line:
                    return
                self.term.append((self._prompt_str() + line, C.TEXT))
                if line == "clear":
                    self.term = []
                    return
                verdict, output, reason = judge_line(self.fs, self.ch.data.get("check", {}), line)
                if output:
                    for ol in output.split("\n"):
                        self.term.append((ol, C.TERM_TEXT))
                if verdict == "peek":
                    return
                why = reason
                self._judge(verdict == "correct", line, why, output)

    def _handle_code(self, e):
        if self.running:
            return
        if e.type == pygame.KEYDOWN:
            if e.key == pygame.K_F3:
                self.show_problem = not self.show_problem
                self.prompt_scroll = 0
                return
            if self.show_problem:
                if e.key in (pygame.K_DOWN, pygame.K_s):
                    self.prompt_scroll += 1
                elif e.key in (pygame.K_UP, pygame.K_w):
                    self.prompt_scroll = max(0, self.prompt_scroll - 1)
                elif e.key in (pygame.K_ESCAPE, pygame.K_RETURN):  # not Z: it would be typed into the code
                    self.show_problem = False
                return
            if e.key == pygame.K_F4:
                self._give_up()
                return
        if self.show_problem:
            return
        if self.editor.handle(e) == "run":
            self._start_run()

    def submit_design(self):
        report = self.board.run()
        details = [(("PASS  " if ok else "FAIL  ") + line, C.GOOD if ok else C.BAD) for line, ok in report.checks]
        details += [(h, C.ACCENT) for h in report.hints]
        what = self.board.design.summary() if self.ch.type == "design" else self.board.pipe.summary()
        self._judge(report.ok, what, "", details=details)

    # ----- items -----
    def _use_hint(self):
        if self.show_hint:
            return
        st = self.app.state
        hint = self.ch.hint or "Think about the lesson: " + self.concept.summary
        if st.inventory.get("scroll", 0) > 0:
            st.use_item("scroll")
            self.flash = "You unroll a Man-Page Scroll."
        elif st.hero.fp >= 3:
            st.hero.fp -= 3
            self.flash = "You focus (-3 FP) and recall a hint."
        else:
            self.flash = "No Man-Page Scrolls and not enough Focus (3)."
            self.app.audio.play("deny")
            return
        self.app.audio.play("item")
        self.hint_text = hint
        self.show_hint = True
        self.used_hint = True

    def _use_lens(self):
        if self.ch.type != "mc":
            return
        st = self.app.state
        if st.inventory.get("lens", 0) <= 0:
            self.flash = "You have no Lens of Elimination."
            self.app.audio.play("deny")
            return
        correct = judge.mc_correct_option(self.ch)
        wrongs = [o for o in self.options if o != correct]
        if len(wrongs) <= 1:
            self.flash = "The Lens can't narrow it further."
            return
        st.use_item("lens")
        drop = random.choice(wrongs)
        self.removed.add(drop)
        i = self.options.index(drop)
        self.options.pop(i)
        self.menu = Menu([f"{chr(65 + k)}) {o}" for k, o in enumerate(self.options)], cancellable=False)
        self.menu.audio = self.app.audio
        self.flash = "The Lens burns away one false answer."
        self.app.audio.play("item")

    # ----- judging -----
    def _judge(self, ok: bool, given: str, why: str, output: str = "", details=None):
        self.attempts += 1
        self.mode = "feedback"
        self.feedback_scroll = 0
        fb: list[tuple[str, tuple]] = []
        if ok:
            self.correct = True
            if self.attempts == 1:
                self.correct_first = True
            self.app.audio.play("correct")
            fb.append(("Correct!", C.GOOD))
            fb.extend(details or [])
            fb.append(("", C.TEXT))
            fb.append((self.ch.explanation, C.TEXT))
        else:
            self.app.audio.play("wrong")
            fb.append(("Not quite.", C.BAD))
            if self.on_wrong:
                msg = self.on_wrong(self.attempts)
                if msg:
                    fb.append((msg, C.BAD))
            fb.append(("", C.TEXT))
            fb.append(("Your answer: " + given, C.DIM))
            fb.extend(details or [])
            if output:
                shown = output if len(output) < 240 else output[:240] + "…"
                fb.append(("Output: " + shown, C.TERM_TEXT))
            if why:
                fb.append((why, C.ACCENT))
            fb.append(("", C.TEXT))
            fb.append((self.ch.explanation, C.TEXT))
            if self.allow_retry and self.attempts == 1:
                fb.append(("", C.TEXT))
                if self.ch.generated and self.ch.type not in ("design", "pipeline"):
                    fb.append(("Try a fresh variant of the same question. (A correct retry still counts, "
                               "at reduced power.)", C.BLUE))
                else:
                    fb.append(("Try again. (A correct retry still counts, at reduced power.)", C.BLUE))
            else:
                fb.append(("", C.TEXT))
                ans = judge.correct_answer_text(self.ch)
                if "\n" in ans:  # code: show it as code
                    fb.append(("Answer:", C.GOOD))
                    fb.extend((ln, C.TERM_TEXT) for ln in ans.strip("\n").split("\n"))
                elif self.ch.type not in ("code", "config"):
                    fb.append(("Answer: " + ans, C.GOOD))
        self.feedback = fb

    def _after_feedback(self):
        if self.ch.type in ("code", "config") or self.correct or not (self.allow_retry and self.attempts == 1):
            self._finish()
            return
        # retry. A generated challenge comes back as a close variant (same kind of question, new
        # names and numbers), so the explanation you just read has to be understood, not copied.
        if self.ch.generated and self.ch.type not in ("design", "pipeline"):
            from ..learning import generators
            variant = generators.generate(self.ch.concept, name=self.ch.id.rsplit(".", 1)[-1])
            if variant is not None:
                self.ch = variant
                self.removed = set()
        self.mode = "answer"
        self.flash = ""
        self.show_hint = False
        self._setup_input()

    def _finish(self):
        first, hint = self.correct_first, self.used_hint
        if self.ch.type in ("code", "config") and self.correct and not first:
            first, hint = True, True  # PRD §9.2: a pass after failed runs is "hard", not a lapse
        if self.record:
            session.record(self.app.state, self.ch.concept, first, self.correct, hint, _now())
        self.finish(ChallengeResult(self.ch.id, self.ch.concept, first, self.correct, hint,
                                    max(1, self.attempts)))

    # ----- drawing -----
    def draw(self, surf):
        shade = pygame.Surface((C.W, C.H), pygame.SRCALPHA)
        shade.fill((0, 0, 0, 170))
        surf.blit(shade, (0, 0))
        r = panel(surf, (10, 8, C.W - 20, C.H - 16), color=(18, 22, 48))
        if self.ch.type in ("code", "config") and self.mode == "answer":
            self._draw_code(surf, r)
            return
        x0 = r.x + 14
        y = r.y + 10
        level = {1: "Easy", 2: "Medium", 3: "Hard"}.get(self.ch.difficulty, "")
        kind = self.ch.data.get("label") or TYPE_LABELS.get(self.ch.type, self.ch.type)
        label = f"{self.concept.name} · {kind} · {level}"
        if self.title:
            text(surf, self.title, x0, y, C.ACCENT)
            y += 20
        text(surf, label, x0, y, C.DIM, Fonts.small)
        y += 20
        if self.attempts == 1 and not self.correct and self.mode == "answer":
            text(surf, "Retry", r.right - 60, r.y + 10, C.BLUE, Fonts.small)
        for line in wrap(self.ch.prompt, Fonts.main, r.width - 30):
            text(surf, line, x0, y)
            y += 20
        if self.ch.code and self.ch.type == "fix" and self.mode == "answer":
            pass  # the code is the menu
        elif self.ch.code:
            code_lines = self.ch.code.split("\n")
            box = pygame.Rect(x0, y + 4, r.width - 28, 8 + 17 * len(code_lines))
            pygame.draw.rect(surf, C.TERM_BG, box)
            for i, cl in enumerate(code_lines):
                text(surf, cl, box.x + 8, box.y + 4 + i * 17, C.TERM_TEXT, Fonts.mono, shadow=False)
            y = box.bottom + 4
        dash = self.ch.data.get("dashboard") if self.ch.type == "mc" else None
        if dash and self.mode == "answer":
            dh = min(190, max(120, r.bottom - 34 - 22 * len(self.options) - (y + 6)))
            draw_dashboard(surf, pygame.Rect(x0, y + 4, r.width - 28, dh), dash, getattr(self, "dash_pane", "changes"))
            y += dh + 6
        if self.show_hint and self.mode == "answer":
            for line in wrap("Hint: " + self.hint_text, Fonts.small, r.width - 30):
                text(surf, line, x0, y + 2, C.BLUE, Fonts.small)
                y += 16
        y += 8
        bottom = r.bottom - 26
        if self.mode == "feedback":
            self._draw_feedback(surf, pygame.Rect(x0, y, r.width - 28, bottom - y))
            text(surf, "Z/Enter: " + ("continue" if self.correct or not (self.allow_retry and self.attempts == 1)
                                      else "retry") + "   ↑↓: scroll", x0, r.bottom - 22, C.DIM, Fonts.small)
            return
        t = self.ch.type
        if t in ("mc", "multi"):
            self.menu.draw(surf, x0 + 6, y, r.width - 40)
        elif t in ("design", "pipeline"):
            self.board.draw(surf, pygame.Rect(x0, y, r.width - 28, bottom - y - 4))
        elif t == "fix":
            if self.fix_line is None:
                text(surf, "Which line has the bug?", x0, y, C.BLUE, Fonts.small)
                self.menu.draw(surf, x0 + 6, y + 18, r.width - 40, font=Fonts.mono, line_h=17)
            else:
                text(surf, f"Line {self.fix_line}:  {self.code_lines[self.fix_line - 1].strip()}", x0, y, C.BLUE,
                     Fonts.mono)
                text(surf, "Replace it with:", x0, y + 22, C.DIM, Fonts.small)
                self.menu.draw(surf, x0 + 6, y + 42, r.width - 40, font=Fonts.mono, line_h=20)
        elif t == "parsons":
            box = pygame.Rect(x0, y, r.width - 28, 8 + 15 * max(1, len(self.chosen)))
            pygame.draw.rect(surf, C.TERM_BG, box)
            if not self.chosen:
                text(surf, "(pick the first line)", box.x + 8, box.y + 3, C.DIM, Fonts.small, shadow=False)
            for i, ln in enumerate(self.chosen[-8:]):
                text(surf, ln, box.x + 8, box.y + 3 + i * 15, C.TERM_TEXT, Fonts.mono, shadow=False)
            self.menu.draw(surf, x0 + 6, box.bottom + 8, r.width - 40, font=Fonts.mono, line_h=17)
        elif t in ("fill", "estimate", "trace", "complexity"):
            unit = self.ch.data.get("unit")
            hint = ("Your estimate" + (f" ({unit}):" if unit else ":") if t == "estimate" else
                    "Big-O (like O(n log n)):" if t == "complexity" else "Your answer:")
            text(surf, hint, x0, y, C.DIM)
            box = pygame.Rect(x0, y + 22, r.width - 28, 28)
            pygame.draw.rect(surf, C.TERM_BG, box)
            pygame.draw.rect(surf, C.DIM, box, 1)
            self.input.draw(surf, box.x + 8, box.y + 6, "> ", C.TERM_TEXT, width=box.width)
            if t == "estimate":
                text(surf, tolerance_note(self.ch) + " Write it any way: 3500, 3.5k, 2 million, 500GB.",
                     x0, box.bottom + 6, C.DIM, Fonts.small)
        elif t == "order":
            chosen = " → ".join(self.chosen) if self.chosen else "(pick the first)"
            for line in wrap("Order: " + chosen, Fonts.main, r.width - 30):
                text(surf, line, x0, y, C.BLUE)
                y += 20
            self.menu.draw(surf, x0 + 6, y + 6, r.width - 40)
        elif t == "shell":
            box = pygame.Rect(x0, y, r.width - 28, bottom - y - 4)
            pygame.draw.rect(surf, C.TERM_BG, box)
            pygame.draw.rect(surf, C.DIM, box, 1)
            lines: list[tuple[str, tuple]] = []
            for s, col in self.term:
                for wl in wrap(s, Fonts.mono, box.width - 16) or [""]:
                    lines.append((wl, col))
            rows = max(1, (box.height - 30) // 17)
            for i, (s, col) in enumerate(lines[-rows:]):
                text(surf, s, box.x + 8, box.y + 6 + i * 17, col, Fonts.mono, shadow=False)
            self.input.draw(surf, box.x + 8, box.bottom - 24, self._prompt_str(), C.TEXT, width=box.width - 16)
        help_parts = []
        if t in ("fill", "shell", "estimate", "trace", "complexity"):
            help_parts.append("Enter: submit")
        if t == "fix":
            help_parts.append("Z: pick" + ("   Bksp: other line" if self.fix_line else ""))
        if t == "parsons":
            help_parts.append("Z: place line  Bksp: undo")
        if t == "design":
            help_parts.append("Up/Down: choose  Left/Right: change  Z: run")
        if t == "pipeline":
            help_parts = ["Z: toggle/change", "←/→: move stage"]
        if t == "multi":
            help_parts.append("Z: tick/untick   then SUBMIT")
        if t == "order":
            help_parts.append("Z: pick  Bksp: undo")
        multi = t == "shell" and is_multi_step(self.ch.data.get("check", {}))
        if multi:
            help_parts = ["Enter: run a step", "F5: start over", "F4: give up"]
        elif t == "shell":
            help_parts.append("ls/cat/pwd: free looks  ↑: history")
        help_parts.append(f"F1: hint (×{self.app.state.inventory.get('scroll', 0)})" if multi else
                          f"F1: hint (Scroll ×{self.app.state.inventory.get('scroll', 0)} or 3 FP)")
        if t == "mc":
            help_parts.append(f"F2: Lens ×{self.app.state.inventory.get('lens', 0)}")
            if (self.ch.data.get("dashboard") or {}).get("logs"):
                help_parts.append("Tab: logs/changes")
        text(surf, "   ".join(help_parts), x0, r.bottom - 22, C.DIM, Fonts.small)
        if self.flash:
            text(surf, self.flash, r.right - 14 - Fonts.small.size(self.flash)[0], r.y + 10, C.BLUE, Fonts.small)

    def _draw_code(self, surf, r: pygame.Rect):
        x0, y = r.x + 12, r.y + 8
        kind = self.ch.data.get("label") or ("Write the config" if self.ch.type == "config" else "Write the code")
        if self.title:
            text(surf, self.title, x0, y, C.ACCENT)
            y += 18
        text(surf, f"{self.concept.name} · {kind}", x0, y, C.DIM, Fonts.small)
        if self.flash:
            text(surf, self.flash, r.right - 12 - Fonts.small.size(self.flash)[0], y, C.BLUE, Fonts.small)
        y += 18
        width = r.width - 24
        if self.show_problem:
            lines = []
            for para in self.ch.prompt.split("\n"):
                lines += wrap(para, Fonts.small, width) or [""]
            if self.show_hint:
                lines += [""] + wrap("Hint: " + self.hint_text, Fonts.small, width)
            rows = (r.bottom - 30 - y) // 15
            self.prompt_scroll = min(self.prompt_scroll, max(0, len(lines) - rows))
            for i, ln in enumerate(lines[self.prompt_scroll:self.prompt_scroll + rows]):
                text(surf, ln, x0, y + i * 15, C.TEXT, Fonts.small)
            text(surf, "F3/Esc: back to the code   ↑↓: scroll", x0, r.bottom - 20, C.DIM, Fonts.small)
            return
        # a short version of the problem: the first paragraph, cut to three lines
        head = wrap(self.ch.prompt.split("\n")[0], Fonts.small, width)
        if self.show_hint:
            head = head[:2] + wrap("Hint: " + self.hint_text, Fonts.small, width)[:2]
        for i, ln in enumerate(head[:3]):
            text(surf, ln, x0, y + i * 15, C.BLUE if ln.startswith("Hint") else C.TEXT, Fonts.small)
        if len(head) > 3 or "Examples" in self.ch.prompt:
            more = "F3: full problem and examples"
            text(surf, more, r.right - 12 - Fonts.small.size(more)[0], y + min(3, len(head)) * 15 - 1, C.ACCENT,
                 Fonts.small)
        y += min(3, len(head)) * 15 + 14
        out_h = 60
        box = pygame.Rect(x0, y, width, r.bottom - 24 - out_h - y)
        self.editor.draw(surf, box, focused=not self.running)
        oy = box.bottom + 4
        v = self.verdict
        if self.running:
            dots = "." * (1 + int(pygame.time.get_ticks() / 300) % 3)
            text(surf, "The engine runs your procedure" + dots, x0, oy, C.ACCENT, Fonts.small)
        elif v is not None:
            text(surf, v.summary, x0, oy, C.GOOD if v.passed else C.BAD, Fonts.small)
            rows = [ln for d in v.details if d for ln in wrap(d, Fonts.small, width)]
            for i, ln in enumerate(rows[:3]):
                text(surf, ln, x0, oy + 14 + i * 14, C.TEXT, Fonts.small)
        else:
            idle = ("Write the script, then run it against the hidden tests." if self.ch.data.get("script") else
                    f"Write {self.problem.file}, then run the checks." if self.ch.type == "config" else
                    "Write the function, then run it against the hidden tests.")
            text(surf, idle, x0, oy, C.DIM, Fonts.small)
        help_ = (f"Ctrl+Enter/F5: run   F3: problem   F1: hint ({self.app.state.inventory.get('scroll', 0)} "
                 f"scrolls or 3 FP)   F4: give up")
        text(surf, help_, x0, r.bottom - 18, C.DIM, Fonts.small)

    def _draw_feedback(self, surf, area: pygame.Rect):
        lines: list[tuple[str, tuple]] = []
        for s, col in self.feedback:
            if col == C.TERM_TEXT and s.startswith(" ") or s.startswith("def "):
                lines.append((s, "code"))  # code keeps its indentation, in a fixed-width font
                continue
            for wl in wrap(s, Fonts.main, area.width) or [""]:
                lines.append((wl, col))
        rows = max(1, area.height // 20)
        self.feedback_scroll = min(self.feedback_scroll, max(0, len(lines) - rows))
        for i, (s, col) in enumerate(lines[self.feedback_scroll:self.feedback_scroll + rows]):
            if col == "code":
                text(surf, s, area.x + 8, area.y + i * 20, C.TERM_TEXT, Fonts.mono)
            else:
                text(surf, s, area.x, area.y + i * 20, col)


def _now() -> float:
    import time
    return time.time()
