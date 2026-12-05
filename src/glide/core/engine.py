"""Turns a stream of hands into commands.

Always:        fist held 1 s = on/off; thumbs-up held 1 s = mouse/drawing mode.
Mouse mode:    point = move, pinch = click/drag, thumb+middle pinch = right-click,
               V sign = scroll, open palm swipe up/down = maximize/minimize.
Drawing mode:  point = move pen, pinch = draw, thumb+middle pinch = undo,
               open palm swipe = clear.
"""

from collections import deque
from typing import NamedTuple

from glide.config import Config
from glide.core.commands import Command
from glide.core.commands import CommandKind as K
from glide.core.filters import OneEuroFilter2D
from glide.core.hand import INDEX_TIP, THUMB_TIP, Hand
from glide.core.modes import DrawingMode, Mode, MouseMode, Point, Swipe, Tick
from glide.core.poses import Pose, PoseReading, classify


class PoseDebouncer:
    """A new pose only counts once it has been seen `frames` times in a row."""

    def __init__(self, frames: int):
        self.frames = frames
        self.reset()

    def reset(self) -> None:
        self.pose = Pose.NONE
        self.since = 0.0
        self._candidate = Pose.NONE
        self._count = 0

    def update(self, pose: Pose, t: float) -> Pose:
        if pose is self._candidate:
            self._count += 1
        else:
            self._candidate, self._count = pose, 1
        if self._candidate is not self.pose and self._count >= self.frames:
            self.pose, self.since = self._candidate, t
        return self.pose


class HoldTrigger:
    """Fires once when a condition has held for `seconds`; re-arms when it stops."""

    def __init__(self, seconds: float):
        self.seconds = seconds
        self.reset()

    def reset(self) -> None:
        self._start: float | None = None
        self._fired = False

    def update(self, active: bool, t: float) -> bool:
        if not active:
            self.reset()
            return False
        if self._start is None:
            self._start = t
        if self._fired or t - self._start < self.seconds:
            return False
        self._fired = True
        return True


class SwipeDetector:
    """An open palm, held still briefly, then moved quickly up or down."""

    def __init__(self, cfg: Config):
        self.cfg = cfg
        self._track: deque[tuple[float, float]] = deque()  # t, palm y in hand sizes
        self._last = float("-inf")

    def reset(self) -> None:
        self._track.clear()
        self._last = float("-inf")

    def update(self, pose: Pose, pose_since: float, palm_y: float, t: float) -> Swipe | None:
        cfg = self.cfg
        if pose is not Pose.PALM:
            self._track.clear()
            return None
        self._track.append((t, palm_y))
        while t - self._track[0][0] > cfg.swipe_window_s:
            self._track.popleft()
        if t - pose_since < cfg.swipe_settle_s or t - self._last < cfg.swipe_cooldown_s:
            return None
        dy = self._track[-1][1] - self._track[0][1]
        if abs(dy) < cfg.swipe_distance:
            return None
        self._last = t
        self._track.clear()
        return Swipe.UP if dy < 0 else Swipe.DOWN


class PointerTrack:
    """A smoothed screen position plus the last second of its history."""

    def __init__(self, cfg: Config):
        self.filter = OneEuroFilter2D(cfg.smooth_min_cutoff, cfg.smooth_beta)
        self._history: deque[tuple[float, Point]] = deque()
        self.position: Point | None = None

    def reset(self) -> None:
        self.filter.reset()
        self._history.clear()
        self.position = None

    def update(self, x: float, y: float, t: float) -> Point:
        self.position = self.filter(x, y, t)
        self._history.append((t, self.position))
        while t - self._history[0][0] > 1.0:
            self._history.popleft()
        return self.position

    def at(self, t: float) -> Point:
        """Position at time t, or the oldest one known."""
        for when, position in reversed(self._history):
            if when <= t:
                return position
        return self._history[0][1]


class Area(NamedTuple):
    """A screen rectangle in points, top-left origin."""

    x: float
    y: float
    width: float
    height: float

    def fit(self, aspect: float) -> "Area":
        """The largest centred rectangle of this aspect ratio (width / height)
        inside this one: where a picture shown with its shape kept appears."""
        width, height = min(self.width, self.height * aspect), min(self.height, self.width / aspect)
        return Area(self.x + (self.width - width) / 2, self.y + (self.height - height) / 2, width, height)


