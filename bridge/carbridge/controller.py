"""Timed execution that refreshes the short transport safety lease."""
from __future__ import annotations

import time

from .intents import Command, Intent, validate_command
from .transport import CarTransport, SAFETY_LEASE_MS


class CarController:
    def __init__(self, car: CarTransport) -> None:
        self.car = car

    def run(self, command: Command) -> None:
        command = validate_command(command)
        if not command.is_motion:
            self.car.send(command)
            return
        end = time.monotonic() + command.duration_ms / 1000
        try:
            while time.monotonic() < end:
                self.car.send(command)
                time.sleep(min(SAFETY_LEASE_MS / 2000, max(0, end - time.monotonic())))
        finally:
            self.car.send(Command(Intent.STOP, 0, 0))
