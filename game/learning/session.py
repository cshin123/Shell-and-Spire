"""Glue between the game and the learning system: which concept and challenge
to ask next, how answers feed spaced repetition, and mastery-based stats."""
from __future__ import annotations

import random
import time

from . import srs
from .content import SKILL_TYPES, Challenge, Content


def concept_weight(state, concept_id: str, now: float) -> float:
    card = state.cards.get(concept_id)
    if card is None or card.first_seen is None:
        return 2.0  # new concepts appear fairly often, so they get introduced
    if srs.is_due(card, now):
        return 6.0  # due reviews dominate encounters
    return 1.0 if not card.graduated else 0.4


def pick_concept(state, concept_ids: list[str], now: float | None = None, rng=random) -> str:
    now = time.time() if now is None else now
    weights = [concept_weight(state, c, now) for c in concept_ids]
    return rng.choices(concept_ids, weights=weights, k=1)[0]


# How often a concept with generators gets a freshly generated question instead
# of one of its hand-written ones. Hand-written ones teach; generated ones make
# sure you understand rather than remember.
GENERATED_SHARE = 0.65


def fits(ch: Challenge, kind: str) -> bool:
    if kind == "recall":
        return ch.is_recall
    if kind == "skill":
        return ch.type in SKILL_TYPES or ch.difficulty >= 2
    return True


def generated_challenge(concept_id: str, kind: str = "any", avoid: set[str] | None = None,
                        rng=random) -> Challenge | None:
    """A fresh generated challenge that fits `kind`, or None."""
    from . import generators
    if concept_id not in generators.GENERATORS:
        return None
    for _ in range(8):
        ch = generators.generate(concept_id, rng, avoid=avoid)
        if ch is not None and fits(ch, kind):
            return ch
    return None


def pick_challenge(content: Content, concept_id: str, kind: str = "recall",
                   avoid: set[str] | None = None, rng=random) -> Challenge:
    """kind: 'recall' (Attack/riddles: mc, fill, order, estimate), 'skill' (shell, design or harder), 'any'."""
    if rng.random() < GENERATED_SHARE:
        ch = generated_challenge(concept_id, kind, avoid, rng)
        if ch is not None:
            return ch
    pool = content.challenges_for(concept_id)
    if not pool:
        ch = generated_challenge(concept_id, kind, avoid, rng) or generated_challenge(concept_id, "any", avoid, rng)
        if ch is None:
            raise ValueError(f"no challenges for concept {concept_id}")
        return ch
    if kind == "recall":
        pref = [c for c in pool if c.is_recall]
    elif kind == "skill":
        pref = [c for c in pool if c.type in SKILL_TYPES] or [c for c in pool if c.difficulty >= 2]
    else:
        pref = pool
    pref = pref or pool
    fresh = [c for c in pref if not avoid or c.id not in avoid]
    return rng.choice(fresh or pref)


def grade_for(correct_first: bool, correct: bool, used_hint: bool) -> str:
    if correct_first and not used_hint:
        return "good"
    if correct_first and used_hint:
        return "hard"
    return "again"  # wrong on the first try is a lapse, even if the retry was right


def record(state, concept_id: str, correct_first: bool, correct: bool, used_hint: bool,
           now: float | None = None) -> str:
    now = time.time() if now is None else now
    grade = grade_for(correct_first, correct, used_hint)
    srs.review(state.card(concept_id), grade, now)
    return grade


def discipline_points(state, content: Content, region_id: str) -> int:
    return sum(srs.MASTERY_POINTS[srs.mastery(state.cards.get(c))] for c in content.region_concepts(region_id))


def due_concepts(state, content: Content, now: float | None = None) -> list[str]:
    now = time.time() if now is None else now
    return [cid for cid in content.concepts if (card := state.cards.get(cid)) and srs.is_due(card, now)]


def familiar_count(state, concept_ids: list[str]) -> int:
    return sum(1 for c in concept_ids if srs.mastery(state.cards.get(c)) in ("Familiar", "Proficient", "Mastered"))
