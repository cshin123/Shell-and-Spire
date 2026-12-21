"""A headless driver that plays the real game by sending key events.

Used by the smoke test and to take screenshots for review:
    python -m tests.driver <screenshot_dir>
"""
from __future__ import annotations

import os
import sys
import tempfile

os.environ.setdefault("SDL_VIDEODRIVER", "dummy")
os.environ.setdefault("SDL_AUDIODRIVER", "dummy")
os.environ.setdefault("SHELL_SPIRE_HOME", tempfile.mkdtemp(prefix="ss_test_"))

import pygame  # noqa: E402

from game.engine.app import App  # noqa: E402
from game.learning import judge  # noqa: E402
from game.scenes.battle import BattleScene  # noqa: E402
from game.scenes.challenge import ChallengeScene  # noqa: E402
from game.scenes.common import ChoiceScene, DialogueScene, LessonScene, TextPromptScene  # noqa: E402
from game.scenes.explore import ExploreScene  # noqa: E402
from game.scenes.title import TitleScene  # noqa: E402

DT = 1 / 60


class Driver:
    def __init__(self, shots: str | None = None):
        self.app = App(headless=True)
        self.app.push(TitleScene(self.app))
        self.shots = shots
        self.n = 0
        self.answered: list[str] = []
        self.tick(3)

    def tick(self, frames: int = 1, events=None):
        for i in range(frames):
            self.app.step(DT, events if i == 0 and events else [])

    def key(self, key, frames: int = 2):
        self.tick(1, [pygame.event.Event(pygame.KEYDOWN, key=key, mod=0, unicode="")])
        self.tick(frames)

    def type(self, s: str):
        self.tick(2)
        for ch in s:
            self.tick(1, [pygame.event.Event(pygame.TEXTINPUT, text=ch)])

    def shot(self, name: str):
        if self.shots:
            os.makedirs(self.shots, exist_ok=True)
            self.n += 1
            pygame.image.save(self.app.screen, os.path.join(self.shots, f"{self.n:02d}_{name}.png"))

    @property
    def top(self):
        return self.app.top

    def answer(self, correct: bool = True):
        """Answer the challenge on top of the stack, then dismiss the feedback."""
        ch_scene = self.top
        assert isinstance(ch_scene, ChallengeScene), type(ch_scene)
        ch = ch_scene.ch
        self.answered.append(ch.id)
        if ch.type == "mc":
            want = judge.mc_correct_option(ch)
            options = ch_scene.options
            idx = options.index(want) if correct else next(i for i, o in enumerate(options) if o != want)
            ch_scene.menu.index = idx
            self.key(pygame.K_RETURN)
        elif ch.type == "multi":
            want = set(ch.data["answers"])
            pick = want if correct else {next(o for o in ch_scene.options if o not in want)}
            for o in ch_scene.options:
                if o in pick:
                    ch_scene.menu.index = ch_scene.options.index(o)
                    self.key(pygame.K_RETURN)
            ch_scene.menu.index = len(ch_scene.options)
            self.key(pygame.K_RETURN)
        elif ch.type in ("fill", "trace"):
            self.type(str(ch.data["answers"][0]) if correct else "definitely wrong")
            self.key(pygame.K_RETURN)
        elif ch.type == "complexity":
            self.type(f"O({ch.data['answers'][0]})" if correct else "O(n!)")
            self.key(pygame.K_RETURN)
        elif ch.type == "fix":
            line = ch.data["bug_line"] if correct else (1 if ch.data["bug_line"] != 1 else 2)
            ch_scene.menu.index = line - 1
            self.key(pygame.K_RETURN)
            if ch_scene.mode == "answer":
                ch_scene.menu.index = ch_scene.fixes.index(str(ch.data["answer"]))
                self.key(pygame.K_RETURN)
        elif ch.type == "parsons":
            want, distractors = judge.parsons_lines(ch)
            lines = want if correct else (distractors + want)[:len(want)]
            for ln in lines:
                ch_scene.menu.index = ch_scene.remaining.index(ln)
                self.key(pygame.K_RETURN)
        elif ch.type == "code":
            from game.learning.problems import PROBLEMS
            from game.learning.scripts import SCRIPTS
            self.tick(3)  # arm the editor
            if ch.data.get("script"):
                p = SCRIPTS[ch.data["script"]]
                ch_scene.editor.set_value(p.solution if correct else "#!/bin/bash\nexit 3\n")
            else:
                p = PROBLEMS[ch.data["problem"]]
                ch_scene.editor.set_value(p.solution if correct else f"def {p.func}(*args):\n    return None\n")
            self.key(pygame.K_F5)
            for _ in range(2000):  # the runner works in a thread
                self.tick(1)
                if not ch_scene.running:
                    break
                import time
                time.sleep(0.01)
            if not correct:
                assert ch_scene.mode == "answer" and ch_scene.verdict and not ch_scene.verdict.passed
                self.key(pygame.K_F4)
        elif ch.type == "order":
            items = list(ch.data["items"]) if correct else list(reversed(ch.data["items"]))
            for it in items:
                ch_scene.menu.index = ch_scene.remaining.index(it)
                self.key(pygame.K_RETURN)
        elif ch.type == "shell":
            from game.learning.shell import is_multi_step, is_output_check
            check = ch.data.get("check") or {}
            if not correct and is_multi_step(check):
                self.type("ls")
                self.key(pygame.K_RETURN)
                self.key(pygame.K_F4)  # a multi-step puzzle: give up
            else:
                wrong = "cat /no/such/file" if is_output_check(check) else "rm -rf nothing_here"
                for line in (str(ch.data["accepted_examples"][0]).split("\n") if correct else [wrong]):
                    if ch_scene.mode != "answer":
                        break
                    self.type(line)
                    self.key(pygame.K_RETURN)
        elif ch.type == "config":
            self.tick(3)  # arm the editor
            ch_scene.editor.set_value(str(ch.data["solution"]) if correct else str(ch.data.get("starter", "")))
            self.key(pygame.K_F5)
            for _ in range(2000):
                self.tick(1)
                if not ch_scene.running:
                    break
                import time
                time.sleep(0.01)
            if not correct:
                assert ch_scene.mode == "answer" and ch_scene.verdict and not ch_scene.verdict.passed
                self.key(pygame.K_F4)
        elif ch.type == "pipeline":
            from game.learning.shipsim import Pipeline
            board = ch_scene.board
            if correct:
                board.pipe = Pipeline.from_dict(ch.data["solution"])
            board.index = len(board.rows) - 1
            self.key(pygame.K_RETURN)
        elif ch.type == "estimate":
            self.type(str(ch.data["answer"]) if correct else str(float(ch.data["answer"]) * 1000 + 7))
            self.key(pygame.K_RETURN)
        elif ch.type == "design":
            from game.learning.designsim import Design
            board = ch_scene.board
            board.design = Design.from_dict(ch.data["solution"]) if correct else Design()
            board.index = board.rows.index("run")
            self.key(pygame.K_RETURN)
        assert ch_scene.mode == "feedback", ("challenge did not reach feedback", ch.id,
                                             [t for t, _ in getattr(ch_scene, "term", [])][-8:])

    def advance_until(self, cond, limit: int = 200, answer_correct: bool = True, shoot: set | None = None):
        """Press through dialogue/lessons/battles (answering challenges) until cond() is true."""
        seen = set()
        for _ in range(limit):
            if cond():
                return True
            top = self.top
            name = type(top).__name__
            if shoot is not None and name in shoot and name not in seen:
                seen.add(name)
                self.shot(name)
            if isinstance(top, ChallengeScene):
                if top.mode == "answer":
                    self.answer(answer_correct)
                else:
                    self.key(pygame.K_RETURN)
            elif isinstance(top, (DialogueScene, LessonScene)):
                self.key(pygame.K_z)
            elif isinstance(top, ChoiceScene):
                self.key(pygame.K_RETURN)
            elif isinstance(top, TextPromptScene):
                self.type("Rin")
                self.key(pygame.K_RETURN)
            elif isinstance(top, BattleScene):
                self.key(pygame.K_RETURN)  # Attack / confirm messages / first target
            else:
                self.tick(1)
        return cond()

    def explore(self) -> ExploreScene:
        return next(s for s in self.app.stack if isinstance(s, ExploreScene))

    def teleport(self, map_id: str, x: int, y: int, facing: str):
        ex = self.explore()
        ex.load_map(map_id, x, y, facing, autosave=False)

    def interact(self):
        self.key(pygame.K_z)

    def step_onto(self, map_id: str, x: int, y: int, facing: str):
        """Stand on (x, y) as if you had just walked there (warps and encounters fire)."""
        from game.scenes.explore import FACING
        dx, dy = FACING[facing]
        self.teleport(map_id, x - dx, y - dy, facing)
        ex = self.explore()
        ex.trail.append((ex.app.state.x, ex.app.state.y))
        ex.app.state.x, ex.app.state.y = x, y
        ex.grace = 99
        ex.arrive()
        self.tick(2)


