"""Wave-it main loop: camera → hand tracking → gestures → mouse and windows."""

from __future__ import annotations

import argparse
import sys
import threading
import time

import cv2

from wave_it.camera import Camera, CameraError
from wave_it.config import Config
from wave_it.gestures import Command, GestureEngine

HELP = """\
  Turn on/off     hold a fist for 1 second, or press Ctrl+Option+W
  Move cursor     point with your index finger
  Click           quick pinch, thumb + index finger
  Double-click    two quick pinches
  Drag            pinch and hold, move, then let go
  Right-click     pinch thumb + middle finger
  Scroll          V sign (index + middle up), move your hand up or down
  Maximize        open palm, swipe up (again to restore)
  Minimize        open palm, swipe down

Swipes act on the window under the cursor.
Quit: press q in the preview window, or Ctrl+C here.
"""


class PrintActions:
    """Stand-in for the Mac controls: prints commands instead (for --dry-run)."""

    left_down = False

    def execute(self, cmd: Command) -> None:
        if cmd.kind != "move":
            print(f"[dry-run] {cmd.kind} x={cmd.x:.0f} y={cmd.y:.0f} amount={cmd.amount}")

    def release_all(self) -> None:
        pass


def _parse(argv) -> argparse.Namespace:
    p = argparse.ArgumentParser(prog="wave-it", description="Control your Mac with hand gestures.")
    p.add_argument("--camera", type=int, default=0, help="camera number (default 0)")
    p.add_argument("--no-preview", action="store_true", help="don't show the camera window")
    p.add_argument("--start-on", action="store_true", help="start with control turned on")
    p.add_argument("--no-hotkey", action="store_true", help="don't listen for Ctrl+Option+W")
    p.add_argument("--dry-run", action="store_true", help="print gestures instead of controlling the Mac")
    return p.parse_args(argv)


def _start_hotkey(cfg: Config, flag: threading.Event):
    try:
        from pynput import keyboard

        listener = keyboard.GlobalHotKeys({cfg.hotkey: flag.set})
        listener.start()
        return listener
    except Exception as exc:
        print(f"Couldn't set up the Ctrl+Option+W shortcut ({exc}). The fist gesture still works.")
        return None


def main(argv=None) -> int:
    args = _parse(argv)
    cfg = Config(camera_index=args.camera, start_enabled=args.start_on)
    on_mac = sys.platform == "darwin"

    if not on_mac and not args.dry_run:
        print("Wave-it controls macOS only. Use --dry-run to try the gestures on this computer.")
        return 1

    if on_mac and not args.dry_run:
        from wave_it import mac_input

        if not mac_input.has_accessibility(prompt=True):
            print(
                "Wave-it needs Accessibility permission to move the mouse and windows.\n"
                "  System Settings → Privacy & Security → Accessibility → turn on the app\n"
                "  you're running Wave-it from (e.g. Terminal), then start Wave-it again.\n"
                "Gestures will show in the preview but won't do anything until then.\n"
            )
        actions = mac_input.MacActions(cfg)
        screen_w, screen_h = mac_input.screen_size()
    else:
        actions = PrintActions()
        screen_w, screen_h = 1440.0, 900.0

    from wave_it.tracker import HandTracker  # slow import: MediaPipe

    try:
        tracker = HandTracker(cfg)
    except Exception as exc:
        print(f"Couldn't load the hand-tracking model: {exc}")
        return 1
    try:
        camera = Camera(cfg.camera_index, cfg.camera_width, cfg.camera_height).start()
    except CameraError as exc:
        print(exc)
        tracker.close()
        return 1

    engine = GestureEngine(cfg, screen_w, screen_h)
    toggle = threading.Event()
    hotkey = None if args.no_hotkey else _start_hotkey(cfg, toggle)

    if cfg.start_enabled:
        print("Wave-it is running and ON.\n")
    else:
        print("Wave-it is running. It starts OFF so you don't click anything by accident.\n")
    print(HELP)
    seq, fps, last = 0, 0.0, time.monotonic()
    try:
        from wave_it import preview

        while True:
            seq, frame = camera.read(seq)
            frame = cv2.flip(frame, 1)  # mirror, so it moves like a mirror image
            now = time.monotonic()
            fps = 0.9 * fps + 0.1 / max(now - last, 1e-3)
            last = now

            hand = tracker.detect(frame, int(now * 1000))
            cmds = []
            if toggle.is_set():
                toggle.clear()
                cmds += engine.set_enabled(not engine.enabled)
            cmds += engine.update(hand, now)

            for cmd in cmds:
                if cmd.kind in ("enabled", "disabled"):
                    print(f"Wave-it {'ON' if cmd.kind == 'enabled' else 'OFF'}")
                    if cmd.kind == "disabled":
                        actions.release_all()
                    continue
                actions.execute(cmd)

            if not args.no_preview:
                key = preview.show(preview.draw(frame, hand, engine, cfg, fps))
                if key in (ord("q"), 27):
                    break
    except KeyboardInterrupt:
        pass
    except CameraError as exc:
        print(exc)
        return 1
    finally:
        actions.release_all()
        if hotkey:
            hotkey.stop()
        camera.stop()
        tracker.close()
        if not args.no_preview:
            cv2.destroyAllWindows()
    return 0
