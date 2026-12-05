"""Turns hand landmarks into mouse, window and drawing commands.

This module is pure logic: no camera, no OS calls. That keeps it testable.

Always
------
- Fist held 1 s: turn Wave-it on/off
- Thumbs-up held 1 s: switch between mouse mode and drawing mode

Mouse mode
----------
- Point (index finger up, other fingers folded): move the cursor
- Pinch thumb + index: quick = click, hold or move = drag
- Pinch thumb + middle: right-click
- V sign moved up/down: scroll
- Open palm swiped up: maximize the window under the cursor; down: minimize it

Drawing mode
------------
- Point: move the pen (the real mouse stays still)
- Pinch thumb + index: pen down, draw
- Pinch thumb + middle: undo the last stroke
- Open palm swiped up or down: clear everything
"""

from __future__ import annotations

import math
from collections import deque
from dataclasses import dataclass, field
from enum import Enum

import numpy as np

from wave_it.config import Config
from wave_it.filters import OneEuroFilter2D

# MediaPipe hand landmark indices.
WRIST = 0
THUMB_TIP = 4
INDEX_MCP, INDEX_PIP, INDEX_TIP = 5, 6, 8
MIDDLE_MCP, MIDDLE_PIP, MIDDLE_TIP = 9, 10, 12
RING_PIP, RING_TIP = 14, 16
PINKY_MCP, PINKY_PIP, PINKY_TIP = 17, 18, 20

FINGERS = {  # name: (pip, tip)
    "index": (INDEX_PIP, INDEX_TIP),
    "middle": (MIDDLE_PIP, MIDDLE_TIP),
    "ring": (RING_PIP, RING_TIP),
    "pinky": (PINKY_PIP, PINKY_TIP),
}
PALM_POINTS = (WRIST, INDEX_MCP, MIDDLE_MCP, PINKY_MCP)


class Pose(Enum):
    NONE = "none"
    POINT = "point"
    PINCH = "pinch"
    RIGHT_PINCH = "right pinch"
    V = "v sign"
    PALM = "open palm"
    FIST = "fist"
    THUMBS_UP = "thumbs up"


@dataclass
class Command:
    """One thing for the Mac side to do.

    kinds — mouse: move, mouse_down, mouse_up, click, right_click, scroll
            windows: maximize, minimize
            drawing: pen (show pen dot), pen_hide, stroke_start, stroke_point,
                     stroke_end, undo, clear
            state: enabled, disabled, draw_on, draw_off
    """

    kind: str
    x: float = 0.0
    y: float = 0.0
    amount: int = 0


@dataclass
class Hand:
    """One tracked hand.

    points: (21, 2) array of x, y in 0..1 image fractions, already mirrored
    so that moving your hand right moves x up.
    aspect: image width / height, to measure true distances.
    """

    points: np.ndarray
    aspect: float = 4 / 3


@dataclass
class PoseInfo:
    pose: Pose
    pinch_ratio: float  # thumb-to-index distance / hand size (for tuning)
    middle_pinch_ratio: float
    extended: dict[str, bool] = field(default_factory=dict)


def _dist(a: np.ndarray, b: np.ndarray) -> float:
    return float(math.hypot(a[0] - b[0], a[1] - b[1]))


