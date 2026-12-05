"""Reads the webcam on its own thread so tracking always gets the newest frame."""

import sys
import threading
import time
from types import TracebackType

import cv2
import numpy as np

MAX_FAILED_READS = 60


class CameraError(RuntimeError):
    pass


class Camera:
    def __init__(self, index: int = 0, width: int = 640, height: int = 480):
        self._index = index
        self._size = (width, height)
        self._capture: cv2.VideoCapture | None = None
        self._frame: np.ndarray | None = None
        self._sequence = 0
        self._running = False
        self._changed = threading.Condition()
        self._thread: threading.Thread | None = None

    def __enter__(self) -> "Camera":
        backend = cv2.CAP_AVFOUNDATION if sys.platform == "darwin" else cv2.CAP_ANY
        capture = cv2.VideoCapture(self._index, backend)
        if not capture.isOpened():
            raise CameraError(
                "Couldn't open the camera.\n"
                "  • Allow camera access: System Settings → Privacy & Security → Camera,\n"
                "    turn on the app you ran Glide from (e.g. Terminal), then restart that app.\n"
                "  • If another app is using the camera, try quitting it to check."
            )
        capture.set(cv2.CAP_PROP_FRAME_WIDTH, self._size[0])
        capture.set(cv2.CAP_PROP_FRAME_HEIGHT, self._size[1])
        capture.set(cv2.CAP_PROP_FPS, 30)
        self._capture = capture
        self._running = True
        self._thread = threading.Thread(target=self._read_loop, args=(capture,), name="camera", daemon=True)
        self._thread.start()
        return self

    def __exit__(
        self, kind: type[BaseException] | None, error: BaseException | None, trace: TracebackType | None
    ) -> None:
        with self._changed:
            self._running = False
        if self._thread:
            self._thread.join(timeout=1.0)
        if self._capture:
            self._capture.release()

    def _read_loop(self, capture: cv2.VideoCapture) -> None:
        failures = 0
        while self._running and failures < MAX_FAILED_READS:
            ok, frame = capture.read()
            if not ok:
                failures += 1
                time.sleep(0.02)
                continue
            failures = 0
            with self._changed:
                self._frame = frame
                self._sequence += 1
                self._changed.notify_all()
        with self._changed:
            self._running = False
            self._changed.notify_all()

    def next_frame(self, after: int, timeout: float = 2.0) -> tuple[int, np.ndarray]:
        """Wait for a frame newer than sequence number `after`."""
        with self._changed:
            arrived = self._changed.wait_for(lambda: self._sequence > after or not self._running, timeout)
            if not self._running:
                raise CameraError("The camera stopped sending video.")
            if not arrived or self._frame is None:
                raise CameraError(f"The camera sent no video for {timeout:.0f} seconds.")
            return self._sequence, self._frame
