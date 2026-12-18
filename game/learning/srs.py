"""Spaced repetition: one schedule per *concept*, based on a simplified SM-2.

New concepts go through short "learning steps" (1 min, then 10 min) inside a
play session. After the last step they "graduate" to day-based intervals that
grow by the concept's ease factor. A wrong answer is a lapse: the concept goes
back to the learning steps and its ease drops.

Answering a concept before it is due still counts toward accuracy, but only a
review that is due moves the schedule forward.
"""
from __future__ import annotations

from dataclasses import asdict, dataclass, field

DAY = 86400.0
LEARNING_STEPS = [60.0, 600.0]  # seconds between learning-step reviews
MIN_EASE = 1.3

MASTERY_LEVELS = ["Unseen", "Learning", "Familiar", "Proficient", "Mastered"]
MASTERY_POINTS = {"Unseen": 0, "Learning": 1, "Familiar": 2, "Proficient": 3, "Mastered": 4}


@dataclass
class CardState:
    concept: str
    first_seen: float | None = None
    graduated: bool = False
    step: int = 0
    ease: float = 2.5
    interval_days: float = 0.0
    due: float = 0.0
    lapses: int = 0
    attempts: int = 0
    correct: int = 0
    recent: list[bool] = field(default_factory=list)  # last 10 results

    def to_dict(self) -> dict:
        return asdict(self)

    @classmethod
    def from_dict(cls, d: dict) -> "CardState":
        fields = cls.__dataclass_fields__
        return cls(**{k: v for k, v in d.items() if k in fields})


def mark_seen(card: CardState, now: float) -> None:
    if card.first_seen is None:
        card.first_seen = now
        card.due = now  # a new concept is due right away


def is_due(card: CardState, now: float) -> bool:
    return card.first_seen is not None and now >= card.due


def review(card: CardState, grade: str, now: float) -> None:
    """grade: 'again' (wrong), 'hard' (right with a hint or on retry), 'good' (right first try)."""
    if grade not in ("again", "hard", "good"):
        raise ValueError(grade)
    mark_seen(card, now)
    due_now = now >= card.due
    card.attempts += 1
    right = grade != "again"
    if right:
        card.correct += 1
    card.recent = (card.recent + [right])[-10:]

    if grade == "again":
        if card.graduated:
            card.lapses += 1
        card.graduated = False
        card.step = 0
        card.interval_days = 0.0
        card.ease = max(MIN_EASE, card.ease - 0.2)
        card.due = now + LEARNING_STEPS[0]
        return

    if not due_now:
        return  # early review: accuracy counts, schedule doesn't move

    if not card.graduated:
        # three correct, spaced answers: wait 1 min, wait 10 min, then graduate
        card.step += 1
        if card.step > len(LEARNING_STEPS):
            card.graduated = True
            card.interval_days = 1.0
            card.due = now + DAY
        else:
            card.due = now + LEARNING_STEPS[card.step - 1]
        return

    if grade == "hard":
        card.ease = max(MIN_EASE, card.ease - 0.15)
        card.interval_days = max(1.0, card.interval_days * 1.2)
    else:
        card.interval_days = max(card.interval_days + 1.0, card.interval_days * card.ease)
    card.due = now + card.interval_days * DAY


def mastery(card: CardState | None) -> str:
    if card is None or card.first_seen is None:
        return "Unseen"
    if not card.graduated:
        return "Learning"
    if card.interval_days < 4:
        return "Familiar"
    if card.interval_days < 21:
        return "Proficient"
    return "Mastered"


def accuracy(card: CardState | None) -> float | None:
    if card is None or card.attempts == 0:
        return None
    return card.correct / card.attempts
