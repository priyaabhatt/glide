"""Finds the hand in each camera frame with MediaPipe Hand Landmarker."""

import hashlib
import logging
import os
import ssl
import sys
import tempfile
import urllib.request
from pathlib import Path
from types import TracebackType

import certifi
import cv2
import numpy as np

from glide.config import Config
from glide.core.hand import Hand

log = logging.getLogger(__name__)

# Pinned so the download can be verified: version 1 of the float16 model.
MODEL_URL = (
    "https://storage.googleapis.com/mediapipe-models/hand_landmarker/hand_landmarker/float16/1/hand_landmarker.task"
)
MODEL_SHA256 = "fbc2a30080c3c557093b5ddfc334698132eb341044ccee322ccf8bcf3607cde1"
MODEL_MAX_BYTES = 32 * 1024 * 1024


class ModelError(RuntimeError):
    pass


def _cache_dir() -> Path:
    if sys.platform == "darwin":
        return Path.home() / "Library" / "Caches" / "Glide"
    return Path(os.environ.get("XDG_CACHE_HOME", Path.home() / ".cache")) / "glide"


def _sha256(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as file:
        for block in iter(lambda: file.read(1 << 20), b""):
            digest.update(block)
    return digest.hexdigest()


def _download(url: str, destination: Path) -> None:
    if not url.startswith("https://"):
        raise ModelError(f"Refusing to download the model over a non-https URL: {url}")
    context = ssl.create_default_context(cafile=certifi.where())
    fd, temporary = tempfile.mkstemp(dir=destination.parent, suffix=".part")
    try:
        with os.fdopen(fd, "wb") as out, urllib.request.urlopen(url, context=context, timeout=60) as response:  # noqa: S310 - pinned https URL
            received = 0
            while block := response.read(1 << 20):
                received += len(block)
                if received > MODEL_MAX_BYTES:
                    raise ModelError("The model download is larger than expected.")
                out.write(block)
        if _sha256(Path(temporary)) != MODEL_SHA256:
            raise ModelError("The downloaded model doesn't match its expected checksum.")
        os.replace(temporary, destination)
    finally:
        Path(temporary).unlink(missing_ok=True)


def ensure_model() -> Path:
    """The verified hand model, downloaded (about 8 MB) on first use."""
    path = _cache_dir() / "hand_landmarker.task"
    if path.exists() and _sha256(path) == MODEL_SHA256:
        return path
    path.parent.mkdir(parents=True, exist_ok=True)
    log.info("Downloading the hand-tracking model (about 8 MB, first run only)…")
    _download(MODEL_URL, path)
    return path


class HandTracker:
    def __init__(self, cfg: Config, model_path: Path | None = None):
        # Imported here: loading MediaPipe takes a moment.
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
        self._last_timestamp = -1

    def __enter__(self) -> "HandTracker":
        return self

    def __exit__(
        self, kind: type[BaseException] | None, error: BaseException | None, trace: TracebackType | None
    ) -> None:
        self._landmarker.close()

    def detect(self, mirrored_bgr: np.ndarray, timestamp_ms: int) -> Hand | None:
        # MediaPipe requires strictly increasing timestamps.
        timestamp_ms = max(timestamp_ms, self._last_timestamp + 1)
        self._last_timestamp = timestamp_ms
        image = self._mp.Image(
            image_format=self._mp.ImageFormat.SRGB, data=cv2.cvtColor(mirrored_bgr, cv2.COLOR_BGR2RGB)
        )
        result = self._landmarker.detect_for_video(image, timestamp_ms)
        if not result.hand_landmarks:
            return None
        points = np.array([[landmark.x, landmark.y] for landmark in result.hand_landmarks[0]])
        height, width = mirrored_bgr.shape[:2]
        return Hand(points=points, aspect=width / height)
