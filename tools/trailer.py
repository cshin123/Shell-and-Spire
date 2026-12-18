"""Record a short trailer of the real game, headless, with music and captions.

    python -m tools.trailer out.mp4

Needs `imageio-ffmpeg` (pip install imageio-ffmpeg) for the bundled ffmpeg.
"""
from __future__ import annotations

import os
import random
import subprocess
import sys
import tempfile

os.environ.setdefault("SDL_VIDEODRIVER", "dummy")
os.environ.setdefault("SDL_AUDIODRIVER", "dummy")
os.environ.setdefault("SHELL_SPIRE_HOME", tempfile.mkdtemp(prefix="ss_trailer_"))

import pygame  # noqa: E402

from game import config as C  # noqa: E402
from game.engine.ui import Fonts, window  # noqa: E402
from game.scenes.battle import BattleScene  # noqa: E402
from game.scenes.challenge import ChallengeScene  # noqa: E402
from game.scenes.common import ChoiceScene, DialogueScene, LessonScene  # noqa: E402
from game.scenes.explore import ExploreScene  # noqa: E402
from game.state import Member  # noqa: E402
from tests.driver import Driver  # noqa: E402

FPS = 30
TOUR = 16  # bars of the four-realm tour (the music stretches to match)
LENGTH = (28 + TOUR) * 1.6 + 2.6
OUT_W, OUT_H = 1280, 720


class Cut(Exception):
    """Raised when a scene reaches its deadline, so the trailer cuts on the beat."""


