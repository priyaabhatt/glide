"""Builds simple, fake 21-point hands for tests.

Coordinates are in "hand units" (wrist to middle knuckle = 1), with y
pointing down like an image, then placed into the camera image.
"""

import numpy as np

from wave_it.gestures import Hand

# Knuckle (MCP) positions relative to the wrist, in hand units.
MCP = {"index": (-0.35, -0.95), "middle": (-0.05, -1.0), "ring": (0.2, -0.95), "pinky": (0.42, -0.85)}
BASE = {"index": 5, "middle": 9, "ring": 13, "pinky": 17}


def _finger(mcp, straight: bool):
    mx, my = mcp
    if straight:
        return [(mx, my), (mx, my - 0.45), (mx, my - 0.75), (mx, my - 1.0)]
    # Curled back towards the palm.
    return [(mx, my), (mx, my - 0.3), (mx + 0.05, my - 0.1), (mx + 0.05, my + 0.1)]


def make_hand(index=False, middle=False, ring=False, pinky=False,
              thumb_to=None, center=(0.5, 0.45), size=0.18, aspect=4 / 3) -> Hand:
    """thumb_to: None (thumb out to the side), 'index' or 'middle' (touching
    that tip), 'tucked' (folded over the fingers) or 'up' (thumbs-up)."""
    pts = np.zeros((21, 2))
    straight = {"index": index, "middle": middle, "ring": ring, "pinky": pinky}
    for name, base in BASE.items():
        for k, xy in enumerate(_finger(MCP[name], straight[name])):
            pts[base + k] = xy

    if thumb_to in ("index", "middle"):
        # A pinch: bend that finger so its tip meets the thumb tip.
        base = BASE[thumb_to]
        mx, my = MCP[thumb_to]
        tip = (mx - 0.25, my - 0.45)
        pts[base + 1] = (mx - 0.1, my - 0.35)
        pts[base + 2] = (mx - 0.2, my - 0.45)
        pts[base + 3] = tip
        thumb_tip = (tip[0] + 0.03, tip[1] + 0.03)
    elif thumb_to == "tucked":
        thumb_tip = (-0.05, -1.15)
    elif thumb_to == "up":
        thumb_tip = (-0.5, -1.9)
    else:
        thumb_tip = (-0.9, -0.5)
    thumb = np.linspace((-0.25, -0.2), thumb_tip, 4)
    pts[1:5] = thumb

    # Place into image fractions. x is scaled down by the aspect ratio so
    # that true distances come back out after classify() multiplies by it.
    img = np.empty_like(pts)
    img[:, 0] = center[0] + pts[:, 0] * size / aspect
    img[:, 1] = center[1] + pts[:, 1] * size
    return Hand(points=img, aspect=aspect)


def point(**kw):
    return make_hand(index=True, **kw)


def pinch(**kw):
    return make_hand(thumb_to="index", **kw)


def right_pinch(**kw):
    return make_hand(index=True, thumb_to="middle", **kw)


def v_sign(**kw):
    return make_hand(index=True, middle=True, **kw)


def palm(**kw):
    return make_hand(index=True, middle=True, ring=True, pinky=True, **kw)


def fist(**kw):
    return make_hand(thumb_to="tucked", **kw)


def thumbs_up(**kw):
    return make_hand(thumb_to="up", **kw)
