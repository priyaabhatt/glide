# Glide 👋

Control your Mac with hand gestures through the webcam, even in the middle of
a Google Meet, Zoom or Slack Huddle call. Move the cursor, click, drag, scroll,
maximize or minimize windows, and draw on the screen, all without touching
the trackpad.

Everything runs on your Mac. No video leaves your computer.

## Gestures

| Do this | To |
|---|---|
| ✊ Hold a fist for 1 second (or press **Ctrl+Option+W**) | Turn Glide on / off |
| ☝️ Point with your index finger | Move the cursor |
| 🤏 Quick pinch, thumb + index | Click (two quick pinches = double-click) |
| 🤏 Pinch and hold, move, let go | Drag |
| Pinch thumb + middle finger | Right-click |
| ✌️ V sign, move your hand up / down | Scroll |
| ✋ Open palm, swipe up | Maximize the window under the cursor (swipe up again to restore) |
| ✋ Open palm, swipe down | Minimize the window under the cursor |

Glide **starts off**, so you don't click anything by accident. Any other hand
shape, or a relaxed hand, does nothing.

### Drawing mode ✍️

| Do this | To |
|---|---|
| 👍 Hold a thumbs-up for 1 second (or press **Ctrl+Option+D**) | Turn drawing mode on / off |
| ☝️ Point with your index finger | Move the pen (the mouse stays still) |
| 🤏 Pinch thumb + index and move | Draw |
| Pinch thumb + middle finger | Undo the last stroke |
| ✋ Open palm, swipe up or down | Clear everything |

The ink sits on a see-through layer above every window. Clicks pass through it,
and people see it when you share your screen. Leaving drawing mode wipes the ink.

## Setup

You need an Apple Silicon Mac (M1 or newer), macOS 11+, and Python 3.10 or
newer. Current MediaPipe releases aren't built for Intel Macs.

```bash
git clone https://github.com/priyaabhatt/wave-it.git
cd wave-it
python3 -m venv .venv
source .venv/bin/activate
pip install -e .
```

Then run it:

```bash
glide
```

The first run downloads the hand-tracking model (about 8 MB).

### Permissions (first run)

macOS gives these permissions to **the app you run Glide from**, e.g. Terminal,
iTerm or VS Code. Turn each one on in **System Settings → Privacy & Security**,
then quit and reopen that app:

- **Camera**: so Glide can see your hand.
- **Accessibility**: so it can move the mouse and windows.
- **Input Monitoring**: only for the Ctrl+Option+W and Ctrl+Option+D shortcuts.

## Using it in a meeting

1. Join the call as usual, with your camera on or off.
2. Run `glide` in Terminal. A small preview window shows what it sees.
3. Hold a fist for a second, or press Ctrl+Option+W. The preview says **ON**.
4. When you're done, hold a fist again to turn it off.

On a Mac, Meet, Zoom and Slack can use the camera at the same time as Glide.
People in the call will see your hand gestures.

Options:

```
glide --no-preview   # no camera window
glide --start-on     # start already on
glide --camera 1     # use another camera
glide --no-hotkey    # if the keyboard shortcuts cause problems
glide --dry-run      # print gestures instead of controlling the Mac
```

## Tuning

All the settings are in [`glide/config.py`](glide/config.py), with notes:

- **Cursor too shaky?** Lower `smooth_min_cutoff`. **Cursor lags?** Raise `smooth_beta`.
- **Too much arm movement to reach the edges?** Make the tracking rectangle
  smaller (`rect_left` / `rect_right` / `rect_top` / `rect_bottom`). The preview draws it as a box.
- **Pinches not detected, or detected too easily?** The preview shows a live `pinch`
  number. Set `pinch_on` a little above what you see when your fingers touch.
- **Ink colour and thickness:** `ink_color` and `ink_width`.

## How it works

```
Webcam → MediaPipe Hand Landmarker (21 points per hand)
       → pose + gesture state machine  (glide/gestures.py)
       → One Euro smoothing            (glide/filters.py)
       → macOS mouse events + Accessibility window control
```

| File | What it does |
|---|---|
| `app.py` | Main loop and command-line options |
| `camera.py` | Reads the webcam on its own thread |
| `tracker.py` | MediaPipe hand tracking; downloads the model |
| `gestures.py` | Turns hand shapes and movement into commands (no OS code, fully tested) |
| `filters.py` | One Euro filter for a steady cursor |
| `mac_input.py` | Mouse, clicks and scrolling through Quartz events |
| `mac_windows.py` | Maximize / minimize through the Accessibility API |
| `mac_overlay.py` | The see-through drawing layer |
| `preview.py` | The camera preview window |

Run the tests with `pip install -e '.[dev]' && pytest`.

Background research and prior projects: [docs/research.md](docs/research.md).

## Coming next

- Choosing ink colours with a gesture
- Menu bar icon and settings window