def play_through(shots: str | None = None) -> Driver:
    d = Driver(shots)
    d.shot("title")
    d.key(pygame.K_RETURN)  # New Game
    d.shot("prologue")
    assert d.advance_until(lambda: isinstance(d.top, ExploreScene) and len(d.app.stack) == 1)
    st = d.app.state
    assert st.name == "Rin"
    d.shot("rootholm")

    # meet Thessaly (north of her, facing down)
    d.teleport("rootholm", 15, 10, "down")
    d.interact()
    d.shot("thessaly")
    assert d.advance_until(lambda: isinstance(d.top, ChoiceScene))
    d.top.menu.index = 3  # Farewell
    d.key(pygame.K_RETURN)
    assert st.has("met_thessaly") and st.inventory.get("echo") == 1

    # recruit Maren
    d.teleport("rootholm", 14, 2, "right")
    d.interact()
    assert d.advance_until(lambda: isinstance(d.top, ExploreScene))
    assert st.has("maren_joined") and st.member("maren")

    # side quest (Wren)
    d.teleport("rootholm", 8, 11, "down")
    d.interact()
    assert d.advance_until(lambda: isinstance(d.top, ChallengeScene), shoot={"ChoiceScene"})
    d.tick(2)
    d.shot("quest_shell_challenge")
    assert d.advance_until(lambda: isinstance(d.top, ExploreScene), shoot={"LessonScene"})
    assert st.has("quest_wren_log_done")

    # a battle in the Hollow: answer correctly
    d.teleport("hollow_1", 5, 13, "up")
    ex = d.explore()
    xp_before, lvl_before = st.xp, st.level
    ex.start_encounter()
    d.tick(3)
    d.shot("battle")
    assert d.advance_until(lambda: isinstance(d.top, ChallengeScene) and d.top.mode == "answer")
    d.tick(2)
    d.shot("challenge")
    assert d.advance_until(lambda: isinstance(d.top, ExploreScene), limit=400)
    assert (st.level, st.xp) != (lvl_before, xp_before)

    # a wrong answer: damage + explanation + retry
    ex.start_encounter()
    assert d.advance_until(lambda: isinstance(d.top, ChallengeScene) and d.top.mode == "answer")
    hp = st.hero.hp
    d.answer(correct=False)
    d.shot("wrong_feedback")
    assert st.hero.hp < hp
    d.key(pygame.K_RETURN)  # retry
    assert d.top.mode == "answer" and d.top.attempts == 1
    d.answer(correct=True)
    assert d.advance_until(lambda: isinstance(d.top, ExploreScene), limit=400)

    # rune door obstacle with Maren
    d.teleport("hollow_1", 10, 6, "right")
    st.card("linux.nav.pwd_cd").first_seen = st.card("linux.nav.pwd_cd").first_seen or 1.0
    d.interact()
    assert d.advance_until(lambda: isinstance(d.top, ExploreScene))
    assert st.has("cleared_rune_door")

    # menus
    d.key(pygame.K_ESCAPE)
    d.shot("pause_menu")
    d.top.menu.index = 3
    d.key(pygame.K_RETURN)
    d.shot("atlas")
    d.key(pygame.K_ESCAPE)
    d.top.menu.index = 2
    d.key(pygame.K_RETURN)
    d.shot("codex")
    d.key(pygame.K_ESCAPE)
    d.top.menu.index = 4
    d.key(pygame.K_RETURN)  # save
    d.key(pygame.K_ESCAPE)
    assert isinstance(d.top, ExploreScene)

    # gate + boss: make every concept Familiar, then fight
    for cid in d.app.content.concepts:
        card = st.card(cid)
        card.first_seen = card.first_seen or 1.0
        card.graduated = True
        card.interval_days = 1.0
        card.due = 10 ** 12
    st.party[0].max_hp = st.party[0].hp = 500
    st.party[0].fp = st.party[0].max_fp = 50
    d.teleport("hollow_3", 10, 4, "right")
    d.interact()
    assert d.advance_until(lambda: isinstance(d.top, ExploreScene))
    assert st.has("cleared_vault_gate")
    d.teleport("hollow_3", 16, 2, "right")
    d.interact()
    assert d.advance_until(lambda: isinstance(d.top, BattleScene))
    # use Skill -> Break the Seal each turn
    for _ in range(60):
        if not isinstance(d.top, (BattleScene, ChallengeScene, DialogueScene, LessonScene, ChoiceScene)):
            break
        top = d.top
        if isinstance(top, BattleScene) and top.waiting == "menu" and top.menu_title == "Command":
            top.menu.index = 1
            d.key(pygame.K_RETURN)
            if isinstance(d.top, BattleScene) and d.top.waiting == "menu":
                d.top.menu.index = 0
                d.key(pygame.K_RETURN)
            continue
        if isinstance(top, ChallengeScene) and top.ch.id == "scn.boss_3" and top.mode == "answer":
            d.tick(2)
            d.shot("boss_seal")
        d.advance_until(lambda: True, limit=1)
        if isinstance(d.top, ChallengeScene):
            if d.top.mode == "answer":
                d.answer(True)
            else:
                d.key(pygame.K_RETURN)
        elif isinstance(d.top, (DialogueScene, LessonScene)):
            d.key(pygame.K_z)
        elif isinstance(d.top, BattleScene) and d.top.waiting != "menu":
            d.key(pygame.K_RETURN)
    assert d.advance_until(lambda: isinstance(d.top, ExploreScene), limit=100)
    assert st.has("boss_gatekeeper_defeated")
    d.shot("after_boss")
    play_spire(d)
    return d


