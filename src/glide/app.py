"""The main loop: camera → hand tracking → gestures → controller."""

import logging
import time
from collections.abc import Callable
from typing import Protocol

import cv2
import numpy as np

from glide.controller import Controller
from glide.core.commands import Command
from glide.core.commands import CommandKind as K
from glide.core.engine import GestureEngine
from glide.core.hand import Hand
from glide.inbox import Inbox, Request
from glide.preview import Preview

log = logging.getLogger(__name__)

STATE_MESSAGES = {
    K.ENABLED: "Glide ON",
    K.DISABLED: "Glide OFF",
    K.DRAW_ON: "Drawing mode ON",
    K.DRAW_OFF: "Drawing mode OFF",
}


class FrameSource(Protocol):
    def next_frame(self, after: int) -> tuple[int, np.ndarray]: ...


class HandDetector(Protocol):
    def detect(self, mirrored_bgr: np.ndarray, timestamp_ms: int) -> Hand | None: ...


class StatusDisplay(Protocol):
    def show_state(self, enabled: bool, drawing: bool, preview: bool) -> None: ...


class GlideApp:
    def __init__(
        self,
        engine: GestureEngine,
        controller: Controller,
        camera: FrameSource,
        tracker: HandDetector,
        preview: Preview,
        inbox: Inbox,
        status: StatusDisplay | None = None,
        open_settings: Callable[[], None] | None = None,
    ):
        self.engine = engine
        self.controller = controller
        self.camera = camera
        self.tracker = tracker
        self.preview = preview
        self.inbox = inbox
        self.status = status
        self.open_settings = open_settings
        self._fps = 0.0
        self._last_frame = time.monotonic()

    def run(self) -> None:
        sequence = 0
        try:
            while True:
                sequence, frame = self.camera.next_frame(sequence)
                if not self.step(cv2.flip(frame, 1)):  # mirrored, so it moves like a mirror
                    return
        finally:
            self.shutdown()

    def step(self, frame: np.ndarray) -> bool:
        """Process one camera frame. Returns False when Glide should quit."""
        now = time.monotonic()
        self._fps = 0.9 * self._fps + 0.1 / max(now - self._last_frame, 1e-3)
        self._last_frame = now

        hand = self.tracker.detect(frame, int(now * 1000))
        self.engine.ink_area = self.preview.screen_area()
        requests = self.inbox.take()
        if Request.QUIT in requests:
            return False
        for command in self._handle(requests) + self.engine.update(hand, now):
            self._execute(command)

        if self.status:
            self.status.show_state(self.engine.enabled, self.engine.drawing, self.preview.visible)
        if self.preview.visible:
            return not self.preview.show(frame, hand, self.engine, self._fps)
        self.controller.pump_events()
        return True

    def shutdown(self) -> None:
        for command in self.engine.set_enabled(False):
            self._execute(command)
        self.controller.release_all()
        self.preview.close()

    def _handle(self, requests: set[Request]) -> list[Command]:
        engine = self.engine
        commands: list[Command] = []
        if Request.TOGGLE in requests:
            commands += engine.set_enabled(not engine.enabled)
        if Request.DRAW in requests:
            if engine.enabled:
                commands += engine.set_drawing(not engine.drawing)
            else:  # the shortcut turns Glide on straight into drawing mode
                commands += engine.set_enabled(True) + engine.set_drawing(True)
        if Request.PREVIEW in requests:
            self.preview.toggle()
        if Request.SETTINGS in requests and self.open_settings:
            self.open_settings()
        return commands

    def _execute(self, command: Command) -> None:
        if message := STATE_MESSAGES.get(command.kind):
            log.info(message)
        self.controller.execute(command)