def classify(hand: Hand, cfg: Config, pinching: bool = False, right_pinching: bool = False) -> PoseInfo:
    """Work out the hand pose from one frame of landmarks.

    `pinching` / `right_pinching` say whether the previous stable pose was a
    pinch, so the looser release threshold applies.
    """
    p = hand.points[:, :2] * np.array([hand.aspect, 1.0])
    scale = _dist(p[WRIST], p[MIDDLE_MCP])
    if scale < 1e-6:
        return PoseInfo(Pose.NONE, math.inf, math.inf)

    wrist = p[WRIST]
    extended = {
        name: _dist(wrist, p[tip]) > cfg.extend_ratio * _dist(wrist, p[pip])
        for name, (pip, tip) in FINGERS.items()
    }
    pinch_ratio = _dist(p[THUMB_TIP], p[INDEX_TIP]) / scale
    middle_ratio = _dist(p[THUMB_TIP], p[MIDDLE_TIP]) / scale

    def info(pose: Pose) -> PoseInfo:
        return PoseInfo(pose, pinch_ratio, middle_ratio, extended)

    # Fist first: in a fist the thumb rests near the fingertips, which would
    # otherwise look like a pinch. A fist with the thumb sticking out is a
    # thumbs-up.
    tips_near_palm = all(
        _dist(wrist, p[tip]) / scale < cfg.fist_tip_ratio for _, tip in FINGERS.values()
    )
    if tips_near_palm:
        # In a fist the thumb rests on the middle finger's knuckle.
        thumb_out = _dist(p[THUMB_TIP], p[MIDDLE_PIP]) / scale > cfg.thumb_out_ratio
        return info(Pose.THUMBS_UP if thumb_out else Pose.FIST)

    if pinch_ratio < (cfg.pinch_off if pinching else cfg.pinch_on):
        return info(Pose.PINCH)
    if middle_ratio < (cfg.pinch_off if right_pinching else cfg.pinch_on) and not extended["middle"]:
        return info(Pose.RIGHT_PINCH)

    idx, mid, ring, pinky = (extended[n] for n in ("index", "middle", "ring", "pinky"))
    if idx and mid and ring and pinky:
        return info(Pose.PALM)
    if idx and mid and not ring and not pinky:
        return info(Pose.V)
    if idx and not mid and not ring and not pinky:
        return info(Pose.POINT)
    return info(Pose.NONE)


class _Hold:
    """Fires once when a pose has been held for `seconds`; re-arms on release."""

    def __init__(self, seconds: float):
        self.seconds = seconds
        self.start: float | None = None
        self.fired = False

    def update(self, active: bool, t: float) -> bool:
        if not active:
            self.start, self.fired = None, False
            return False
        if self.start is None:
            self.start = t
        if not self.fired and t - self.start >= self.seconds:
            self.fired = True
            return True
        return False