def fight_boss(d: Driver, boss_scenario_prefix: str, shot_id: str | None = None):
    """Skill -> first option (Break the Seal) every turn until the boss battle ends."""
    for _ in range(80):
        if not isinstance(d.top, (BattleScene, ChallengeScene, DialogueScene, LessonScene, ChoiceScene)):
            break
        top = d.top
        if isinstance(top, BattleScene) and top.waiting == "menu" and top.menu_title == "Command":
            top.menu.index = 1
            d.key(pygame.K_RETURN)
            if isinstance(d.top, BattleScene) and d.top.waiting == "menu":
                d.top.menu.index = 0
                d.key(pygame.K_RETURN)
            continue
        if isinstance(top, ChallengeScene) and shot_id and top.ch.id == shot_id and top.mode == "answer":
            d.tick(2)
            d.shot(shot_id)
        d.advance_until(lambda: True, limit=1)
        if isinstance(d.top, ChallengeScene):
            if d.top.mode == "answer":
                d.answer(True)
            else:
                d.key(pygame.K_RETURN)
        elif isinstance(d.top, (DialogueScene, LessonScene)):
            d.key(pygame.K_z)
        elif isinstance(d.top, BattleScene) and d.top.waiting != "menu":
            d.key(pygame.K_RETURN)


def play_spire(d: Driver):
    """Chapter Two: the south road, Lowtown, Ilias, the Blueprint skill, the aqueduct, the Tide."""
    st = d.app.state
    for cid in d.app.content.concepts:  # a fresh land: forget the Spire's concepts again
        if cid.startswith("sd."):
            st.cards.pop(cid, None)
    d.step_onto("rootholm", 14, 16, "down")  # the south road
    assert d.explore().map.id == "spire_lowtown", d.explore().map.id
    d.shot("lowtown")

    # the Gatehouse is sealed until Ilias joins
    d.step_onto("spire_lowtown", 14, 1, "up")
    assert d.advance_until(lambda: isinstance(d.top, ExploreScene))
    assert d.explore().map.id == "spire_lowtown"

    d.teleport("spire_lowtown", 11, 2, "right")
    d.interact()
    d.shot("ilias")
    assert d.advance_until(lambda: isinstance(d.top, ExploreScene))
    assert st.has("ilias_joined") and st.member("ilias")

    # Quartermaster Odile's estimation quest
    d.teleport("spire_lowtown", 9, 9, "down")
    d.interact()
    assert d.advance_until(lambda: isinstance(d.top, ChallengeScene) and d.top.mode == "answer")
    d.tick(2)
    d.shot("estimate_challenge")
    assert d.advance_until(lambda: isinstance(d.top, ExploreScene))
    assert st.has("quest_odile_estimate_done")

    # Tamsin's design quest: first a wrong design (see the failing checks), then the right one
    d.teleport("spire_lowtown", 21, 9, "down")
    d.interact()
    assert d.advance_until(lambda: isinstance(d.top, ChallengeScene) and d.top.mode == "answer")
    d.tick(30)
    d.shot("design_board")
    d.answer(False)
    d.shot("design_fail")
    d.key(pygame.K_RETURN)
    d.answer(True)
    d.shot("design_pass")
    assert d.advance_until(lambda: isinstance(d.top, ExploreScene))
    assert st.has("quest_tamsin_tiles_done")

    # a battle in Lowtown using Ilias's Blueprint
    ex = d.explore()
    ex.start_encounter()
    assert d.advance_until(lambda: isinstance(d.top, BattleScene) and d.top.waiting == "menu", limit=50)
    d.shot("spire_battle")
    battle = d.top
    assert battle.region() == "sd"
    labels = None
    battle.menu.index = 1
    d.key(pygame.K_RETURN)
    labels = list(d.top.menu.items)
    assert any("Ilias" in str(x) for x in labels), labels
    d.top.menu.index = next(i for i, x in enumerate(labels) if "Ilias" in str(x))
    d.key(pygame.K_RETURN)
    assert d.advance_until(lambda: isinstance(d.top, ChallengeScene) and d.top.mode == "answer", limit=50)
    assert d.top.ch.type in ("design", "estimate", "mc", "fill", "order"), d.top.ch.type
    assert d.advance_until(lambda: isinstance(d.top, ExploreScene), limit=400)

    # into the Gatehouse; the aqueduct needs Ilias and two concepts
    d.step_onto("spire_lowtown", 14, 1, "up")
    assert d.explore().map.id == "gatehouse_1", d.explore().map.id
    d.shot("gatehouse")
    for cid in ("sd.scaling", "sd.load_balancer"):
        st.card(cid).first_seen = st.card(cid).first_seen or 1.0
    d.teleport("gatehouse_1", 5, 8, "up")
    d.interact()
    assert d.advance_until(lambda: isinstance(d.top, ExploreScene))
    assert st.has("cleared_aqueduct")

    # gate + boss
    for cid in d.app.content.concepts:
        card = st.card(cid)
        card.first_seen = card.first_seen or 1.0
        card.graduated = True
        card.interval_days = 1.0
        card.due = 10 ** 12
    st.hero.hp = st.hero.max_hp
    d.teleport("gatehouse_2", 9, 4, "right")
    d.interact()
    assert d.advance_until(lambda: isinstance(d.top, ExploreScene))
    assert st.has("cleared_tide_gate")
    d.teleport("gatehouse_2", 14, 2, "right")
    d.interact()
    assert d.advance_until(lambda: isinstance(d.top, BattleScene))
    d.tick(3)
    d.shot("tide_boss")
    fight_boss(d, "scn.sd_boss", "scn.sd_boss_3")
    assert d.advance_until(lambda: isinstance(d.top, ExploreScene), limit=100)
    assert st.has("boss_thronging_tide_defeated") and st.has("chapter2_complete")
    d.shot("after_tide")
    play_archive(d)


def play_archive(d: Driver):
    """Chapter Three: the Archive Vaults, the Mirror Halls, and the URL Shortener capstone."""
    st = d.app.state
    d.step_onto("gatehouse_2", 18, 1, "right")  # the stairs behind the Tide's throne
    assert d.explore().map.id == "archive_vaults", d.explore().map.id
    d.shot("archive_vaults")

    # Pell-Ruun's read-replica quest
    d.teleport("archive_vaults", 19, 13, "up")
    d.interact()
    assert d.advance_until(lambda: isinstance(d.top, ChallengeScene) and d.top.mode == "answer")
    d.tick(10)
    d.shot("replica_design")
    assert d.advance_until(lambda: isinstance(d.top, ExploreScene))
    assert st.has("quest_catalogue_replicas_done")

    # the toppled ledger-stacks (sharding), then the Archive Gate
    d.teleport("archive_vaults", 6, 10, "up")
    d.interact()
    assert d.advance_until(lambda: isinstance(d.top, ExploreScene))
    assert st.has("cleared_ledger_stacks")
    d.teleport("archive_vaults", 10, 4, "right")
    d.interact()
    assert d.advance_until(lambda: isinstance(d.top, ExploreScene))
    assert st.has("cleared_archive_gate")
    d.step_onto("archive_vaults", 16, 5, "up")
    assert d.explore().map.id == "mirror_halls", d.explore().map.id
    d.shot("mirror_halls")

    # Ysolde's LRU riddle, the shattered mirror (a hot key), the Mirror Gate
    d.teleport("mirror_halls", 15, 11, "up")
    d.interact()
    assert d.advance_until(lambda: isinstance(d.top, ExploreScene))
    assert st.has("quest_mirror_lru_done")
    d.teleport("mirror_halls", 4, 8, "up")
    d.interact()
    assert d.advance_until(lambda: isinstance(d.top, ExploreScene))
    assert st.has("cleared_shattered_mirror")
    d.teleport("mirror_halls", 9, 4, "right")
    d.interact()
    assert d.advance_until(lambda: isinstance(d.top, ExploreScene))
    assert st.has("cleared_mirror_gate")

    # the Abridger: six phases, requirements to deep dive
    for m in st.party:
        m.hp, m.fp = m.max_hp, max(m.max_fp, 60)
        m.max_fp = max(m.max_fp, 60)
    d.teleport("mirror_halls", 16, 3, "right")
    d.interact()
    assert d.advance_until(lambda: isinstance(d.top, BattleScene))
    d.tick(3)
    d.shot("abridger")
    start = len(d.answered)
    fight_boss(d, "scn.cap", "scn.cap_5")
    assert d.advance_until(lambda: isinstance(d.top, ExploreScene), limit=100)
    seen = {c for c in d.answered[start:] if c.startswith("scn.cap_")}
    assert seen == {f"scn.cap_{i}" for i in range(1, 7)}, d.answered[start:]
    assert st.has("boss_abridger_defeated") and st.has("chapter3_complete")
    d.shot("after_abridger")
    play_spire2(d)
    play_wastes(d)


