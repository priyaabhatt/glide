"""Finds the hand in each camera frame with MediaPipe Hand Landmarker."""

from __future__ import annotations

import os
import shutil
import ssl
import sys
import tempfile
import urllib.request
from pathlib import Path

import cv2
import numpy as np

from wave_it.config import Config
from wave_it.gestures import Hand

MODEL_URL = (
    "https://storage.googleapis.com/mediapipe-models/hand_landmarker/"
    "hand_landmarker/float16/latest/hand_landmarker.task"
)


def _cache_dir() -> Path:
    if sys.platform == "darwin":
        return Path.home() / "Library" / "Caches" / "wave-it"
    return Path(os.environ.get("XDG_CACHE_HOME", Path.home() / ".cache")) / "wave-it"


def ensure_model() -> Path:
    """Download the hand model (about 8 MB) the first time."""
    path = _cache_dir() / "hand_landmarker.task"
    if path.exists():
        return path
    path.parent.mkdir(parents=True, exist_ok=True)
    print("Downloading the hand-tracking model (about 8 MB, first run only)…")
    try:
        import certifi

        ctx = ssl.create_default_context(cafile=certifi.where())
    except ImportError:
        ctx = ssl.create_default_context()
    with urllib.request.urlopen(MODEL_URL, context=ctx, timeout=60) as resp:
        with tempfile.NamedTemporaryFile(dir=path.parent, delete=False) as tmp:
            shutil.copyfileobj(resp, tmp)
    os.replace(tmp.name, path)
    return path


class HandTracker:
    def __init__(self, cfg: Config, model_path: Path | None = None):
        # Imported here because loading MediaPipe takes a moment.
        import mediapipe as mp
        from mediapipe.tasks.python import BaseOptions, vision

        self._mp = mp
        options = vision.HandLandmarkerOptions(
            base_options=BaseOptions(model_asset_path=str(model_path or ensure_model())),
            running_mode=vision.RunningMode.VIDEO,
            num_hands=1,
            min_hand_detection_confidence=cfg.min_detection_confidence,
            min_hand_presence_confidence=cfg.min_presence_confidence,
            min_tracking_confidence=cfg.min_tracking_confidence,
        )
        self._landmarker = vision.HandLandmarker.create_from_options(options)
        self._last_ts = -1

    def detect(self, frame_bgr: np.ndarray, timestamp_ms: int) -> Hand | None:
        """frame_bgr should already be mirrored (flipped left-right)."""
        timestamp_ms = max(timestamp_ms, self._last_ts + 1)  # must always increase
        self._last_ts = timestamp_ms
        rgb = cv2.cvtColor(frame_bgr, cv2.COLOR_BGR2RGB)
        image = self._mp.Image(image_format=self._mp.ImageFormat.SRGB, data=rgb)
        result = self._landmarker.detect_for_video(image, timestamp_ms)
        if not result.hand_landmarks:
            return None
        lms = result.hand_landmarks[0]
        points = np.array([[lm.x, lm.y] for lm in lms], dtype=float)
        h, w = frame_bgr.shape[:2]
        return Hand(points=points, aspect=w / h)

    def close(self) -> None:
        self._landmarker.close()
