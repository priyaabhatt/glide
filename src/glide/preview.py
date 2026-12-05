"""A small camera window showing what Glide sees, for checking and tuning."""

from collections.abc import Callable

import cv2
import numpy as np

from glide.config import Config
from glide.core.engine import Area, GestureEngine
from glide.core.hand import Hand

WINDOW_TITLE = "Glide"
QUIT_KEYS = {ord("q"), 27}  # q, Esc
SKELETON = (
    (0, 1),
    (1, 2),
    (2, 3),
    (3, 4),
    (0, 5),
    (5, 6),
    (6, 7),
    (7, 8),
    (5, 9),
    (9, 10),
    (10, 11),
    (11, 12),
    (9, 13),
    (13, 14),
    (14, 15),
    (15, 16),
    (13, 17),
    (17, 18),
    (18, 19),
    (19, 20),
    (0, 17),
)
# OpenCV colours are BGR.
GREEN, GREY, RED, WHITE, BLACK = (80, 200, 120), (150, 150, 150), (60, 60, 255), (255, 255, 255), (0, 0, 0)


class Preview:
    def __init__(self, cfg: Config, visible: bool, locate: Callable[[str], Area | None] | None = None):
        self.cfg = cfg
        self.visible = visible
        self._locate = locate
        self._aspect: float | None = None

    def screen_area(self) -> Area | None:
        """Where the camera picture is on screen, if it is showing. A window
        wider or taller than the picture (e.g. full screen) shows it centred."""
        if not (self.visible and self._locate and self._aspect):
            return None
        window = self._locate(WINDOW_TITLE)
        return window.fit(self._aspect) if window else None

    def toggle(self) -> None:
        self.visible = not self.visible
        if not self.visible:
            cv2.destroyWindow(WINDOW_TITLE)
            cv2.waitKey(1)  # lets the window actually close

    def show(self, frame: np.ndarray, hand: Hand | None, engine: GestureEngine, fps: float) -> bool:
        """Draw and show one frame. Returns True if the user pressed a quit key."""
        height, width = frame.shape[:2]
        self._aspect = width / height
        cv2.imshow(WINDOW_TITLE, self._render(frame, hand, engine, fps))
        return (cv2.waitKey(1) & 0xFF) in QUIT_KEYS

    def close(self) -> None:
        if self.visible:
            cv2.destroyAllWindows()

    def _render(self, frame: np.ndarray, hand: Hand | None, engine: GestureEngine, fps: float) -> np.ndarray:
        image = frame.copy()
        height, width = image.shape[:2]
        colour = RED if engine.drawing else GREEN if engine.enabled else GREY

        cfg = self.cfg
        cv2.rectangle(  # the part of the image that maps to the whole screen
            image,
            (int(cfg.rect_left * width), int(cfg.rect_top * height)),
            (int(cfg.rect_right * width), int(cfg.rect_bottom * height)),
            colour,
            1,
        )
        if hand is not None:
            points = [(int(x * width), int(y * height)) for x, y in hand.points[:, :2]]
            for a, b in SKELETON:
                cv2.line(image, points[a], points[b], colour, 2)
            for point in points:
                cv2.circle(image, point, 3, WHITE, -1)

        mode = "DRAW" if engine.drawing else "ON" if engine.enabled else "OFF"
        activity = "   dragging" if engine.dragging else "   drawing" if engine.stroking else ""
        lines = [f"{mode}   {engine.pose.value}{activity}"]
        reading = engine.last_reading
        lines.append(f"pinch {reading.pinch:.2f}   fps {fps:.0f}" if hand and reading else f"fps {fps:.0f}")
        if not engine.enabled:
            lines.append("Hold a fist 1s or press Ctrl+Option+W to turn on")

        cv2.rectangle(image, (0, 0), (width, 22 * len(lines) + 10), BLACK, -1)
        for row, text in enumerate(lines):
            cv2.putText(
                image,
                text,
                (10, 24 + 22 * row),
                cv2.FONT_HERSHEY_SIMPLEX,
                0.6,
                colour if row == 0 else WHITE,
                1,
                cv2.LINE_AA,
            )
        return image