def play_wastes(d: Driver):
    """The Cipher Wastes: Duneward, Sefa, the Sunken Bazaar, the Twin Colonnades and the Mirage Engine."""
    st = d.app.state
    for cid in list(st.cards):  # a fresh land: forget the Wastes' concepts
        if cid.startswith("alg."):
            st.cards.pop(cid, None)
    d.step_onto("rootholm", 29, 7, "right")  # the east road
    assert d.explore().map.id == "duneward", d.explore().map.id
    d.shot("duneward")

    # Surveyor Hadi's complexity question (the first meeting with a concept shows its lesson)
    d.teleport("duneward", 9, 14, "up")
    d.interact()
    assert d.advance_until(lambda: isinstance(d.top, ChallengeScene) and d.top.mode == "answer",
                           shoot={"LessonScene"})
    d.tick(2)
    d.shot("complexity_challenge")
    assert d.advance_until(lambda: isinstance(d.top, ExploreScene))
    assert st.has("quest_hadi_survey_done")

    # the Bazaar stair is sealed until Sefa joins
    d.step_onto("duneward", 14, 1, "up")
    assert d.advance_until(lambda: isinstance(d.top, ExploreScene))
    assert d.explore().map.id == "duneward"
    d.teleport("duneward", 16, 3, "up")
    d.interact()
    d.shot("sefa")
    assert d.advance_until(lambda: isinstance(d.top, ExploreScene))
    assert st.has("sefa_joined") and st.member("sefa")

    # a battle in the Glyph Market, using Sefa's Recurrence
    d.teleport("duneward", 13, 14, "up")
    ex = d.explore()
    ex.start_encounter()
    assert d.advance_until(lambda: isinstance(d.top, BattleScene) and d.top.waiting == "menu", limit=50)
    battle = d.top
    assert battle.region() == "alg"
    d.shot("wastes_battle")
    battle.menu.index = 1
    d.key(pygame.K_RETURN)
    labels = list(d.top.menu.items)
    d.top.menu.index = next(i for i, x in enumerate(labels) if "Sefa" in str(x))
    d.key(pygame.K_RETURN)
    assert d.advance_until(lambda: isinstance(d.top, ChallengeScene) and d.top.mode == "answer", limit=50)
    ch = d.top.ch
    assert ch.type in ("code", "trace", "fix", "parsons") or ch.data.get("label") == "Name the pattern", ch.type
    assert d.advance_until(lambda: isinstance(d.top, ExploreScene), limit=400)

    # down into the Sunken Bazaar
    d.step_onto("duneward", 14, 1, "up")
    assert d.explore().map.id == "sunken_bazaar", d.explore().map.id
    d.shot("sunken_bazaar")

    # Lutfa's jars: write real code. First a wrong attempt (give up shows the model), then right
    d.teleport("sunken_bazaar", 19, 13, "up")
    d.interact()
    assert d.advance_until(lambda: isinstance(d.top, ChallengeScene) and d.top.mode == "answer")
    d.tick(5)
    d.shot("code_editor")
    scene = d.top
    scene.editor.set_value("def matching_pairs(nums):\n    pairs = 0\n    for i in range(len(nums)):\n"
                           "        for j in range(i + 1, len(nums)):\n            if nums[i] == nums[j]:\n"
                           "                pairs += 1\n    return pairs\n")
    d.key(pygame.K_F5)
    import time
    for _ in range(3000):
        d.tick(1)
        if not scene.running:
            break
        time.sleep(0.01)
    assert scene.verdict and not scene.verdict.passed and "Too slow" in scene.verdict.summary, scene.verdict
    d.shot("code_too_slow")
    d.answer(True)
    d.shot("code_passed")
    assert d.advance_until(lambda: isinstance(d.top, ExploreScene))
    assert st.has("quest_lutfa_jars_done")

    # the glyph-lock (Sefa), then the Bazaar Gate
    d.teleport("sunken_bazaar", 6, 9, "up")
    d.interact()
    assert d.advance_until(lambda: isinstance(d.top, ExploreScene))
    assert st.has("cleared_bazaar_lock")
    for cid in d.app.content.concepts:
        if cid.startswith("alg."):
            card = st.card(cid)
            card.first_seen = card.first_seen or 1.0
            card.graduated = True
            card.interval_days = 1.0
            card.due = 10 ** 12
    d.teleport("sunken_bazaar", 10, 4, "right")
    d.interact()
    assert d.advance_until(lambda: isinstance(d.top, ExploreScene))
    assert st.has("cleared_bazaar_gate")
    d.step_onto("sunken_bazaar", 16, 5, "up")
    assert d.explore().map.id == "twin_colonnades", d.explore().map.id
    d.shot("twin_colonnades")

    # the window-lock: fix the line
    d.teleport("twin_colonnades", 5, 9, "up")
    d.interact()
    assert d.advance_until(lambda: isinstance(d.top, ChallengeScene) and d.top.mode == "answer")
    d.tick(2)
    d.shot("fix_the_line")
    assert d.advance_until(lambda: isinstance(d.top, ExploreScene))
    assert st.has("cleared_colonnade_lock")

    # Ossa's balance, the Engine Gate
    d.teleport("twin_colonnades", 3, 7, "up")
    d.interact()
    assert d.advance_until(lambda: isinstance(d.top, ExploreScene))
    assert st.has("quest_ossa_balance_done")
    d.teleport("twin_colonnades", 10, 4, "right")
    d.interact()
    assert d.advance_until(lambda: isinstance(d.top, ExploreScene))
    assert st.has("cleared_engine_gate")

    # the Mirage Engine: the whole interview loop
    for m in st.party:
        m.max_fp = max(m.max_fp, 60)
        m.hp, m.fp = m.max_hp, m.max_fp
    d.teleport("twin_colonnades", 16, 1, "right")
    d.interact()
    assert d.advance_until(lambda: isinstance(d.top, BattleScene))
    d.tick(3)
    d.shot("mirage_engine")
    start = len(d.answered)
    fight_boss(d, "scn.mirage", "scn.mirage_1")
    assert d.advance_until(lambda: isinstance(d.top, ExploreScene), limit=100)
    seen = {c for c in d.answered[start:] if c.startswith("scn.mirage_")}
    assert seen == {f"scn.mirage_{i}" for i in range(1, 7)}, d.answered[start:]
    assert st.has("boss_mirage_engine_defeated") and st.has("chapter_wastes1_complete")
    d.shot("after_engine")
    play_wastes2(d)
    play_rootlands2(d)
    play_rootlands3(d)
    play_forge(d)


