"""Timed execution that refreshes the short transport safety lease."""
from __future__ import annotations

import time

from .gate import SafetyGate
from .intents import Command, Intent, validate_command
from .transport import CarTransport, SAFETY_LEASE_MS, TransportError


class CarController:
    def __init__(self, car: CarTransport, *, gate: SafetyGate | None = None) -> None:
        self.car = car
        self.gate = gate or SafetyGate()
        self._seq = 0

    @staticmethod
    def _now_ms() -> int:
        return int(time.monotonic() * 1000)

    def _armed(self) -> bool:
        """Linked is not enough: a link that blinked is back, but the car must have stayed armed."""
        return getattr(self.car, "connected", True) and self.car.motion_enabled

    def enable_motion(self) -> None:
        # The car goes first: if it refuses, the gate stays disarmed too.
        self.car.enable_motion()
        now_ms = self._now_ms()
        if self._armed():
            self.gate.reconnect(now_ms)
            self.gate.enable(now_ms)
        else:
            self.gate.disconnect(now_ms)

    def _send(self, command: Command) -> None:
        """Send once. Any sign of a lost link disarms the gate until someone enables motion again."""
        try:
            self.car.send(command)
        except TransportError:
            self.gate.disconnect(self._now_ms())
            raise
        if not self._armed():
            self.gate.disconnect(self._now_ms())

    def _send_gated(self, source: Command, now_ms: int, duration_ms: int) -> None:
        if not self._armed():  # The link may have dropped and come back since the last send.
            self.gate.disconnect(now_ms)
        self._seq += 1
        self.gate.handle({
            "intent": source.intent.value,
            "speed": source.speed / 8,
            "duration_ms": duration_ms,
            "seq": self._seq,
        }, now_ms)
        state = self.gate.motor_state()
        if state["moving"]:
            self._send(Command(Intent(state["intent"]), duration_ms, source.speed))
        else:
            self._send(Command(Intent.STOP, 0, 0))

    def run(self, command: Command) -> None:
        command = validate_command(command)
        if not command.is_motion:
            self._send_gated(command, self._now_ms(), 0)
            return
        end = time.monotonic() + command.duration_ms / 1000
        try:
            while time.monotonic() < end:
                if not self._armed():
                    raise TransportError("motion is off: the link dropped or was never armed; enable motion again")
                remaining_ms = max(1, int((end - time.monotonic()) * 1000))
                self._send_gated(command, self._now_ms(), remaining_ms)
                time.sleep(min(SAFETY_LEASE_MS / 2000, max(0, end - time.monotonic())))
        finally:
            self._send_gated(Command(Intent.STOP, 0, 0), self._now_ms(), 0)
