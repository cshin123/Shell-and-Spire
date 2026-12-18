"""Loads all game content (concepts, challenges, enemies, maps, items, quests) from YAML.

Everything a player learns lives in content/ as plain YAML, so adding a lesson,
a challenge or an enemy never needs code changes. See content/README.md.
"""
from __future__ import annotations

import re
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

import yaml

RECALL_TYPES = {"mc", "fill", "order", "estimate", "multi", "trace", "complexity", "fix"}
SKILL_TYPES = {"shell", "design", "code", "parsons", "config", "pipeline"}


@dataclass
class Concept:
    id: str
    name: str
    region: str
    tier: str
    summary: str
    lesson: str


@dataclass
class Challenge:
    id: str
    concept: str
    type: str  # mc | multi | fill | order | estimate | shell | design | trace | complexity | fix | parsons | code
    prompt: str
    explanation: str
    difficulty: int = 1
    hint: str = ""
    code: str = ""
    data: dict[str, Any] = field(default_factory=dict)  # the full raw entry

    @property
    def is_recall(self) -> bool:
        return self.type in RECALL_TYPES

    @property
    def generated(self) -> bool:
        return bool(self.data.get("generated"))


@dataclass
class Enemy:
    id: str
    name: str
    concepts: list[str]
    hp: int
    atk: int
    xp: int
    gold: int
    color: tuple[int, int, int]
    shape: str = "blob"
    riddle_chance: float = 0.4
    flavor: str = ""
    boss: bool = False
    phases: list[str] = field(default_factory=list)  # boss: one challenge id per phase
    phase_lines: list[str] = field(default_factory=list)
    win_flag: str = ""   # story flag set when this boss falls
    ending: str = ""     # story.yaml key for the lines shown afterwards


@dataclass
class Tier:
    id: str
    name: str
    region: str
    concepts: list[str]


@dataclass
class Region:
    id: str
    name: str
    stat: str
    tiers: list[Tier]


@dataclass
class Item:
    id: str
    name: str
    price: int
    description: str
    effect: str
    amount: int = 0
    battle: bool = True


@dataclass
class Content:
    regions: dict[str, Region] = field(default_factory=dict)
    tiers: dict[str, Tier] = field(default_factory=dict)
    concepts: dict[str, Concept] = field(default_factory=dict)
    challenges: dict[str, Challenge] = field(default_factory=dict)
    enemies: dict[str, Enemy] = field(default_factory=dict)
    items: dict[str, Item] = field(default_factory=dict)
    maps: dict[str, dict] = field(default_factory=dict)
    quests: dict[str, dict] = field(default_factory=dict)
    story: dict[str, Any] = field(default_factory=dict)
    duplicates: list[str] = field(default_factory=list)  # ids defined more than once (the validator rejects them)

    def challenges_for(self, concept_id: str) -> list[Challenge]:
        return [c for c in self.challenges.values() if c.concept == concept_id and not c.data.get("scenario")]

    def region_concepts(self, region_id: str) -> list[str]:
        return [c for t in self.regions[region_id].tiers for c in t.concepts]


def _fold(text: str) -> str:
    """Join single line breaks (YAML block text) into spaces; keep blank-line paragraph breaks."""
    return re.sub(r"(?<!\n)\n(?!\n)", " ", str(text).strip())


def _read(path: Path) -> Any:
    with open(path, encoding="utf-8") as f:
        return yaml.safe_load(f)