def _ready(d: Driver, prefixes: tuple[str, ...]):
    """Mark a set of concepts as known well (Familiar), as many spaced reviews would."""
    for cid in d.app.content.concepts:
        if cid.startswith(prefixes):
            card = d.app.state.card(cid)
            card.first_seen = card.first_seen or 1.0
            card.graduated = True
            card.interval_days = 1.0
            card.due = 10 ** 12


def _talk(d: Driver, map_id: str, x: int, y: int, facing: str, shoot: set | None = None):
    d.teleport(map_id, x, y, facing)
    d.interact()
    assert d.advance_until(lambda: isinstance(d.top, ExploreScene), shoot=shoot)


def play_rootlands2(d: Driver):
    """Linux Tiers 3-6: the Channels, the Barrows (the Hydra), the Scriptorium and the Keep (the Daemon)."""
    st = d.app.state
    assert st.member("maren")
    deep = ("linux.text.", "linux.proc.", "linux.script.", "linux.sys.")
    for cid in list(st.cards):
        if cid.startswith(deep):
            st.cards.pop(cid, None)

    # the stair behind the Gatekeeper's hall
    d.step_onto("hollow_3", 21, 1, "up")
    assert d.explore().map.id == "flowing_channels", d.explore().map.id
    d.shot("flowing_channels")

    # Hollis's barges: a real pipeline (the first meeting shows the lesson)
    d.teleport("flowing_channels", 19, 12, "up")
    d.interact()
    assert d.advance_until(lambda: isinstance(d.top, ChallengeScene) and d.top.mode == "answer",
                           shoot={"LessonScene"})
    d.answer(True)
    d.tick(2)
    d.shot("shell_pipeline")
    assert d.advance_until(lambda: isinstance(d.top, ExploreScene))
    assert st.has("quest_hollis_barges_done")

    # the sluice (Maren), once its words are known
    for cid in ("linux.text.redirect", "linux.text.grep"):
        st.card(cid).first_seen = 1.0
    _talk(d, "flowing_channels", 6, 9, "up")
    assert st.has("cleared_channels_sluice")
    _ready(d, ("linux.text.",))
    _talk(d, "flowing_channels", 10, 5, "right")
    assert st.has("cleared_channel_gate")
    d.step_onto("flowing_channels", 21, 1, "up")
    assert d.explore().map.id == "restless_barrows", d.explore().map.id
    d.shot("restless_barrows")

    # a battle among the barrows
    d.teleport("restless_barrows", 5, 11, "up")
    d.explore().start_encounter()
    assert d.advance_until(lambda: isinstance(d.top, BattleScene) and d.top.waiting == "menu", limit=50)
    d.shot("barrows_battle")
    assert d.advance_until(lambda: isinstance(d.top, ExploreScene), limit=400)

    # Corvin's lamp (nohup), the barrow seal (bg), the Mound Gate, the Hydra
    _talk(d, "restless_barrows", 20, 10, "up")
    assert st.has("quest_corvin_lamp_done")
    for cid in ("linux.proc.jobs", "linux.proc.ps"):
        st.card(cid).first_seen = st.card(cid).first_seen or 1.0
    _talk(d, "restless_barrows", 9, 9, "up")
    assert st.has("cleared_barrow_seal")
    _ready(d, ("linux.text.", "linux.proc."))
    _talk(d, "restless_barrows", 10, 4, "right")
    assert st.has("cleared_hydra_gate")
    for m in st.party:
        m.max_fp = max(m.max_fp, 60)
        m.hp, m.fp = m.max_hp, m.max_fp
    d.teleport("restless_barrows", 16, 3, "right")
    d.interact()
    assert d.advance_until(lambda: isinstance(d.top, BattleScene))
    d.tick(3)
    d.shot("hydra_of_forks")
    start = len(d.answered)
    fight_boss(d, "scn.hydra", "scn.hydra_3")
    assert d.advance_until(lambda: isinstance(d.top, ExploreScene), limit=100)
    seen = {c for c in d.answered[start:] if c.startswith("scn.hydra_")}
    assert seen == {f"scn.hydra_{i}" for i in range(1, 5)}, d.answered[start:]
    assert st.has("boss_hydra_of_forks_defeated") and st.has("chapter_root2_complete")
    d.step_onto("restless_barrows", 16, 7, "down")
    assert d.explore().map.id == "scriptorium", d.explore().map.id
    d.shot("scriptorium")

    # write a real script in the editor
    from game.scenes.challenge import ChallengeScene as CS
    ch = d.app.content.challenges["linux.script.basics.004"]
    d.app.push(CS(d.app, ch, title="A scroll on the lectern"))
    d.tick(3)  # the first meeting opens the lesson
    assert d.advance_until(lambda: isinstance(d.top, CS) and d.top.mode == "answer", shoot={"LessonScene"})
    d.tick(5)
    d.shot("script_editor")
    d.answer(True)
    assert d.top.verdict and d.top.verdict.passed, d.top.verdict
    d.shot("script_passed")
    assert d.advance_until(lambda: isinstance(d.top, ExploreScene))

    # Ottoline's inkwells (cron), the scripted door, the Lectern Gate
    _talk(d, "scriptorium", 20, 12, "up")
    assert st.has("quest_ottoline_ink_done")
    for cid in ("linux.script.conditionals", "linux.script.basics"):
        st.card(cid).first_seen = st.card(cid).first_seen or 1.0
    _talk(d, "scriptorium", 3, 9, "up")
    assert st.has("cleared_script_door")
    _ready(d, ("linux.script.",))
    _talk(d, "scriptorium", 10, 4, "right")
    assert st.has("cleared_scriptorium_gate")
    d.step_onto("scriptorium", 19, 1, "up")
    assert d.explore().map.id == "keep_of_daemons", d.explore().map.id
    d.shot("keep_of_daemons")

    # Brune's bells (apt), the portcullis (systemctl), the Daemon Gate, the Unwaking Daemon
    _talk(d, "keep_of_daemons", 2, 12, "up")
    assert st.has("quest_brune_bells_done")
    for cid in ("linux.sys.systemctl", "linux.sys.units"):
        st.card(cid).first_seen = st.card(cid).first_seen or 1.0
    _talk(d, "keep_of_daemons", 10, 9, "up")
    assert st.has("cleared_keep_portcullis")
    _ready(d, ("linux.script.", "linux.sys."))
    _talk(d, "keep_of_daemons", 10, 4, "right")
    assert st.has("cleared_daemon_gate")
    for m in st.party:
        m.hp, m.fp = m.max_hp, m.max_fp
    d.teleport("keep_of_daemons", 16, 3, "right")
    d.interact()
    assert d.advance_until(lambda: isinstance(d.top, BattleScene))
    d.tick(3)
    d.shot("unwaking_daemon")
    start = len(d.answered)
    fight_boss(d, "scn.daemon", "scn.daemon_1")
    assert d.advance_until(lambda: isinstance(d.top, ExploreScene), limit=100)
    seen = {c for c in d.answered[start:] if c.startswith("scn.daemon_")}
    assert seen == {f"scn.daemon_{i}" for i in range(1, 5)}, d.answered[start:]
    assert st.has("boss_unwaking_daemon_defeated") and st.has("chapter_root3_complete")
    d.shot("after_daemon")


