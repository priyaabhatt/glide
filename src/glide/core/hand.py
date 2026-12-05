from dataclasses import dataclass
from functools import cached_property

import numpy as np

# MediaPipe hand landmark indices.
WRIST = 0
THUMB_TIP = 4
INDEX_MCP, INDEX_PIP, INDEX_TIP = 5, 6, 8
MIDDLE_MCP, MIDDLE_PIP, MIDDLE_TIP = 9, 10, 12
RING_PIP, RING_TIP = 14, 16
PINKY_MCP, PINKY_PIP, PINKY_TIP = 17, 18, 20

FINGERS: dict[str, tuple[int, int]] = {  # name: (middle joint, tip)
    "index": (INDEX_PIP, INDEX_TIP),
    "middle": (MIDDLE_PIP, MIDDLE_TIP),
    "ring": (RING_PIP, RING_TIP),
    "pinky": (PINKY_PIP, PINKY_TIP),
}
PALM_POINTS = (WRIST, INDEX_MCP, MIDDLE_MCP, PINKY_MCP)


@dataclass(frozen=True, eq=False)  # numpy arrays have no single truth value for ==
class Hand:
    """One tracked hand in one camera frame.

    points: (21, 2) x, y as fractions of the image, mirrored so that moving
    your hand right increases x. aspect: image width / height.
    """

    points: np.ndarray
    aspect: float = 4 / 3

    @cached_property
    def _metric(self) -> np.ndarray:
        # x and y fractions are in different units until x is scaled by the aspect.
        return self.points[:, :2] * np.array([self.aspect, 1.0])

    def _distance(self, a: int, b: int) -> float:
        return float(np.hypot(*(self._metric[a] - self._metric[b])))

    @cached_property
    def size(self) -> float:
        """Wrist to middle-finger knuckle, in image-height units."""
        return self._distance(WRIST, MIDDLE_MCP)

    def span(self, a: int, b: int) -> float:
        """Distance between two landmarks in hand sizes, so it doesn't change
        as the hand moves closer to or further from the camera."""
        return self._distance(a, b) / self.size

    @cached_property
    def palm_center(self) -> tuple[float, float]:
        x, y = self.points[list(PALM_POINTS), :2].mean(axis=0)
        return float(x), float(y)

    def point(self, index: int) -> tuple[float, float]:
        return float(self.points[index][0]), float(self.points[index][1])

    def midpoint(self, a: int, b: int) -> tuple[float, float]:
        (ax, ay), (bx, by) = self.point(a), self.point(b)
        return (ax + bx) / 2, (ay + by) / 2
