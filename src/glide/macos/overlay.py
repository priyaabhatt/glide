"""The see-through drawing layer.

A borderless, transparent window covers the main display, floats above every
window (full-screen apps included) and ignores the mouse, so clicks reach the
apps below. Ink drawn on it shows in screen shares. Main thread only.
"""

import objc
from AppKit import (
    NSApplication,
    NSBackingStoreBuffered,
    NSBezierPath,
    NSColor,
    NSCompositingOperationCopy,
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
MIN_SEGMENT = 1.0  # points; finer movement is jitter

Point = tuple[float, float]


def _ns_color(rgb: tuple[float, float, float]) -> NSColor:
    return NSColor.colorWithSRGBRed_green_blue_alpha_(*rgb, 1.0)


class InkView(NSView):
    def initWithFrame_(self, frame: object) -> "InkView | None":
        self = objc.super(InkView, self).initWithFrame_(frame)
        if self is None:
            return None
        self.strokes: list[list[Point]] = []
        self.pen: Point | None = None
        self.color = NSColor.systemRedColor()
        self.width = 5.0
        return self

    def isFlipped(self) -> bool:
        # Top-left origin, matching mouse coordinates.
        return True

    def drawRect_(self, rect: object) -> None:
        NSColor.clearColor().set()
        NSRectFillUsingOperation(rect, NSCompositingOperationCopy)
        self.color.set()
        for stroke in self.strokes:
            self._draw_stroke(stroke)
        if self.pen is not None:
            self._draw_pen(*self.pen)

    @objc.python_method
    def _draw_stroke(self, stroke: list[Point]) -> None:
        if len(stroke) == 1:
            (x, y), r = stroke[0], self.width / 2
            NSBezierPath.bezierPathWithOvalInRect_(((x - r, y - r), (2 * r, 2 * r))).fill()
            return
        path = NSBezierPath.bezierPath()
        path.setLineWidth_(self.width)
        path.setLineCapStyle_(NSLineCapStyleRound)
        path.setLineJoinStyle_(NSLineJoinStyleRound)
        path.moveToPoint_(stroke[0])
        for point in stroke[1:]:
            path.lineToPoint_(point)
        path.stroke()

    @objc.python_method
    def _draw_pen(self, x: float, y: float) -> None:
        ring = NSBezierPath.bezierPathWithOvalInRect_(
            ((x - PEN_RADIUS, y - PEN_RADIUS), (2 * PEN_RADIUS, 2 * PEN_RADIUS))
        )
        ring.setLineWidth_(2.0)
        self.color.colorWithAlphaComponent_(0.35).set()
        ring.fill()
        self.color.set()
        ring.stroke()


class Overlay:
    def __init__(self, color: tuple[float, float, float], width: float):
        NSApplication.sharedApplication()
        frame = NSScreen.screens()[0].frame()  # the main display, which the cursor maps to

        window = NSWindow.alloc().initWithContentRect_styleMask_backing_defer_(
            frame, NSWindowStyleMaskBorderless, NSBackingStoreBuffered, False
        )
        window.setOpaque_(False)
        window.setBackgroundColor_(NSColor.clearColor())
        window.setHasShadow_(False)
        window.setIgnoresMouseEvents_(True)
        window.setLevel_(NSScreenSaverWindowLevel)
        window.setCollectionBehavior_(
            NSWindowCollectionBehaviorCanJoinAllSpaces
            | NSWindowCollectionBehaviorFullScreenAuxiliary
            | NSWindowCollectionBehaviorStationary
        )
        window.setReleasedWhenClosed_(False)

        self._view = InkView.alloc().initWithFrame_(((0, 0), (frame.size.width, frame.size.height)))
        window.setContentView_(self._view)
        self._window = window
        self.set_ink(color, width)

    def show(self) -> None:
        self._window.orderFrontRegardless()

    def hide(self) -> None:
        self._window.orderOut_(None)

    def set_ink(self, color: tuple[float, float, float], width: float) -> None:
        self._view.color = _ns_color(color)
        self._view.width = width
        self._redraw()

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
        stroke = self._view.strokes[-1]
        last_x, last_y = stroke[-1]
        if abs(x - last_x) + abs(y - last_y) >= MIN_SEGMENT:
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