def _chapter(d: Driver, entry: tuple, stops: list[dict], boss: dict):
    """Play a run of three maps: for each, enter, fight once, do the quest, clear the obstacle and the gate;
    then beat the boss on the last map. A stop: {map, prefixes, quest, obstacle concepts}."""
    st = d.app.state
    maps = d.app.content.maps

    def obj(map_id, kind):
        return next(o for o in maps[map_id]["objects"] if o["type"] == kind)

    d.step_onto(*entry)
    known: list[str] = []
    for i, stop in enumerate(stops):
        m = stop["map"]
        assert d.explore().map.id == m, d.explore().map.id
        for cid in list(st.cards):
            if cid.startswith(stop["prefixes"]):
                st.cards.pop(cid, None)
        d.shot(m)
        d.teleport(m, 5, 10, "up")
        d.explore().start_encounter()
        assert d.advance_until(lambda: isinstance(d.top, BattleScene) and d.top.waiting == "menu", limit=50)
        d.shot(m + "_battle")
        assert d.advance_until(lambda: isinstance(d.top, ExploreScene), limit=400)
        for m_ in st.party:
            m_.hp, m_.fp = m_.max_hp, m_.max_fp
        npc = maps[m]["npcs"][0]
        _use(d, m, npc["x"], npc["y"], shot=m + "_quest")
        assert st.has(f"quest_{npc['quest']}_done"), npc["quest"]
        ob = obj(m, "obstacle")
        for cid in ob["requires"]:
            st.card(cid).first_seen = st.card(cid).first_seen or 1.0
        _use(d, m, ob["x"], ob["y"], prefer="below", shot=m + "_obstacle")
        assert st.has(f"cleared_{ob['id']}"), ob["id"]
        pre = stop["prefixes"]
        known.extend([pre] if isinstance(pre, str) else pre)
        _ready(d, tuple(known))
        gate = obj(m, "gate")
        _use(d, m, gate["x"], gate["y"], prefer="right")
        assert st.has(f"cleared_{gate['id']}"), gate["id"]
        if i + 1 < len(stops):
            w = next(w for w in maps[m]["warps"] if w["to"] == stops[i + 1]["map"])
            d.step_onto(m, w["x"], w["y"], "right")
    m = stops[-1]["map"]
    b = obj(m, "boss")
    for m_ in st.party:
        m_.max_fp = max(m_.max_fp, 80)
        m_.hp, m_.fp = m_.max_hp, m_.max_fp
    bx, by, facing = _beside(d, m, b["x"], b["y"], "left")
    d.teleport(m, bx, by, facing)
    d.interact()
    assert d.advance_until(lambda: isinstance(d.top, BattleScene))
    d.tick(3)
    d.shot(boss["id"])
    start = len(d.answered)
    fight_boss(d, boss["prefix"], boss["prefix"] + "_1")
    assert d.advance_until(lambda: isinstance(d.top, ExploreScene), limit=100, shoot={"DialogueScene"})
    seen_ = {c for c in d.answered[start:] if c.startswith(boss["prefix"] + "_")}
    assert seen_ == {f"{boss['prefix']}_{i}" for i in range(1, boss["phases"] + 1)}, d.answered[start:]
    assert st.has(f"boss_{boss['id']}_defeated") and st.has(boss["flag"])
    d.shot("after_" + boss["id"])


def play_wastes2(d: Driver):
    """Algorithms Tiers 4-5: the Caravan Road, the Hourglass Ruins (the Oracle's Ledger)."""
    _chapter(d, ("twin_colonnades", 22, 1, "right"),
             [{"map": "caravan_road", "prefixes": ("alg.stack", "alg.monotonic_stack", "alg.deque", "alg.linked_")},
              {"map": "hourglass_ruins", "prefixes": ("alg.binary_search", "alg.search_answer", "alg.sorting",
                                                      "alg.stability", "alg.sort_first", "alg.intervals")}],
             {"id": "oracle_ledger", "prefix": "scn.ledger", "phases": 6, "flag": "chapter_wastes2_complete"})


def play_rootlands3(d: Driver):
    """Linux Tiers 7-9: the Signal Towers, the Deep Strata, the Kernel's Heart (the Oom Reaper)."""
    _chapter(d, ("keep_of_daemons", 22, 1, "right"),
             [{"map": "signal_towers", "prefixes": "linux.net."},
              {"map": "deep_strata", "prefixes": "linux.store."},
              {"map": "kernels_heart", "prefixes": "linux.kern."}],
             {"id": "oom_reaper", "prefix": "scn.reaper", "phases": 5, "flag": "chapter_root4_complete"})


def play_spire2(d: Driver):
    """SD Tiers 5-7: the Messenger Guild, the Council of Nodes, the Bulwark (the Cascade)."""
    st = d.app.state
    for cid in ("sd.queues", "sd.pubsub", "sd.kafka", "sd.idempotency", "sd.retries", "sd.rate_limiting",
                "sd.cap", "sd.consistency", "sd.quorums", "sd.leader_election", "sd.transactions", "sd.clocks",
                "sd.nines", "sd.slos", "sd.failover", "sd.circuit_breakers", "sd.observability",
                "sd.disaster_recovery"):
        st.cards.pop(cid, None)
    _chapter(d, ("mirror_halls", 20, 1, "right"),
             [{"map": "messenger_guild", "prefixes": ("sd.queues", "sd.pubsub", "sd.kafka", "sd.idempotency",
                                                      "sd.retries", "sd.rate_limiting")},
              {"map": "council_of_nodes", "prefixes": ("sd.cap", "sd.consistency", "sd.quorums",
                                                       "sd.leader_election", "sd.transactions", "sd.clocks")},
              {"map": "bulwark", "prefixes": ("sd.nines", "sd.slos", "sd.failover", "sd.circuit_breakers",
                                              "sd.observability", "sd.disaster_recovery")}],
             {"id": "cascade", "prefix": "scn.cascade", "phases": 6, "flag": "chapter4_complete"})


