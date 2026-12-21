"""Turn-based battle: Attack / Skill / Item / Run, where every blow is a challenge."""
from __future__ import annotations

import math
import random

import pygame

from .. import config as C
from ..engine import art, pixel
from ..engine.ui import DIR_KEYS, Fonts, Menu, cursor, is_cancel, is_confirm, panel, text, window, wrap
from ..learning import session, srs
from .common import Modal, build_scene

HERO_SKILL_FP = 4
COMPANION_SKILL_FP = 4
MAREN_SKILL_FP = COMPANION_SKILL_FP  # (old name)

# Each companion's special: which challenge types they draw on, and how it reads.
COMPANION_SKILLS = {
    "maren": {"label": "Maren: Root Incantation", "types": ("shell",), "mult": 2.2,
              "title": "Maren chants. Speak the incantation with her!",
              "hit": "Roots burst from the stone! {foe} takes {dmg}!", "miss": "Maren's incantation falters."},
    "sefa": {"label": "Sefa: Recurrence", "types": ("code", "trace", "fix", "pattern", "parsons"), "mult": 2.4,
             "title": "Sefa reads the procedure aloud. Finish it with her!",
             "hit": "The procedure runs true, and its echo strikes {foe} for {dmg}!",
             "miss": "The procedure loops back on itself."},
    "bryn": {"label": "Bryn: Temper", "types": ("config", "pipeline", "ops-shell"), "mult": 2.3,
             "title": "Bryn heats the forge. Shape it with her!",
             "hit": "The work rings true on the anvil, and the blow lands on {foe} for {dmg}!",
             "miss": "The metal cools before it takes shape."},
    "ilias": {"label": "Ilias: Blueprint", "types": ("design", "estimate"), "mult": 2.2,
              "title": "Ilias unrolls a blueprint. Draft it with him!",
              "hit": "The design holds, and the weight of it crushes {foe} for {dmg}!", "miss": "The blueprint tears."},
}


class Foe:
    def __init__(self, enemy, label: str, concepts: list[str]):
        self.e = enemy
        self.name = label
        self.hp = enemy.hp
        self.max_hp = enemy.hp
        self.concepts = concepts
        self.flash = 0.0
        self.phase = 0  # bosses
        self.seals_done: set[str] = set()

    @property
    def alive(self) -> bool:
        return self.hp > 0


BATTLE_ALIAS = {"towers": ("keep", (190, 215, 240)), "strata": ("barrows", (230, 180, 140)),
                "kernel": ("keep", (240, 150, 160)), "guild": ("archive", (255, 225, 170)),
                "council": ("mirror", (215, 185, 255)), "bulwark": ("spire_hall", (185, 210, 200))}


