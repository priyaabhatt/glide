from dataclasses import dataclass
from enum import Enum

from glide.config import Config
from glide.core.hand import (
    FINGERS,
    INDEX_TIP,
    MIDDLE_PIP,
    MIDDLE_TIP,
    THUMB_TIP,
    WRIST,
    Hand,
)


class Pose(Enum):
    NONE = "none"
    POINT = "point"
    PINCH = "pinch"
    RIGHT_PINCH = "right pinch"
    V = "v sign"
    PALM = "open palm"
    FIST = "fist"
    THUMBS_UP = "thumbs up"


@dataclass(frozen=True, slots=True)
class PoseReading:
    pose: Pose
    pinch: float  # thumb-to-index distance in hand sizes; shown in the preview for tuning


def classify(hand: Hand, cfg: Config, previous: Pose = Pose.NONE) -> PoseReading:
    """The pose of one frame. `previous` is the last stable pose: a pinch that
    is already held uses the looser release threshold, so it doesn't flicker."""
    if hand.size < 1e-6:
        return PoseReading(Pose.NONE, float("inf"))

    pinch = hand.span(THUMB_TIP, INDEX_TIP)
    middle_pinch = hand.span(THUMB_TIP, MIDDLE_TIP)
    extended = {
        name: hand.span(WRIST, tip) > cfg.extend_ratio * hand.span(WRIST, pip) for name, (pip, tip) in FINGERS.items()
    }

    def reading(pose: Pose) -> PoseReading:
        return PoseReading(pose, pinch)

    # Checked before pinches: in a fist the thumb rests near the fingertips.
    if all(hand.span(WRIST, tip) < cfg.fist_tip_ratio for _, tip in FINGERS.values()):
        # A resting thumb lies on the middle finger's middle knuckle.
        thumb_out = hand.span(THUMB_TIP, MIDDLE_PIP) > cfg.thumb_out_ratio
        return reading(Pose.THUMBS_UP if thumb_out else Pose.FIST)

    def pinching(distance: float, held: Pose) -> bool:
        return distance < (cfg.pinch_off if previous is held else cfg.pinch_on)

    if pinching(pinch, Pose.PINCH):
        return reading(Pose.PINCH)
    if pinching(middle_pinch, Pose.RIGHT_PINCH) and not extended["middle"]:
        return reading(Pose.RIGHT_PINCH)

    match extended["index"], extended["middle"], extended["ring"], extended["pinky"]:
        case True, True, True, True:
            return reading(Pose.PALM)
        case True, True, False, False:
            return reading(Pose.V)
        case True, False, False, False:
            return reading(Pose.POINT)
    return reading(Pose.NONE)