class GestureEngine:
    """Feed it one hand per camera frame; it returns commands to run."""

    def __init__(self, cfg: Config, screen_w: float, screen_h: float):
        self.cfg = cfg
        self.screen_w = screen_w
        self.screen_h = screen_h
        self.enabled = cfg.start_enabled
        self.drawing = False
        self.filter = OneEuroFilter2D(cfg.smooth_min_cutoff, cfg.smooth_beta)
        self.pen_filter = OneEuroFilter2D(cfg.smooth_min_cutoff, cfg.smooth_beta)
        self.last_info: PoseInfo | None = None
        self.cursor: tuple[float, float] | None = None
        self.pen: tuple[float, float] | None = None
        self._fist = _Hold(cfg.fist_toggle_s)
        self._thumbs = _Hold(cfg.thumbs_toggle_s)
        self._reset_hand_state()

    # ----------------------------------------------------------------- state
    def _reset_hand_state(self) -> None:
        self.pose = Pose.NONE
        self._candidate = Pose.NONE
        self._candidate_count = 0
        self._pose_since = 0.0
        self._history: deque[tuple[float, float, float]] = deque()  # t, x, y
        self._pinch_pos: tuple[float, float] | None = None
        self._pinch_start = 0.0
        self.dragging = False
        self.stroking = False
        self._pen_shown = False
        self._fist.update(False, 0.0)
        self._thumbs.update(False, 0.0)
        self._scroll_last_y: float | None = None
        self._scroll_accum = 0.0
        self._palm: deque[tuple[float, float]] = deque()  # t, y (in hand sizes)
        self._last_seen: float | None = None
        self._last_swipe = -math.inf
        self.filter.reset()
        self.pen_filter.reset()

    def _release(self) -> list[Command]:
        """Let go of anything held, e.g. when the hand disappears."""
        cmds = []
        if self.dragging and self.cursor:
            cmds.append(Command("mouse_up", *self.cursor))
        if self.stroking:
            cmds.append(Command("stroke_end"))
        if self._pen_shown:
            cmds.append(Command("pen_hide"))
        self.dragging = False
        self.stroking = False
        self._pen_shown = False
        self._pinch_pos = None
        return cmds

    def set_enabled(self, enabled: bool) -> list[Command]:
        if enabled == self.enabled:
            return []
        cmds = [] if enabled else self.set_drawing(False) + self._release()
        self.enabled = enabled
        cmds.append(Command("enabled" if enabled else "disabled"))
        return cmds

    def set_drawing(self, drawing: bool) -> list[Command]:
        if drawing == self.drawing:
            return []
        cmds = self._release()
        self.drawing = drawing
        self.pen_filter.reset()
        cmds.append(Command("draw_on" if drawing else "draw_off"))
        return cmds

    # -------------------------------------------------------------- mapping
    def _to_screen(self, x: float, y: float, y_offset: float = 0.0) -> tuple[float, float]:
        c = self.cfg
        u = (x - c.rect_left) / (c.rect_right - c.rect_left)
        v = (y - (c.rect_top + y_offset)) / (c.rect_bottom - c.rect_top)
        u = min(max(u, 0.0), 1.0)
        v = min(max(v, 0.0), 1.0)
        return u * (self.screen_w - 1), v * (self.screen_h - 1)

    def _cursor_at(self, t: float) -> tuple[float, float]:
        """Where the cursor was at time t (or the oldest point we have)."""
        for ht, hx, hy in reversed(self._history):
            if ht <= t:
                return hx, hy
        if self._history:
            _, hx, hy = self._history[0]
            return hx, hy
        assert self.cursor is not None
        return self.cursor

    # --------------------------------------------------------------- update
    def update(self, hand: Hand | None, t: float) -> list[Command]:
        cfg = self.cfg
        if hand is None:
            if self._last_seen is not None and t - self._last_seen > cfg.lost_hand_s:
                cmds = self._release()
                self._reset_hand_state()
                return cmds
            return []
        self._last_seen = t

        info = classify(
            hand, cfg,
            pinching=self.pose is Pose.PINCH,
            right_pinching=self.pose is Pose.RIGHT_PINCH,
        )
        self.last_info = info

        # Debounce: a new pose must hold for a few frames.
        if info.pose is self._candidate:
            self._candidate_count += 1
        else:
            self._candidate, self._candidate_count = info.pose, 1
        prev = self.pose
        if self._candidate is not self.pose and self._candidate_count >= cfg.confirm_frames:
            self.pose = self._candidate
            self._pose_since = t
        pose = self.pose

        pts = hand.points
        # Cursor from the palm centre (moves less than a fingertip when you
        # pinch); pen from the index fingertip (feels like writing).
        ax = float(np.mean([pts[i][0] for i in PALM_POINTS]))
        ay = float(np.mean([pts[i][1] for i in PALM_POINTS]))
        self.cursor = self.filter(*self._to_screen(ax, ay), t)
        self._history.append((t, *self.cursor))
        while self._history and t - self._history[0][0] > 1.0:
            self._history.popleft()
        px, py = self._to_screen(float(pts[INDEX_TIP][0]), float(pts[INDEX_TIP][1]), cfg.pen_rect_offset_y)
        self.pen = self.pen_filter(px, py, t)

        cmds: list[Command] = []

        # Fist held: on/off. Works even while off.
        if self._fist.update(pose is Pose.FIST, t):
            cmds += self.set_enabled(not self.enabled)
        if not self.enabled:
            return cmds

        # Thumbs-up held: switch mouse / drawing mode.
        if self._thumbs.update(pose is Pose.THUMBS_UP, t):
            cmds += self.set_drawing(not self.drawing)
            return cmds

        swipe = self._swipe(hand, pose, prev, ay, t)
        if self.drawing:
            cmds += self._update_drawing(pose, prev, swipe)
        else:
            cmds += self._update_mouse(pose, prev, ay, swipe, t)
        return cmds

    def _swipe(self, hand: Hand, pose: Pose, prev: Pose, ay: float, t: float) -> str | None:
        """Detects an open-palm swipe: returns 'up', 'down' or None."""
        cfg = self.cfg
        if pose is not Pose.PALM:
            self._palm.clear()
            return None
        if prev is not Pose.PALM:
            self._palm.clear()
        p = hand.points[:, :2] * np.array([hand.aspect, 1.0])
        scale = max(_dist(p[WRIST], p[MIDDLE_MCP]), 1e-6)
        self._palm.append((t, ay / scale))
        while self._palm and t - self._palm[0][0] > cfg.swipe_window_s:
            self._palm.popleft()
        settled = t - self._pose_since >= cfg.swipe_settle_s
        cooled = t - self._last_swipe >= cfg.swipe_cooldown_s
        if not (settled and cooled and len(self._palm) >= 2):
            return None
        dy = self._palm[-1][1] - self._palm[0][1]
        if abs(dy) < cfg.swipe_distance:
            return None
        self._last_swipe = t
        self._palm.clear()
        return "up" if dy < 0 else "down"

    def _update_mouse(self, pose: Pose, prev: Pose, ay: float, swipe: str | None, t: float) -> list[Command]:
        cfg = self.cfg
        cmds: list[Command] = []
        assert self.cursor is not None

        # Leaving a pinch: finish the click or the drag.
        if prev is Pose.PINCH and pose is not Pose.PINCH:
            if self.dragging:
                cmds.append(Command("mouse_up", *self.cursor))
            elif self._pinch_pos is not None:
                cmds.append(Command("click", *self._pinch_pos))
            self.dragging = False
            self._pinch_pos = None

        if pose is Pose.PINCH:
            if prev is not Pose.PINCH:
                self._pinch_pos = self._cursor_at(t - cfg.click_lookback_s)
                self._pinch_start = t
            elif not self.dragging and self._pinch_pos is not None:
                moved = math.hypot(self.cursor[0] - self._pinch_pos[0], self.cursor[1] - self._pinch_pos[1])
                if t - self._pinch_start >= cfg.drag_delay_s or moved >= cfg.drag_move_px:
                    cmds.append(Command("mouse_down", *self._pinch_pos))
                    self.dragging = True
            if self.dragging:
                cmds.append(Command("move", *self.cursor))

        elif pose is Pose.RIGHT_PINCH:
            if prev is not Pose.RIGHT_PINCH:
                cmds.append(Command("right_click", *self._cursor_at(t - cfg.click_lookback_s)))

        elif pose is Pose.POINT:
            cmds.append(Command("move", *self.cursor))

        # Scrolling with the V sign.
        if pose is Pose.V:
            if prev is not Pose.V or self._scroll_last_y is None:
                self._scroll_last_y = ay
                self._scroll_accum = 0.0
            else:
                self._scroll_accum += (self._scroll_last_y - ay) * cfg.scroll_gain
                self._scroll_last_y = ay
                lines = int(self._scroll_accum)
                if lines:
                    self._scroll_accum -= lines
                    cmds.append(Command("scroll", amount=lines))
        else:
            self._scroll_last_y = None

        if swipe == "up":
            cmds.append(Command("maximize"))
        elif swipe == "down":
            cmds.append(Command("minimize"))
        return cmds

    def _update_drawing(self, pose: Pose, prev: Pose, swipe: str | None) -> list[Command]:
        cmds: list[Command] = []
        assert self.pen is not None

        if self.stroking and pose is not Pose.PINCH:
            cmds.append(Command("stroke_end"))
            self.stroking = False

        if pose in (Pose.POINT, Pose.PINCH):
            cmds.append(Command("pen", *self.pen))
            self._pen_shown = True
        elif self._pen_shown:
            cmds.append(Command("pen_hide"))
            self._pen_shown = False

        if pose is Pose.PINCH:
            if not self.stroking:
                cmds.append(Command("stroke_start", *self.pen))
                self.stroking = True
            else:
                cmds.append(Command("stroke_point", *self.pen))
        elif pose is Pose.RIGHT_PINCH and prev is not Pose.RIGHT_PINCH:
            cmds.append(Command("undo"))

        if swipe:
            cmds.append(Command("clear"))
        return cmds
