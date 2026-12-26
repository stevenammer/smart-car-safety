"""Replaceable car transports. They never interpret free-form text."""

from __future__ import annotations

from abc import ABC, abstractmethod
from dataclasses import asdict, dataclass
import json
import random
import threading
import time
from typing import TextIO
from urllib.error import URLError
from urllib.parse import urlencode
from urllib.request import Request, urlopen

from .intents import Command, Intent, validate_command

SAFETY_LEASE_MS = 400
_FIRMWARE_VALUES = {Intent.FORWARD: 1, Intent.BACK: 2, Intent.LEFT: 3, Intent.RIGHT: 4, Intent.STOP: 5}


class TransportError(RuntimeError):
    pass


@dataclass(frozen=True, slots=True)
class CommandLog:
    timestamp: float
    command: Command
    outcome: str


class CarTransport(ABC):
    """An endpoint that accepts typed commands and has an explicit arming step."""

    def __init__(self, log: TextIO | None = None) -> None:
        self.motion_enabled = False
        self.history: list[CommandLog] = []
        self._log = log

    def _record(self, command: Command, outcome: str) -> None:
        entry = CommandLog(time.monotonic(), command, outcome)
        self.history.append(entry)
        if self._log:
            self._log.write(json.dumps({"timestamp": entry.timestamp, "command": asdict(command), "outcome": outcome}) + "\n")
            self._log.flush()

    def enable_motion(self) -> None:
        self.motion_enabled = True

    def disable_motion(self) -> None:
        self.motion_enabled = False
        self.send(Command(Intent.STOP, 0, 0))

    @abstractmethod
    def send(self, command: Command) -> bool:
        """Send a validated command. Returns False only for a simulated drop."""


class FakeCar(CarTransport):
    """In-memory simulator with optional delay, packet loss, and disconnects.

    Motion has a 400 ms dead-man lease. A caller keeping a direction active must
    refresh it. This makes a lost laptop or dropped final stop fail safe.
    """

    def __init__(self, *, latency_ms: int = 0, drop_rate: float = 0.0,
                 connected: bool = True, seed: int | None = None, log: TextIO | None = None) -> None:
        super().__init__(log)
        if latency_ms < 0 or not 0 <= drop_rate <= 1:
            raise ValueError("latency_ms must be non-negative and drop_rate must be 0..1")
        self.latency_ms, self.drop_rate, self.connected = latency_ms, drop_rate, connected
        self._rng = random.Random(seed)
        self.current = Command(Intent.STOP, 0, 0)
        self._deadline = 0.0
        self._lock = threading.RLock()
        self._timer: threading.Timer | None = None

    def reconnect(self) -> None:
        with self._lock:
            self.connected = True
            self.motion_enabled = False  # reconnect never re-arms the car
            self._stop_locked("reconnected-stopped")

    def disconnect(self) -> None:
        with self._lock:
            self.connected = False
            self.motion_enabled = False  # A link that comes back needs a person to turn motion on again.
            self._stop_locked("disconnected-stopped")

    def _stop_locked(self, outcome: str) -> None:
        if self._timer is not None:
            self._timer.cancel()
            self._timer = None
        self.current = Command(Intent.STOP, 0, 0)
        self._deadline = 0.0
        self._record(self.current, outcome)

    def _expire(self, deadline: float) -> None:
        with self._lock:
            if not self.current.is_motion or self._deadline != deadline:
                return
            left = deadline - time.monotonic()
            if left <= 0:
                self._stop_locked("lease-expired")
            else:  # Woke early: without another timer the car would keep moving.
                self._start_timer(left, deadline)

    def _start_timer(self, seconds: float, deadline: float) -> None:
        self._timer = threading.Timer(seconds, self._expire, (deadline,))
        self._timer.daemon = True
        self._timer.start()

    def state(self) -> Command:
        with self._lock:
            if self.current.is_motion and time.monotonic() >= self._deadline:
                self._stop_locked("lease-expired")
            return self.current

    def send(self, command: Command) -> bool:
        command = validate_command(command)
        if self.latency_ms:
            time.sleep(self.latency_ms / 1000)
        with self._lock:
            if command.intent is Intent.STOP:
                self._stop_locked("stopped")
                return True
            if not self.motion_enabled:
                self._record(command, "rejected-motion-disabled")
                raise TransportError("motion is disabled; call enable_motion() first")
            if not self.connected:
                self._stop_locked("disconnected-stopped")
                raise TransportError("fake car is disconnected")
            if self._rng.random() < self.drop_rate:
                self._record(command, "dropped")
                return False
            self.current = command
            self._deadline = time.monotonic() + min(command.duration_ms, SAFETY_LEASE_MS) / 1000
            if self._timer is not None:
                self._timer.cancel()
            self._start_timer(max(0, self._deadline - time.monotonic()), self._deadline)
            self._record(command, "accepted")
            return True


class HttpCar(CarTransport):
    """Client for the improved firmware's POST /control endpoint.

    This intentionally has no discovery or reconnect replay. An operator must
    explicitly re-enable motion after any connection failure or reconnect.
    """

    def __init__(self, host: str, *, timeout: float = 1.0, log: TextIO | None = None) -> None:
        super().__init__(log)
        if not host or "/" in host.strip("/"):
            raise ValueError("host must be a bare hostname or IP address")
        self.host, self.timeout, self.connected = host, timeout, True

    def reconnect(self) -> None:
        self.connected = True
        self.motion_enabled = False

    def _post(self, name: str, value: int) -> None:
        query = urlencode({"var": name, "val": value})
        request = Request(f"http://{self.host}/control?{query}", method="POST", headers={"X-Car": "1"})
        with urlopen(request, timeout=self.timeout) as response:  # nosec B310: caller explicitly opts into a LAN host
            if not 200 <= response.status < 300:
                raise TransportError(f"firmware returned HTTP {response.status}")

    def send(self, command: Command) -> bool:
        command = validate_command(command)
        if command.is_motion and not self.motion_enabled:
            self._record(command, "rejected-motion-disabled")
            raise TransportError("motion is disabled; call enable_motion() first")
        try:
            # Firmware speed is explicitly 0..8, then direction is 1..5.
            if command.is_motion:
                self._post("speed", command.speed)
            self._post("car", _FIRMWARE_VALUES[command.intent])
        except (URLError, OSError, TimeoutError) as exc:
            self.connected = False
            self.motion_enabled = False
            if command.intent is Intent.STOP:
                self._record(command, "connection-failed-stop-accepted")
                return False
            self._record(command, "connection-failed-stopped")
            raise TransportError("car connection failed; motion remains disabled") from exc
        self._record(command, "accepted")
        return True