def challenge_from_raw(ch: dict) -> Challenge:
    """Build a Challenge from a raw dict (a YAML entry, or a generator's output)."""
    if ch.get("script") and ch.get("type") == "code":
        from .scripts import SCRIPTS  # write-a-script challenges take their text from the script problem
        sp = SCRIPTS[ch["script"]]
        ch.setdefault("prompt", sp.full_prompt())
        ch.setdefault("explanation", sp.explanation)
        ch.setdefault("hint", sp.hint)
        ch.setdefault("difficulty", sp.difficulty)
        ch.setdefault("label", f"Write the script: {sp.title}")
    if ch.get("problem") and ch.get("type") in ("code", "parsons"):
        from .problems import PROBLEMS  # code and Parsons challenges take their text from the problem
        p = PROBLEMS[ch["problem"]]
        ch.setdefault("prompt", p.full_prompt() if ch["type"] == "code" else
                      p.prompt.strip() + " Put the lines of a solution in order. One line doesn't belong.")
        ch.setdefault("explanation", p.explanation)
        ch.setdefault("hint", p.hint)
        ch.setdefault("difficulty", p.difficulty)
        if ch["type"] == "code":
            ch.setdefault("label", f"Write the code: {p.title}")
    return Challenge(
        id=ch["id"], concept=ch["concept"], type=ch["type"],
        prompt=str(ch["prompt"]).strip() if ch["type"] == "code" else _fold(ch["prompt"]),
        explanation=str(ch.get("explanation", "")).strip(), difficulty=int(ch.get("difficulty", 1)),
        hint=str(ch.get("hint", "")).strip(), code=str(ch.get("code", "")).rstrip(), data=ch)


def load_content(root: Path) -> Content:
    c = Content()
    for region_file in sorted((root / "regions").glob("*/region.yaml")):
        rdata = _read(region_file)
        region = Region(rdata["id"], rdata["name"], rdata.get("stat", rdata["name"]), [])
        c.regions[region.id] = region
        for tier_dir in sorted((region_file.parent / "tiers").iterdir()):
            if not tier_dir.is_dir():
                continue
            tdata = _read(tier_dir / "tier.yaml")
            tier = Tier(tdata["id"], tdata["name"], region.id, [])
            region.tiers.append(tier)
            c.tiers[tier.id] = tier
            for cd in _read(tier_dir / "concepts.yaml") or []:
                concept = Concept(cd["id"], cd["name"], region.id, tier.id,
                                  cd.get("summary", ""), cd.get("lesson", "").strip())
                if concept.id in c.concepts:
                    c.duplicates.append(f"concept {concept.id}")
                c.concepts[concept.id] = concept
                tier.concepts.append(concept.id)
            for fname in ("challenges.yaml", "scenarios.yaml"):
                path = tier_dir / fname
                if not path.exists():
                    continue
                for ch in _read(path) or []:
                    if fname == "scenarios.yaml":
                        ch["scenario"] = True
                    if ch["id"] in c.challenges or ch["id"] in c.concepts:
                        c.duplicates.append(f"challenge {ch['id']}")
                    c.challenges[ch["id"]] = challenge_from_raw(ch)
            epath = tier_dir / "enemies.yaml"
            if epath.exists():
                for ed in _read(epath) or []:
                    _add_enemy(c, ed)
    if (root / "bosses.yaml").exists():
        for ed in _read(root / "bosses.yaml") or []:
            _add_enemy(c, ed)
    for idata in _read(root / "items.yaml") or []:
        c.items[idata["id"]] = Item(idata["id"], idata["name"], int(idata["price"]), idata["description"],
                                    idata["effect"], int(idata.get("amount", 0)), bool(idata.get("battle", True)))
    for map_file in sorted((root / "maps").glob("*.yaml")):
        m = _read(map_file)
        c.maps[m["id"]] = m
    qpath = root / "quests.yaml"
    if qpath.exists():
        for q in _read(qpath) or []:
            c.quests[q["id"]] = q
    spath = root / "story.yaml"
    if spath.exists():
        c.story = _read(spath) or {}
    return c


def _add_enemy(c: Content, ed: dict) -> None:
    if ed["id"] in c.enemies:
        c.duplicates.append(f"enemy {ed['id']}")
    c.enemies[ed["id"]] = Enemy(
        id=ed["id"], name=ed["name"], concepts=list(ed.get("concepts", [])), hp=int(ed["hp"]), atk=int(ed["atk"]),
        xp=int(ed.get("xp", 0)), gold=int(ed.get("gold", 0)), color=tuple(ed.get("color", [200, 200, 200])),
        shape=ed.get("shape", "blob"), riddle_chance=float(ed.get("riddle_chance", 0.4)),
        flavor=ed.get("flavor", ""), boss=bool(ed.get("boss", False)), phases=list(ed.get("phases", [])),
        phase_lines=list(ed.get("phase_lines", [])), win_flag=ed.get("win_flag", ""),
        ending=ed.get("ending", ""))
