import pytest

from wave_it.config import Config
from wave_it.gestures import GestureEngine, Pose, classify

from handshapes import fist, palm, pinch, point, right_pinch, v_sign

FPS = 30
DT = 1 / FPS


@pytest.mark.parametrize(
    "shape, expected",
    [
        (point, Pose.POINT),
        (pinch, Pose.PINCH),
        (right_pinch, Pose.RIGHT_PINCH),
        (v_sign, Pose.V),
        (palm, Pose.PALM),
        (fist, Pose.FIST),
    ],
)
@pytest.mark.parametrize("size", [0.12, 0.25])
def test_classify(shape, expected, size):
    assert classify(shape(size=size), Config()).pose is expected


class Driver:
    """Feeds frames into the engine at 30 fps and collects commands."""

    def __init__(self, **cfg):
        self.engine = GestureEngine(Config(start_enabled=True, **cfg), 1440, 900)
        self.t = 0.0
        self.log = []

    def run(self, make, seconds=None, frames=None, **kw):
        n = frames if frames is not None else round(seconds * FPS)
        out = []
        for _ in range(n):
            self.t += DT
            out += self.engine.update(make(**kw) if make else None, self.t)
        self.log += out
        return out

    def kinds(self, cmds):
        return [c.kind for c in cmds if c.kind != "move"]


def test_point_moves_cursor():
    d = Driver()
    cmds = d.run(point, 0.5, center=(0.3, 0.4))
    first = [c for c in cmds if c.kind == "move"][-1]
    cmds = d.run(point, 1.0, center=(0.7, 0.7))
    last = [c for c in cmds if c.kind == "move"][-1]
    assert last.x > first.x + 500 and last.y > first.y + 300


def test_quick_pinch_clicks_where_cursor_was():
    d = Driver()
    d.run(point, 0.5, center=(0.5, 0.4))
    before = d.engine.cursor
    d.run(pinch, 0.15, center=(0.5, 0.4))
    cmds = d.run(point, 0.2, center=(0.5, 0.4))
    clicks = [c for c in cmds if c.kind == "click"]
    assert len(clicks) == 1
    assert abs(clicks[0].x - before[0]) < 30 and abs(clicks[0].y - before[1]) < 30
    assert "mouse_down" not in d.kinds(d.log)


def test_held_pinch_drags():
    d = Driver()
    d.run(point, 0.5, center=(0.4, 0.4))
    d.run(pinch, 0.5, center=(0.4, 0.4))
    d.run(pinch, 0.5, center=(0.6, 0.5))
    d.run(point, 0.2, center=(0.6, 0.5))
    k = d.kinds(d.log)
    assert k.count("mouse_down") == 1 and k.count("mouse_up") == 1
    assert k.index("mouse_down") < k.index("mouse_up")
    assert "click" not in k


def test_right_pinch_right_clicks_once():
    d = Driver()
    d.run(point, 0.3)
    d.run(right_pinch, 0.5)
    assert d.kinds(d.log).count("right_click") == 1


def test_v_sign_scrolls_up_when_hand_moves_up():
    d = Driver()
    d.run(v_sign, 0.2, center=(0.5, 0.6))
    total = 0
    for i in range(20):
        total += sum(c.amount for c in d.run(v_sign, frames=1, center=(0.5, 0.6 - i * 0.01)))
    assert total > 5


def test_palm_swipes():
    d = Driver()
    d.run(palm, 0.4, center=(0.5, 0.7))
    up = []
    for i in range(8):
        up += d.run(palm, frames=1, center=(0.5, 0.7 - i * 0.05))
    assert "maximize" in d.kinds(up)

    d.run(palm, 1.2, center=(0.5, 0.35))
    down = []
    for i in range(8):
        down += d.run(palm, frames=1, center=(0.5, 0.35 + i * 0.05))
    assert "minimize" in d.kinds(down)


def test_still_palm_does_nothing():
    d = Driver()
    assert d.kinds(d.run(palm, 2.0)) == []


def test_fist_toggles_and_disabled_ignores_gestures():
    d = Driver()
    cmds = d.run(fist, 1.3)
    assert d.kinds(cmds) == ["disabled"]
    assert d.kinds(d.run(fist, 1.0)) == []  # must release the fist first
    assert d.run(point, 0.5) == []  # off: nothing happens
    d.run(fist, 1.3)
    assert d.engine.enabled


def test_starts_disabled_by_default():
    e = GestureEngine(Config(), 1440, 900)
    t, out = 0.0, []
    for _ in range(30):
        t += DT
        out += e.update(point(), t)
    assert out == []


def test_losing_hand_mid_drag_releases_button():
    d = Driver()
    d.run(point, 0.3)
    d.run(pinch, 0.6)
    assert d.engine.dragging
    d.run(None, 0.5)
    assert d.kinds(d.log)[-1] == "mouse_up"
    assert not d.engine.dragging


def test_brief_flicker_is_ignored():
    d = Driver()
    d.run(point, 0.3)
    d.run(pinch, frames=1)
    d.run(point, 0.3)
    assert "click" not in d.kinds(d.log)
