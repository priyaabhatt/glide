"""The Glide icon and menu in the macOS menu bar. Main thread only."""

import objc
from AppKit import (
    NSApplication,
    NSApplicationActivationPolicyAccessory,
    NSControlStateValueOff,
    NSControlStateValueOn,
    NSImage,
    NSMenu,
    NSMenuItem,
    NSObject,
    NSStatusBar,
    NSVariableStatusItemLength,
)

from glide.inbox import Inbox, Request

ICONS = {  # state: (SF Symbol, text if the symbol is unavailable)
    "off": ("hand.raised.slash", "Glide off"),
    "on": ("hand.raised.fill", "Glide on"),
    "draw": ("pencil.tip", "Glide ✍️"),
}
SHORTCUT_HINTS = {"toggle": "   (✊ or ⌃⌥W)", "draw": "   (👍 or ⌃⌥D)"}


class _MenuTarget(NSObject):
    def initWithInbox_(self, inbox: Inbox) -> "_MenuTarget | None":
        self = objc.super(_MenuTarget, self).init()
        if self is None:
            return None
        self.inbox = inbox
        return self

    def toggle_(self, sender: object) -> None:
        self.inbox.post(Request.TOGGLE)

    def draw_(self, sender: object) -> None:
        self.inbox.post(Request.DRAW)

    def preview_(self, sender: object) -> None:
        self.inbox.post(Request.PREVIEW)

    def settings_(self, sender: object) -> None:
        self.inbox.post(Request.SETTINGS)

    def quit_(self, sender: object) -> None:
        self.inbox.post(Request.QUIT)


class MenuBar:
    def __init__(self, inbox: Inbox):
        NSApplication.sharedApplication().setActivationPolicy_(NSApplicationActivationPolicyAccessory)
        self._target = _MenuTarget.alloc().initWithInbox_(inbox)
        self._item = NSStatusBar.systemStatusBar().statusItemWithLength_(NSVariableStatusItemLength)

        menu = NSMenu.alloc().init()
        menu.setAutoenablesItems_(False)
        self._status = self._add(menu, "Glide is off", None)
        self._status.setEnabled_(False)
        menu.addItem_(NSMenuItem.separatorItem())
        self._toggle = self._add(menu, "Turn On" + SHORTCUT_HINTS["toggle"], "toggle:")
        self._draw = self._add(menu, "Drawing Mode" + SHORTCUT_HINTS["draw"], "draw:")
        self._preview = self._add(menu, "Show Camera Preview", "preview:")
        menu.addItem_(NSMenuItem.separatorItem())
        self._add(menu, "Settings…", "settings:")
        menu.addItem_(NSMenuItem.separatorItem())
        self._add(menu, "Quit Glide", "quit:")
        self._item.setMenu_(menu)
        self._shown: tuple[bool, bool, bool] | None = None

    def _add(self, menu: NSMenu, title: str, action: str | None) -> NSMenuItem:
        item = NSMenuItem.alloc().initWithTitle_action_keyEquivalent_(title, action, "")
        if action:
            item.setTarget_(self._target)
        menu.addItem_(item)
        return item

    def show_state(self, enabled: bool, drawing: bool, preview: bool) -> None:
        if (enabled, drawing, preview) == self._shown:
            return
        self._shown = (enabled, drawing, preview)

        symbol, fallback = ICONS["draw" if drawing else "on" if enabled else "off"]
        button = self._item.button()
        image = NSImage.imageWithSystemSymbolName_accessibilityDescription_(symbol, "Glide")
        if image is None:
            button.setImage_(None)
            button.setTitle_(fallback)
        else:
            image.setTemplate_(True)  # follows the light or dark menu bar
            button.setImage_(image)
            button.setTitle_("")

        self._status.setTitle_(
            "Glide is on · drawing mode" if drawing else "Glide is on" if enabled else "Glide is off"
        )
        self._toggle.setTitle_(("Turn Off" if enabled else "Turn On") + SHORTCUT_HINTS["toggle"])
        self._draw.setState_(NSControlStateValueOn if drawing else NSControlStateValueOff)
        self._preview.setState_(NSControlStateValueOn if preview else NSControlStateValueOff)
