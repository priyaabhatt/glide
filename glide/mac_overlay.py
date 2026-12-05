"""The see-through drawing layer on macOS.

A borderless, transparent window covers the main screen, floats above every
other window (including full-screen apps), and lets all mouse clicks pass
straight through to the apps underneath. Ink drawn on it shows up in screen
shares.

All of this must run on the main thread.
"""

from __future__ import annotations

import objc
from AppKit import (
    NSApplication,
    NSBackingStoreBuffered,
    NSBezierPath,
    NSColor,
    NSCompositingOperationCopy,
    NSDate,
    NSDefaultRunLoopMode,
    NSEventMaskAny,
    NSLineCapStyleRound,
    NSLineJoinStyleRound,
    NSRectFillUsingOperation,
    NSScreen,
    NSScreenSaverWindowLevel,
    NSView,
    NSWindow,
    NSWindowCollectionBehaviorCanJoinAllSpaces,
    NSWindowCollectionBehaviorFullScreenAuxiliary,
    NSWindowCollectionBehaviorStationary,
    NSWindowStyleMaskBorderless,
)

PEN_RADIUS = 7.0


class InkView(NSView):
    def initWithFrame_(self, frame):
        self = objc.super(InkView, self).initWithFrame_(frame)
        if self is None:
            return None
        self.strokes = []  # list of lists of (x, y), top-left origin
        self.pen = None
        self.color = NSColor.systemRedColor()
        self.width = 5.0
        return self

    def isFlipped(self):
        # Top-left origin, the same as mouse coordinates.
        return True

    def drawRect_(self, rect):
        NSColor.clearColor().set()
        NSRectFillUsingOperation(rect, NSCompositingOperationCopy)

        self.color.set()
        for stroke in self.strokes:
            if len(stroke) == 1:
                x, y = stroke[0]
                r = self.width / 2
                NSBezierPath.bezierPathWithOvalInRect_(((x - r, y - r), (2 * r, 2 * r))).fill()
                continue
            path = NSBezierPath.bezierPath()
            path.setLineWidth_(self.width)
            path.setLineCapStyle_(NSLineCapStyleRound)
            path.setLineJoinStyle_(NSLineJoinStyleRound)
            path.moveToPoint_(stroke[0])
            for point in stroke[1:]:
                path.lineToPoint_(point)
            path.stroke()

        if self.pen is not None:
            x, y = self.pen
            ring = NSBezierPath.bezierPathWithOvalInRect_(
                ((x - PEN_RADIUS, y - PEN_RADIUS), (2 * PEN_RADIUS, 2 * PEN_RADIUS))
            )
            ring.setLineWidth_(2.0)
            self.color.colorWithAlphaComponent_(0.35).set()
            ring.fill()
            self.color.set()
            ring.stroke()


class Overlay:
    def __init__(self, color: tuple[float, float, float] = (1.0, 0.23, 0.19), width: float = 5.0):
        NSApplication.sharedApplication()
        frame = NSScreen.screens()[0].frame()  # the main display, as the cursor uses

        window = NSWindow.alloc().initWithContentRect_styleMask_backing_defer_(
            frame, NSWindowStyleMaskBorderless, NSBackingStoreBuffered, False
        )
        window.setOpaque_(False)
        window.setBackgroundColor_(NSColor.clearColor())
        window.setHasShadow_(False)
        window.setIgnoresMouseEvents_(True)  # clicks go to the apps below
        window.setLevel_(NSScreenSaverWindowLevel)
        window.setCollectionBehavior_(
            NSWindowCollectionBehaviorCanJoinAllSpaces
            | NSWindowCollectionBehaviorFullScreenAuxiliary
            | NSWindowCollectionBehaviorStationary
        )
        window.setReleasedWhenClosed_(False)

        view = InkView.alloc().initWithFrame_(((0, 0), (frame.size.width, frame.size.height)))
        view.color = NSColor.colorWithSRGBRed_green_blue_alpha_(*color, 1.0)
        view.width = width
        window.setContentView_(view)

        self._window = window
        self._view = view
        self.visible = False

    # ------------------------------------------------------------ showing
    def show(self) -> None:
        self._window.orderFrontRegardless()
        self.visible = True
        self._redraw()

    def hide(self) -> None:
        self._window.orderOut_(None)
        self.visible = False

    # ------------------------------------------------------------ drawing
    def set_pen(self, x: float, y: float) -> None:
        self._view.pen = (x, y)
        self._redraw()

    def hide_pen(self) -> None:
        self._view.pen = None
        self._redraw()

    def start_stroke(self, x: float, y: float) -> None:
        self._view.strokes.append([(x, y)])
        self._redraw()

    def add_point(self, x: float, y: float) -> None:
        if not self._view.strokes:
            self.start_stroke(x, y)
            return
        stroke = self._view.strokes[-1]
        last = stroke[-1]
        if abs(x - last[0]) + abs(y - last[1]) >= 1.0:  # skip tiny jitter
            stroke.append((x, y))
            self._redraw()

    def undo(self) -> None:
        if self._view.strokes:
            self._view.strokes.pop()
            self._redraw()

    def clear(self) -> None:
        self._view.strokes.clear()
        self._redraw()

    def _redraw(self) -> None:
        self._view.setNeedsDisplay_(True)
        self._view.displayIfNeeded()

    # ------------------------------------------------------- event loop
    @staticmethod
    def pump_events() -> None:
        """Let macOS process window events. Needed when there's no preview
        window (OpenCV's preview does this for us otherwise)."""
        app = NSApplication.sharedApplication()
        while True:
            event = app.nextEventMatchingMask_untilDate_inMode_dequeue_(
                NSEventMaskAny, NSDate.distantPast(), NSDefaultRunLoopMode, True
            )
            if event is None:
                break
            app.sendEvent_(event)
