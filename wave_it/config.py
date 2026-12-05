"""All tunable settings in one place.

Distances on the hand are measured relative to the hand's own size (wrist to
middle-finger knuckle), so they keep working when you move closer to or
further from the camera.
"""

from dataclasses import dataclass


@dataclass
class Config:
    # --- Camera ---------------------------------------------------------
    camera_index: int = 0
    camera_width: int = 640
    camera_height: int = 480

    # --- Hand tracking (MediaPipe) --------------------------------------
    min_detection_confidence: float = 0.6
    min_presence_confidence: float = 0.6
    min_tracking_confidence: float = 0.5

    # --- Tracking rectangle ---------------------------------------------
    # The part of the (mirrored) camera image that maps to the whole screen,
    # as fractions of the image. Smaller = less arm movement needed.
    rect_left: float = 0.25
    rect_right: float = 0.75
    rect_top: float = 0.20
    rect_bottom: float = 0.65

    # --- Cursor smoothing (One Euro filter, in screen points) -----------
    # Lower min_cutoff = steadier when still. Higher beta = less lag when fast.
    smooth_min_cutoff: float = 0.5
    smooth_beta: float = 0.01

    # --- Pose detection ---------------------------------------------------
    # A finger counts as straight when its tip is this much further from the
    # wrist than its middle joint.
    extend_ratio: float = 1.15
    # Fist: every fingertip is closer to the wrist than this (x hand size).
    fist_tip_ratio: float = 1.05
    # Thumbs-up: a fist whose thumb tip is at least this far from the middle
    # finger's middle knuckle (x hand size).
    thumb_out_ratio: float = 0.6
    # Pinch: thumb tip to fingertip distance (x hand size). Two thresholds so
    # a pinch doesn't flicker on and off at the boundary.
    pinch_on: float = 0.28
    pinch_off: float = 0.40
    # A new pose must be seen this many frames in a row before it counts.
    confirm_frames: int = 2

    # --- Clicking and dragging --------------------------------------------
    # The click lands where the cursor was this long before the pinch,
    # because pinching tends to nudge the hand.
    click_lookback_s: float = 0.10
    # Holding a pinch longer than this, or moving it further than
    # drag_move_px, turns it into a drag instead of a click.
    drag_delay_s: float = 0.35
    drag_move_px: float = 25.0
    double_click_s: float = 0.5
    double_click_px: float = 30.0

    # --- Scrolling (V sign moved up/down) --------------------------------
    # Scroll lines per full camera-image height of hand movement.
    scroll_gain: float = 60.0

    # --- Window gestures (open palm swiped up/down) ----------------------
    swipe_window_s: float = 0.35
    # Vertical distance (x hand size) the palm must travel within the window.
    swipe_distance: float = 1.0
    # Hold the palm still this long before a swipe can count.
    swipe_settle_s: float = 0.15
    swipe_cooldown_s: float = 1.0

    # --- Turning control on and off --------------------------------------
    start_enabled: bool = False
    fist_toggle_s: float = 1.0
    hotkey: str = "<ctrl>+<alt>+w"  # Ctrl+Option+W on a Mac

    # --- Drawing mode -------------------------------------------------------
    thumbs_toggle_s: float = 1.0
    draw_hotkey: str = "<ctrl>+<alt>+d"  # Ctrl+Option+D on a Mac
    # The pen follows the index fingertip, which sits higher in the image than
    # the palm, so its rectangle is shifted up by this much.
    pen_rect_offset_y: float = -0.12
    ink_color: tuple[float, float, float] = (1.0, 0.23, 0.19)  # red, 0..1 RGB
    ink_width: float = 5.0

    # Release everything if the hand has been gone this long.
    lost_hand_s: float = 0.25
