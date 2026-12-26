"""The deliberately small command language accepted by carbridge."""

from __future__ import annotations

from dataclasses import dataclass
from enum import Enum
import re
from typing import Any, Callable, Mapping

MAX_DURATION_MS = 1500
DEFAULT_SPEED = 5


class Intent(str, Enum):
    FORWARD = "forward"
    BACK = "back"
    LEFT = "left"
    RIGHT = "right"
    STOP = "stop"


class IntentError(ValueError):
    """Raised when input is not one precise, safe car command."""


@dataclass(frozen=True, slots=True)
class Command:
    intent: Intent
    duration_ms: int = 0
    speed: int = DEFAULT_SPEED

    @property
    def is_motion(self) -> bool:
        return self.intent is not Intent.STOP


def validate_command(value: Command | Mapping[str, Any]) -> Command:
    """Return a safe typed command, rejecting coercion and unknown fields."""
    if isinstance(value, Command):
        command = value
    elif isinstance(value, Mapping):
        if set(value) != {"intent", "duration_ms", "speed"}:
            raise IntentError("command must contain only intent, duration_ms, and speed")
        try:
            intent = value["intent"] if isinstance(value["intent"], Intent) else Intent(value["intent"])
        except (KeyError, TypeError, ValueError) as exc:
            raise IntentError("unknown intent") from exc
        command = Command(intent, value["duration_ms"], value["speed"])
    else:
        raise IntentError("command must be a Command or a complete mapping")

    if type(command.duration_ms) is not int or not 0 <= command.duration_ms <= MAX_DURATION_MS:
        raise IntentError(f"duration_ms must be an integer from 0 to {MAX_DURATION_MS}")
    if type(command.speed) is not int or not 0 <= command.speed <= 8:
        raise IntentError("speed must be an integer from 0 to 8")
    if command.intent is Intent.STOP:
        if command.duration_ms != 0:
            raise IntentError("stop must have duration_ms 0")
    elif command.duration_ms == 0 or command.speed == 0:
        raise IntentError("movement needs a positive duration and speed")
    return command


_MOTION = re.compile(r"^(forward|back|left|right) ([0-9]+)(?: speed ([0-9]+))?$")


def parse_text_intent(text: str) -> Command:
    """Parse only ``forward 250 speed 5`` or ``stop``. No guessing."""
    if not isinstance(text, str):
        raise IntentError("intent text must be a string")
    if text == "stop":
        return Command(Intent.STOP, 0, 0)
    match = _MOTION.fullmatch(text)
    if not match:
        raise IntentError("use exactly: forward|back|left|right <milliseconds> [speed <1-8>], or stop")
    intent, duration, speed = match.groups()
    return validate_command(Command(Intent(intent), int(duration), int(speed or DEFAULT_SPEED)))


def suggest_intent(text: str, suggester: Callable[[str], Command | Mapping[str, Any] | str]) -> Command:
    """Accept an optional local-model suggestion only after normal validation.

    A string suggestion uses the same narrow grammar as user text. A structured
    suggestion must be complete, so a model cannot silently inherit defaults.
    """
    suggested = suggester(text)
    return parse_text_intent(suggested) if isinstance(suggested, str) else validate_command(suggested)
