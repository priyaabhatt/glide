# Wave-it: research notes

Wave-it lets you control your computer with hand gestures through the webcam
during a Google Meet, Zoom or Slack Huddle call. You can move the cursor, click,
minimize or maximize windows, and draw on the screen.

These notes were researched on 2026-12-05.

## Summary

- **No existing project does all of this.** Each piece exists in open-source
  projects: a gesture mouse, window shortcuts, and air drawing. None combines
  them into one app that works on both macOS and Windows and stays out of the
  way during a call. Wave-it can combine the best ideas from them.
- **The standard approach** is the same in every serious project:
  webcam → MediaPipe hand landmarks (21 points) → gesture state machine →
  smoothing filter → OS mouse and keyboard input.
- **Most tutorial repos are not worth copying.** They use MediaPipe's old
  `mp.solutions.hands` API, which Google stopped supporting in March 2023. They
  also hard-code pixel thresholds and have no smoothing and no pause gesture.

## Best projects to learn from

| Project | Platform / language | License | What to take from it |
|---|---|---|---|
| [Rcidshacker/airmouse](https://github.com/Rcidshacker/airmouse) | Windows, Python 3.12+ | The README says MIT, but the repo has no LICENSE file | The closest architecture to Wave-it: the current MediaPipe `HandLandmarker` Tasks API, a separate camera thread, a One Euro filter, a gesture state machine for each hand, and window actions (snap left/right, show desktop, Alt+Tab). |
| [slastra/pointer](https://github.com/slastra/pointer) | Linux (Wayland), Python | MIT (README) | A **tracking rectangle** that maps part of the camera frame to the whole screen. Click when the thumb touches the index finger's *first knuckle* (steadier than tip-to-tip). Debounces every gesture over 3 frames. One Euro settings can be tuned while the app runs. |
| [mahdidigitalx-oss/mausely](https://github.com/mahdidigitalx-oss/mausely) | Windows, C++20 | MIT | The best *design ideas*: the **palm centre** moves the cursor, so pinching doesn't move it. The click lands where the cursor was **~100 ms before the pinch**. The app **starts paused**, with a hotkey and a hold-a-fist gesture to toggle it. Mouse buttons are released if the hand leaves the frame. A hand that enters the frame already pinched never clicks. |
| [kinivi/hand-gesture-recognition-mediapipe](https://github.com/kinivi/hand-gesture-recognition-mediapipe) | Python | Apache-2.0 | How to train a small custom gesture classifier on landmark points, for later if the rule-based gestures aren't reliable enough. |
| [bot041/Air-Workspace](https://github.com/bot041/Air-Workspace) | Windows, PyQt6 | Unclear ("open-source"); **don't copy code** | Ideas for drawing: pointing draws, a V sign moves without drawing, an open palm erases, and a choice of brushes and colours. |

Simpler examples of the same idea: [priscilla1207/virtual-mouse](https://github.com/priscilla1207/virtual-mouse) (MIT),
[Pythonpreran/Aircursor](https://github.com/Pythonpreran/Aircursor), [sahilmate/GesturePainter](https://github.com/sahilmate/GesturePainter).

**Code reuse policy:** copy code only from MIT or Apache-2.0 projects, and keep
their copyright notice. For everything else, take ideas only.

## What the documentation says

### Hand tracking: MediaPipe Tasks
- Use **Hand Landmarker** or **Gesture Recognizer** from `mediapipe.tasks`
  with `running_mode=LIVE_STREAM`. Send frames with `detect_async(image, timestamp_ms)`.
  Results come back through a callback. Timestamps must always increase, and the
  library may drop frames to keep latency low.
  [Gesture Recognizer, Python guide](https://ai.google.dev/edge/mediapipe/solutions/vision/gesture_recognizer/python)
- Gesture Recognizer has built-in gestures: open palm, closed fist, pointing up,
  thumbs up/down, victory (✌️) and "I love you". It does **not** detect pinches.
  Pinches have to be worked out from the landmark points anyway, so Hand
  Landmarker plus our own rules is the simpler choice.
- The legacy `mp.solutions.hands` has had no support since 2023-03-01.
  [MediaPipe solutions guide](https://ai.google.dev/edge/mediapipe/solutions/guide)

### Cursor smoothing: One Euro filter
- It smooths heavily when the hand is still and reacts quickly when it moves,
  which is exactly what a hand-controlled cursor needs.
- To tune it, set `beta = 0` and `min_cutoff ≈ 1 Hz` and adjust until the cursor
  is still at rest. Then raise `beta` until fast movements no longer lag.
  [1€ filter homepage](https://cristal.univ-lille.fr/~casiez/1euro/)

### Sharing the camera with Meet / Zoom / Slack
- **macOS:** several apps can usually use the camera at once.
- **Windows:** depends on the camera. Windows 11 has a per-camera switch, *Settings →
  Bluetooth & devices → Cameras → "Allow multiple apps to use camera at the same
  time"*. Without it, whichever app opens the camera second fails.
  [Microsoft Q&A](https://learn.microsoft.com/en-us/answers/questions/171402/sharing-webcam-within-multiple-applications),
  [TechSmith](https://support.techsmith.com/hc/en-us/articles/46044114768397-Unable-to-Start-a-Video-Capture-The-Selected-Camera-Is-Already-in-Use)
- Wave-it should detect this failure and show the user how to fix it.
  A later option is to have Wave-it own the camera and send the video on to the
  meeting app as a **virtual camera** (e.g. `pyvirtualcam`).

### Drawing layer: transparent, click-through, always on top
- **Windows:** in Qt, `Qt.WindowType.WindowTransparentForInput` together with
  frameless + stay-on-top + a translucent background works. Re-show the window
  after changing its flags.
- **macOS:** Qt's flags alone are unreliable. Use native calls through PyObjC:
  `NSWindow.setIgnoresMouseEvents_(True)` and a high window level such as
  `NSScreenSaverWindowLevel`. Without them, the overlay either blocks clicks or
  falls behind other windows.
  [Qt forum thread](https://forum.qt.io/topic/83161/click-through-windows)

### Permissions
- **macOS:** Camera, plus **Accessibility** so the app can control the mouse and
  keyboard. Screen Recording is only needed if we read the screen.
- **Windows:** none. Note that a normal app can't click inside apps that run as
  administrator.

## Problems every project ran into, and the fixes

| Problem | Fix |
|---|---|
| Clicking by accident while talking with your hands | Start paused; toggle with a hotkey or a hold-a-fist gesture; require a gesture to be held for N frames before acting on it |
| Cursor moves when you pinch | Move the cursor from the palm centre or the index knuckle, not the fingertip; click where the cursor was ~100 ms earlier |
| Shaky cursor | One Euro filter |
| Reaching the screen edges is tiring | Map a smaller rectangle of the camera view to the whole screen |
| Pinch thresholds break when you move closer or further from the camera | Measure pinch distance relative to hand size (e.g. wrist to middle knuckle), not in pixels |
| Mouse button stays pressed when the hand leaves the frame | Release all buttons when tracking is lost |
| Low frame rate in dim light | Recommend good lighting; read the camera on its own thread |

## Recommended stack for Wave-it

- **Python 3.12**, `mediapipe` (Tasks API, `hand_landmarker.task` model), `opencv-python`
- **`pynput`** for the mouse, keyboard and global hotkey. It works on macOS,
  Windows and Linux X11.
- **PyQt6** for the tray icon, settings window and the transparent drawing layer.
  On macOS, add **PyObjC** for click-through.
- Window actions through OS shortcuts: Windows `Win+↑ / Win+↓`, macOS
  `Ctrl+Cmd+F` for full screen and `Cmd+M` to minimize.

Proposed modules: `camera`, `tracker` (MediaPipe), `gestures` (state machine),
`filters` (One Euro), `actions` (mouse and window control), `overlay` (drawing
layer), `app` (tray icon, hotkey, settings).
