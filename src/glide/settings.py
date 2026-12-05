"""The settings shown in the Settings window, and saving them between runs.

Stored as JSON in ~/Library/Application Support/Glide/settings.json on a Mac.
The file is treated as untrusted: unknown keys are ignored and every value is
type-checked and clamped to its slider's range.
"""

import json
import math
import os
import sys
from collections.abc import Callable
from dataclasses import dataclass
from pathlib import Path
from typing import TypeGuard

from glide.config import Config

PINCH_RELEASE_GAP = 0.12  # the pinch releases this much further out than it engages
AREA_CENTER = (0.5, 0.425)
AREA_HEIGHT_RATIO = 0.9


def set_pinch(cfg: Config, on: float) -> None:
    cfg.pinch_on = on
    cfg.pinch_off = on + PINCH_RELEASE_GAP


def tracking_area(cfg: Config) -> float:
    """Width of the tracking rectangle as a fraction of the camera image."""
    return cfg.rect_right - cfg.rect_left


def set_tracking_area(cfg: Config, width: float) -> None:
    cx, cy = AREA_CENTER
    height = min(width * AREA_HEIGHT_RATIO, 0.85)
    cfg.rect_left, cfg.rect_right = cx - width / 2, cx + width / 2
    cfg.rect_top, cfg.rect_bottom = cy - height / 2, cy + height / 2


def _attribute(name: str) -> tuple[Callable[[Config], float], Callable[[Config, float], None]]:
    return (lambda cfg: getattr(cfg, name)), (lambda cfg, value: setattr(cfg, name, value))


@dataclass(frozen=True)
class Slider:
    key: str
    label: str
    hint: str
    low: float
    high: float
    get: Callable[[Config], float]
    set: Callable[[Config, float], None]
    fmt: str = "{:.2f}"

    def apply(self, cfg: Config, value: float) -> None:
        self.set(cfg, min(max(value, self.low), self.high))


SLIDERS = (
    Slider(
        "cursor_smoothing",
        "Cursor smoothing",
        "Left = steadier, right = snappier",
        0.1,
        3.0,
        *_attribute("smooth_min_cutoff"),
    ),
    Slider(
        "fast_move_response",
        "Fast-move response",
        "Higher = less lag when you move quickly",
        0.0,
        0.05,
        *_attribute("smooth_beta"),
        fmt="{:.3f}",
    ),
    Slider(
        "pinch_sensitivity",
        "Pinch sensitivity",
        "Higher = pinch counts sooner",
        0.15,
        0.45,
        lambda cfg: cfg.pinch_on,
        set_pinch,
    ),
    Slider(
        "tracking_area",
        "Tracking area",
        "Smaller = less arm movement to reach the edges",
        0.25,
        1.0,
        tracking_area,
        set_tracking_area,
    ),
    Slider(
        "scroll_speed",
        "Scroll speed",
        "Lines per full hand movement",
        10,
        150,
        *_attribute("scroll_gain"),
        fmt="{:.0f}",
    ),
    Slider("ink_thickness", "Ink thickness", "Drawing mode", 1, 20, *_attribute("ink_width"), fmt="{:.0f}"),
)
INK_COLOR = "ink_color"
# Config fields the settings can change, for Restore Defaults.
_TOUCHED_FIELDS = (
    "smooth_min_cutoff",
    "smooth_beta",
    "pinch_on",
    "pinch_off",
    "rect_left",
    "rect_right",
    "rect_top",
    "rect_bottom",
    "scroll_gain",
    "ink_width",
    "ink_color",
)


def settings_path() -> Path:
    if sys.platform == "darwin":
        return Path.home() / "Library" / "Application Support" / "Glide" / "settings.json"
    return Path(os.environ.get("XDG_CONFIG_HOME", Path.home() / ".config")) / "glide" / "settings.json"


def _is_number(value: object) -> TypeGuard[int | float]:
    return isinstance(value, (int, float)) and not isinstance(value, bool) and math.isfinite(value)


def load_into(cfg: Config, path: Path | None = None) -> Config:
    """Apply saved settings to cfg. A missing file means defaults; anything
    invalid in it is skipped."""
    path = path or settings_path()
    try:
        saved = json.loads(path.read_text())
    except FileNotFoundError:
        return cfg
    except (OSError, ValueError) as error:
        raise SettingsError(f"Couldn't read {path}: {error}") from error
    if not isinstance(saved, dict):
        raise SettingsError(f"{path} doesn't contain settings")

    for slider in SLIDERS:
        value = saved.get(slider.key)
        if _is_number(value):
            slider.apply(cfg, float(value))
    color = saved.get(INK_COLOR)
    if isinstance(color, list) and len(color) == 3 and all(_is_number(c) for c in color):
        red, green, blue = (min(max(float(c), 0.0), 1.0) for c in color)
        cfg.ink_color = (red, green, blue)
    return cfg


def save(cfg: Config, path: Path | None = None) -> None:
    path = path or settings_path()
    path.parent.mkdir(parents=True, exist_ok=True)
    data: dict[str, object] = {slider.key: slider.get(cfg) for slider in SLIDERS}
    data[INK_COLOR] = list(cfg.ink_color)
    temporary = path.with_suffix(".tmp")
    temporary.write_text(json.dumps(data, indent=2))
    os.replace(temporary, path)  # atomic: a crash never leaves a half-written file


def reset(cfg: Config) -> None:
    defaults = Config()
    for name in _TOUCHED_FIELDS:
        setattr(cfg, name, getattr(defaults, name))


class SettingsError(Exception):
    pass