class BattleScene(Modal):
    transparent = False

    def __init__(self, app, enemy_ids: list[str], concepts: list[str] | None = None,
                 bonus_gold: int = 0, theme: str = "cave", can_run: bool = True):
        super().__init__(app)
        self.theme = theme
        self.can_run = can_run
        self.bonus_gold = bonus_gold
        content = app.content
        counts: dict[str, int] = {}
        self.foes: list[Foe] = []
        for eid in enemy_ids:
            e = content.enemies[eid]
            counts[eid] = counts.get(eid, 0) + 1
            label = e.name + (f" {chr(64 + counts[eid])}" if enemy_ids.count(eid) > 1 else "")
            pool = [c for c in e.concepts if not concepts or c in concepts] or list(e.concepts)
            self.foes.append(Foe(e, label, pool))
        self.boss = any(f.e.boss for f in self.foes)
        self.gen = None
        self.waiting = None
        self.message = ""
        self.msg_t = 0.0
        self.menu: Menu | None = None
        self.menu_title = ""
        self.target = 0
        self.shake = 0.0
        self.recent: set[str] = set()
        self.frame = 0
        self.anim_t = 0.0
        self.floaters: list[list] = []  # [text, x, y, age, color]: rising damage numbers
        self.member_flash: dict[str, float] = {}

    # ----- runner -----
    def _send(self, value=None):
        while True:
            try:
                cmd = self.gen.send(value)
            except StopIteration as stop:
                self.finish(stop.value)
                return
            k = cmd[0]
            if k == "msg":
                self.message = cmd[1]
                self.msg_t = 0.0
                self.waiting = "msg"
                return
            if k == "menu":
                self.menu = Menu(cmd[1], cmd[2] if len(cmd) > 2 else None, cancellable=cmd[3] if len(cmd) > 3 else True)
                self.menu.audio = self.app.audio
                self.menu_title = cmd[4] if len(cmd) > 4 else ""
                self.waiting = "menu"
                return
            if k == "target":
                alive = [i for i, f in enumerate(self.foes) if f.alive]
                if len(alive) <= 1:
                    value = alive[0] if alive else None
                    continue
                self.target = alive[0]
                self.waiting = "target"
                return
            if k == "call":
                value = cmd[1]()
                continue
            scene = build_scene(self.app, cmd)
            scene.on_done = self._send
            self.waiting = "scene"
            self.app.push(scene)
            return

    def update(self, dt):
        self.anim_t += dt
        if self.anim_t > 0.4:
            self.anim_t = 0
            self.frame += 1
        if self.gen is None:
            self.app.audio.play_music("battle")
            self.gen = self.flow()
            self._send(None)
            return
        self.shake = max(0.0, self.shake - dt)
        for f in self.foes:
            f.flash = max(0.0, f.flash - dt)
        for k in list(self.member_flash):
            self.member_flash[k] = max(0.0, self.member_flash[k] - dt)
        for fl in self.floaters:
            fl[3] += dt
        self.floaters = [fl for fl in self.floaters if fl[3] < 1.0]
        if self.waiting == "msg":
            self.msg_t += dt

    def handle(self, e):
        if self.waiting == "msg":
            if is_confirm(e) or is_cancel(e):
                self.waiting = None
                self._send(None)
        elif self.waiting == "menu":
            r = self.menu.handle(e)
            if r:
                self.waiting = None
                if r[0] == "select":
                    self.app.audio.play("confirm")
                self._send(r[1] if r[0] == "select" else None)
        elif self.waiting == "target":
            if e.type == pygame.KEYDOWN and e.key in DIR_KEYS:
                dx, dy = DIR_KEYS[e.key]
                step = dx or dy
                alive = [i for i, f in enumerate(self.foes) if f.alive]
                pos = alive.index(self.target)
                self.target = alive[(pos + step) % len(alive)]
                self.app.audio.play("blip")
            elif is_confirm(e):
                self.waiting = None
                self._send(self.target)
            elif is_cancel(e):
                self.waiting = None
                self._send(None)

    # ----- helpers -----
    @property
    def st(self):
        return self.app.state

    def maren(self):
        return self.st.member("maren")

    def companions(self):
        return [m for m in self.st.party if m.id != "hero"]

    def region(self) -> str:
        """The discipline this fight is about (where most of the foes' concepts come from)."""
        counts: dict[str, int] = {}
        for f in self.foes:
            for c in f.concepts:
                r = self.app.content.concepts[c].region if c in self.app.content.concepts else "linux"
                counts[r] = counts.get(r, 0) + 1
        return max(counts, key=counts.get) if counts else "linux"

    def base_power(self) -> int:
        pts = session.discipline_points(self.st, self.app.content, self.region())
        return 5 + 2 * self.st.level + pts // 3

    def companion_challenge(self, foe: Foe, types: tuple[str, ...]):
        """A challenge of the companion's kind, from the foe's concepts if any fit, else any skill challenge."""
        content = self.app.content
        first = self.pick_concept(foe)
        for cid in [first] + random.sample(foe.concepts, len(foe.concepts)):
            def fits(c):
                return c.type in types or ("pattern" in types and c.data.get("label") == "Name the pattern") \
                    or ("ops-shell" in types and c.type == "shell" and c.concept.startswith("ops."))
            static = [c for c in content.challenges_for(cid) if fits(c) and c.id not in self.recent]
            gen = None
            if random.random() < session.GENERATED_SHARE or not static:
                from ..learning import generators
                for _ in range(6):
                    cand = generators.generate(cid) if cid in generators.GENERATORS else None
                    if cand is not None and fits(cand):
                        gen = cand
                        break
            ch = gen or (random.choice(static) if static else None)
            if ch is not None:
                self.recent.add(ch.id)
                return ch
        return self.pick(foe, "skill")

    def hurt(self, member, amount: int) -> str:
        member.hp = max(0, member.hp - amount)
        self.shake = 0.3
        i = self.st.party.index(member) if member in self.st.party else 0
        x, y = self.member_pos(i)
        self.floaters.append([str(amount), x + 16, y, 0.0, (255, 255, 255)])
        self.member_flash[member.id] = 0.4
        self.app.audio.play("hurt")
        extra = f" {member.name} falls!" if member.hp == 0 else ""
        return f"{member.name} takes {amount} damage.{extra}"

    def wrong_hurt(self, foe: Foe):
        def cb(attempt):
            return self.hurt(self.st.hero, max(2, foe.e.atk - 1 + random.randint(-1, 1)))
        return cb

    def pick_concept(self, foe: Foe) -> str:
        return session.pick_concept(self.st, foe.concepts)

    def pick(self, foe: Foe, kind: str):
        cid = self.pick_concept(foe)
        ch = session.pick_challenge(self.app.content, cid, kind, self.recent)
        self.recent.add(ch.id)
        if len(self.recent) > 6:
            self.recent.pop()
        return ch

    def deal(self, foe: Foe, amount: int):
        foe.hp = max(0, foe.hp - amount)
        if foe.e.boss and foe.e.phases and len(foe.seals_done) < len(foe.e.phases):
            if foe.hp == 0:  # a boss can't fall while a seal still holds: every phase gets played
                foe.hp = 1
                x, y = self.foe_pos(self.foes.index(foe))
                self.floaters.append(["Break the Seals!", x - 40, y - 50, 0.0, (250, 210, 90)])
        foe.flash = 0.4
        self.app.audio.play("hit")
        x, y = self.foe_pos(self.foes.index(foe))
        self.floaters.append([str(amount), x, y - 30, 0.0, (255, 255, 255)])

    def power(self, mult: float, result) -> int:
        p = self.base_power() * mult * random.uniform(0.9, 1.1)
        if not result.correct_first:
            p *= 0.5
        elif result.used_hint:
            p *= 0.8
        return max(1, int(p))

    # ----- the battle itself -----
    def flow(self):
        names = ", ".join(f.name for f in self.foes)
        if self.boss:
            foe = self.foes[0]
            yield ("msg", f"{foe.name} awakens! {foe.e.flavor}")
            if foe.e.phase_lines:
                yield ("msg", foe.e.phase_lines[0])
        else:
            yield ("msg", f"{names} appear{'s' if len(self.foes) == 1 else ''}!")
        while True:
            acted = yield from self.hero_turn()
            if acted == "run":
                self.app.audio.play_music(None)
                return "run"
            if not acted:
                continue
            if all(not f.alive for f in self.foes):
                return (yield from self.victory())
            yield from self.boss_phase_check()
            yield from self.enemy_turn()
            if all(not f.alive for f in self.foes):  # a rebounded riddle can finish the fight
                return (yield from self.victory())
            if not self.st.hero.alive:
                yield ("msg", "Your vision fades to black...")
                self.app.audio.play_music(None)
                return "lose"

    def hero_turn(self):
        hero = self.st.hero
        opts = ["Attack", "Skill", "Item", "Run"]
        choice = yield ("menu", opts, [True, True, True, self.can_run and not self.boss], False, "Command")
        if choice == 0:
            t = yield ("target",)
            if t is None:
                return False
            foe = self.foes[t]
            ch = self.pick(foe, "recall")
            res = yield ("challenge", ch, {"title": f"Attack: {foe.name}", "on_wrong": self.wrong_hurt(foe)})
            if not hero.alive:
                return True
            if res.correct:
                dmg = self.power(1.0, res)
                self.deal(foe, dmg)
                yield ("msg", f"You strike {foe.name} for {dmg}!" + (" (retry: half power)" if not res.correct_first else ""))
                yield from self.maren_follow_up(res)
            else:
                yield ("msg", "Your attack fizzles.")
            return True
        if choice == 1:
            skills = []
            enabled = []
            if self.boss:
                skills.append(f"Break the Seal ({HERO_SKILL_FP} FP)")
                enabled.append(hero.fp >= HERO_SKILL_FP)
            else:
                skills.append(f"Focus Strike ({HERO_SKILL_FP} FP)")
                enabled.append(hero.fp >= HERO_SKILL_FP)
            comps = [m for m in self.companions() if m.id in COMPANION_SKILLS]
            for m in comps:
                skills.append(f"{COMPANION_SKILLS[m.id]['label']} ({COMPANION_SKILL_FP} FP)")
                enabled.append(m.alive and m.fp >= COMPANION_SKILL_FP)
            pick = yield ("menu", skills, enabled, True, "Skill")
            if pick is None:
                return False
            t = yield ("target",)
            if t is None:
                return False
            foe = self.foes[t]
            if pick == 0:
                hero.fp -= HERO_SKILL_FP
                if self.boss and foe.e.phases:
                    return (yield from self.seal_attack(foe))
                ch = self.pick(foe, "skill")
                res = yield ("challenge", ch, {"title": f"Focus Strike: {foe.name}", "on_wrong": self.wrong_hurt(foe)})
                if res.correct:
                    dmg = self.power(1.8, res)
                    self.deal(foe, dmg)
                    yield ("msg", f"Focus Strike! {foe.name} takes {dmg}!")
                    yield from self.maren_follow_up(res)
                else:
                    yield ("msg", "Your focus breaks.")
                return True
            m = comps[pick - 1]
            sk = COMPANION_SKILLS[m.id]
            m.fp -= COMPANION_SKILL_FP
            ch = self.companion_challenge(foe, sk["types"])
            res = yield ("challenge", ch, {"title": sk["title"], "on_wrong": self.wrong_hurt(foe)})
            if res.correct:
                dmg = self.power(sk["mult"], res)
                self.deal(foe, dmg)
                yield ("msg", sk["hit"].format(foe=foe.name, dmg=dmg))
            else:
                yield ("msg", sk["miss"])
            return True
        if choice == 2:
            return (yield from self.item_menu())
        if choice == 3:
            yield ("msg", "You slip away into the dark.")
            return "run"
        return False

    def seal_attack(self, foe: Foe):
        phases = [p for p in foe.e.phases if p not in foe.seals_done]
        if not phases:
            ch = self.pick(foe, "skill")
            res = yield ("challenge", ch, {"title": f"Strike at {foe.name}!", "on_wrong": self.wrong_hurt(foe)})
            if res.correct:
                dmg = self.power(1.8, res)
                self.deal(foe, dmg)
                yield ("msg", f"{foe.name} takes {dmg}!")
            return True
        ch = self.app.content.challenges[phases[0]]
        res = yield ("challenge", ch, {"title": f"Break the Seal ({len(foe.seals_done) + 1}/{len(foe.e.phases)})",
                                       "on_wrong": self.wrong_hurt(foe)})
        if res.correct:
            foe.seals_done.add(ch.id)
            dmg = foe.max_hp // len(foe.e.phases) if res.correct_first else foe.max_hp // (len(foe.e.phases) * 2)
            self.deal(foe, dmg)
            yield ("msg", f"The seal SHATTERS! {foe.name} takes {dmg}!")
        else:
            yield ("msg", "The seal holds.")
        return True

    def maren_follow_up(self, res):
        """A first-try correct answer inspires one companion to follow up."""
        ready = [m for m in self.companions() if m.alive]
        alive = [f for f in self.foes if f.alive]
        if ready and res.correct_first and alive:
            m = random.choice(ready)
            foe = random.choice(alive)
            dmg = max(1, self.base_power() // 3 + random.randint(0, 2))
            self.deal(foe, dmg)
            yield ("msg", f"{m.name} follows up! {foe.name} takes {dmg}.")

    def item_menu(self):
        content = self.app.content
        inv = self.st.inventory
        ids = [i for i in ("potion", "tonic", "echo") if inv.get(i, 0) > 0]
        if not ids:
            yield ("msg", "You have no items to use in battle.")
            return False
        labels = [f"{content.items[i].name} ×{inv[i]}  ({content.items[i].description})" for i in ids]
        pick = yield ("menu", labels, None, True, "Item")
        if pick is None:
            return False
        item = content.items[ids[pick]]
        if item.effect == "lesson":
            t = yield ("target",)
            if t is None:
                return False
            foe = self.foes[t]
            seen = [c for c in foe.concepts if srs.mastery(self.st.cards.get(c)) != "Unseen"] or foe.concepts
            cid = session.pick_concept(self.st, seen)
            self.st.use_item(item.id)
            srs.mark_seen(self.st.card(cid), _now())
            yield ("lesson", cid, "The Echo Stone hums, and Thessaly's voice returns to you.")
            return False  # reading doesn't cost your turn
        members = [m for m in self.st.party]
        target = 0
        if len(members) > 1:
            target = yield ("menu", [f"{m.name}  HP {m.hp}/{m.max_hp}  FP {m.fp}/{m.max_fp}" for m in members],
                            None, True, "Use on")
            if target is None:
                return False
        m = members[target]
        self.st.use_item(item.id)
        self.app.audio.play("heal")
        if item.effect == "heal":
            revived = m.hp == 0
            m.hp = min(m.max_hp, m.hp + item.amount)
            yield ("msg", f"{m.name} {'is revived and ' if revived else ''}recovers HP.")
        elif item.effect == "focus":
            m.fp = min(m.max_fp, m.fp + item.amount)
            yield ("msg", f"{m.name} recovers Focus.")
        return True

    def boss_phase_check(self):
        for f in self.foes:
            if f.e.boss and f.alive and f.e.phase_lines:
                n = len(f.e.phase_lines)
                phase = min(n - 1, int((f.max_hp - f.hp) * n / f.max_hp))
                if phase > f.phase:
                    f.phase = phase
                    yield ("msg", f.e.phase_lines[phase])

    def enemy_turn(self):
        for foe in self.foes:
            if not foe.alive or not self.st.hero.alive:
                continue
            targets = [m for m in self.st.party if m.alive]
            weights = [2 if m.id == "hero" else 1 for m in targets]
            m = random.choices(targets, weights)[0]
            if random.random() < foe.e.riddle_chance:
                ch = self.pick(foe, "recall")

                def on_wrong(attempt, foe=foe, m=m):
                    return self.hurt(m, int(foe.e.atk * 1.3) + random.randint(0, 2))

                res = yield ("challenge", ch, {"title": f"{foe.name} casts a riddle at {m.name}! Answer to block.",
                                               "allow_retry": False, "on_wrong": on_wrong})
                if res.correct:
                    counter = 2 + self.st.level
                    self.deal(foe, counter)
                    yield ("msg", f"You see through it! The riddle rebounds: {foe.name} takes {counter}.")
                if all(not f.alive for f in self.foes):
                    return
            else:
                dmg = max(1, foe.e.atk + random.randint(-1, 2))
                yield ("msg", f"{foe.name} attacks! " + self.hurt(m, dmg))

    def victory(self):
        st = self.st
        xp = sum(f.e.xp for f in self.foes)
        gold = sum(f.e.gold for f in self.foes) + self.bonus_gold
        self.app.audio.play_music("victory", loop=False)
        st.gold += gold
        yield ("msg", f"Victory! You gain {xp} XP and {gold} gold.")
        for line in st.gain_xp(xp):
            self.app.audio.play("levelup")
            yield ("msg", line)
        if random.random() < 0.15:
            st.add_item("potion")
            yield ("msg", "You found a Root Draught!")
        for m in st.party:
            if m.hp == 0:
                m.hp = 1
        self.app.audio.play_music(None)
        return "win"

    # ----- drawing -----
    # Side view: enemies on the left, the party in a staggered column on the right,
    # a message banner on top, and enemy names + party status windows below.

    def foe_pos(self, i: int) -> tuple[int, int]:
        """Center-bottom (feet) of enemy i."""
        n = len(self.foes)
        if self.boss or n == 1:
            return 175, 236
        slots = [(120, 196), (240, 232), (130, 262)]
        return slots[i % len(slots)]

    def member_pos(self, i: int) -> tuple[int, int]:
        """Top-left of party member i's sprite."""
        n = len(self.st.party)
        if n <= 2:
            return 470 + i * 26, 128 + i * 58
        if n == 3:
            return 466 + i * 24, 112 + i * 50
        gap = min(38, 114 // (n - 1))  # four or more: a tighter column that still clears the status window
        return 462 + i * 20, 92 + i * gap

    def _background(self, surf):
        key = ("bg", self.theme)
        bg = _BG_CACHE.get(key)
        if bg is None and self.theme in BATTLE_ALIAS:  # a newer place: an older backdrop, recoloured
            base, tint = BATTLE_ALIAS[self.theme]
            mine, self.theme = self.theme, base
            try:
                self._background(pygame.Surface((C.W, C.H)))
            finally:
                self.theme = mine
            bg = _BG_CACHE[("bg", base)].copy()
            bg.fill(tint, special_flags=pygame.BLEND_RGB_MULT)
            _BG_CACHE[key] = bg
        if bg is None:
            bg = pygame.Surface((C.W // 2, C.H // 2))
            w, h = bg.get_size()
            horizon = 58
            if self.theme == "cave":
                # back wall of stone blocks with pillars and torches
                bg.fill((70, 60, 82), (0, 0, w, horizon))
                for row in range(0, horizon, 6):
                    off = 0 if (row // 6) % 2 == 0 else 6
                    pygame.draw.line(bg, (46, 40, 56), (0, row), (w, row))
                    for x in range(off, w, 12):
                        pygame.draw.line(bg, (46, 40, 56), (x, row), (x, row + 5))
                        pygame.draw.line(bg, (92, 82, 106), (x + 1, row + 1), (x + 10, row + 1))
                for px in (24, 104, 184, 264):
                    bg.fill((96, 86, 112), (px, 0, 14, horizon))
                    bg.fill((60, 52, 70), (px + 10, 0, 4, horizon))
                    bg.fill((40, 34, 48), (px - 1, horizon - 4, 16, 4))
                for tx in (64, 224):
                    bg.fill((60, 40, 30), (tx, 22, 4, 8))
                    pygame.draw.circle(bg, (250, 200, 90), (tx + 2, 19), 3)
                    pygame.draw.circle(bg, (255, 240, 180), (tx + 2, 19), 1)
                floor_a, floor_b, line = (176, 160, 116), (118, 104, 76), (96, 84, 60)
            elif self.theme == "spire_hall":
                # the Gatehouse: slate-blue walls, tall arched windows full of sky, glowing lattice lines
                bg.fill((58, 66, 104), (0, 0, w, horizon))
                for row in range(0, horizon, 6):
                    pygame.draw.line(bg, (40, 46, 78), (0, row), (w, row))
                for wx in (30, 110, 190, 270):
                    pygame.draw.rect(bg, (150, 190, 240), (wx, 10, 20, 38))
                    pygame.draw.circle(bg, (150, 190, 240), (wx + 10, 10), 10)
                    pygame.draw.line(bg, (40, 46, 78), (wx + 10, 0), (wx + 10, 48), 2)
                    pygame.draw.line(bg, (40, 46, 78), (wx, 28), (wx + 20, 28), 2)
                pygame.draw.line(bg, (120, 210, 255), (0, horizon - 3), (w, horizon - 3))
                floor_a, floor_b, line = (178, 184, 210), (96, 108, 150), (80, 90, 130)
            elif self.theme in ("archive", "mirror"):
                # the Archive: tall shelves under lamplight / the Mirror Halls: glass panels and glints
                archive = self.theme == "archive"
                bg.fill((60, 40, 28) if archive else (70, 86, 130), (0, 0, w, horizon))
                for x in range(0, w, 32):
                    if archive:
                        bg.fill((44, 28, 20), (x, 0, 3, horizon))
                        for sy in range(6, horizon - 4, 12):
                            bg.fill((44, 28, 20), (x, sy + 8, 32, 2))
                            for bx in range(x + 4, x + 30, 3):
                                bg.fill(((150, 60, 50), (60, 90, 140), (170, 140, 70), (70, 120, 80))[(bx + sy) % 4],
                                        (bx, sy, 2, 8))
                    else:
                        bg.fill((150, 176, 214), (x + 3, 6, 26, horizon - 12))
                        pygame.draw.line(bg, (230, 240, 255), (x + 6, horizon - 10), (x + 22, 10))
                        pygame.draw.line(bg, (190, 206, 240), (x + 14, horizon - 8), (x + 27, 16))
                if archive:
                    for tx in (60, 160, 260):
                        pygame.draw.circle(bg, (250, 210, 120), (tx, 8), 3)
                floor_a, floor_b, line = ((150, 110, 72), (96, 66, 44), (80, 56, 36)) if archive else \
                    ((70, 66, 120), (40, 36, 80), (90, 90, 150))
            elif self.theme in ("desert", "bazaar", "colonnade", "caravan", "hourglass"):
                if self.theme == "desert":  # dunes under a white-hot sky
                    for y in range(horizon):
                        t = y / horizon
                        bg.fill((int(250 - 20 * t), int(226 - 30 * t), int(180 - 40 * t)), (0, y, w, 1))
                    pygame.draw.circle(bg, (255, 250, 220), (250, 16), 10)
                    for i, (dx, dh) in enumerate([(-40, 18), (60, 26), (150, 14), (240, 22), (330, 16)]):
                        pygame.draw.ellipse(bg, (222, 180, 110) if i % 2 else (206, 164, 98),
                                            (dx, horizon - dh, 140, dh * 2))
                    for px in (40, 280):
                        bg.fill((120, 84, 50), (px, horizon - 26, 3, 26))
                        for ddx in (-8, 8, -5, 5):
                            pygame.draw.line(bg, (60, 140, 70), (px + 1, horizon - 26), (px + 1 + ddx, horizon - 20))
                    floor_a, floor_b, line = (232, 202, 140), (196, 160, 100), (206, 172, 112)
                elif self.theme == "bazaar":  # a sunken market: sandstone arches, lanterns, awnings
                    bg.fill((150, 104, 64), (0, 0, w, horizon))
                    for ax in range(0, w, 64):
                        pygame.draw.rect(bg, (60, 38, 26), (ax + 12, 14, 40, horizon - 14))
                        pygame.draw.circle(bg, (60, 38, 26), (ax + 32, 14), 20)
                        for sx in range(ax + 14, ax + 50, 8):
                            pygame.draw.rect(bg, ((200, 70, 60), (230, 190, 90))[(sx // 8) % 2], (sx, 26, 8, 6))
                        pygame.draw.circle(bg, (250, 200, 100), (ax + 32, 8), 3)
                    for gx in range(6, w, 22):
                        bg.fill((90, 200, 220), (gx, horizon - 6, 3, 2))
                    floor_a, floor_b, line = (196, 150, 98), (140, 100, 64), (70, 140, 150)
                elif self.theme == "caravan":  # a sunken road between walls of crates, a wagon-train waiting
                    for y in range(horizon):
                        t = y / horizon
                        bg.fill((int(244 - 30 * t), int(206 - 30 * t), int(150 - 30 * t)), (0, y, w, 1))
                    for x in range(0, w, 22):
                        for k, hh in enumerate((18, 14, 12)):
                            if (x // 22 + k) % 4 == 3:
                                continue
                            yy = horizon - 18 - 14 * k
                            col = ((176, 120, 70), (150, 70, 56), (190, 150, 96))[(x // 22 + k) % 3]
                            bg.fill(col, (x + 1, yy, 20, hh))
                            bg.fill((110, 74, 44), (x + 10, yy, 2, hh))
                    for wx in (60, 120, 180):  # wagons, nose to tail
                        bg.fill((236, 224, 196), (wx, horizon - 30, 46, 16))
                        bg.fill((140, 96, 56), (wx, horizon - 14, 46, 6))
                        for cx in (wx + 8, wx + 38):
                            pygame.draw.circle(bg, (70, 50, 30), (cx, horizon - 6), 5)
                    floor_a, floor_b, line = (214, 180, 120), (176, 140, 88), (190, 154, 98)
                elif self.theme == "hourglass":  # a buried hall: great hourglasses, sand pouring from cracks above
                    bg.fill((96, 70, 48), (0, 0, w, horizon))
                    for gx in range(20, w, 70):
                        bg.fill((70, 50, 32), (gx - 18, 4, 36, 4))
                        bg.fill((70, 50, 32), (gx - 18, horizon - 8, 36, 4))
                        pygame.draw.polygon(bg, (150, 176, 190), [(gx - 14, 8), (gx + 14, 8), (gx + 2, horizon // 2),
                                                                   (gx + 14, horizon - 8), (gx - 14, horizon - 8),
                                                                   (gx - 2, horizon // 2)])
                        pygame.draw.polygon(bg, (230, 196, 110), [(gx - 14, horizon - 8), (gx + 14, horizon - 8), (gx, horizon - 22)])
                        bg.fill((230, 196, 110), (gx, horizon // 2, 1, horizon // 2 - 20))
                    for sx in (54, 128, 196, 262):
                        bg.fill((220, 190, 120), (sx, 0, 2, horizon))
                    floor_a, floor_b, line = (150, 118, 84), (110, 84, 58), (122, 94, 64)
                else:  # the Twin Colonnades: two rows of pale columns into the distance
                    for y in range(horizon):
                        t = y / horizon
                        bg.fill((int(190 - 40 * t), int(170 - 30 * t), int(140 - 20 * t)), (0, y, w, 1))
                    for i, cx in enumerate(range(8, w, 38)):
                        bg.fill((236, 220, 180), (cx, 4, 14, horizon - 4))
                        bg.fill((196, 174, 128), (cx + 10, 4, 4, horizon - 4))
                        bg.fill((170, 146, 100), (cx - 3, 2, 20, 4))
                    floor_a, floor_b, line = (228, 212, 170), (180, 160, 120), (200, 182, 140)
            elif self.theme in ("docks", "works", "yards", "foundry", "slip", "charts", "hive", "lighthouse", "reef"):
                if self.theme == "docks":  # grey sea under a pale sky, pilings and a moored hull
                    for y in range(horizon):
                        t = y / horizon
                        bg.fill((int(190 - 50 * t), int(200 - 40 * t), int(214 - 20 * t)), (0, y, w, 1))
                    bg.fill((70, 100, 130), (0, horizon - 18, w, 18))
                    for x in range(0, w, 14):
                        bg.fill((140, 170, 200), (x + 3, horizon - 12 + (x // 14) % 3 * 3, 6, 1))
                    for px in range(10, w, 46):
                        bg.fill((70, 54, 40), (px, horizon - 34, 6, 34))
                    pygame.draw.polygon(bg, (110, 76, 46), [(180, horizon - 22), (290, horizon - 22),
                                                            (276, horizon - 8), (192, horizon - 8)])
                    bg.fill((90, 70, 50), (232, horizon - 52, 3, 30))
                    floor_a, floor_b, line = (156, 118, 76), (112, 82, 50), (100, 72, 44)
                elif self.theme == "works":  # brick, gauges and test benches
                    bg.fill((96, 60, 48), (0, 0, w, horizon))
                    for row in range(0, horizon, 6):
                        off = 0 if (row // 6) % 2 == 0 else 6
                        pygame.draw.line(bg, (70, 42, 34), (0, row), (w, row))
                        for x in range(off, w, 12):
                            pygame.draw.line(bg, (70, 42, 34), (x, row), (x, row + 5))
                    for gx in (40, 150, 260):
                        pygame.draw.circle(bg, (200, 160, 70), (gx, 20), 9)
                        pygame.draw.circle(bg, (240, 236, 220), (gx, 20), 7)
                        pygame.draw.line(bg, (180, 40, 40), (gx, 20), (gx + 4, 16))
                    for bx in (20, 200):
                        bg.fill((120, 90, 60), (bx, horizon - 16, 80, 6))
                        for k in range(5):
                            bg.fill((120, 200, 140) if k % 2 else (230, 90, 70), (bx + 6 + k * 14, horizon - 22, 6, 6))
                    floor_a, floor_b, line = (168, 160, 150), (120, 114, 108), (110, 104, 98)
                elif self.theme == "yards":  # stacks of crates and a gantry crane
                    for y in range(horizon):
                        bg.fill((210 - y, 190 - y, 170 - y // 2), (0, y, w, 1))
                    cols = [(176, 70, 52), (52, 110, 160), (60, 140, 90), (210, 160, 60)]
                    for i, x in enumerate(range(0, w, 34)):
                        for j in range(1 + (i * 7) % 3):
                            c = cols[(i + j) % 4]
                            bg.fill(c, (x, horizon - 14 - j * 14, 32, 13))
                            for rx in range(x + 2, x + 30, 4):
                                bg.fill(tuple(int(v * 0.7) for v in c), (rx, horizon - 13 - j * 14, 1, 11))
                    bg.fill((230, 190, 60), (60, 4, 4, horizon - 4))
                    bg.fill((230, 190, 60), (60, 4, 160, 4))
                    pygame.draw.line(bg, (40, 40, 40), (180, 8), (180, 30))
                    floor_a, floor_b, line = (150, 150, 146), (110, 110, 106), (230, 190, 60)
                elif self.theme == "slip":  # a dusk sky over the slipway, a hull's ribs on the stocks
                    for y in range(horizon):
                        t = y / horizon
                        bg.fill((int(230 - 90 * t), int(150 - 60 * t), int(110 - 30 * t)), (0, y, w, 1))
                    bg.fill((70, 100, 130), (0, horizon - 14, w, 14))
                    for i, x in enumerate(range(150, 300, 16)):
                        hgt = 46 - abs(i - 4) * 5
                        pygame.draw.arc(bg, (130, 90, 54), (x - 8, horizon - 14 - hgt, 16, hgt * 2), 0, math.pi, 3)
                    bg.fill((120, 84, 50), (140, horizon - 16, 170, 3))
                    floor_a, floor_b, line = (130, 98, 62), (96, 70, 44), (90, 64, 40)
                elif self.theme == "charts":  # a chart room: shelves of rolls, a great map on the wall
                    bg.fill((96, 64, 40), (0, 0, w, horizon))
                    for y in (6, 26):
                        bg.fill((70, 46, 28), (0, y + 14, w, 2))
                        for x in range(0, w, 6):
                            bg.fill((232, 218, 180) if (x // 6) % 3 else (200, 180, 136), (x + 1, y + 3, 4, 11))
                    bg.fill((226, 210, 170), (110, 8, 100, horizon - 16))
                    pygame.draw.lines(bg, (60, 110, 170), False, [(118, 20), (140, 14), (160, 30), (190, 24), (204, 40)], 2)
                    pygame.draw.lines(bg, (180, 60, 50), False, [(124, 40), (150, 36), (176, 46)], 1)
                    floor_a, floor_b, line = (222, 206, 166), (190, 172, 130), (196, 178, 136)
                elif self.theme == "hive":  # the Hive's honeycomb walls, every cell numbered
                    bg.fill((120, 80, 20), (0, 0, w, horizon))
                    for row, cy in enumerate(range(8, horizon, 14)):
                        for cx in range(8 + (row % 2) * 9, w, 18):
                            pts = [(cx - 8, cy), (cx - 4, cy - 7), (cx + 4, cy - 7), (cx + 8, cy), (cx + 4, cy + 7),
                                   (cx - 4, cy + 7)]
                            pygame.draw.polygon(bg, (226, 170, 50) if (cx + cy) % 5 else (150, 220, 120), pts)
                            pygame.draw.polygon(bg, (90, 60, 16), pts, 1)
                    floor_a, floor_b, line = (196, 150, 70), (160, 116, 50), (150, 104, 40)
                elif self.theme == "lighthouse":  # night sea, the tower and its sweeping beam
                    for y in range(horizon):
                        t = y / horizon
                        bg.fill((int(20 + 30 * t), int(26 + 36 * t), int(60 + 40 * t)), (0, y, w, 1))
                    bg.fill((30, 50, 80), (0, horizon - 14, w, 14))
                    bg.fill((214, 212, 204), (230, 6, 18, horizon - 20))
                    bg.fill((176, 50, 44), (230, 20, 18, 6))
                    bg.fill((255, 230, 120), (232, 8, 14, 6))
                    pygame.draw.polygon(bg, (255, 240, 170), [(232, 11), (40, 0), (60, 24)])
                    floor_a, floor_b, line = (124, 128, 136), (96, 100, 108), (104, 108, 116)
                elif self.theme == "reef":  # a bastion on the reef: walls, a portcullis, breaking surf
                    for y in range(horizon):
                        t = y / horizon
                        bg.fill((int(150 - 40 * t), int(190 - 40 * t), int(210 - 30 * t)), (0, y, w, 1))
                    bg.fill((84, 96, 104), (20, 10, w - 40, horizon - 20))
                    for x in range(20, w - 20, 16):
                        bg.fill((84, 96, 104), (x, 4, 10, 6))
                    bg.fill((40, 44, 52), (w // 2 - 14, horizon - 34, 28, 24))
                    for x in range(w // 2 - 12, w // 2 + 14, 5):
                        bg.fill((110, 116, 124), (x, horizon - 34, 2, 24))
                    for x in range(0, w, 12):
                        bg.fill((240, 248, 250), (x, horizon - 12 + (x // 12) % 2 * 2, 7, 2))
                    floor_a, floor_b, line = (206, 190, 150), (170, 154, 116), (180, 164, 124)
                else:  # foundry: iron walls, a molten channel and a stalled belt
                    bg.fill((60, 62, 72), (0, 0, w, horizon))
                    for x in range(0, w, 32):
                        pygame.draw.line(bg, (44, 46, 54), (x, 0), (x, horizon))
                        for y in (6, horizon - 10):
                            bg.fill((120, 124, 136), (x + 3, y, 2, 2))
                    bg.fill((230, 110, 40), (0, 30, w, 4))
                    bg.fill((255, 200, 90), (0, 31, w, 1))
                    bg.fill((40, 40, 46), (0, horizon - 12, w, 8))
                    for x in range(0, w, 10):
                        bg.fill((90, 90, 100), (x, horizon - 11, 2, 6))
                    floor_a, floor_b, line = (100, 66, 44), (70, 70, 78), (60, 60, 68)
            elif self.theme in ("channels", "barrows", "scriptorium", "keep"):
                wall = {"channels": (52, 70, 82), "barrows": (86, 64, 46), "scriptorium": (120, 92, 64),
                        "keep": (58, 60, 70)}[self.theme]
                seam = tuple(max(0, v - 22) for v in wall)
                bg.fill(wall, (0, 0, w, horizon))
                for row in range(0, horizon, 8):
                    off = 0 if (row // 8) % 2 == 0 else 8
                    pygame.draw.line(bg, seam, (0, row), (w, row))
                    for x in range(off, w, 16):
                        pygame.draw.line(bg, seam, (x, row), (x, row + 7))
                if self.theme == "channels":  # a channel of water flowing along the back wall
                    bg.fill((40, 90, 130), (0, horizon - 14, w, 10))
                    for x in range(0, w, 18):
                        bg.fill((140, 200, 230), (x + 4, horizon - 12, 8, 1))
                    for px in (40, 150, 260):
                        bg.fill((90, 96, 110), (px, 8, 16, 10))
                        bg.fill((60, 120, 170), (px + 6, 18, 4, horizon - 32))
                    floor_a, floor_b, line = (110, 124, 134), (70, 82, 92), (60, 72, 82)
                elif self.theme == "barrows":  # burial niches with old bones and grave-lamps
                    for nx in range(14, w, 52):
                        pygame.draw.rect(bg, (40, 30, 22), (nx, 12, 30, 18))
                        bg.fill((220, 214, 196), (nx + 6, 24, 18, 3))
                        pygame.draw.circle(bg, (220, 214, 196), (nx + 6, 25), 3)
                    for tx in (80, 236):
                        pygame.draw.circle(bg, (160, 255, 150), (tx, 40), 3)
                    floor_a, floor_b, line = (156, 124, 82), (104, 80, 52), (90, 70, 46)
                elif self.theme == "scriptorium":  # lecterns and candles before the shelves
                    for x in range(0, w, 24):
                        for sy in (8, 26):
                            for bx in range(x + 2, x + 22, 4):
                                bg.fill((236, 224, 190), (bx, sy, 3, 10))
                    for cx in (50, 160, 270):
                        bg.fill((240, 236, 220), (cx, horizon - 18, 4, 12))
                        pygame.draw.circle(bg, (255, 200, 90), (cx + 2, horizon - 21), 3)
                    floor_a, floor_b, line = (226, 210, 172), (170, 150, 110), (190, 172, 132)
                else:  # keep: banners and a cold rune-light
                    for bx in (30, 130, 230):
                        bg.fill((140, 40, 50), (bx, 0, 24, 40))
                        pygame.draw.polygon(bg, (140, 40, 50), [(bx, 40), (bx + 12, 48), (bx + 24, 40)])
                        bg.fill((220, 190, 110), (bx + 10, 10, 4, 16))
                    pygame.draw.line(bg, (120, 220, 200), (0, horizon - 3), (w, horizon - 3))
                    floor_a, floor_b, line = (140, 142, 152), (84, 86, 98), (100, 102, 114)
            elif self.theme == "spire":
                # Lowtown: dusk sky with pale towers and lit windows
                for y in range(horizon):
                    t = y / horizon
                    bg.fill((int(240 - 60 * t), int(170 + 30 * t), int(140 + 80 * t)), (0, y, w, 1))
                for i, (tx, th, tw) in enumerate([(20, 50, 18), (60, 34, 24), (120, 56, 16), (170, 40, 26),
                                                  (230, 52, 20), (280, 30, 24)]):
                    bg.fill((206, 208, 222), (tx, horizon - th, tw, th))
                    bg.fill((160, 164, 190), (tx + tw - 5, horizon - th, 5, th))
                    pygame.draw.polygon(bg, (90, 110, 160), [(tx - 2, horizon - th), (tx + tw // 2, horizon - th - 12),
                                                            (tx + tw + 2, horizon - th)])
                    for wy in range(horizon - th + 6, horizon - 4, 9):
                        bg.fill((250, 214, 120), (tx + 4, wy, 3, 4))
                floor_a, floor_b, line = (170, 166, 180), (120, 116, 132), (100, 96, 112)
            else:
                for y in range(horizon):
                    t = y / horizon
                    bg.fill((int(110 + 80 * t), int(170 + 50 * t), int(240 - 10 * t)), (0, y, w, 1))
                for i, (mx, mh) in enumerate([(30, 26), (90, 34), (160, 22), (230, 30), (300, 24)]):
                    pygame.draw.polygon(bg, (110, 130, 170), [(mx - 40, horizon), (mx, horizon - mh), (mx + 40, horizon)])
                    pygame.draw.polygon(bg, (240, 244, 255), [(mx - 6, horizon - mh + 5), (mx, horizon - mh), (mx + 6, horizon - mh + 5)])
                floor_a, floor_b, line = (110, 182, 84), (70, 140, 60), (60, 126, 52)
            for y in range(horizon, h):
                t = (y - horizon) / (h - horizon)
                bg.fill(tuple(int(a + (b - a) * t) for a, b in zip(floor_a, floor_b)), (0, y, w, 1))
            # floor slabs in perspective
            vx, vy = w // 2, -120
            for x in range(-200, w + 200, 26):
                pygame.draw.line(bg, line, (vx + (x - vx) * (horizon - vy) / (h - vy), horizon), (x, h))
            y, gap = horizon, 4
            while y < h:
                pygame.draw.line(bg, line, (0, int(y)), (w, int(y)))
                y += gap
                gap *= 1.35
            bg = pygame.transform.scale(bg, (C.W, C.H))
            _BG_CACHE[key] = bg
        surf.blit(bg, (0, 0))

    def draw(self, surf):
        self._background(surf)
        shake = random.randint(-3, 3) if self.shake > 0 else 0
        size = 150 if self.boss else 96
        # enemies
        for i, f in enumerate(self.foes):
            if not f.alive:
                continue
            cx, feet = self.foe_pos(i)
            cx += shake
            img = art.enemy(f.e.shape, f.e.color, size, self.frame)
            if f.flash > 0 and int(f.flash * 20) % 2 == 0:
                img = img.copy()
                img.fill((255, 255, 255, 0), special_flags=pygame.BLEND_RGBA_MAX)
            shadow = pygame.Surface((size * 2 // 3, 12), pygame.SRCALPHA)
            pygame.draw.ellipse(shadow, (0, 0, 0, 90), shadow.get_rect())
            surf.blit(shadow, (cx - size // 3, feet - 8))
            surf.blit(img, (cx - img.get_width() // 2, feet - img.get_height()))
            if self.waiting == "target" and self.target == i:
                bob = int(self.app.time * 6) % 2 * 2
                cursor(surf, cx - img.get_width() // 2 - 16 + bob, feet - img.get_height() // 2, 8)
        # party (facing left, toward the enemies)
        for i, m in enumerate(self.st.party):
            x, y = self.member_pos(i)
            pal = pixel.CAST.get(m.id, pixel.HERO)
            acting = self.waiting in ("menu", "target") and m.id == "hero"
            if acting:
                x -= 16
            tint = (255, 60, 60) if self.member_flash.get(m.id, 0) > 0 else None
            frame = (self.frame % 2) if acting else 0
            sprite = pixel.character(pal, "left", frame, tint=tint)
            if not m.alive:
                sprite = pygame.transform.rotate(sprite, 90)
                y += 24
            shadow = pygame.Surface((30, 8), pygame.SRCALPHA)
            pygame.draw.ellipse(shadow, (0, 0, 0, 90), shadow.get_rect())
            surf.blit(shadow, (x + 1, y + 42))
            surf.blit(sprite, (x - 8 + (shake if tint else 0), y - 14))
        # rising damage numbers
        for label, x, y, age, col in self.floaters:
            yy = int(y - 24 * min(age, 0.4) / 0.4)
            img = Fonts.big.render(label, False, col)
            out = Fonts.big.render(label, False, (20, 14, 30))
            for dx, dy in ((-2, 0), (2, 0), (0, -2), (0, 2)):
                surf.blit(out, (x - img.get_width() // 2 + dx, yy + dy))
            surf.blit(img, (x - img.get_width() // 2, yy))
        # top banner: battle messages
        if self.message and self.waiting not in ("menu", "target"):
            lines = wrap(self.message, Fonts.main, 520)[:3]
            h = 18 + 20 * len(lines)
            r = window(surf, (52, 8, C.W - 104, h))
            for i, line in enumerate(lines):
                w = Fonts.main.size(line)[0]
                text(surf, line, r.centerx - w // 2, r.y + 9 + i * 20)
            if self.waiting == "msg" and int(self.app.time * 2) % 2 == 0:
                text(surf, "▼", r.right - 20, r.bottom - 18, C.ACCENT, Fonts.small)
        elif self.waiting == "target":
            r = window(surf, (152, 8, C.W - 304, 34))
            msg = "Choose a target   ↑↓ / ←→   Z: confirm"
            text(surf, msg, r.centerx - Fonts.small.size(msg)[0] // 2, r.y + 10, C.TEXT, Fonts.small)
        # bottom-left: command menu, or the enemy names
        left = window(surf, (8, 270, 196, 82))
        if self.waiting == "menu" and self.menu and self.menu_title == "Command":
            self.menu.draw(surf, left.x + 12, left.y + 8, left.width - 20, Fonts.small, line_h=17)
        else:
            names: dict[str, int] = {}
            for f in self.foes:
                if f.alive:
                    names[f.e.name] = names.get(f.e.name, 0) + 1
            for i, (nm, cnt) in enumerate(list(names.items())[:3]):
                text(surf, nm + (f"  ×{cnt}" if cnt > 1 else ""), left.x + 12, left.y + 10 + i * 20)
        # bottom-right: party status table
        right = window(surf, (208, 270, C.W - 216, 82))
        text(surf, "HP", right.x + 200, right.y + 6, C.DIM, Fonts.small)
        text(surf, "FP", right.x + 268, right.y + 6, C.DIM, Fonts.small)
        n = len(self.st.party)
        step = 24 if n <= 2 else 19 if n == 3 else 14 if n == 4 else 12
        font = Fonts.main if n <= 3 else Fonts.small
        top = 22 if n <= 3 else 20 if n == 4 else 18
        for i, m in enumerate(self.st.party[:5]):
            y = right.y + top + i * step
            col = C.TEXT if m.alive else C.BAD
            if m.hp and m.hp <= m.max_hp // 4:
                col = C.ACCENT
            text(surf, m.name[:10], right.x + 12, y, col, font)
            hp = f"{m.hp:>3}/{m.max_hp:>3}"
            text(surf, hp, right.x + 238 - font.size(hp)[0], y, col, font)
            text(surf, f"{m.fp:>2}", right.x + 268, y, col, font)
            g = pygame.Rect(right.x + 300, y + (5 if n <= 3 else 3), right.width - 316, 9 if n <= 3 else 7 if n == 4 else 6)
            pygame.draw.rect(surf, (20, 20, 40), g, border_radius=4)
            fill = g.copy()
            fill.width = int(g.width * m.hp / m.max_hp)
            pygame.draw.rect(surf, (200, 230, 255) if m.hp > m.max_hp // 4 else (250, 180, 90), fill, border_radius=4)
            pygame.draw.rect(surf, (236, 236, 246), g, 1, border_radius=4)
        # sub-menus (Skill / Item / Use on) open in their own window
        if self.waiting == "menu" and self.menu and self.menu_title != "Command":
            rows = min(len(self.menu.items), self.menu.visible)
            h = 30 + rows * 22
            sub = panel(surf, (8, 262 - h, 470, h), self.menu_title)
            self.menu.draw(surf, sub.x + 12, sub.y + 14, sub.width - 24, line_h=22)


_BG_CACHE: dict = {}

def _now():
    import time
    return time.time()
