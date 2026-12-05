import threading
from enum import Enum


class Request(Enum):
    TOGGLE = "toggle"
    DRAW = "draw"
    PREVIEW = "preview"
    SETTINGS = "settings"
    QUIT = "quit"


class Inbox:
    """Requests from the menu bar and keyboard shortcuts (which run on other
    threads), collected for the main loop."""

    def __init__(self) -> None:
        self._lock = threading.Lock()
        self._requests: set[Request] = set()

    def post(self, request: Request) -> None:
        with self._lock:
            self._requests.add(request)

    def take(self) -> set[Request]:
        with self._lock:
            requests, self._requests = self._requests, set()
        return requests
