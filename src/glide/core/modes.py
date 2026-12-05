"""What each pose does, in mouse mode and in drawing mode."""

import math
from dataclasses import dataclass
from enum import Enum
from typing import Protocol

from glide.config import Config
from glide.core.commands import Command
from glide.core.commands import CommandKind as K
from glide.core.poses import Pose

Point = tuple[float, float]


class Swipe(Enum):
    UP = "up"
    DOWN = "down"


@dataclass(frozen=True, slots=True)
class Tick:
    """Everything a mode needs to know about one camera frame."""

    t: float
    pose: Pose
    previous: Pose
    cursor: Point
    pen: Point
    # Where the cursor was a moment ago: pinching nudges the hand, so clicks
    # land here rather than at the current cursor.
    click_point: Point
    palm_y: float
    swipe: Swipe | None


class Mode(Protocol):
    def update(self, tick: Tick) -> list[Command]: ...

    def release(self) -> list[Command]:
        """Let go of anything held and forget in-progress gestures."""
        ...


class MouseMode:
    def __init__(self, cfg: Config):
        self.cfg = cfg
        self.dragging = False
        self._pinch_point: Point | None = None
        self._pinch_start = 0.0
        self._scroll_from: float | None = None
        self._scroll_carry = 0.0
        self._cursor: Point | None = None

    def update(self, tick: Tick) -> list[Command]:
        self._cursor = tick.cursor
        commands = self._pinch(tick)
        if tick.pose is Pose.RIGHT_PINCH and tick.previous is not Pose.RIGHT_PINCH:
            commands.append(Command(K.RIGHT_CLICK, *tick.click_point))
        elif tick.pose is Pose.POINT:
            commands.append(Command(K.MOVE, *tick.cursor))
        commands += self._scroll(tick)
        if tick.swipe is Swipe.UP:
            commands.append(Command(K.MAXIMIZE))
        elif tick.swipe is Swipe.DOWN:
            commands.append(Command(K.MINIMIZE))
        return commands

    def release(self) -> list[Command]:
        commands = []
        if self.dragging and self._cursor is not None:
            commands.append(Command(K.MOUSE_UP, *self._cursor))
        self.dragging = False
        self._pinch_point = None
        self._scroll_from = None
        return commands

    def _pinch(self, tick: Tick) -> list[Command]:
        """Quick pinch = click; held or moved pinch = drag."""
        if tick.pose is not Pose.PINCH:
            if tick.previous is not Pose.PINCH:
                return []
            if self.dragging:
                commands = [Command(K.MOUSE_UP, *tick.cursor)]
            elif self._pinch_point is not None:
                commands = [Command(K.CLICK, *self._pinch_point)]
            else:
                commands = []
            self.dragging = False
            self._pinch_point = None
            return commands

        if tick.previous is not Pose.PINCH:
            self._pinch_point = tick.click_point
            self._pinch_start = tick.t
            return []

        commands = []
        if not self.dragging and self._pinch_point is not None:
            moved = math.dist(tick.cursor, self._pinch_point)
            if tick.t - self._pinch_start >= self.cfg.drag_delay_s or moved >= self.cfg.drag_move_px:
                commands.append(Command(K.MOUSE_DOWN, *self._pinch_point))
                self.dragging = True
        if self.dragging:
            commands.append(Command(K.MOVE, *tick.cursor))
        return commands

    def _scroll(self, tick: Tick) -> list[Command]:
        if tick.pose is not Pose.V:
            self._scroll_from = None
            return []
        if self._scroll_from is None:
            self._scroll_from, self._scroll_carry = tick.palm_y, 0.0
            return []
        # Moving the hand up (smaller y) scrolls up (positive lines).
        self._scroll_carry += (self._scroll_from - tick.palm_y) * self.cfg.scroll_gain
        self._scroll_from = tick.palm_y
        lines = int(self._scroll_carry)
        if not lines:
            return []
        self._scroll_carry -= lines
        return [Command(K.SCROLL, amount=lines)]


class DrawingMode:
    def __init__(self) -> None:
        self.stroking = False
        self._pen_shown = False

    def update(self, tick: Tick) -> list[Command]:
        commands = []
        if self.stroking and tick.pose is not Pose.PINCH:
            commands.append(Command(K.STROKE_END))
            self.stroking = False

        if tick.pose in (Pose.POINT, Pose.PINCH):
            commands.append(Command(K.PEN, *tick.pen))
            self._pen_shown = True
        elif self._pen_shown:
            commands.append(Command(K.PEN_HIDE))
            self._pen_shown = False

        if tick.pose is Pose.PINCH:
            kind = K.STROKE_POINT if self.stroking else K.STROKE_START
            commands.append(Command(kind, *tick.pen))
            self.stroking = True
        elif tick.pose is Pose.RIGHT_PINCH and tick.previous is not Pose.RIGHT_PINCH:
            commands.append(Command(K.UNDO))

        if tick.swipe is not None:
            commands.append(Command(K.CLEAR))
        return commands

    def release(self) -> list[Command]:
        commands = []
        if self.stroking:
            commands.append(Command(K.STROKE_END))
        if self._pen_shown:
            commands.append(Command(K.PEN_HIDE))
        self.stroking = False
        self._pen_shown = False
        return commands
