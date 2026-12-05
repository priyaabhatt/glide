"""The Settings window. Changes apply immediately and are saved. Main thread only."""

from collections.abc import Callable

import objc
from AppKit import (
    NSApplication,
    NSBackingStoreBuffered,
    NSButton,
    NSColor,
    NSColorSpace,
    NSColorWell,
    NSFont,
    NSObject,
    NSSlider,
    NSTextField,
    NSWindow,
    NSWindowStyleMaskClosable,
    NSWindowStyleMaskTitled,
)

from glide import settings
from glide.config import Config
from glide.settings import SLIDERS

WIDTH = 460
ROW_HEIGHT = 54
MARGIN = 20
LABEL_WIDTH = 170
VALUE_WIDTH = 50

Rect = tuple[tuple[float, float], tuple[float, float]]


def _label(text: str, frame: Rect, size: float = 13, bold: bool = False, secondary: bool = False) -> NSTextField:
    label = NSTextField.labelWithString_(text)
    label.setFrame_(frame)
    label.setFont_(NSFont.boldSystemFontOfSize_(size) if bold else NSFont.systemFontOfSize_(size))
    if secondary:
        label.setTextColor_(NSColor.secondaryLabelColor())
    return label


def _ns_color(rgb: tuple[float, float, float]) -> NSColor:
    return NSColor.colorWithSRGBRed_green_blue_alpha_(*rgb, 1.0)


class _Actions(NSObject):
    """Forwards control actions to the SettingsWindow (AppKit needs an NSObject target)."""

    def initWithOwner_(self, owner: "SettingsWindow") -> "_Actions | None":
        self = objc.super(_Actions, self).init()
        if self is None:
            return None
        self.owner = owner
        return self

    def sliderMoved_(self, slider: NSSlider) -> None:
        self.owner.slider_moved(slider)

    def colorPicked_(self, well: NSColorWell) -> None:
        self.owner.color_picked(well)

    def restoreDefaults_(self, sender: object) -> None:
        self.owner.restore_defaults()

    def done_(self, sender: object) -> None:
        self.owner.close()


class SettingsWindow:
    def __init__(self, cfg: Config, on_change: Callable[[], None]):
        self.cfg = cfg
        self.on_change = on_change
        self._actions = _Actions.alloc().initWithOwner_(self)

        height = MARGIN * 2 + ROW_HEIGHT * (len(SLIDERS) + 1) + 40
        self.window = NSWindow.alloc().initWithContentRect_styleMask_backing_defer_(
            ((0, 0), (WIDTH, height)),
            NSWindowStyleMaskTitled | NSWindowStyleMaskClosable,
            NSBackingStoreBuffered,
            False,
        )
        self.window.setTitle_("Glide Settings")
        self.window.setReleasedWhenClosed_(False)
        content = self.window.contentView()

        self._sliders: list[NSSlider] = []
        self._readouts: list[NSTextField] = []
        y = height - MARGIN - ROW_HEIGHT
        for index, spec in enumerate(SLIDERS):
            content.addSubview_(_label(spec.label, ((MARGIN, y + 26), (LABEL_WIDTH, 20)), bold=True))
            content.addSubview_(_label(spec.hint, ((MARGIN, y + 6), (WIDTH - 2 * MARGIN, 18)), 11, secondary=True))
            slider = NSSlider.sliderWithValue_minValue_maxValue_target_action_(
                spec.get(cfg), spec.low, spec.high, self._actions, "sliderMoved:"
            )
            slider_width = WIDTH - 2 * MARGIN - LABEL_WIDTH - VALUE_WIDTH - 8
            slider.setFrame_(((MARGIN + LABEL_WIDTH, y + 26), (slider_width, 22)))
            slider.setTag_(index)
            content.addSubview_(slider)
            readout = _label(
                spec.fmt.format(spec.get(cfg)), ((WIDTH - MARGIN - VALUE_WIDTH, y + 26), (VALUE_WIDTH, 20))
            )
            content.addSubview_(readout)
            self._sliders.append(slider)
            self._readouts.append(readout)
            y -= ROW_HEIGHT

        content.addSubview_(_label("Ink colour", ((MARGIN, y + 26), (LABEL_WIDTH, 20)), bold=True))
        content.addSubview_(_label("Drawing mode", ((MARGIN, y + 6), (LABEL_WIDTH, 18)), 11, secondary=True))
        self._well = NSColorWell.alloc().initWithFrame_(((MARGIN + LABEL_WIDTH, y + 18), (60, 30)))
        self._well.setColor_(_ns_color(cfg.ink_color))
        self._well.setTarget_(self._actions)
        self._well.setAction_("colorPicked:")
        content.addSubview_(self._well)

        restore = NSButton.buttonWithTitle_target_action_("Restore Defaults", self._actions, "restoreDefaults:")
        restore.setFrame_(((MARGIN, MARGIN), (150, 30)))
        content.addSubview_(restore)
        done = NSButton.buttonWithTitle_target_action_("Done", self._actions, "done:")
        done.setFrame_(((WIDTH - MARGIN - 90, MARGIN), (90, 30)))
        done.setKeyEquivalent_("\r")
        content.addSubview_(done)

    def show(self) -> None:
        self.window.center()
        self.window.makeKeyAndOrderFront_(None)
        # Menu bar apps aren't active by default, so the window would open behind others.
        NSApplication.sharedApplication().activateIgnoringOtherApps_(True)

    def close(self) -> None:
        self.window.orderOut_(None)

    def slider_moved(self, slider: NSSlider) -> None:
        index = slider.tag()
        spec = SLIDERS[index]
        spec.apply(self.cfg, float(slider.doubleValue()))
        self._readouts[index].setStringValue_(spec.fmt.format(spec.get(self.cfg)))
        self._changed()

    def color_picked(self, well: NSColorWell) -> None:
        color = well.color().colorUsingColorSpace_(NSColorSpace.sRGBColorSpace())
        if color is None:  # e.g. a pattern colour, which has no RGB value
            return
        self.cfg.ink_color = (float(color.redComponent()), float(color.greenComponent()), float(color.blueComponent()))
        self._changed()

    def restore_defaults(self) -> None:
        settings.reset(self.cfg)
        for slider, readout, spec in zip(self._sliders, self._readouts, SLIDERS, strict=True):
            slider.setDoubleValue_(spec.get(self.cfg))
            readout.setStringValue_(spec.fmt.format(spec.get(self.cfg)))
        self._well.setColor_(_ns_color(self.cfg.ink_color))
        self._changed()

    def _changed(self) -> None:
        settings.save(self.cfg)
        self.on_change()
