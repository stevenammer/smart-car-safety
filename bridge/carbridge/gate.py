"""A deterministic, transport-independent safety gate for car commands."""

from __future__ import annotations

from collections.abc import Mapping
from typing import Any


_MOTION_INTENTS = frozenset({"forward", "back", "left", "right"})
_STOPPED = {"moving": False, "intent": "stop", "speed": 0}


class SafetyGate:
    """Validate and lease motion without owning time, I/O, or a transport.

    The caller supplies a monotonically increasing millisecond time value to
    every operation.  This makes the state machine straightforward to test and
    prevents it from silently doing work in a background thread.
    """

    def __init__(self) -> None:
        self._enabled = False
        self._connected = True
        self._highest_seq: int | None = None
        self._state = _STOPPED.copy()
        self._motion_deadline: int | None = None
        self._refresh_deadline: int | None = None

    def enable(self, now_ms: int) -> None:
        """Arm motion only while connected."""
        self.tick(now_ms)
        if self._connected:
            self._enabled = True

    def handle(self, command: Any, now_ms: int) -> None:
        """Apply one command, never raising for untrusted input."""
        self.tick(now_ms)
        if self._is_stop(command):
            # A stop is deliberately useful even when the rest of its payload
            # is corrupt or replayed.  A well-formed newer sequence can still
            # advance the replay watermark; an old one can never move it back.
            seq = command.get("seq") if isinstance(command, Mapping) else None
            if self._valid_int(seq) and (self._highest_seq is None or seq > self._highest_seq):
                self._highest_seq = seq
            self._stop()
            return

        parsed = self._parse_motion(command)
        if parsed is None:
            return
        intent, speed, duration_ms, seq = parsed
        if self._highest_seq is not None and seq <= self._highest_seq:
            return
        if not self._enabled or not self._connected:
            return
        self._highest_seq = seq
        if speed == 0:  # A valid command to go nowhere is a stop.
            self._stop()
            return
        self._state = {"moving": True, "intent": intent, "speed": speed}
        self._motion_deadline = now_ms + duration_ms
        self._refresh_deadline = now_ms + 500

    def tick(self, now_ms: int) -> None:
        """Expire active motion at either inclusive deadline."""
        if (not self._connected or
                (self._motion_deadline is not None and now_ms >= self._motion_deadline) or
                (self._refresh_deadline is not None and now_ms >= self._refresh_deadline)):
            self._stop()

    def disconnect(self, now_ms: int) -> None:
        self.tick(now_ms)
        self._connected = False
        self._enabled = False
        self._stop()

    def reconnect(self, now_ms: int) -> None:
        self.tick(now_ms)
        self._connected = True
        self._enabled = False
        self._stop()

    def motor_state(self) -> dict[str, bool | str | float | int]:
        """Return a copy, so callers cannot mutate the gate's state."""
        return self._state.copy()

    @staticmethod
    def _valid_int(value: Any) -> bool:
        return type(value) is int

    @staticmethod
    def _is_stop(command: Any) -> bool:
        return isinstance(command, Mapping) and command.get("intent") == "stop"

    def _parse_motion(self, command: Any) -> tuple[str, float | int, int, int] | None:
        if not isinstance(command, Mapping) or set(command) != {"intent", "speed", "duration_ms", "seq"}:
            return None
        intent = command.get("intent")
        speed = command.get("speed")
        duration_ms = command.get("duration_ms")
        seq = command.get("seq")
        if type(intent) is not str or intent not in _MOTION_INTENTS or type(speed) not in (int, float):
            return None
        # NaN and infinities fail this too; math.isfinite would raise on huge ints.
        if not 0 <= speed <= 1:
            return None
        if not (self._valid_int(duration_ms) and 1 <= duration_ms <= 1500 and self._valid_int(seq)):
            return None
        return intent, speed, duration_ms, seq

    def _stop(self) -> None:
        self._state = _STOPPED.copy()
        self._motion_deadline = None
        self._refresh_deadline = None
