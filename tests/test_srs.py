from game.learning import srs
from game.learning.srs import DAY, CardState


def test_learning_steps_then_graduation():
    c = CardState("x")
    t = 1000.0
    srs.mark_seen(c, t)
    assert srs.mastery(c) == "Learning" and srs.is_due(c, t)
    srs.review(c, "good", t)                 # step 1 -> due in 1 min
    assert c.due == t + 60
    srs.review(c, "good", t + 10)            # early: counts, doesn't advance
    assert c.step == 1 and c.attempts == 2
    srs.review(c, "good", t + 61)            # step 2 -> due in 10 min
    assert not c.graduated
    srs.review(c, "good", t + 61 + 600)      # graduates
    assert c.graduated and c.interval_days == 1.0
    assert srs.mastery(c) == "Familiar"


def test_intervals_grow_and_lapse_resets():
    c = CardState("x", first_seen=0, graduated=True, interval_days=1.0, due=0)
    srs.review(c, "good", 0)
    assert c.interval_days == 2.5
    srs.review(c, "good", c.due)
    assert c.interval_days > 6
    assert srs.mastery(c) == "Proficient"
    ease = c.ease
    srs.review(c, "again", c.due)
    assert not c.graduated and c.lapses == 1 and c.ease < ease
    assert srs.mastery(c) == "Learning"


def test_hard_grows_less_than_good():
    a = CardState("a", first_seen=0, graduated=True, interval_days=4.0, due=0)
    b = CardState("b", first_seen=0, graduated=True, interval_days=4.0, due=0)
    srs.review(a, "hard", 0)
    srs.review(b, "good", 0)
    assert a.interval_days < b.interval_days


def test_mastered_after_long_interval():
    c = CardState("x", first_seen=0, graduated=True, interval_days=30, due=0)
    assert srs.mastery(c) == "Mastered"
    assert srs.accuracy(c) is None
    srs.review(c, "good", 0)
    assert srs.accuracy(c) == 1.0
    assert c.due == 30 * 2.5 * DAY
