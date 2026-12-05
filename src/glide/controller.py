import logging
from typing import Protocol

from glide.core.commands import Command
from glide.core.commands import CommandKind as K

log = logging.getLogger(__name__)


class Controller(Protocol):
    """Carries out commands on the computer."""

    def execute(self, command: Command) -> None: ...

    def release_all(self) -> None:
        """Let go of any mouse button still held."""
        ...

    def pump_events(self) -> None:
        """Let the OS handle pending window and menu events."""
        ...

    def apply_settings(self) -> None: ...


class DryRunController:
    """Logs commands instead of carrying them out."""

    _CONTINUOUS = frozenset({K.MOVE, K.PEN, K.STROKE_POINT})

    def execute(self, command: Command) -> None:
        if command.kind not in self._CONTINUOUS:
            log.info("[dry run] %s x=%.0f y=%.0f amount=%d", command.kind, command.x, command.y, command.amount)

    def release_all(self) -> None:
        pass

    def pump_events(self) -> None:
        pass

    def apply_settings(self) -> None:
        pass
