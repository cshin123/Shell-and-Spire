import numpy as np

from game.engine.music import MOODS, RATE, compose


def test_each_mood_composes_a_long_calm_piece():
    for name in MOODS:
        s = compose(name, seed=1)
        assert len(s) / RATE > 90           # long, so repetition isn't obvious
        assert np.max(np.abs(s)) <= 1.0
        assert np.isfinite(s).all()
        assert abs(s[0]) < 1e-3 and abs(s[-1]) < 1e-3  # fades in and out


def test_different_seeds_give_different_music():
    a = compose("town", seed=1)
    b = compose("town", seed=2)
    n = min(len(a), len(b))
    assert not np.allclose(a[:n], b[:n])
