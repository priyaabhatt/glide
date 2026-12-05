"""Moves the mouse, clicks, scrolls and presses keys on macOS (Quartz events).

macOS only lets an app do this once it has Accessibility permission.
"""

from __future__ import annotations

import time

import Quartz as Q

from wave_it.config import Config
from wave_it.gestures import Command
from wave_it import mac_windows

def screen_size() -> tuple[float, float]:
    """Main display size in points (the units mouse events use)."""
    b = Q.CGDisplayBounds(Q.CGMainDisplayID())
    return float(b.size.width), float(b.size.height)


def _post(event) -> None:
    Q.CGEventPost(Q.kCGHIDEventTap, event)


def _mouse(kind, x: float, y: float, button=Q.kCGMouseButtonLeft, clicks: int = 1) -> None:
    ev = Q.CGEventCreateMouseEvent(None, kind, (x, y), button)
    if clicks > 1:
        Q.CGEventSetIntegerValueField(ev, Q.kCGMouseEventClickState, clicks)
    _post(ev)


class MacActions:
    def __init__(self, cfg: Config):
        self.cfg = cfg
        self.left_down = False
        self._last_click = (-1e9, 0.0, 0.0, 0)  # time, x, y, click count
        self._overlay = None

    @property
    def overlay(self):
        if self._overlay is None:
            from wave_it.mac_overlay import Overlay

            self._overlay = Overlay(self.cfg.ink_color, self.cfg.ink_width)
        return self._overlay

    def pump_events(self) -> None:
        if self._overlay is not None:
            self._overlay.pump_events()

    def execute(self, cmd: Command) -> None:
        k = cmd.kind
        if k == "move":
            kind = Q.kCGEventLeftMouseDragged if self.left_down else Q.kCGEventMouseMoved
            _mouse(kind, cmd.x, cmd.y)
        elif k == "mouse_down":
            _mouse(Q.kCGEventLeftMouseDown, cmd.x, cmd.y)
            self.left_down = True
        elif k == "mouse_up":
            _mouse(Q.kCGEventLeftMouseUp, cmd.x, cmd.y)
            self.left_down = False
        elif k == "click":
            self._click(cmd.x, cmd.y)
        elif k == "right_click":
            _mouse(Q.kCGEventRightMouseDown, cmd.x, cmd.y, Q.kCGMouseButtonRight)
            _mouse(Q.kCGEventRightMouseUp, cmd.x, cmd.y, Q.kCGMouseButtonRight)
        elif k == "scroll":
            ev = Q.CGEventCreateScrollWheelEvent(None, Q.kCGScrollEventUnitLine, 1, cmd.amount)
            _post(ev)
        elif k == "maximize":
            mac_windows.toggle_maximize()
        elif k == "minimize":
            mac_windows.minimize()
        # Drawing. Leaving drawing mode wipes the ink.
        elif k == "draw_on":
            self.overlay.show()
        elif k == "draw_off":
            if self._overlay is not None:
                self._overlay.clear()
                self._overlay.hide_pen()
                self._overlay.hide()
        elif k == "pen":
            self.overlay.set_pen(cmd.x, cmd.y)
        elif k == "pen_hide":
            self.overlay.hide_pen()
        elif k == "stroke_start":
            self.overlay.start_stroke(cmd.x, cmd.y)
        elif k == "stroke_point":
            self.overlay.add_point(cmd.x, cmd.y)
        elif k == "undo":
            self.overlay.undo()
        elif k == "clear":
            self.overlay.clear()

    def _click(self, x: float, y: float) -> None:
        # macOS only treats two clicks as a double-click if the second one
        # says so, so count quick clicks in the same spot ourselves.
        now = time.monotonic()
        lt, lx, ly, count = self._last_click
        if now - lt <= self.cfg.double_click_s and abs(x - lx) <= self.cfg.double_click_px \
                and abs(y - ly) <= self.cfg.double_click_px:
            count += 1
            x, y = lx, ly  # land exactly on the first click
        else:
            count = 1
        _mouse(Q.kCGEventLeftMouseDown, x, y, clicks=count)
        _mouse(Q.kCGEventLeftMouseUp, x, y, clicks=count)
        self._last_click = (now, x, y, count)

    def release_all(self) -> None:
        if self.left_down:
            loc = Q.CGEventGetLocation(Q.CGEventCreate(None))
            _mouse(Q.kCGEventLeftMouseUp, loc.x, loc.y)
            self.left_down = False


def has_accessibility(prompt: bool = True) -> bool:
    """True if Wave-it may control the Mac. With prompt=True macOS shows its
    'allow' dialog the first time."""
    from ApplicationServices import AXIsProcessTrustedWithOptions, kAXTrustedCheckOptionPrompt

    return bool(AXIsProcessTrustedWithOptions({kAXTrustedCheckOptionPrompt: prompt}))
