"""Carries out commands on macOS: Quartz mouse events, Accessibility window
control and the drawing overlay. Requires Accessibility permission."""

import time
from collections.abc import Callable

import Quartz as Q
from AppKit import NSApplication, NSDate, NSDefaultRunLoopMode, NSEventMaskAny
from ApplicationServices import AXIsProcessTrustedWithOptions, kAXTrustedCheckOptionPrompt

from glide.config import Config
from glide.core.commands import Command
from glide.core.commands import CommandKind as K
from glide.macos.overlay import Overlay
from glide.macos.windows import WindowManager


def screen_size() -> tuple[float, float]:
    """Main display size in points, the unit mouse events use."""
    bounds = Q.CGDisplayBounds(Q.CGMainDisplayID())
    return float(bounds.size.width), float(bounds.size.height)


def has_accessibility(prompt: bool = True) -> bool:
    """Whether Glide may control the Mac; with prompt=True macOS asks the user."""
    return bool(AXIsProcessTrustedWithOptions({kAXTrustedCheckOptionPrompt: prompt}))


def pump_events() -> None:
    """Hand pending window and menu events to AppKit. Needed whenever no
    OpenCV preview window is open (OpenCV does this while one is)."""
    app = NSApplication.sharedApplication()
    while event := app.nextEventMatchingMask_untilDate_inMode_dequeue_(
        NSEventMaskAny, NSDate.distantPast(), NSDefaultRunLoopMode, True
    ):
        app.sendEvent_(event)


def _post_mouse(kind: int, x: float, y: float, button: int = Q.kCGMouseButtonLeft, clicks: int = 1) -> None:
    event = Q.CGEventCreateMouseEvent(None, kind, (x, y), button)
    Q.CGEventSetIntegerValueField(event, Q.kCGMouseEventClickState, clicks)
    Q.CGEventPost(Q.kCGHIDEventTap, event)


class MacController:
    def __init__(self, cfg: Config):
        self.cfg = cfg
        self._left_down = False
        self._last_click = (float("-inf"), 0.0, 0.0, 0)  # time, x, y, click count
        self._overlay: Overlay | None = None
        self._windows = WindowManager()
        self._handlers: dict[K, Callable[[Command], None]] = {
            K.MOVE: self._move,
            K.MOUSE_DOWN: self._mouse_down,
            K.MOUSE_UP: self._mouse_up,
            K.CLICK: self._click,
            K.RIGHT_CLICK: self._right_click,
            K.SCROLL: self._scroll,
            K.MAXIMIZE: lambda _: self._windows.toggle_maximize(),
            K.MINIMIZE: lambda _: self._windows.minimize(),
            K.DRAW_ON: lambda _: self.overlay.show(),
            K.DRAW_OFF: self._draw_off,
            K.PEN: lambda c: self.overlay.set_pen(c.x, c.y),
            K.PEN_HIDE: lambda _: self.overlay.hide_pen(),
            K.STROKE_START: lambda c: self.overlay.start_stroke(c.x, c.y),
            K.STROKE_POINT: lambda c: self.overlay.add_point(c.x, c.y),
            K.STROKE_END: lambda _: None,
            K.UNDO: lambda _: self.overlay.undo(),
            K.CLEAR: lambda _: self.overlay.clear(),
            K.ENABLED: lambda _: None,
            K.DISABLED: lambda _: self.release_all(),
        }

    @property
    def overlay(self) -> Overlay:
        if self._overlay is None:
            self._overlay = Overlay(self.cfg.ink_color, self.cfg.ink_width)
        return self._overlay

    # ------------------------------------------------------------- Controller
    def execute(self, command: Command) -> None:
        self._handlers[command.kind](command)

    def release_all(self) -> None:
        if self._left_down:
            location = Q.CGEventGetLocation(Q.CGEventCreate(None))
            self._mouse_up(Command(K.MOUSE_UP, location.x, location.y))

    def pump_events(self) -> None:
        pump_events()

    def apply_settings(self) -> None:
        if self._overlay is not None:
            self._overlay.set_ink(self.cfg.ink_color, self.cfg.ink_width)

    # --------------------------------------------------------------- handlers
    def _move(self, command: Command) -> None:
        kind = Q.kCGEventLeftMouseDragged if self._left_down else Q.kCGEventMouseMoved
        _post_mouse(kind, command.x, command.y)

    def _mouse_down(self, command: Command) -> None:
        _post_mouse(Q.kCGEventLeftMouseDown, command.x, command.y)
        self._left_down = True

    def _mouse_up(self, command: Command) -> None:
        _post_mouse(Q.kCGEventLeftMouseUp, command.x, command.y)
        self._left_down = False

    def _click(self, command: Command) -> None:
        # macOS only sees a double-click if the second click carries a click
        # count of 2, so quick clicks in the same spot are counted here.
        now = time.monotonic()
        last_time, last_x, last_y, count = self._last_click
        x, y = command.x, command.y
        repeat = (
            now - last_time <= self.cfg.double_click_s
            and abs(x - last_x) <= self.cfg.double_click_px
            and abs(y - last_y) <= self.cfg.double_click_px
        )
        if repeat:
            count += 1
            x, y = last_x, last_y
        else:
            count = 1
        _post_mouse(Q.kCGEventLeftMouseDown, x, y, clicks=count)
        _post_mouse(Q.kCGEventLeftMouseUp, x, y, clicks=count)
        self._last_click = (now, x, y, count)

    def _right_click(self, command: Command) -> None:
        _post_mouse(Q.kCGEventRightMouseDown, command.x, command.y, Q.kCGMouseButtonRight)
        _post_mouse(Q.kCGEventRightMouseUp, command.x, command.y, Q.kCGMouseButtonRight)

    def _scroll(self, command: Command) -> None:
        event = Q.CGEventCreateScrollWheelEvent(None, Q.kCGScrollEventUnitLine, 1, command.amount)
        Q.CGEventPost(Q.kCGHIDEventTap, event)

    def _draw_off(self, _: Command) -> None:
        if self._overlay is not None:
            self._overlay.clear()
            self._overlay.hide_pen()
            self._overlay.hide()
