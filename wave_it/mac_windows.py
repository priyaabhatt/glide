"""Maximizes and minimizes the front window through the macOS Accessibility API.

"Maximize" here means: fill the screen the window is on, leaving the menu bar
and Dock visible (like double-clicking a title bar with "Zoom" set). Doing it
again puts the window back where it was. This avoids macOS full-screen mode,
which moves the app to its own Space in the middle of a call.

Both act on the window under the mouse pointer, and return False if they
couldn't do the job.
"""

from __future__ import annotations

import os

from AppKit import NSScreen, NSWorkspace
from ApplicationServices import (
    AXUIElementCopyAttributeValue,
    AXUIElementCopyElementAtPosition,
    AXUIElementCreateApplication,
    AXUIElementCreateSystemWide,
    AXUIElementGetPid,
    AXUIElementSetAttributeValue,
    AXValueCreate,
    AXValueGetValue,
    kAXFocusedWindowAttribute,
    kAXMinimizedAttribute,
    kAXPositionAttribute,
    kAXSizeAttribute,
    kAXTitleAttribute,
    kAXValueCGPointType,
    kAXValueCGSizeType,
    kAXWindowAttribute,
)
from Quartz import CGEventCreate, CGEventGetLocation, CGPoint, CGSize

# Window frames before we maximized them, so a second swipe restores them.
_saved: dict[tuple[int, str], tuple[float, float, float, float]] = {}


def _get(element, attribute):
    err, value = AXUIElementCopyAttributeValue(element, attribute, None)
    return value if err == 0 else None


def _target_window():
    """The window under the mouse pointer, or else the focused window.

    Never Wave-it's own preview window."""
    loc = CGEventGetLocation(CGEventCreate(None))
    err, element = AXUIElementCopyElementAtPosition(AXUIElementCreateSystemWide(), loc.x, loc.y, None)
    if err == 0 and element is not None:
        _, pid = AXUIElementGetPid(element, None)
        window = _get(element, kAXWindowAttribute)
        if window is not None and pid != os.getpid():
            return pid, window

    app = NSWorkspace.sharedWorkspace().frontmostApplication()
    if app is None or app.processIdentifier() == os.getpid():
        return None, None
    pid = app.processIdentifier()
    return pid, _get(AXUIElementCreateApplication(pid), kAXFocusedWindowAttribute)


def _frame(window) -> tuple[float, float, float, float] | None:
    pos, size = _get(window, kAXPositionAttribute), _get(window, kAXSizeAttribute)
    if pos is None or size is None:
        return None
    ok1, p = AXValueGetValue(pos, kAXValueCGPointType, None)
    ok2, s = AXValueGetValue(size, kAXValueCGSizeType, None)
    if not (ok1 and ok2):
        return None
    return p.x, p.y, s.width, s.height


def _set_frame(window, x: float, y: float, w: float, h: float) -> bool:
    pos = AXValueCreate(kAXValueCGPointType, CGPoint(x, y))
    size = AXValueCreate(kAXValueCGSizeType, CGSize(w, h))
    # Position, size, then position again: some apps adjust one after the other.
    e1 = AXUIElementSetAttributeValue(window, kAXPositionAttribute, pos)
    e2 = AXUIElementSetAttributeValue(window, kAXSizeAttribute, size)
    AXUIElementSetAttributeValue(window, kAXPositionAttribute, pos)
    return e1 == 0 and e2 == 0


def _visible_area_for(frame) -> tuple[float, float, float, float]:
    """Usable area (minus menu bar and Dock) of the screen holding the window,
    in Accessibility coordinates (origin at the top-left of the main screen)."""
    screens = NSScreen.screens()
    main_h = screens[0].frame().size.height
    x, y, w, h = frame
    cx, cy = x + w / 2, main_h - (y + h / 2)  # window centre, flipped to Cocoa
    chosen = screens[0]
    for s in screens:
        f = s.frame()
        if f.origin.x <= cx < f.origin.x + f.size.width and f.origin.y <= cy < f.origin.y + f.size.height:
            chosen = s
            break
    v = chosen.visibleFrame()
    return v.origin.x, main_h - (v.origin.y + v.size.height), v.size.width, v.size.height


def toggle_maximize() -> bool:
    """Fill the screen with the window under the pointer, or restore it."""
    try:
        pid, window = _target_window()
        if window is None:
            return False
        frame = _frame(window)
        if frame is None:
            return False
        key = (pid, str(_get(window, kAXTitleAttribute) or ""))
        area = _visible_area_for(frame)
        filled = all(abs(a - b) < 12 for a, b in zip(frame, area))
        if filled and key in _saved:
            return _set_frame(window, *_saved.pop(key))
        _saved[key] = frame
        return _set_frame(window, *area)
    except Exception as exc:  # never let a window quirk stop the app
        print(f"[wave-it] couldn't maximize: {exc}")
        return False


def minimize() -> bool:
    """Minimize the window under the pointer to the Dock."""
    try:
        _, window = _target_window()
        if window is None:
            return False
        return AXUIElementSetAttributeValue(window, kAXMinimizedAttribute, True) == 0
    except Exception as exc:
        print(f"[wave-it] couldn't minimize: {exc}")
        return False
