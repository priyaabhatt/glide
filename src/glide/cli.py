import argparse
import logging
import sys
from collections.abc import Callable, Sequence
from contextlib import ExitStack

from glide import settings
from glide.app import GlideApp, StatusDisplay
from glide.config import Config
from glide.controller import Controller, DryRunController
from glide.core.engine import Area, GestureEngine
from glide.inbox import Inbox, Request
from glide.preview import Preview
from glide.vision.camera import Camera, CameraError
from glide.vision.tracker import HandTracker, ModelError

log = logging.getLogger("glide")

GUIDE = """\
  Turn on/off     hold a fist for 1 second, or press Ctrl+Option+W
  Move cursor     point with your index finger
  Click           quick pinch, thumb + index finger (twice = double-click)
  Drag            pinch and hold, move, then let go
  Right-click     pinch thumb + middle finger
  Scroll          V sign (index + middle up), move your hand up or down
  Maximize        open palm, swipe up (again to restore)
  Minimize        open palm, swipe down
  Swipes act on the window under the cursor.

  Drawing mode    hold a thumbs-up for 1 second, or press Ctrl+Option+D
    Move pen      point with your index finger
    Draw          pinch thumb + index and move
    Undo          pinch thumb + middle finger
    Clear all     open palm, swipe up or down
  Leaving drawing mode wipes the ink.

Everything is also in the menu bar icon, including Settings.
Quit: menu bar → Quit Glide, q in the preview window, or Ctrl+C here.
"""


def parse_args(argv: Sequence[str] | None) -> argparse.Namespace:
    parser = argparse.ArgumentParser(prog="glide", description="Control your Mac with hand gestures.")
    parser.add_argument("--camera", type=int, default=0, help="camera number (default 0)")
    parser.add_argument("--no-preview", action="store_true", help="start without the camera window")
    parser.add_argument("--start-on", action="store_true", help="start with control turned on")
    parser.add_argument("--no-hotkey", action="store_true", help="don't listen for Ctrl+Option+W / D")
    parser.add_argument("--no-menubar", action="store_true", help="don't show the menu bar icon")
    parser.add_argument("--dry-run", action="store_true", help="log gestures instead of controlling the Mac")
    return parser.parse_args(argv)


def _start_hotkeys(cfg: Config, inbox: Inbox) -> Callable[[], None] | None:
    """Returns a function that stops the listener, or None if shortcuts are unavailable."""
    try:
        from pynput import keyboard

        listener = keyboard.GlobalHotKeys(
            {
                cfg.hotkey: lambda: inbox.post(Request.TOGGLE),
                cfg.draw_hotkey: lambda: inbox.post(Request.DRAW),
            }
        )
        listener.start()
    # pynput fails in platform-specific ways (no permission, no display); the
    # gestures and menu still work, so this is a warning rather than a stop.
    except Exception as error:
        log.warning("Keyboard shortcuts are off (%s). The gestures and menu still work.", error)
        return None
    return listener.stop


def _mac_controller(cfg: Config) -> tuple[Controller, tuple[float, float]]:
    from glide.macos.controller import MacController, has_accessibility, screen_size

    if not has_accessibility(prompt=True):
        log.warning(
            "Glide needs Accessibility permission to move the mouse and windows:\n"
            "  System Settings → Privacy & Security → Accessibility → turn on the app you\n"
            "  run Glide from (e.g. Terminal), then restart Glide. Until then gestures\n"
            "  show in the preview but do nothing."
        )
    return MacController(cfg), screen_size()


def _window_locator() -> Callable[[str], Area | None]:
    from glide.macos.windows import own_window_area

    return own_window_area


def _mac_ui(cfg: Config, inbox: Inbox, on_change: Callable[[], None]) -> tuple[StatusDisplay, Callable[[], None]]:
    from glide.macos.menubar import MenuBar
    from glide.macos.settings_window import SettingsWindow

    window: SettingsWindow | None = None

    def open_settings() -> None:
        nonlocal window
        window = window or SettingsWindow(cfg, on_change)
        window.show()

    return MenuBar(inbox), open_settings


def main(argv: Sequence[str] | None = None) -> int:
    args = parse_args(argv)
    logging.basicConfig(level=logging.INFO, format="%(message)s")
    on_mac = sys.platform == "darwin"
    if not on_mac and not args.dry_run:
        log.error("Glide controls macOS only. Use --dry-run to try the gestures on this computer.")
        return 1

    cfg = Config(camera_index=args.camera, start_enabled=args.start_on)
    try:
        settings.load_into(cfg)
    except settings.SettingsError as error:
        log.warning("%s. Using the default settings.", error)

    controller: Controller
    if args.dry_run:
        controller, screen = DryRunController(), (1440.0, 900.0)
    else:
        controller, screen = _mac_controller(cfg)
    engine = GestureEngine(cfg, *screen)
    inbox = Inbox()

    with ExitStack() as resources:
        try:
            tracker = resources.enter_context(HandTracker(cfg))
            camera = resources.enter_context(Camera(cfg.camera_index, cfg.camera_width, cfg.camera_height))
        except (CameraError, ModelError, OSError) as error:
            log.error("%s", error)
            return 1
        if not args.no_hotkey and (stop_hotkeys := _start_hotkeys(cfg, inbox)):
            resources.callback(stop_hotkeys)

        def on_settings_change() -> None:
            engine.apply_config()
            controller.apply_settings()

        status, open_settings = None, None
        if on_mac and not args.dry_run and not args.no_menubar:
            status, open_settings = _mac_ui(cfg, inbox, on_settings_change)

        preview = Preview(cfg, visible=not args.no_preview, locate=_window_locator() if on_mac else None)
        app = GlideApp(engine, controller, camera, tracker, preview, inbox, status, open_settings)
        state = "ON" if cfg.start_enabled else "OFF (starts off so nothing clicks by accident)"
        log.info("Glide is running and %s.\n\n%s", state, GUIDE)
        try:
            app.run()
        except KeyboardInterrupt:
            pass
        except CameraError as error:
            log.error("%s", error)
            return 1
    return 0
