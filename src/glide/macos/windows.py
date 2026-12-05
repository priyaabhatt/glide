"""Maximize and minimize windows through the macOS Accessibility API.

"Maximize" fills the window's screen but leaves the menu bar and Dock visible,
and doing it again restores the window. macOS full-screen mode is avoided
because it moves the app to its own Space in the middle of a call.
"""

import logging
import os
from typing import Any, NamedTuple

from AppKit import NSApplication, NSScreen, NSWorkspace
from ApplicationServices import (
    AXUIElementCopyAttributeValue,
    AXUIElementCopyElementAtPosition,
    AXUIElementCreateApplication,
    AXUIElementCreateSystemWide,
    AXUIElementGetPid,
    AXUIElementSetAttributeValue,
    AXValueCreate,
    AXValueGetValue,
    kAXErrorSuccess,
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

from glide.core.engine import Area

log = logging.getLogger(__name__)

AXElement = Any  # an opaque AXUIElementRef from PyObjC
FILLED_TOLERANCE = 12  # points


class Frame(NamedTuple):
    """Window position and size in Accessibility coordinates (top-left origin)."""

    x: float
    y: float
    width: float
    height: float

    def matches(self, other: "Frame") -> bool:
        return all(abs(a - b) < FILLED_TOLERANCE for a, b in zip(self, other, strict=True))


def _attribute(element: AXElement, name: str) -> Any:
    error, value = AXUIElementCopyAttributeValue(element, name, None)
    return value if error == kAXErrorSuccess else None


def _target_window() -> tuple[int, AXElement] | None:
    """The window under the pointer, else the focused one; never Glide's own."""
    location = CGEventGetLocation(CGEventCreate(None))
    error, element = AXUIElementCopyElementAtPosition(AXUIElementCreateSystemWide(), location.x, location.y, None)
    if error == kAXErrorSuccess and element is not None:
        _, pid = AXUIElementGetPid(element, None)
        window = _attribute(element, kAXWindowAttribute)
        if window is not None and pid != os.getpid():
            return pid, window

    app = NSWorkspace.sharedWorkspace().frontmostApplication()
    if app is None or app.processIdentifier() == os.getpid():
        return None
    pid = app.processIdentifier()
    window = _attribute(AXUIElementCreateApplication(pid), kAXFocusedWindowAttribute)
    return (pid, window) if window is not None else None


def _frame_of(window: AXElement) -> Frame | None:
    position, size = _attribute(window, kAXPositionAttribute), _attribute(window, kAXSizeAttribute)
    if position is None or size is None:
        return None
    ok_position, point = AXValueGetValue(position, kAXValueCGPointType, None)
    ok_size, extent = AXValueGetValue(size, kAXValueCGSizeType, None)
    if not (ok_position and ok_size):
        return None
    return Frame(point.x, point.y, extent.width, extent.height)


def _move(window: AXElement, frame: Frame) -> bool:
    position = AXValueCreate(kAXValueCGPointType, CGPoint(frame.x, frame.y))
    size = AXValueCreate(kAXValueCGSizeType, CGSize(frame.width, frame.height))
    # Position, size, then position again: some apps clamp one against the other.
    moved = AXUIElementSetAttributeValue(window, kAXPositionAttribute, position)
    resized = AXUIElementSetAttributeValue(window, kAXSizeAttribute, size)
    AXUIElementSetAttributeValue(window, kAXPositionAttribute, position)
    return moved == kAXErrorSuccess and resized == kAXErrorSuccess


def _usable_area(frame: Frame) -> Frame:
    """The screen holding the window's centre, minus the menu bar and Dock."""
    screens = NSScreen.screens()
    main_height = screens[0].frame().size.height
    # Cocoa screen frames have a bottom-left origin; flip the window centre to match.
    cx = frame.x + frame.width / 2
    cy = main_height - (frame.y + frame.height / 2)
    screen = next(
        (
            s
            for s in screens
            if s.frame().origin.x <= cx < s.frame().origin.x + s.frame().size.width
            and s.frame().origin.y <= cy < s.frame().origin.y + s.frame().size.height
        ),
        screens[0],
    )
    visible = screen.visibleFrame()
    return Frame(
        visible.origin.x,
        main_height - (visible.origin.y + visible.size.height),
        visible.size.width,
        visible.size.height,
    )


class WindowManager:
    def __init__(self) -> None:
        # Frames before maximizing, so maximizing again restores them.
        self._restore: dict[tuple[int, str], Frame] = {}

    def toggle_maximize(self) -> None:
        target = _target_window()
        frame = _frame_of(target[1]) if target else None
        if target is None or frame is None:
            log.warning("No window under the cursor to maximize.")
            return
        pid, window = target
        key = (pid, str(_attribute(window, kAXTitleAttribute) or ""))
        area = _usable_area(frame)
        if frame.matches(area) and key in self._restore:
            new_frame = self._restore.pop(key)
        else:
            self._restore[key] = frame
            new_frame = area
        if not _move(window, new_frame):
            log.warning("That window can't be resized.")

    def minimize(self) -> None:
        target = _target_window()
        if target is None:
            log.warning("No window under the cursor to minimize.")
            return
        if AXUIElementSetAttributeValue(target[1], kAXMinimizedAttribute, True) != kAXErrorSuccess:
            log.warning("That window can't be minimized.")


def own_window_area(title: str) -> Area | None:
    """Where this app's window with this title shows its content, in the same
    top-left coordinates as the mouse and the drawing overlay."""
    for window in NSApplication.sharedApplication().windows():
        if window.title() == title and window.isVisible():
            content = window.convertRectToScreen_(window.contentView().frame())
            main_height = NSScreen.screens()[0].frame().size.height
            top = main_height - content.origin.y - content.size.height
            return Area(content.origin.x, top, content.size.width, content.size.height)
    return None
