import pytest

from glide.config import Config
from glide.core.engine import Area, GestureEngine
from glide.core.hand import INDEX_TIP, THUMB_TIP
from glide.core.poses import Pose, classify
from handshapes import fist, palm, pinch, point, right_pinch, thumbs_up, v_sign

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
        (thumbs_up, Pose.THUMBS_UP),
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


# ------------------------------------------------------------- drawing mode


def drawing_driver():
    d = Driver()
    d.run(thumbs_up, 1.3)
    assert d.engine.drawing
    assert "draw_on" in d.kinds(d.log)
    d.log.clear()
    return d


def test_thumbs_up_toggles_drawing_once_per_hold():
    d = drawing_driver()
    d.run(thumbs_up, 2.0)  # still the same hold: no change
    assert d.engine.drawing
    d.run(point, 0.2)
    d.run(thumbs_up, 1.3)
    assert not d.engine.drawing
    assert "draw_off" in d.kinds(d.log)


def test_drawing_mode_never_moves_or_clicks_the_mouse():
    d = drawing_driver()
    d.run(point, 0.5)
    d.run(pinch, 0.5)
    d.run(point, 0.3)
    mouse = {"move", "click", "mouse_down", "mouse_up", "right_click", "scroll"}
    assert not mouse & {c.kind for c in d.log}


def test_pinch_draws_a_stroke():
    d = drawing_driver()
    d.run(point, 0.3, center=(0.4, 0.5))
    for i in range(10):
        d.run(pinch, frames=1, center=(0.4 + i * 0.02, 0.5))
    d.run(point, 0.2, center=(0.6, 0.5))
    k = d.kinds(d.log)
    assert k.count("stroke_start") == 1 and k.count("stroke_end") == 1
    assert k.index("stroke_start") < k.index("stroke_point") < k.index("stroke_end")
    pts = [c for c in d.log if c.kind in ("stroke_start", "stroke_point")]
    assert pts[-1].x > pts[0].x + 100  # the stroke follows the hand


def test_ink_lands_at_the_pinch_on_the_full_camera_frame():
    d = drawing_driver()
    d.run(pinch, 0.5, center=(0.3, 0.5))
    ink = [c for c in d.log if c.kind in ("stroke_start", "stroke_point")][-1]
    x, y = pinch(center=(0.3, 0.5)).midpoint(THUMB_TIP, INDEX_TIP)
    assert abs(ink.x - x * 1439) < 5 and abs(ink.y - y * 899) < 5


def test_ink_follows_the_preview_window_when_it_is_on_screen():
    d = drawing_driver()
    d.engine.ink_area = Area(100, 200, 640, 480)
    d.run(pinch, 0.5, center=(0.3, 0.5))
    ink = [c for c in d.log if c.kind in ("stroke_start", "stroke_point")][-1]
    x, y = pinch(center=(0.3, 0.5)).midpoint(THUMB_TIP, INDEX_TIP)
    assert abs(ink.x - (100 + x * 640)) < 5 and abs(ink.y - (200 + y * 480)) < 5


@pytest.mark.parametrize(
    ("window", "picture"),
    [
        (Area(0, 0, 1600, 900), Area(200, 0, 1200, 900)),  # full screen: bars left and right
        (Area(10, 20, 640, 600), Area(10, 80, 640, 480)),  # tall window: bars above and below
        (Area(5, 5, 640, 480), Area(5, 5, 640, 480)),  # exact fit
    ],
)
def test_area_fit_finds_where_the_picture_is_drawn(window, picture):
    assert window.fit(4 / 3) == picture


def test_point_shows_pen_and_other_poses_hide_it():
    d = drawing_driver()
    d.run(point, 0.3)
    assert "pen" in d.kinds(d.log)
    d.run(v_sign, 0.3)
    assert d.kinds(d.log)[-1] == "pen_hide"


def test_right_pinch_undoes_and_palm_swipe_clears():
    d = drawing_driver()
    d.run(right_pinch, 0.4)
    assert d.kinds(d.log).count("undo") == 1
    d.run(palm, 0.4, center=(0.5, 0.7))
    for i in range(8):
        d.run(palm, frames=1, center=(0.5, 0.7 - i * 0.05))
    assert "clear" in d.kinds(d.log)
    assert "maximize" not in d.kinds(d.log)


def test_turning_off_mid_stroke_ends_stroke_and_leaves_drawing_mode():
    d = drawing_driver()
    d.run(pinch, 0.3)
    assert d.engine.stroking
    cmds = d.engine.set_enabled(False)
    kinds = [c.kind for c in cmds]
    assert kinds[:2] == ["stroke_end", "pen_hide"] and "draw_off" in kinds and kinds[-1] == "disabled"
    assert not d.engine.drawing


def test_losing_hand_mid_stroke_ends_it():
    d = drawing_driver()
    d.run(pinch, 0.3)
    d.run(None, 0.5)
    assert "stroke_end" in d.kinds(d.log)


def test_apply_config_updates_smoothing():
    cfg = Config()
    e = GestureEngine(cfg, 1440, 900)
    cfg.smooth_min_cutoff, cfg.smooth_beta = 2.0, 0.04
    e.apply_config()
    for f in (e.cursor_track.filter, e.pen_track.filter):
        assert f.fx.min_cutoff == 2.0 and f.fy.beta == 0.04
