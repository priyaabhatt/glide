"""Reads the webcam on its own thread so hand tracking always gets the newest frame."""

from __future__ import annotations

import sys
import threading
import time

import cv2


class CameraError(RuntimeError):
    pass


class Camera:
    def __init__(self, index: int = 0, width: int = 640, height: int = 480):
        backend = cv2.CAP_AVFOUNDATION if sys.platform == "darwin" else cv2.CAP_ANY
        self._cap = cv2.VideoCapture(index, backend)
        if not self._cap.isOpened():
            raise CameraError(
                "Couldn't open the camera.\n"
                "  • Allow camera access: System Settings → Privacy & Security → Camera,\n"
                "    then turn on the app you ran Wave-it from (e.g. Terminal), and restart it.\n"
                "  • If another app is using the camera, try quitting it to check."
            )
        self._cap.set(cv2.CAP_PROP_FRAME_WIDTH, width)
        self._cap.set(cv2.CAP_PROP_FRAME_HEIGHT, height)
        self._cap.set(cv2.CAP_PROP_FPS, 30)

        self._cond = threading.Condition()
        self._frame = None
        self._seq = 0
        self._running = False
        self._thread: threading.Thread | None = None

    def start(self) -> "Camera":
        self._running = True
        self._thread = threading.Thread(target=self._loop, name="camera", daemon=True)
        self._thread.start()
        return self

    def _loop(self) -> None:
        failures = 0
        while self._running:
            ok, frame = self._cap.read()
            if not ok:
                failures += 1
                if failures > 60:
                    break
                time.sleep(0.02)
                continue
            failures = 0
            with self._cond:
                self._frame = frame
                self._seq += 1
                self._cond.notify_all()
        with self._cond:
            self._running = False
            self._cond.notify_all()

    def read(self, last_seq: int, timeout: float = 2.0):
        """Wait for a frame newer than last_seq. Returns (seq, frame)."""
        with self._cond:
            ok = self._cond.wait_for(lambda: self._seq > last_seq or not self._running, timeout)
            if not self._running:
                raise CameraError("The camera stopped sending video.")
            if not ok:
                raise CameraError("The camera didn't send any video for 2 seconds.")
            return self._seq, self._frame

    def stop(self) -> None:
        self._running = False
        if self._thread:
            self._thread.join(timeout=1.0)
        self._cap.release()
