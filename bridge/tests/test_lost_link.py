import io
import time
import unittest
from unittest import mock
from urllib.error import URLError

from carbridge.controller import CarController
from carbridge.intents import Command, Intent
from carbridge.transport import FakeCar, HttpCar, TransportError

GO = Command(Intent.FORWARD, 60, 3)


class LostLink(unittest.TestCase):
    def armed(self, car):
        control = CarController(car)
        control.enable_motion()
        return control

    def test_a_drop_disarms_and_reconnecting_alone_does_not_rearm(self):
        car = FakeCar(log=io.StringIO())
        control = self.armed(car)
        control.run(GO)
        car.disconnect()
        with self.assertRaises(TransportError):
            control.run(GO)
        car.connected = True  # the link comes back by itself
        car.motion_enabled = True
        with mock.patch.object(car, "send", wraps=car.send) as send:
            control.run(GO)
        self.assertTrue(send.call_args_list)
        self.assertTrue(all(c.args[0].intent is Intent.STOP for c in send.call_args_list), "moved without a person re-enabling")
        control.enable_motion()
        with mock.patch.object(car, "send", wraps=car.send) as send:
            control.run(GO)
        self.assertTrue(any(c.args[0].is_motion for c in send.call_args_list))

    def test_a_stop_that_never_arrived_also_disarms(self):
        car = HttpCar("car.test", log=io.StringIO())
        control = self.armed(car)
        with mock.patch("carbridge.transport.urlopen", side_effect=URLError("down")):
            control.run(Command(Intent.STOP, 0, 0))
        self.assertFalse(control.gate._enabled)

    def test_an_error_reply_from_the_car_disarms(self):
        car = HttpCar("car.test", log=io.StringIO())
        control = self.armed(car)
        with mock.patch.object(car, "_post", side_effect=TransportError("firmware returned HTTP 500")):
            with self.assertRaises(TransportError):
                control.run(GO)
        self.assertFalse(control.gate._enabled)

    def test_a_car_that_refuses_to_arm_leaves_the_gate_off(self):
        car = FakeCar(log=io.StringIO())
        control = CarController(car)
        with mock.patch.object(car, "enable_motion", side_effect=TransportError("no")):
            with self.assertRaises(TransportError):
                control.enable_motion()
        self.assertFalse(control.gate._enabled)

    def test_a_timer_that_wakes_early_still_stops_the_car(self):
        car = FakeCar(log=io.StringIO())
        car.enable_motion()
        car.send(Command(Intent.FORWARD, 200, 3))
        car._timer.cancel()
        car._expire(car._deadline)  # early wake-up
        self.assertTrue(car.current.is_motion)
        time.sleep(0.35)
        self.assertFalse(car.current.is_motion)  # read directly: state() would hide the fault

    def test_the_link_coming_back_alone_does_not_allow_motion(self):
        car = FakeCar(log=io.StringIO())
        car.enable_motion()
        car.disconnect()
        car.connected = True
        with self.assertRaises(TransportError):
            car.send(GO)


if __name__ == "__main__":
    unittest.main()
