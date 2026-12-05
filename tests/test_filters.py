import random

from glide.core.filters import OneEuroFilter


def test_reduces_jitter_when_still():
    random.seed(1)
    f = OneEuroFilter(min_cutoff=0.5, beta=0.01)
    raw, out = [], []
    for i in range(300):
        x = 500 + random.uniform(-5, 5)
        raw.append(x)
        out.append(f(x, i / 30))

    def spread(xs: list[float]) -> float:
        return max(xs[100:]) - min(xs[100:])

    assert spread(out) < spread(raw) / 2.5


def test_keeps_up_with_fast_motion():
    f = OneEuroFilter(min_cutoff=0.5, beta=0.01)
    for i in range(60):
        y = f(i * 30.0, i / 30)  # 900 points per second
    assert abs(y - 59 * 30.0) < 60


def test_reset():
    f = OneEuroFilter()
    f(10, 0)
    f.reset()
    assert f(99, 1) == 99
