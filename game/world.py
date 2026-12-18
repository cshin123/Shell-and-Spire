"""Map model: parses an ASCII layout plus its NPCs, objects and warps."""
from __future__ import annotations

from .engine.art import SOLID


class GameMap:
    def __init__(self, data: dict):
        self.data = data
        self.id = data["id"]
        self.name = data["name"]
        self.label = data.get("label", "")
        self.theme = data.get("theme", "town")
        self.music = data.get("music", "town")
        self.rows = data["layout"].rstrip("\n").split("\n")
        self.h = len(self.rows)
        self.w = max(len(r) for r in self.rows)
        self.npcs = list(data.get("npcs", []))
        self.objects = list(data.get("objects", []))
        self.warps = list(data.get("warps", []))
        self.encounters = data.get("encounters")
        self.start = data.get("start", {"x": 1, "y": 1})

    def tile(self, x: int, y: int) -> str:
        if 0 <= y < self.h and 0 <= x < len(self.rows[y]):
            return self.rows[y][x]
        return " "

    def npc_at(self, x: int, y: int, state) -> dict | None:
        for n in self.npcs:
            if n["x"] == x and n["y"] == y and npc_visible(n, state):
                return n
        return None

    def object_at(self, x: int, y: int, state) -> dict | None:
        for o in self.objects:
            if o["x"] == x and o["y"] == y and object_present(o, state):
                return o
        return None

    def warp_at(self, x: int, y: int) -> dict | None:
        return next((w for w in self.warps if w["x"] == x and w["y"] == y), None)

    def walkable(self, x: int, y: int, state) -> bool:
        if self.tile(x, y) in SOLID:
            return False
        if self.npc_at(x, y, state):
            return False
        o = self.object_at(x, y, state)
        return o is None or not object_blocks(o, state)

    def in_encounter_area(self, x: int, y: int) -> bool:
        enc = self.encounters
        if not enc or self.tile(x, y) not in ".,":
            return False
        area = enc.get("area")
        if area:
            x1, y1, x2, y2 = area
            return x1 <= x <= x2 and y1 <= y <= y2
        return True


def npc_visible(npc: dict, state) -> bool:
    if npc.get("action") == "recruit" and state.has(f"{npc['id']}_joined"):
        return False
    return True


def object_present(o: dict, state) -> bool:
    if o["type"] == "boss" and state.has(f"boss_{o['id']}_defeated"):
        return False
    return True


def object_blocks(o: dict, state) -> bool:
    t = o["type"]
    if t == "obstacle":
        return not state.has(f"cleared_{o['id']}")
    if t == "gate":
        return not state.has(f"cleared_{o['id']}")
    return True
