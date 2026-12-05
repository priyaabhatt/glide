"""Turns hand landmarks into mouse and window commands.

This module is pure logic: no camera, no OS calls. That keeps it testable.

Gestures
--------
- Point (index finger up, other fingers folded): move the cursor
- Pinch thumb + index: quick = click, hold or move = drag
- Pinch thumb + middle: right-click
- V sign moved up/down: scroll
- Open palm swiped up: maximize the front window; swiped down: minimize it
- Fist held for 1 s: turn Wave-it on/off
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


@dataclass
class Command:
    kind: str  # move, mouse_down, mouse_up, click, right_click, scroll,
    #            maximize, minimize, enabled, disabled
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
    # otherwise look like a pinch.
    tips_near_palm = all(
        _dist(wrist, p[tip]) / scale < cfg.fist_tip_ratio for _, tip in FINGERS.values()
    )
    if tips_near_palm:
        return info(Pose.FIST)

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


class GestureEngine:
    """Feed it one hand per camera frame; it returns commands to run."""

    def __init__(self, cfg: Config, screen_w: float, screen_h: float):
        self.cfg = cfg
        self.screen_w = screen_w
        self.screen_h = screen_h
        self.enabled = cfg.start_enabled
        self.filter = OneEuroFilter2D(cfg.smooth_min_cutoff, cfg.smooth_beta)
        self.last_info: PoseInfo | None = None
        self.cursor: tuple[float, float] | None = None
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
        self._fist_start: float | None = None
        self._fist_fired = False
        self._scroll_last_y: float | None = None
        self._scroll_accum = 0.0
        self._palm: deque[tuple[float, float]] = deque()  # t, y (in hand sizes)
        self._last_seen: float | None = None
        self._last_swipe = -math.inf
        self.filter.reset()

    def _release(self) -> list[Command]:
        """Let go of anything held, e.g. when the hand disappears."""
        cmds = []
        if self.dragging and self.cursor:
            cmds.append(Command("mouse_up", *self.cursor))
        self.dragging = False
        self._pinch_pos = None
        return cmds

    def set_enabled(self, enabled: bool) -> list[Command]:
        if enabled == self.enabled:
            return []
        self.enabled = enabled
        cmds = [] if enabled else self._release()
        cmds.append(Command("enabled" if enabled else "disabled"))
        return cmds

    # -------------------------------------------------------------- mapping
    def _to_screen(self, x: float, y: float) -> tuple[float, float]:
        c = self.cfg
        u = (x - c.rect_left) / (c.rect_right - c.rect_left)
        v = (y - c.rect_top) / (c.rect_bottom - c.rect_top)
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

        # Cursor position from the palm centre (moves less than a fingertip
        # when you pinch).
        pts = hand.points
        ax = float(np.mean([pts[i][0] for i in PALM_POINTS]))
        ay = float(np.mean([pts[i][1] for i in PALM_POINTS]))
        sx, sy = self._to_screen(ax, ay)
        self.cursor = self.filter(sx, sy, t)
        self._history.append((t, *self.cursor))
        while self._history and t - self._history[0][0] > 1.0:
            self._history.popleft()

        cmds: list[Command] = []

        # Fist held: toggle on/off. Works even while off.
        if pose is Pose.FIST:
            if self._fist_start is None:
                self._fist_start = t
            if not self._fist_fired and t - self._fist_start >= cfg.fist_toggle_s:
                self._fist_fired = True
                cmds += self.set_enabled(not self.enabled)
        else:
            self._fist_start = None
            self._fist_fired = False

        if not self.enabled:
            return cmds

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

        # Open-palm swipe up/down.
        if pose is Pose.PALM:
            if prev is not Pose.PALM:
                self._palm.clear()
            p = hand.points[:, :2] * np.array([hand.aspect, 1.0])
            scale = _dist(p[WRIST], p[MIDDLE_MCP])
            self._palm.append((t, ay / max(scale, 1e-6)))
            while self._palm and t - self._palm[0][0] > cfg.swipe_window_s:
                self._palm.popleft()
            settled = t - self._pose_since >= cfg.swipe_settle_s
            cooled = t - self._last_swipe >= cfg.swipe_cooldown_s
            if settled and cooled and len(self._palm) >= 2:
                dy = self._palm[-1][1] - self._palm[0][1]
                if dy <= -cfg.swipe_distance:
                    cmds.append(Command("maximize"))
                elif dy >= cfg.swipe_distance:
                    cmds.append(Command("minimize"))
                if abs(dy) >= cfg.swipe_distance:
                    self._last_swipe = t
                    self._palm.clear()
        else:
            self._palm.clear()

        return cmds
