import json

import pytest

from glide import settings
from glide.config import Config


@pytest.fixture
def path(tmp_path):
    return tmp_path / "settings.json"


def test_save_and_load_round_trip(path):
    cfg = Config()
    for slider in settings.SLIDERS:
        slider.apply(cfg, (slider.low + slider.high) / 2)
    cfg.ink_color = (0.1, 0.5, 0.9)
    settings.save(cfg, path)

    loaded = settings.load_into(Config(), path)
    for slider in settings.SLIDERS:
        assert slider.get(loaded) == pytest.approx(slider.get(cfg)), slider.key
    assert loaded.ink_color == (0.1, 0.5, 0.9)


def test_file_holds_only_the_window_settings(path):
    cfg = Config()
    cfg.camera_index = 3
    settings.save(cfg, path)
    keys = set(json.loads(path.read_text()))
    assert keys == {s.key for s in settings.SLIDERS} | {settings.INK_COLOR}


def test_missing_file_means_defaults(path):
    assert settings.load_into(Config(), path) == Config()


@pytest.mark.parametrize("content", ["{not json", "[1, 2]"])
def test_unreadable_file_raises(path, content):
    path.write_text(content)
    with pytest.raises(settings.SettingsError):
        settings.load_into(Config(), path)


def test_invalid_values_are_skipped(path):
    path.write_text(
        json.dumps(
            {
                "ink_thickness": "thick",
                "ink_color": [1, 2],
                "fast_move_response": True,
                "cursor_smoothing": float("nan"),
                "scroll_speed": 90,
                "camera_index": 5,
            }
        )
    )
    cfg = settings.load_into(Config(), path)
    d = Config()
    assert cfg.ink_width == d.ink_width and cfg.ink_color == d.ink_color
    assert cfg.smooth_beta == d.smooth_beta and cfg.smooth_min_cutoff == d.smooth_min_cutoff
    assert cfg.camera_index == d.camera_index
    assert cfg.scroll_gain == 90.0


def test_out_of_range_values_are_clamped(path):
    path.write_text(json.dumps({"ink_thickness": 5000, "tracking_area": -3, "ink_color": [2, -1, 0.5]}))
    cfg = settings.load_into(Config(), path)
    assert cfg.ink_width == 20
    assert settings.tracking_area(cfg) == pytest.approx(0.25)
    assert cfg.ink_color == (1.0, 0.0, 0.5)


def test_pinch_release_stays_looser():
    cfg = Config()
    settings.set_pinch(cfg, 0.2)
    assert cfg.pinch_off > cfg.pinch_on


def test_tracking_area_stays_inside_the_image():
    for slider_value in (0.25, 0.6, 1.0):
        cfg = Config()
        settings.set_tracking_area(cfg, slider_value)
        assert 0 <= cfg.rect_left < cfg.rect_right <= 1
        assert 0 <= cfg.rect_top < cfg.rect_bottom <= 1


def test_default_area_matches_config_defaults():
    cfg = Config()
    settings.set_tracking_area(cfg, settings.tracking_area(Config()))
    d = Config()
    assert cfg.rect_top == pytest.approx(d.rect_top) and cfg.rect_bottom == pytest.approx(d.rect_bottom)


def test_reset():
    cfg = Config()
    cfg.ink_width = 20.0
    settings.set_tracking_area(cfg, 0.9)
    settings.reset(cfg)
    assert cfg == Config()


def test_every_slider_sets_and_reads_back_its_value():
    for slider in settings.SLIDERS:
        for value in (slider.low, (slider.low + slider.high) / 2, slider.high):
            cfg = Config()
            slider.apply(cfg, value)
            assert slider.get(cfg) == pytest.approx(value), slider.key


def test_slider_ranges_include_the_defaults():
    cfg = Config()
    for slider in settings.SLIDERS:
        assert slider.low <= slider.get(cfg) <= slider.high, slider.key
