from __future__ import annotations

import random
import time
import unittest
from unittest.mock import patch

from carbridge import (Command, FakeCar, HttpCar, Intent, IntentError, SafetyGate,
                       TransportError, parse_text_intent, suggest_intent)


class SafetyGateTests(unittest.TestCase):
    def command(self, **overrides):
        command = {"intent": "forward", "speed": .5, "duration_ms": 100, "seq": 1}
        command.update(overrides)
        return command

    def test_starts_stopped_and_requires_enable(self):
        gate = SafetyGate()
        self.assertEqual(gate.motor_state(), {"moving": False, "intent": "stop", "speed": 0})
        gate.handle(self.command(), 0)
        self.assertFalse(gate.motor_state()["moving"])
        gate.enable(1)
        gate.handle(self.command(), 1)
        self.assertEqual(gate.motor_state(), {"moving": True, "intent": "forward", "speed": .5})

    def test_deadlines_are_inclusive_and_rejections_do_not_refresh(self):
        gate = SafetyGate()
        gate.enable(0)
        gate.handle(self.command(duration_ms=900), 0)
        gate.handle(self.command(seq=1, duration_ms=900), 499)  # replay
        gate.tick(500)
        self.assertFalse(gate.motor_state()["moving"])
        gate.handle(self.command(seq=2, duration_ms=100), 600)
        gate.tick(700)
        self.assertFalse(gate.motor_state()["moving"])

    def test_invalid_values_do_not_move_or_raise(self):
        gate = SafetyGate()
        gate.enable(0)
        for bad in (
            self.command(speed=True), self.command(speed=float("nan")),
            self.command(duration_ms=True), self.command(seq=True),
            self.command(intent="fly"), self.command(intent=[]), {"intent": "forward"},
        ):
            gate.handle(bad, 0)
            self.assertFalse(gate.motor_state()["moving"])

    def test_disconnect_reconnect_and_sequence_watermark(self):
        gate = SafetyGate()
        gate.enable(0)
        gate.handle(self.command(seq=8), 0)
        gate.disconnect(1)
        self.assertFalse(gate.motor_state()["moving"])
        gate.reconnect(2)
        gate.handle(self.command(seq=9), 2)
        self.assertFalse(gate.motor_state()["moving"])
        gate.enable(3)
        gate.handle(self.command(seq=8), 3)
        self.assertFalse(gate.motor_state()["moving"])
        gate.handle(self.command(seq=9), 3)
        self.assertTrue(gate.motor_state()["moving"])

    def test_stop_overrides_everything_without_lowering_sequence(self):
        gate = SafetyGate()
        gate.enable(0)
        gate.handle(self.command(seq=5), 0)
        gate.handle({"intent": "stop", "seq": 1}, 1)
        self.assertEqual(gate.motor_state(), {"moving": False, "intent": "stop", "speed": 0})
        gate.handle(self.command(seq=5), 2)
        self.assertFalse(gate.motor_state()["moving"])


class IntentTests(unittest.TestCase):
    def test_narrow_text_grammar(self):
        self.assertEqual(parse_text_intent("forward 100 speed 3"), Command(Intent.FORWARD, 100, 3))
        self.assertEqual(parse_text_intent("stop"), Command(Intent.STOP, 0, 0))
        for bad in ("go forward", "forward", "forward 1 now", "forward 1501", "stop 1", "back 10 speed 9"):
            with self.assertRaises(IntentError):
                parse_text_intent(bad)

    def test_suggestion_uses_same_validator(self):
        self.assertEqual(suggest_intent("whatever", lambda _: {"intent": "left", "duration_ms": 20, "speed": 1}).intent, Intent.LEFT)
        with self.assertRaises(IntentError):
            suggest_intent("whatever", lambda _: {"intent": "fly", "duration_ms": 20, "speed": 1})


class FakeCarTests(unittest.TestCase):
    def test_gate_stop_disconnect_and_reconnect(self):
        car = FakeCar()
        with self.assertRaises(TransportError):
            car.send(Command(Intent.FORWARD, 100, 2))
        car.send(Command(Intent.STOP, 0, 0))
        car.enable_motion()
        car.send(Command(Intent.FORWARD, 100, 2))
        car.disconnect()
        self.assertEqual(car.state().intent, Intent.STOP)
        car.reconnect()
        with self.assertRaises(TransportError):
            car.send(Command(Intent.FORWARD, 100, 2))

    def test_fuzz_car_stops_within_500ms_of_last_valid_command(self):
        rng = random.Random(734)
        car = FakeCar(drop_rate=.35, seed=91)
        car.enable_motion()
        for _ in range(150):
            intent = rng.choice([Intent.FORWARD, Intent.BACK, Intent.LEFT, Intent.RIGHT])
            car.send(Command(intent, rng.randint(1, 1500), rng.randint(1, 8)))
            time.sleep(rng.random() * .003)
        # Do not poll state: the simulator's independent dead-man timer is the
        # assertion that a silent host can't leave the motors active.
        time.sleep(.5)
        self.assertEqual(car.current.intent, Intent.STOP)


class HttpCarTests(unittest.TestCase):
    def test_firmware_endpoint_and_header_without_network(self):
        seen = []
        class Response:
            status = 200
            def __enter__(self): return self
            def __exit__(self, *args): return False
        def fake_open(request, timeout):
            seen.append((request.full_url, request.get_header("X-car"), timeout))
            return Response()
        car = HttpCar("192.168.4.1")
        car.enable_motion()
        with patch("carbridge.transport.urlopen", fake_open):
            car.send(Command(Intent.RIGHT, 10, 6))
            car.send(Command(Intent.STOP, 0, 0))
        self.assertEqual(seen[0][0], "http://192.168.4.1/control?var=speed&val=6")
        self.assertEqual(seen[1][0], "http://192.168.4.1/control?var=car&val=4")
        self.assertEqual(seen[2][0], "http://192.168.4.1/control?var=car&val=5")
        self.assertTrue(all(header == "1" for _, header, _ in seen))


if __name__ == "__main__":
    unittest.main()