def play_forge(d: Driver):
    """The Forge Isles (DevOps Tiers 1-4): Port Tallow, Bryn, the Docks, the Works, the Yards, the Foundry."""
    st = d.app.state
    assert st.has("boss_gatekeeper_defeated")
    for cid in list(st.cards):
        if cid.startswith("ops."):
            st.cards.pop(cid, None)

    # the west road out of Rootholm
    d.step_onto("rootholm", 0, 7, "left")
    assert d.explore().map.id == "port_tallow", d.explore().map.id
    d.shot("port_tallow")
    # the Docks are closed until Bryn joins
    d.step_onto("port_tallow", 14, 1, "up")
    assert d.advance_until(lambda: isinstance(d.top, ExploreScene))
    assert d.explore().map.id == "port_tallow"
    _talk(d, "port_tallow", 16, 3, "up", shoot={"DialogueScene"})
    assert st.member("bryn"), "Bryn should have joined"
    # Clerk Sabine's manifest: a git commit in the real (simulated) shell
    d.teleport("port_tallow", 8, 13, "up")
    d.interact()
    assert d.advance_until(lambda: isinstance(d.top, ChallengeScene) and d.top.mode == "answer",
                           shoot={"LessonScene"})
    d.tick(3)  # a first meeting opens the lesson
    assert d.advance_until(lambda: isinstance(d.top, ChallengeScene) and d.top.mode == "answer",
                           shoot={"LessonScene"})
    d.type("git status")
    d.key(pygame.K_RETURN)
    d.tick(2)
    d.shot("git_status")
    d.answer(True)
    assert d.advance_until(lambda: isinstance(d.top, ExploreScene))
    assert st.has("quest_sabine_manifest_done")

    # the Ledger Docks: the grounded ferry (a merge conflict), Quill's tags, the Tally Gate
    d.step_onto("port_tallow", 14, 1, "up")
    assert d.explore().map.id == "ledger_docks", d.explore().map.id
    d.shot("ledger_docks")
    for cid in ("ops.git.merge", "ops.git.branches"):
        st.card(cid).first_seen = 1.0
    d.teleport("ledger_docks", 10, 9, "up")
    d.interact()
    assert d.advance_until(lambda: isinstance(d.top, ChallengeScene) and d.top.mode == "answer")
    d.tick(3)
    assert d.advance_until(lambda: isinstance(d.top, ChallengeScene) and d.top.mode == "answer",
                           shoot={"LessonScene"})
    d.type("git merge tide-route")
    d.key(pygame.K_RETURN)
    d.tick(2)
    d.shot("git_conflict")
    for line in ("echo 'north channel at high tide' > route.txt", "git add route.txt",
                 "git commit -m 'Merge tide-route'"):
        d.type(line)
        d.key(pygame.K_RETURN)
    assert d.top.mode == "feedback" and d.top.correct
    assert d.advance_until(lambda: isinstance(d.top, ExploreScene))
    assert st.has("cleared_docks_ferry")
    _talk(d, "ledger_docks", 2, 10, "up")
    assert st.has("quest_quill_tides_done")
    _ready(d, ("ops.git.",))
    _talk(d, "ledger_docks", 10, 5, "right")
    assert st.has("cleared_ledger_gate")
    d.step_onto("ledger_docks", 19, 1, "up")
    assert d.explore().map.id == "assay_works", d.explore().map.id
    d.shot("assay_works")

    # a battle in the Works
    d.teleport("assay_works", 16, 11, "up")
    d.explore().start_encounter()
    assert d.advance_until(lambda: isinstance(d.top, BattleScene) and d.top.waiting == "menu", limit=50)
    d.shot("works_battle")
    assert d.advance_until(lambda: isinstance(d.top, ExploreScene), limit=400)

    # Bryn's Temper in a battle: a config or pipeline challenge
    for m in st.party:
        m.hp, m.fp = m.max_hp, max(m.fp, 20)
    # the jammed belt (make), Fenn's pins (a config file), the Assay Gate
    st.card("ops.build.make").first_seen = 1.0
    _talk(d, "assay_works", 13, 9, "up")
    assert st.has("cleared_works_conveyor")
    d.teleport("assay_works", 22, 12, "up")
    d.interact()
    assert d.advance_until(lambda: isinstance(d.top, ChallengeScene) and d.top.mode == "answer",
                           shoot={"LessonScene"})
    d.tick(5)
    d.shot("config_editor")
    d.answer(True)
    d.shot("config_passed")
    assert d.advance_until(lambda: isinstance(d.top, ExploreScene))
    assert st.has("quest_fenn_scales_done")
    _ready(d, ("ops.git.", "ops.build.", "ops.test."))
    _talk(d, "assay_works", 12, 5, "left")
    assert st.has("cleared_assay_gate")
    d.step_onto("assay_works", 4, 1, "up")
    assert d.explore().map.id == "crate_yards", d.explore().map.id
    d.shot("crate_yards")

    # the idle crane (docker run -p), Kesh's Dockerfile, the Crane Gate
    st.card("ops.ctr.run").first_seen = 1.0
    d.teleport("crate_yards", 3, 9, "up")
    d.interact()
    assert d.advance_until(lambda: isinstance(d.top, ChallengeScene) and d.top.mode == "answer")
    d.tick(3)
    assert d.advance_until(lambda: isinstance(d.top, ChallengeScene) and d.top.mode == "answer",
                           shoot={"LessonScene"})
    d.type("docker run -d --name crane crane:2")
    d.key(pygame.K_RETURN)
    d.type("docker logs crane")
    d.key(pygame.K_RETURN)
    d.tick(2)
    d.shot("docker_logs")
    d.key(pygame.K_F5)  # start the puzzle over
    d.answer(True)
    assert d.advance_until(lambda: isinstance(d.top, ExploreScene))
    assert st.has("cleared_yards_crane")
    _talk(d, "crate_yards", 1, 12, "up")
    assert st.has("quest_kesh_manifest_done")
    _ready(d, ("ops.ctr.",))
    _talk(d, "crate_yards", 13, 5, "right")
    assert st.has("cleared_crate_gate")
    d.step_onto("crate_yards", 19, 1, "up")
    assert d.explore().map.id == "conveyor_foundry", d.explore().map.id
    d.shot("conveyor_foundry")

    # a pipeline on the board, then the feeder belt, the Conveyor Gate and the Broken Conveyor
    from game.scenes.challenge import ChallengeScene as CS
    d.app.push(CS(d.app, d.app.content.challenges["ops.ci.pipeline.001"], title="A slate by the belt"))
    d.tick(3)
    assert d.advance_until(lambda: isinstance(d.top, CS) and d.top.mode == "answer", shoot={"LessonScene"})
    d.top.board.run()
    d.tick(3)
    d.shot("pipeline_board_start")
    d.answer(True)
    assert d.top.correct
    d.shot("pipeline_passed")
    assert d.advance_until(lambda: isinstance(d.top, ExploreScene))
    for cid in ("ops.ci.jobs", "ops.ci.triggers"):
        st.card(cid).first_seen = st.card(cid).first_seen or 1.0
    _talk(d, "conveyor_foundry", 6, 9, "up")
    assert st.has("cleared_foundry_belt")
    _ready(d, ("ops.ctr.", "ops.ci."))
    _talk(d, "conveyor_foundry", 10, 4, "right")
    assert st.has("cleared_conveyor_gate")
    for m in st.party:
        m.max_fp = max(m.max_fp, 60)
        m.hp, m.fp = m.max_hp, m.max_fp
    d.teleport("conveyor_foundry", 16, 3, "right")
    d.interact()
    assert d.advance_until(lambda: isinstance(d.top, BattleScene))
    d.tick(3)
    d.shot("broken_conveyor")
    start = len(d.answered)
    fight_boss(d, "scn.conveyor", "scn.conveyor_5")
    assert d.advance_until(lambda: isinstance(d.top, ExploreScene), limit=100)
    seen = {c for c in d.answered[start:] if c.startswith("scn.conveyor_")}
    assert seen == {f"scn.conveyor_{i}" for i in range(1, 6)}, d.answered[start:]
    assert st.has("boss_broken_conveyor_defeated") and st.has("chapter_forge1_complete")
    d.shot("after_conveyor")
    play_forge_trials(d)
    play_forge2(d)


