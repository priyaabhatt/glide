"""A small camera window showing what Wave-it sees. Useful for tuning."""

from __future__ import annotations

import cv2
import numpy as np

from wave_it.config import Config
from wave_it.gestures import GestureEngine, Hand

WINDOW = "Wave-it"
CONNECTIONS = [
    (0, 1), (1, 2), (2, 3), (3, 4),
    (0, 5), (5, 6), (6, 7), (7, 8),
    (5, 9), (9, 10), (10, 11), (11, 12),
    (9, 13), (13, 14), (14, 15), (15, 16),
    (13, 17), (17, 18), (18, 19), (19, 20), (0, 17),
]
GREEN = (80, 200, 120)
GREY = (150, 150, 150)
WHITE = (255, 255, 255)


def draw(frame: np.ndarray, hand: Hand | None, engine: GestureEngine, cfg: Config, fps: float) -> np.ndarray:
    img = frame.copy()
    h, w = img.shape[:2]
    on = engine.enabled
    colour = (60, 60, 255) if engine.drawing else (GREEN if on else GREY)

    # The part of the image that maps to the whole screen.
    cv2.rectangle(
        img,
        (int(cfg.rect_left * w), int(cfg.rect_top * h)),
        (int(cfg.rect_right * w), int(cfg.rect_bottom * h)),
        colour, 1,
    )

    if hand is not None:
        pts = [(int(x * w), int(y * h)) for x, y in hand.points[:, :2]]
        for a, b in CONNECTIONS:
            cv2.line(img, pts[a], pts[b], colour, 2)
        for p in pts:
            cv2.circle(img, p, 3, WHITE, -1)

    info = engine.last_info
    mode = "DRAW" if engine.drawing else ("ON" if on else "OFF")
    lines = [
        f"{mode}   {engine.pose.value}"
        + ("   dragging" if engine.dragging else "")
        + ("   drawing" if engine.stroking else ""),
        f"pinch {info.pinch_ratio:.2f}   fps {fps:.0f}" if info and hand is not None else f"fps {fps:.0f}",
    ]
    if not on:
        lines.append("Hold a fist 1s or press Ctrl+Option+W to turn on")
    cv2.rectangle(img, (0, 0), (w, 22 * len(lines) + 10), (0, 0, 0), -1)
    for i, text in enumerate(lines):
        cv2.putText(img, text, (10, 24 + 22 * i), cv2.FONT_HERSHEY_SIMPLEX, 0.6, colour if i == 0 else WHITE, 1, cv2.LINE_AA)
    return img


def show(img: np.ndarray) -> int:
    """Show a frame. Returns the key pressed, or -1."""
    cv2.imshow(WINDOW, img)
    return cv2.waitKey(1) & 0xFF


def close() -> None:
    cv2.destroyAllWindows()
