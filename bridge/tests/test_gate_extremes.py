import unittest

from carbridge.gate import SafetyGate


class GateExtremes(unittest.TestCase):
    def test_absurd_speeds_never_raise_or_change_motion(self):
        for speed in (10**400, -10**400, float("nan"), float("inf"), float("-inf")):
            with self.subTest(speed=str(speed)[:8]):
                gate = SafetyGate()
                gate.enable(0)
                gate.handle({"intent": "left", "speed": 0.5, "duration_ms": 400, "seq": 1}, 0)
                before = gate.motor_state()
                gate.handle({"intent": "forward", "speed": speed, "duration_ms": 400, "seq": 2}, 10)
                self.assertEqual(gate.motor_state(), before)

    def test_zero_speed_stops_and_is_never_reported_as_moving(self):
        gate = SafetyGate()
        gate.enable(0)
        gate.handle({"intent": "left", "speed": 0.5, "duration_ms": 400, "seq": 1}, 0)
        gate.handle({"intent": "left", "speed": 0, "duration_ms": 400, "seq": 2}, 10)
        self.assertEqual(gate.motor_state(), {"moving": False, "intent": "stop", "speed": 0})


if __name__ == "__main__":
    unittest.main()