def play_forge_trials(d: Driver):
    """The Real Forge Trials' hall: get the sample app, read a brief, have (unfinished) real work checked."""
    import tempfile
    from game.learning import trials
    from game.scenes.trials import TrialScene
    os.environ["SHELL_SPIRE_TRIALS"] = tempfile.mkdtemp(prefix="spire_trials_")
    d.teleport("port_tallow", 20, 10, "up")
    d.interact()
    assert d.advance_until(lambda: isinstance(d.top, TrialScene), limit=60)
    ts = d.top
    d.shot("trials_hall")
    d.key(pygame.K_DOWN)
    d.key(pygame.K_RETURN)  # the Conveyor Trial
    assert ts.mode == "trial" and ts.trial.id == "forge_conveyor"
    ts.menu.index = 1
    d.key(pygame.K_RETURN)  # copy the app
    assert (trials.workspace() / "app.py").exists() and (trials.workspace() / "TRIALS.md").exists()
    ts.menu.index = 0
    d.key(pygame.K_RETURN)
    assert ts.mode == "brief"
    d.shot("trial_brief")
    d.key(pygame.K_ESCAPE)
    ts.menu.index = 2
    d.key(pygame.K_RETURN)  # check: no workflow and no repository yet (git runs for real; GitHub isn't asked)
    for _ in range(600):
        d.tick(1)
        if ts.mode == "results":
            break
        import time
        time.sleep(0.01)
    assert ts.mode == "results", ts.mode
    assert not ts.results[0].ok and not d.app.state.has("trial_forge_conveyor_done")
    d.shot("trial_results")
    d.key(pygame.K_ESCAPE)
    d.key(pygame.K_ESCAPE)
    d.key(pygame.K_ESCAPE)
    assert d.advance_until(lambda: isinstance(d.top, ExploreScene), limit=30)


def _beside(d: Driver, map_id: str, x: int, y: int, prefer: str = "") -> tuple[int, int, str]:
    """A walkable tile next to (x, y), and the facing that looks at it (prefer: a side, e.g. 'below')."""
    rows = d.app.content.maps[map_id]["layout"].rstrip("\n").split("\n")
    sides = {"below": (0, 1, "up"), "left": (-1, 0, "right"), "above": (0, -1, "down"), "right": (1, 0, "left")}
    order = ([prefer] if prefer else []) + [k for k in sides if k != prefer]
    for k in order:
        dx, dy, facing = sides[k]
        if rows[y + dy][x + dx] not in "T~FRHd# ":
            return x + dx, y + dy, facing
    raise AssertionError(f"nothing walkable beside {map_id} ({x},{y})")


def _use(d: Driver, map_id: str, x: int, y: int, prefer: str = "", shot: str = "", shoot: set | None = None):
    """Walk up to something and deal with it: talk, answer its challenge (shooting it first if asked)."""
    bx, by, facing = _beside(d, map_id, x, y, prefer)
    d.teleport(map_id, bx, by, facing)
    d.interact()
    if shot:
        assert d.advance_until(lambda: isinstance(d.top, ChallengeScene) and d.top.mode == "answer",
                               shoot={"LessonScene"} | (shoot or set()))
        d.tick(4)
        d.shot(shot)
        d.answer(True)
        d.shot(shot + "_passed")
    assert d.advance_until(lambda: isinstance(d.top, ExploreScene), shoot=shoot)


def play_forge2(d: Driver):
    """DevOps Tiers 5-9: the Slip, the Cartographers' Isle, the Hive, the Lighthouse, the Reef (the Burning Fleet)."""
    st = d.app.state
    maps = d.app.content.maps

    def objs(map_id, kind):
        return [o for o in maps[map_id]["objects"] if o["type"] == kind]

    def seen(concepts):
        for cid in concepts:
            st.card(cid).first_seen = st.card(cid).first_seen or 1.0

    d.step_onto("conveyor_foundry", 22, 1, "up")
    assert d.explore().map.id == "shipwrights_slip", d.explore().map.id
    d.shot("shipwrights_slip")
    stages = [("shipwrights_slip", ("ops.cd.",), "slip_pipeline", "slip_gate"),
              ("cartographers_isle", ("ops.iac.",), "chart_drift", "chart_gate"),
              ("hive_docks", ("ops.k8s.",), "hive_kubectl", "hive_gate"),
              ("lighthouse_watch", ("ops.obs.",), "watch_dashboard", "watch_gate"),
              ("bastion_reef", ("ops.sec.", "ops.cost."), "reef_iam", None)]
    nexts = ["cartographers_isle", "hive_docks", "lighthouse_watch", "bastion_reef"]
    for k, (map_id, prefixes, shot, gate_id) in enumerate(stages):
        assert d.explore().map.id == map_id, (d.explore().map.id, map_id)
        m = maps[map_id]
        ob = objs(map_id, "obstacle")[0]
        seen(ob.get("requires", []))
        _use(d, map_id, ob["x"], ob["y"], "below", shot=shot)
        assert st.has(f"cleared_{ob['id']}"), ob["id"]
        npc = m["npcs"][0]
        seen([d.app.content.challenges[d.app.content.quests[npc["quest"]]["challenge"]].concept])
        _use(d, map_id, npc["x"], npc["y"])
        assert st.has(f"quest_{npc['quest']}_done"), npc["quest"]
        if gate_id:
            _ready(d, prefixes)
            g = objs(map_id, "gate")[0]
            _use(d, map_id, g["x"], g["y"], "left")
            assert st.has(f"cleared_{gate_id}")
            d.step_onto(map_id, 17, 1, "up")
            assert d.explore().map.id == nexts[k], d.explore().map.id
            d.shot(nexts[k])

    # the Fleet Gate and the Burning Fleet
    _ready(d, ("ops.obs.", "ops.sec.", "ops.cost."))
    g = objs("bastion_reef", "gate")[0]
    _use(d, "bastion_reef", g["x"], g["y"], "left")
    assert st.has("cleared_fleet_gate")
    for m_ in st.party:
        m_.max_fp = max(m_.max_fp, 80)
        m_.hp, m_.fp = m_.max_hp, m_.max_fp
    b = objs("bastion_reef", "boss")[0]
    bx, by, facing = _beside(d, "bastion_reef", b["x"], b["y"], "left")
    d.teleport("bastion_reef", bx, by, facing)
    d.interact()
    assert d.advance_until(lambda: isinstance(d.top, BattleScene))
    d.tick(3)
    d.shot("burning_fleet")
    start = len(d.answered)
    fight_boss(d, "scn.fleet", "scn.fleet_1")
    assert d.advance_until(lambda: isinstance(d.top, ExploreScene), limit=100,
                           shoot={"DialogueScene"})
    seen_ = {c for c in d.answered[start:] if c.startswith("scn.fleet_")}
    assert seen_ == {f"scn.fleet_{i}" for i in range(1, 6)}, d.answered[start:]
    assert st.has("boss_burning_fleet_defeated") and st.has("chapter_forge2_complete")
    d.shot("after_fleet")

    # Hale's hall now opens the Hive Trial (checked here with no cluster: kubectl is real or missing)
    from game.scenes.trials import TrialScene
    d.teleport("port_tallow", 20, 10, "up")
    d.interact()
    assert d.advance_until(lambda: isinstance(d.top, TrialScene), limit=60)
    ts = d.top
    ts.menu.index = 2
    d.key(pygame.K_RETURN)
    assert ts.mode == "trial" and ts.trial.id == "forge_hive"
    ts.menu.index = 0
    d.key(pygame.K_RETURN)
    assert ts.mode == "brief"
    d.shot("hive_trial_brief")
    d.key(pygame.K_ESCAPE)
    d.key(pygame.K_ESCAPE)
    d.key(pygame.K_ESCAPE)
    assert d.advance_until(lambda: isinstance(d.top, ExploreScene), limit=30)


if __name__ == "__main__":
    play_through(sys.argv[1] if len(sys.argv) > 1 else None)
    print("play-through OK")