class Recorder(Driver):
    def __init__(self, ffmpeg_in):
        self.pipe = ffmpeg_in
        self.recording = False
        self.deadline: float | None = None
        self.caption = ""
        self.caption_t = 0
        self.caption_y = C.H // 2
        self.frames = 0
        self.sub = 0
        self.music_marks: list[tuple[int, str]] = []
        self.fade = 0  # >0: fading in over this many frames; <0: fading out
        self.fade_i = 0
        super().__init__()

    def tick(self, frames: int = 1, events=None):
        for i in range(frames):
            self.app.step(1 / 60, events if i == 0 and events else [])
            self.sub += 1
            if self.recording and self.sub % 2 == 0:
                self.write_frame()

    def write_frame(self):
        if self.deadline is not None and self.frames / FPS >= self.deadline:
            raise Cut()
        frame = self.app.screen.copy()
        if self.caption:
            self.caption_t += 1
            alpha = min(1.0, self.caption_t / 8)
            layer = pygame.Surface((C.W, C.H), pygame.SRCALPHA)
            w = Fonts.big.size(self.caption)[0] + 40
            r = window(layer, ((C.W - w) // 2, self.caption_y - 26, w, 52))
            img = Fonts.big.render(self.caption, True, (255, 236, 150))
            layer.blit(img, (r.centerx - img.get_width() // 2, r.centery - img.get_height() // 2))
            layer.set_alpha(int(255 * alpha))
            frame.blit(layer, (0, 0))
        if self.fade:
            self.fade_i += 1
            k = min(1.0, self.fade_i / abs(self.fade))
            dark = 1 - k if self.fade > 0 else k
            veil = pygame.Surface((C.W, C.H))
            veil.set_alpha(int(255 * dark))
            frame.blit(veil, (0, 0))
            if self.fade_i >= abs(self.fade) and self.fade > 0:
                self.fade = 0
        big = pygame.transform.scale(frame, (OUT_W, OUT_H))
        self.pipe.write(pygame.image.tobytes(big, "RGB"))
        self.frames += 1

    # --- helpers
    def hold(self, seconds: float):
        self.tick(int(seconds * 60))

    def say(self, caption: str, seconds: float, y: int | None = None):
        self.caption, self.caption_t = caption, 0
        self.caption_y = y or C.H // 2
        self.hold(seconds)
        self.caption = ""

    @property
    def t(self) -> float:
        return self.frames / FPS

    def until(self, seconds: float):
        """Hold on the current shot until the video clock reaches `seconds`."""
        while self.frames / FPS < seconds:
            self.tick(2)

    def music(self, mood: str):
        self.music_marks.append((self.frames, mood))

    def fade_in(self, frames: int = 12):
        self.fade, self.fade_i = frames, 0

    def fade_out(self, seconds: float = 0.5):
        self.fade, self.fade_i = -int(seconds * FPS), 0
        self.hold(seconds)
        self.fade = 0

    def walk(self, path: str):
        """Walk a path like 'UUURRD' tile by tile (encounters off)."""
        ex = self.explore()
        ex.grace = 10 ** 6
        st = self.app.state
        for ch in path:
            dx, dy = {"U": (0, -1), "D": (0, 1), "L": (-1, 0), "R": (1, 0)}[ch]
            st.facing = {(0, -1): "up", (0, 1): "down", (-1, 0): "left", (1, 0): "right"}[(dx, dy)]
            if ex.map.walkable(st.x + dx, st.y + dy, st):
                ex.moving = (dx, dy, 0.0)
                while ex.moving:
                    self.tick(1)
            else:
                self.tick(6)

    def tour_shot(self, map_id: str, x: int, y: int, ch_id: str, caption: str, end: float, action):
        """Open one challenge over a map of another realm, film `action`, and cut at `end` seconds."""
        from game.scenes.challenge import ChallengeScene as CS
        self.recording = False
        self.app.stack = self.app.stack[:1]
        self.teleport(map_id, x, y, "up")
        self.app.push(CS(self.app, self.app.content.challenges[ch_id], title=caption))
        self.tick(3)
        self.advance_until(lambda: isinstance(self.top, CS) and self.top.mode == "answer", limit=30)
        self.tick(3)
        self.recording = True
        self.fade_in(6)
        self.say(caption, 0.8)
        action(self.top)
        self.until(end - 0.25)
        self.fade_out(0.25)
        self.recording = False
        self.app.stack = self.app.stack[:1]

    def run_editor(self, scene, code: str):
        scene.editor.set_value(code)
        self.hold(0.5)
        self.key(pygame.K_F5)
        import time as _t
        for _ in range(3000):
            self.tick(1)
            if not scene.running:
                break
            _t.sleep(0.005)

    def slow_type(self, s: str):
        for ch in s:
            self.tick(5, [pygame.event.Event(pygame.TEXTINPUT, text=ch)])


def record(out_path: str):
    import imageio_ffmpeg
    ffmpeg = imageio_ffmpeg.get_ffmpeg_exe()
    silent = out_path + ".video.mp4"
    proc = subprocess.Popen(
        [ffmpeg, "-y", "-loglevel", "error", "-f", "rawvideo", "-pix_fmt", "rgb24", "-s", f"{OUT_W}x{OUT_H}",
         "-r", str(FPS), "-i", "-", "-c:v", "libx264", "-preset", "slow", "-crf", "20", "-pix_fmt", "yuv420p",
         silent], stdin=subprocess.PIPE)
    d = Recorder(proc.stdin)
    random.seed(7)  # same encounters every time, so cuts land on the music
    BAR = 60 / 150 * 4  # the chiptune anthem: 150 bpm, 1.6 s bars

    # 1. title (intro, bars 0-1)
    d.recording = True
    d.fade_in(20)
    d.hold(0.6)
    d.say("Learn tech by playing an RPG", 2.4, y=C.H - 40)
    d.until(2 * BAR)

    # skip the prologue off-camera
    d.recording = False
    d.key(pygame.K_RETURN)
    d.advance_until(lambda: isinstance(d.top, ExploreScene) and len(d.app.stack) == 1)
    st = d.app.state
    st.party.append(Member("maren", "Maren", 34, 34, 14, 14, [50, 130, 80]))
    st.set("maren_joined")
    st.set("met_thessaly")
    d.teleport("rootholm", 15, 16, "up")
    d.tick(2)

    # 2. the village (theme A, bars 2-5)
    d.recording = True
    d.fade_in()
    d.caption, d.caption_t = "Explore a 16-bit world", 0
    d.walk("UUU")
    d.caption = ""
    d.walk("UL")
    d.walk("U")
    d.teleport("rootholm", 15, 13, "up")
    d.walk("U")
    d.interact()
    d.until(4 * BAR - 0.25)
    d.fade_out(0.25)
    d.recording = False
    d.advance_until(lambda: isinstance(d.top, ChoiceScene))
    d.top.menu.index = len(d.top.menu.items) - 1
    d.key(pygame.K_RETURN)
    d.advance_until(lambda: isinstance(d.top, ExploreScene))

    # 3. a quest with a real shell command (bars 6-9)
    d.teleport("rootholm", 8, 11, "down")
    d.interact()
    d.advance_until(lambda: isinstance(d.top, ChallengeScene) and d.top.mode == "answer")
    d.tick(3)
    d.recording = True
    d.fade_in(8)
    d.say("Type real shell commands", 1.4)
    ch = d.top.ch
    d.slow_type(ch.data["accepted_examples"][0])
    d.hold(0.3)
    d.key(pygame.K_RETURN)
    d.until(7 * BAR - 0.25)
    d.fade_out(0.25)
    d.recording = False
    d.advance_until(lambda: isinstance(d.top, ExploreScene))

    # 3b. the Atlas of Mastery (bars 7-9): a varied, lived-in skill map
    import time as _time
    for i, cid in enumerate(d.app.content.concepts):
        card = st.card(cid)
        card.first_seen = card.first_seen or 1.0
        card.graduated = i % 5 != 4
        card.interval_days = [30.0, 12.0, 5.0, 2.0, 0.0][i % 5]
        card.due = _time.time() + card.interval_days * 86400
    d.key(pygame.K_ESCAPE)
    d.top.menu.index = 3
    d.key(pygame.K_RETURN)
    d.recording = True
    d.fade_in(8)
    d.hold(0.5)
    d.say("Watch your skills grow", 1.8)
    d.until(10 * BAR - 0.25)
    d.fade_out(0.25)
    d.recording = False
    d.key(pygame.K_ESCAPE)
    d.key(pygame.K_ESCAPE)

    # 4. the dungeon and a quick battle (theme B, bars 10-15)
    d.teleport("hollow_1", 5, 13, "up")
    d.tick(2)
    d.recording = True
    d.fade_in()
    d.caption, d.caption_t = "Descend into the Hollow", 0
    d.walk("UUUU")
    d.caption = ""
    ex = d.explore()
    ex.grace = 0
    ex.start_encounter()
    if isinstance(d.top, BattleScene):  # one foe, one hit: keeps the cut short
        d.top.foes = d.top.foes[:1]
        d.top.foes[0].hp = 1
    d.hold(1.0)
    d.key(pygame.K_z)  # dismiss "appears!"
    d.hold(0.4)
    d.say("Every attack is a question", 1.2)
    d.key(pygame.K_RETURN)  # Attack
    d.hold(0.3)
    d.key(pygame.K_RETURN)  # target
    d.advance_until(lambda: isinstance(d.top, ChallengeScene) and d.top.mode == "answer", limit=20)
    d.hold(1.4)
    if isinstance(d.top, ChallengeScene):
        d.answer(True)
        d.hold(1.2)
        d.key(pygame.K_RETURN)
    while not isinstance(d.top, ExploreScene) and d.t < 16 * BAR - 0.6:
        top = d.top
        if isinstance(top, ChallengeScene):
            if top.mode == "answer":
                d.answer(True)
                d.hold(0.6)
            else:
                d.key(pygame.K_RETURN)
        else:
            d.hold(0.5)
            d.key(pygame.K_z)
    d.until(16 * BAR - 0.3)
    d.fade_out(0.3)
    d.recording = False

    # 4b. more play (bars 16-23): loot in the Hollow, a fight won with a typed command, the Keep
    G = 8  # bars of extra gameplay before the realm tour

    def settle():
        for _ in range(80):
            if isinstance(d.top, ExploreScene) and len(d.app.stack) == 1:
                return
            d.key(pygame.K_z)
        d.app.stack = d.app.stack[:1]

    settle()
    d.teleport("hollow_1", 9, 4, "up")
    d.explore().grace = 99
    d.tick(2)
    d.recording = True
    d.fade_in(6)
    d.caption, d.caption_t = "Find loot in every corner", 0
    d.walk("UU")
    d.interact()
    d.hold(1.2)
    d.key(pygame.K_z)
    d.hold(0.6)
    d.caption = ""
    d.until(18.5 * BAR - 0.25)
    d.fade_out(0.25)
    d.recording = False
    settle()

    d.teleport("hollow_2", 18, 13, "up")
    d.explore().grace = 99
    d.tick(2)
    d.recording = True
    d.fade_in(6)
    d.walk("UU")
    ex = d.explore()
    ex.grace = 0
    ex.start_encounter()
    d.tick(2)
    if isinstance(d.top, BattleScene):
        d.top.foes = d.top.foes[:1]
        d.top.foes[0].hp = 1
        rm = d.app.content.challenges["linux.files.remove.002"]
        d.top.pick = lambda foe, kind: rm
    d.hold(0.8)
    d.key(pygame.K_z)
    d.hold(0.3)
    d.key(pygame.K_RETURN)  # Attack
    d.hold(0.2)
    d.key(pygame.K_RETURN)  # target
    d.advance_until(lambda: isinstance(d.top, ChallengeScene) and d.top.mode == "answer", limit=20)
    d.say("Fight with real commands", 0.9)
    d.slow_type("rm cursed.txt")
    d.hold(0.2)
    d.key(pygame.K_RETURN)
    d.hold(1.0)
    while not isinstance(d.top, ExploreScene) and d.t < 21.5 * BAR - 0.4:
        d.hold(0.4)
        d.key(pygame.K_z if not isinstance(d.top, ChallengeScene) else pygame.K_RETURN)
    d.until(21.5 * BAR - 0.25)
    d.fade_out(0.25)
    d.recording = False
    settle()

    d.teleport("keep_of_daemons", 12, 12, "up")
    d.explore().grace = 99
    d.tick(2)
    d.recording = True
    d.fade_in(6)
    d.caption, d.caption_t = "Dungeons in every realm", 0
    d.walk("UUULLUU")
    d.caption = ""
    d.until(24 * BAR - 0.25)
    d.fade_out(0.25)
    d.recording = False
    settle()

    # 5. the tour (bars 24-31): one realm every two bars
    for cid in d.app.content.concepts:
        card = st.card(cid)
        card.first_seen = card.first_seen or 1.0
    from game.learning.problems import PROBLEMS

    def design(sc):
        d.hold(1.2)
        d.answer(True)  # the traffic simulation runs on the board

    def code(sc):
        d.hold(0.8)
        d.run_editor(sc, PROBLEMS[sc.ch.data["problem"]].solution)

    def terraform(sc):
        for ch in "terraform plan":  # a little quicker than slow_type: the plan is the payoff
            d.tick(3, [pygame.event.Event(pygame.TEXTINPUT, text=ch)])
        d.key(pygame.K_RETURN)

    def dashboard(sc):
        d.hold(0.9)
        d.answer(True)

    d.tour_shot("spire_lowtown", 14, 14, "sd.scaling.003", "Design systems that scale", (18 + G) * BAR, design)
    d.tour_shot("duneward", 1, 8, "alg.two_sum.001", "Write code that passes tests", (20 + G) * BAR, code)
    d.tour_shot("cartographers_isle", 12, 12, "scn.chart_table", "Drive Terraform and kubectl", (22 + G) * BAR, terraform)
    d.tour_shot("lighthouse_watch", 12, 12, "scn.watch_lamp", "Read the dashboards", (24 + G) * BAR, dashboard)
    T = TOUR

    # 6. the boss reveal (the build, bars 32-33)
    st.party[0].max_hp = st.party[0].hp = 400
    st.party[0].fp = st.party[0].max_fp = 80
    for flag in ("cleared_reef_portcullis", "cleared_fleet_gate"):
        st.set(flag)
    d.teleport("bastion_reef", 14, 3, "right")
    d.tick(2)
    d.recording = True
    d.fade_in(6)
    d.walk("RR")
    d.interact()
    d.until((18 + T) * BAR - 0.15)
    # 7. the boss fight (the chorus, bars 34-41)
    d.advance_until(lambda: isinstance(d.top, BattleScene), limit=60)
    d.hold(1.4)
    d.say("Put out the Burning Fleet", 1.8)
    d.deadline = (26 + T) * BAR - 0.5
    try:
        while True:
            top = d.top
            if isinstance(top, BattleScene) and top.waiting == "menu" and top.menu_title == "Command":
                top.menu.index = 1  # Skill
                d.key(pygame.K_RETURN)
                d.hold(0.4)
                if isinstance(d.top, BattleScene) and d.top.waiting == "menu":
                    d.top.menu.index = 0  # Break the Seal
                    d.key(pygame.K_RETURN)
            elif isinstance(top, ChallengeScene):
                if top.mode == "answer":
                    d.hold(0.8)
                    if top.ch.type == "shell" and "\n" not in str(top.ch.data["accepted_examples"][0]):
                        d.slow_type(top.ch.data["accepted_examples"][0])
                        d.hold(0.2)
                        d.key(pygame.K_RETURN)
                    else:
                        d.answer(True)
                    d.hold(1.2)
                else:
                    d.key(pygame.K_RETURN)
            elif isinstance(top, (DialogueScene, LessonScene, ChoiceScene)):
                d.hold(0.5)
                d.key(pygame.K_z)
            elif isinstance(top, ExploreScene):
                d.hold(0.2)
            else:
                d.hold(0.6)
                d.key(pygame.K_RETURN)
    except Cut:
        d.caption = ""
    d.deadline = None
    d.fade_out(0.5)

    # 8. end card: fades in on the closing stabs, title lands on the final hit (bar 43)
    d.recording = False
    from game.scenes.title import TitleScene
    d.app.replace_all(TitleScene(d.app))
    d.tick(2)
    d.recording = True
    d.fade_in(20)
    d.until((27 + T) * BAR)
    d.caption, d.caption_t, d.caption_y = "Learn by playing. Coming soon.", 0, C.H - 40
    d.until(LENGTH - 1.0)
    d.fade_out(1.0)
    d.caption = ""
    d.recording = False

    proc.stdin.close()
    proc.wait()
    total = d.frames / FPS
    print(f"video: {d.frames} frames, {total:.1f}s")

    # soundtrack: the chiptune anthem, rendered to match the cuts above
    from tools import trailer_music
    wav_path = out_path + ".wav"
    trailer_music.write_wav(wav_path, trailer_music.chiptune(tour=TOUR))
    subprocess.run([ffmpeg, "-y", "-loglevel", "error", "-i", silent, "-i", wav_path, "-c:v", "copy",
                    "-c:a", "aac", "-b:a", "192k", "-shortest", "-movflags", "+faststart", out_path], check=True)
    os.remove(silent)
    os.remove(wav_path)
    print("wrote", out_path, f"{os.path.getsize(out_path) / 1e6:.1f} MB")


if __name__ == "__main__":
    pygame.init()
    record(sys.argv[1] if len(sys.argv) > 1 else "trailer.mp4")
