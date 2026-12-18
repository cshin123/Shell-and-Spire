"""Everything that gets saved: the hero, party, inventory, story flags and learning progress."""
from __future__ import annotations

import time
import uuid
from dataclasses import asdict, dataclass, field
from datetime import date

from .learning.srs import CardState

SAVE_VERSION = 1


@dataclass
class Member:
    id: str
    name: str
    hp: int
    max_hp: int
    fp: int  # Focus (MP)
    max_fp: int
    color: list[int]

    @property
    def alive(self) -> bool:
        return self.hp > 0


def xp_to_next(level: int) -> int:
    return int(20 * level ** 1.5)


@dataclass
class GameState:
    name: str = "Initiate"
    level: int = 1
    xp: int = 0
    gold: int = 50
    party: list[Member] = field(default_factory=list)
    inventory: dict[str, int] = field(default_factory=dict)
    flags: list[str] = field(default_factory=list)
    map_id: str = "rootholm"
    x: int = 0
    y: int = 0
    facing: str = "down"
    cards: dict[str, CardState] = field(default_factory=dict)
    play_days: list[str] = field(default_factory=list)
    playtime: float = 0.0
    encounter_rate: str = "Normal"
    sound: bool = True
    saved_at: float = 0.0
    device_id: str = ""
    version: int = SAVE_VERSION

    # ----- construction -----
    @classmethod
    def new(cls, name: str, start_map: str, x: int, y: int) -> "GameState":
        s = cls(name=name or "Initiate", map_id=start_map, x=x, y=y)
        s.party = [Member("hero", s.name, 40, 40, 12, 12, [90, 140, 230])]
        s.inventory = {"potion": 3, "scroll": 2, "tonic": 1}
        return s

    @property
    def hero(self) -> Member:
        return self.party[0]

    def member(self, member_id: str) -> Member | None:
        return next((m for m in self.party if m.id == member_id), None)

    # ----- flags -----
    def has(self, flag: str) -> bool:
        return flag in self.flags

    def set(self, flag: str) -> None:
        if flag not in self.flags:
            self.flags.append(flag)

    # ----- learning -----
    def card(self, concept_id: str) -> CardState:
        if concept_id not in self.cards:
            self.cards[concept_id] = CardState(concept_id)
        return self.cards[concept_id]

    def note_play_day(self) -> None:
        today = date.today().isoformat()
        if today not in self.play_days:
            self.play_days.append(today)

    def streak(self) -> int:
        """Consecutive days played, ending today or yesterday."""
        days = sorted({date.fromisoformat(d) for d in self.play_days}, reverse=True)
        if not days:
            return 0
        today = date.today()
        if (today - days[0]).days > 1:
            return 0
        streak = 1
        for a, b in zip(days, days[1:]):
            if (a - b).days == 1:
                streak += 1
            else:
                break
        return streak

    # ----- progression -----
    def gain_xp(self, amount: int) -> list[str]:
        """Add XP; returns level-up messages."""
        msgs = []
        self.xp += amount
        while self.xp >= xp_to_next(self.level):
            self.xp -= xp_to_next(self.level)
            self.level += 1
            for m in self.party:
                m.max_hp += 6
                m.max_fp += 2
                m.hp = m.max_hp
                m.fp = m.max_fp
            msgs.append(f"Level up! You are now level {self.level}. HP and Focus restored.")
        return msgs

    def add_item(self, item_id: str, qty: int = 1) -> None:
        self.inventory[item_id] = self.inventory.get(item_id, 0) + qty

    def use_item(self, item_id: str) -> bool:
        if self.inventory.get(item_id, 0) <= 0:
            return False
        self.inventory[item_id] -= 1
        if self.inventory[item_id] == 0:
            del self.inventory[item_id]
        return True

    def heal_all(self) -> None:
        for m in self.party:
            m.hp = m.max_hp
            m.fp = m.max_fp

    # ----- serialization -----
    def to_dict(self) -> dict:
        d = asdict(self)
        d["cards"] = {k: v.to_dict() for k, v in self.cards.items()}
        return d

    @classmethod
    def from_dict(cls, d: dict) -> "GameState":
        d = dict(d)
        party = [Member(**m) for m in d.pop("party", [])]
        cards = {k: CardState.from_dict(v) for k, v in d.pop("cards", {}).items()}
        fields = cls.__dataclass_fields__
        s = cls(**{k: v for k, v in d.items() if k in fields})
        s.party = party
        s.cards = cards
        return s

    def stamp(self, device_id: str) -> None:
        self.saved_at = time.time()
        self.device_id = device_id or str(uuid.uuid4())
