from __future__ import annotations

import random
import time
import unittest
from unittest.mock import patch

from carbridge import Command, FakeCar, HttpCar, Intent, IntentError, TransportError, parse_text_intent, suggest_intent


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