class GestureEngine:
    """Feed it one hand (or None) per camera frame; it returns commands."""

    def __init__(self, cfg: Config, screen_w: float, screen_h: float):
        self.cfg = cfg
        self.screen_w = screen_w
        self.screen_h = screen_h
        self.enabled = cfg.start_enabled
        self.last_reading: PoseReading | None = None
        # Where the camera picture is on screen (the preview window), so ink
        # lands on the fingers in it. None = the whole screen.
        self.ink_area: Area | None = None

        self.cursor_track = PointerTrack(cfg)
        self.pen_track = PointerTrack(cfg)
        self._poses = PoseDebouncer(cfg.confirm_frames)
        self._fist = HoldTrigger(cfg.fist_toggle_s)
        self._thumbs = HoldTrigger(cfg.thumbs_toggle_s)
        self._swipes = SwipeDetector(cfg)
        self._mouse = MouseMode(cfg)
        self._drawing = DrawingMode()
        self._mode: Mode = self._mouse
        self._last_seen: float | None = None

    # ------------------------------------------------------------------ state
    @property
    def pose(self) -> Pose:
        return self._poses.pose

    @property
    def drawing(self) -> bool:
        return self._mode is self._drawing

    @property
    def dragging(self) -> bool:
        return self._mouse.dragging

    @property
    def stroking(self) -> bool:
        return self._drawing.stroking

    @property
    def cursor(self) -> Point | None:
        return self.cursor_track.position

    def set_enabled(self, enabled: bool) -> list[Command]:
        if enabled == self.enabled:
            return []
        commands = [] if enabled else self.set_drawing(False) + self._mode.release()
        self.enabled = enabled
        commands.append(Command(K.ENABLED if enabled else K.DISABLED))
        return commands

    def set_drawing(self, drawing: bool) -> list[Command]:
        if drawing == self.drawing:
            return []
        commands = self._mode.release()
        self._mode = self._drawing if drawing else self._mouse
        self.pen_track.reset()
        commands.append(Command(K.DRAW_ON if drawing else K.DRAW_OFF))
        return commands

    def apply_config(self) -> None:
        """Pick up changed smoothing settings; everything else is read live."""
        for track in (self.cursor_track, self.pen_track):
            track.filter.tune(self.cfg.smooth_min_cutoff, self.cfg.smooth_beta)

    # ----------------------------------------------------------------- update
    def update(self, hand: Hand | None, t: float) -> list[Command]:
        if hand is None:
            return self._hand_missing(t)
        self._last_seen = t

        previous = self.pose
        self.last_reading = classify(hand, self.cfg, previous)
        pose = self._poses.update(self.last_reading.pose, t)
        cursor = self.cursor_track.update(*self._to_screen(*hand.palm_center), t)
        pen = self.pen_track.update(*self._frame_to_screen(*hand.midpoint(THUMB_TIP, INDEX_TIP)), t)

        commands: list[Command] = []
        if self._fist.update(pose is Pose.FIST, t):
            commands += self.set_enabled(not self.enabled)
        if not self.enabled:
            return commands
        if self._thumbs.update(pose is Pose.THUMBS_UP, t):
            return commands + self.set_drawing(not self.drawing)

        palm_y = hand.palm_center[1]
        tick = Tick(
            t=t,
            pose=pose,
            previous=previous,
            cursor=cursor,
            pen=pen,
            click_point=self.cursor_track.at(t - self.cfg.click_lookback_s),
            palm_y=palm_y,
            swipe=self._swipes.update(pose, self._poses.since, palm_y / hand.size, t),
        )
        return commands + self._mode.update(tick)

    def _hand_missing(self, t: float) -> list[Command]:
        if self._last_seen is None or t - self._last_seen <= self.cfg.lost_hand_s:
            return []
        commands = self._mode.release()
        self._last_seen = None
        for part in (self._poses, self._fist, self._thumbs, self._swipes, self.cursor_track, self.pen_track):
            part.reset()
        return commands

    def _to_screen(self, x: float, y: float) -> Point:
        """Map the tracking rectangle of the camera image onto the screen, so
        small hand movements cover the whole screen."""
        c = self.cfg
        u = (x - c.rect_left) / (c.rect_right - c.rect_left)
        v = (y - c.rect_top) / (c.rect_bottom - c.rect_top)
        return self._frame_to_screen(u, v)

    def _frame_to_screen(self, u: float, v: float) -> Point:
        """Map the whole camera image onto the ink area, so ink lands where the
        fingers are in the (mirrored) camera picture."""
        area = self.ink_area or Area(0.0, 0.0, self.screen_w - 1, self.screen_h - 1)
        return (
            area.x + min(max(u, 0.0), 1.0) * area.width,
            area.y + min(max(v, 0.0), 1.0) * area.height,
        )
