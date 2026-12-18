"""Walking around the world: movement, NPCs, objects, warps and random encounters."""
from __future__ import annotations

import random

import pygame

from .. import config as C
from ..engine import art, pixel
from ..engine.app import Scene
from ..engine.ui import DIR_KEYS, Fonts, is_cancel, is_confirm, text, window
from ..world import GameMap
from . import events
from .common import run_script

FACING = {"up": (0, -1), "down": (0, 1), "left": (-1, 0), "right": (1, 0)}
MOVE_TIME = 0.15


class ExploreScene(Scene):
    def __init__(self, app):
        super().__init__(app)
        st = app.state
        self.load_map(st.map_id, st.x, st.y, st.facing, autosave=False)
        self.busy = False

    # ----- map -----
    def load_map(self, map_id: str, x: int, y: int, facing: str = "down", autosave: bool = True):
        st = self.app.state
        self.map = GameMap(self.app.content.maps[map_id])
        st.map_id, st.x, st.y, st.facing = map_id, x, y, facing
        self.moving = None  # (dx, dy, t)
        self.trail = [(x, y)]
        self.grace = 6
        self.anim = 0
        self.anim_t = 0.0
        self.banner_t = 2.5
        self.app.audio.play_music(self.map.music)
        if autosave:
            events.try_save(self.app)

    def resume(self):
        self.app.audio.play_music(self.map.music)

    # ----- scripts -----
    def run(self, gen):
        self.busy = True

        def done(_):
            self.busy = False
        run_script(self.app, gen, done)

    def respawn_point(self) -> tuple[str, dict]:
        """The inn of the town this map belongs to (a map's `respawn`, or its `respawn_map`'s)."""
        maps = self.app.content.maps
        mid = self.map.data.get("respawn_map", self.map.id) if "respawn" not in self.map.data else self.map.id
        r = maps.get(mid, {}).get("respawn")
        if not r:
            return "rootholm", maps["rootholm"].get("respawn", {"x": 6, "y": 7, "facing": "up"})
        return mid, r

    def defeat(self):
        st = self.app.state
        lost = st.gold // 10
        st.gold -= lost
        st.heal_all()
        mid, r = self.respawn_point()
        yield ("call", lambda: self.load_map(mid, r["x"], r["y"], r.get("facing", "up")))
        yield ("say", [r.get("line", "You wake at the inn.") + f" (Lost {lost} gold.)",
                       "Knowledge you missed will come back around. That's how it's meant to work."], None)

    # ----- input -----
    def handle(self, e):
        if self.busy or self.moving:
            return
        if is_confirm(e):
            self.interact()
        elif is_cancel(e) or (e.type == pygame.KEYDOWN and e.key == pygame.K_TAB):
            from .menus import PauseMenu
            self.app.audio.play("confirm")
            self.app.push(PauseMenu(self.app, self))

    def interact(self):
        st = self.app.state
        dx, dy = FACING[st.facing]
        tx, ty = st.x + dx, st.y + dy
        npc = self.map.npc_at(tx, ty, st)
        if npc:
            npc["_face"] = {(0, -1): "down", (0, 1): "up", (-1, 0): "right", (1, 0): "left"}[(dx, dy)]
            self.run(events.npc_script(self.app, self, npc))
            return
        obj = self.map.object_at(tx, ty, st)
        if obj:
            self.run(events.object_script(self.app, self, obj))

    def update(self, dt):
        st = self.app.state
        self.banner_t = max(0.0, self.banner_t - dt)
        if self.moving:
            dx, dy, t = self.moving
            t += dt / MOVE_TIME
            self.anim_t += dt
            if self.anim_t > MOVE_TIME / 2:
                self.anim_t = 0
                self.anim = (self.anim + 1) % 4
            if t >= 1.0:
                self.moving = None
                self.trail.append((st.x, st.y))
                st.x += dx
                st.y += dy
                self.trail = self.trail[-4:]
                self.arrive()
            else:
                self.moving = (dx, dy, t)
            return
        if self.busy or self.app.top is not self:
            return
        keys = pygame.key.get_pressed()
        for key, (dx, dy) in DIR_KEYS.items():
            if keys[key]:
                st.facing = {(0, -1): "up", (0, 1): "down", (-1, 0): "left", (1, 0): "right"}[(dx, dy)]
                if self.map.walkable(st.x + dx, st.y + dy, st):
                    self.moving = (dx, dy, 0.0)
                break
        else:
            self.anim = 0

    def arrive(self):
        st = self.app.state
        warp = self.map.warp_at(st.x, st.y)
        if warp:
            flag = warp.get("requires_flag")
            if flag and not st.has(flag):
                st.y -= FACING[st.facing][1]
                st.x -= FACING[st.facing][0]
                self.run(iter_say(warp.get("blocked_lines", ["The way is shut."])))
                return
            self.app.audio.play("door")
            self.load_map(warp["to"], warp["tx"], warp["ty"], warp.get("facing", st.facing))
            return
        self.grace = max(0, self.grace - 1)
        enc = self.map.encounters
        if enc and self.grace == 0 and self.map.in_encounter_area(st.x, st.y):
            rate = enc.get("rate", 0.08) * C.ENCOUNTER_RATES.get(st.encounter_rate, 1.0)
            if random.random() < rate:
                self.start_encounter()

    def start_encounter(self):
        from .battle import BattleScene
        enc = self.map.encounters
        lo, hi = enc.get("group", [1, 2])
        foes = [random.choice(enc["enemies"]) for _ in range(random.randint(lo, hi))]
        self.grace = 8
        self.app.audio.play("encounter")

        def script():
            result = yield ("scene", BattleScene(self.app, foes, concepts=enc.get("concepts"), theme=self.map.theme))
            if result == "lose":
                yield from self.defeat()
        self.run(script())

    # ----- drawing -----
    def draw(self, surf):
        st = self.app.state
        ox = oy = 0.0
        if self.moving:
            dx, dy, t = self.moving
            ox, oy = dx * t, dy * t
        px = (st.x + ox) * C.TILE
        py = (st.y + oy) * C.TILE
        cam_x = px - C.W / 2 + C.TILE / 2
        cam_y = py - C.H / 2 + C.TILE / 2
        mw, mh = self.map.w * C.TILE, self.map.h * C.TILE
        cam_x = (mw - C.W) / 2 if mw <= C.W else max(0, min(cam_x, mw - C.W))
        cam_y = (mh - C.H) / 2 if mh <= C.H else max(0, min(cam_y, mh - C.H))
        cam_x, cam_y = int(cam_x), int(cam_y)
        water_frame = int(self.app.time * 2) % 2
        x0, y0 = cam_x // C.TILE, cam_y // C.TILE
        for ty in range(y0 - 1, y0 + C.H // C.TILE + 2):
            for tx in range(x0 - 1, x0 + C.W // C.TILE + 2):
                ch = self.map.tile(tx, ty)
                t = self.map.tile
                around = t(tx, ty - 1) + t(tx + 1, ty) + t(tx, ty + 1) + t(tx - 1, ty)
                surf.blit(art.tile(ch, self.map.theme, tx, ty, water_frame, around), (tx * C.TILE - cam_x, ty * C.TILE - cam_y))
        frame = int(self.app.time * 3)
        for o in self.map.objects:
            if not _present(o, st):
                continue
            kind, state = o["type"], ""
            if kind == "chest" and st.has(f"chest_{o['id']}"):
                state = "open"
            if kind == "obstacle":
                if st.has(f"cleared_{o['id']}"):
                    continue
                kind = o.get("art") or ("rune_door" if "door" in o["name"].lower() else "rubble")
            if kind == "gate" and st.has(f"cleared_{o['id']}"):
                continue
            pos = (o["x"] * C.TILE - cam_x, o["y"] * C.TILE - cam_y)
            if kind == "boss":
                e = self.app.content.enemies[o["enemy"]]
                img = art.enemy(e.shape, e.color, 48, frame)
                surf.blit(img, (pos[0] - 8, pos[1] - 16))
                continue
            surf.blit(art.obj(kind, state, frame), pos)
        sprites = []
        for n in self.map.npcs:
            if not _npc_visible(n, st):
                continue
            sprites.append((n["y"], pixel.character(pixel.design_for(n), n.get("_face", "down"), 0),
                            pixel.anchor(n["x"] * C.TILE - cam_x, n["y"] * C.TILE - cam_y)))
        # companions walk in a line behind you, each one step further back along your trail
        chain = [(st.x, st.y)] + self.trail[::-1]
        for i, m in enumerate([m for m in st.party if m.id != "hero"]):
            if i + 1 >= len(chain):
                break
            (fx, fy), (nx, ny) = chain[i + 1], chain[i]
            if (fx, fy) == (nx, ny) or (fx, fy) == (st.x, st.y):
                continue
            if self.moving:
                t = self.moving[2]
                fxp, fyp = fx + (nx - fx) * t, fy + (ny - fy) * t
            else:
                fxp, fyp = fx, fy
            face = _dir_to(fx, fy, nx, ny)
            sprites.append((fyp, pixel.character(pixel.CAST.get(m.id, pixel.MAREN), face, self.anim),
                            pixel.anchor(fxp * C.TILE - cam_x, fyp * C.TILE - cam_y)))
        sprites.append((st.y + oy, pixel.character(pixel.HERO, st.facing, self.anim),
                        pixel.anchor(px - cam_x, py - cam_y)))
        for _, img, pos in sorted(sprites, key=lambda s: s[0]):
            surf.blit(img, pos)
        self.draw_hud(surf)

    def draw_hud(self, surf):
        st = self.app.state
        label = f"{self.map.name}  {self.map.label}"
        r = window(surf, (6, 6, Fonts.small.size(label)[0] + 24, 26))
        text(surf, label, r.x + 12, r.y + 6, C.TEXT, Fonts.small)
        r = window(surf, (C.W - 206, 6, 200, 26))
        text(surf, f"Lv {st.level}  {st.gold}g", r.x + 10, r.y + 6, C.ACCENT, Fonts.small)
        text(surf, f"HP {st.hero.hp}/{st.hero.max_hp}", r.x + 100, r.y + 6, C.TEXT, Fonts.small)
        if self.banner_t > 0:
            label = self.map.name
            w = Fonts.big.size(label)[0]
            alpha = min(1.0, self.banner_t)
            img = Fonts.big.render(label, False, C.ACCENT)
            img.set_alpha(int(255 * alpha))
            surf.blit(img, ((C.W - w) // 2, 60))
        if self.banner_t > 0:
            text(surf, "Z: talk/check   Esc: menu", 8, C.H - 18, C.TEXT, Fonts.small)


def _present(o, st):
    from ..world import object_present
    return object_present(o, st)


def _npc_visible(n, st):
    from ..world import npc_visible
    return npc_visible(n, st)


def _dir_to(fx, fy, tx, ty) -> str:
    if tx > fx:
        return "right"
    if tx < fx:
        return "left"
    if ty < fy:
        return "up"
    return "down"


def iter_say(lines):
    yield ("say", lines, None)
