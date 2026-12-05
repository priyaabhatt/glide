from dataclasses import dataclass
from enum import StrEnum


class CommandKind(StrEnum):
    MOVE = "move"
    MOUSE_DOWN = "mouse_down"
    MOUSE_UP = "mouse_up"
    CLICK = "click"
    RIGHT_CLICK = "right_click"
    SCROLL = "scroll"

    MAXIMIZE = "maximize"
    MINIMIZE = "minimize"

    PEN = "pen"
    PEN_HIDE = "pen_hide"
    STROKE_START = "stroke_start"
    STROKE_POINT = "stroke_point"
    STROKE_END = "stroke_end"
    UNDO = "undo"
    CLEAR = "clear"

    ENABLED = "enabled"
    DISABLED = "disabled"
    DRAW_ON = "draw_on"
    DRAW_OFF = "draw_off"


@dataclass(frozen=True, slots=True)
class Command:
    """Something for the controller to do. x, y are in screen points;
    amount is scroll lines (positive = up)."""

    kind: CommandKind
    x: float = 0.0
    y: float = 0.0
    amount: int = 0
