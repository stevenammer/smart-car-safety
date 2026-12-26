"""NumberedHttpCar against the firmware's own safety.h, over real local HTTP."""
import contextlib
import ctypes
import http.server
import io
import pathlib
import shutil
import subprocess
import tempfile
import threading
import time
import unittest
from urllib.parse import parse_qs, urlparse

from carbridge.__main__ import main
from carbridge.controller import CarController
from carbridge.intents import Command, Intent
from carbridge.transport import HttpCar, NumberedHttpCar, TransportError

ROOT = pathlib.Path(__file__).resolve().parents[2]
SAFETY = next((p for p in (ROOT / "safety.h", ROOT / "improved/4_VideoCar_improved/safety.h") if p.exists()), None)
SHIM = '''#include "%s"
extern "C" {
Drive d;
void reset() { d = Drive(); }
uint32_t claim(uint32_t r) { return d.claim(r); }
int move(uint32_t s, uint32_t n, int v, uint32_t t) { return d.move(s, n, v, t); }
void stop(uint32_t s, uint32_t n) { d.stop(s, n); }
int poll(uint32_t t, int c) { return d.poll(t, c); }
int number(const char* t, uint32_t* o) { return parseNumber(t, o); }
}'''


class Car(http.server.BaseHTTPRequestHandler):
    """Same decisions as cmd_handler in the firmware, using the compiled safety.h."""
    gate = None
    seen = []

    def do_POST(self):
        q = {k: v[0] for k, v in parse_qs(urlparse(self.path).query).items()}
        Car.seen.append(q)
        code, body, now = 200, "", int(time.monotonic() * 1000) & 0xFFFFFFFF
        if q["var"] == "claim":
            body = str(Car.gate.claim(ctypes.c_uint32(4000000000 + len(Car.seen))) & 0xFFFFFFFF)
        elif q["var"] == "car":
            s, n = ctypes.c_uint32(), ctypes.c_uint32()
            ok = all(Car.gate.number(q.get(k, "").encode(), ctypes.byref(v)) for k, v in (("s", s), ("n", n)))
            if q["val"] == "5":
                Car.gate.stop(s if ok else 0, n)
            elif not (ok and Car.gate.move(s, n, int(q["val"]), ctypes.c_uint32(now))):
                code = 409
        self.send_response(code)
        self.send_header("Content-Length", str(len(body)))
        self.end_headers()
        self.wfile.write(body.encode())

    def log_message(self, *args):
        pass


@unittest.skipUnless(SAFETY and shutil.which("g++"), "needs safety.h and g++")
class NumberedCarTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.dir = tempfile.TemporaryDirectory()
        source = pathlib.Path(cls.dir.name, "shim.cpp")
        source.write_text(SHIM % SAFETY)
        subprocess.run(["g++", "-std=c++11", "-shared", "-fPIC", str(source), "-o", str(source.with_suffix(".so"))], check=True)
        Car.gate = ctypes.CDLL(str(source.with_suffix(".so")))
        cls.server = http.server.ThreadingHTTPServer(("127.0.0.1", 0), Car)
        threading.Thread(target=cls.server.serve_forever, daemon=True).start()
        cls.host = f"127.0.0.1:{cls.server.server_port}"

    @classmethod
    def tearDownClass(cls):
        cls.server.shutdown()
        cls.server.server_close()
        cls.dir.cleanup()

    def setUp(self):
        Car.gate.reset()
        Car.seen.clear()

    def moving(self):
        return Car.gate.poll(ctypes.c_uint32(int(time.monotonic() * 1000) & 0xFFFFFFFF), 1)

    def test_drives_then_stops(self):
        car = NumberedHttpCar(self.host)
        car.enable_motion()
        self.assertTrue(car.send(Command(Intent.LEFT, 300, 3)))
        self.assertEqual(self.moving(), 3)
        car.send(Command(Intent.STOP, 0, 0))
        self.assertEqual(self.moving(), 0)

    def test_a_long_run_keeps_moving_and_numbers_rise(self):
        control = CarController(NumberedHttpCar(self.host))
        control.enable_motion()
        control.run(Command(Intent.FORWARD, 900, 3))
        numbers = [int(q["n"]) for q in Car.seen if q["var"] == "car"]
        self.assertGreater(len(numbers), 3)
        self.assertEqual(numbers, list(range(1, len(numbers) + 1)))
        self.assertEqual(self.moving(), 0)

    def test_a_move_that_arrives_after_the_stop_is_refused(self):
        car = NumberedHttpCar(self.host)
        car.enable_motion()
        car.send(Command(Intent.FORWARD, 300, 3))
        car._number += 1  # number 2 is stuck in the network
        car.send(Command(Intent.STOP, 0, 0))
        with self.assertRaises(OSError):
            car._post("car", 1, s=car._session, n=2)
        self.assertEqual(self.moving(), 0)

    def test_a_second_controller_takes_over_and_the_first_is_disarmed(self):
        first, second = NumberedHttpCar(self.host), NumberedHttpCar(self.host)
        control = CarController(first)
        control.enable_motion()
        second.enable_motion()
        with self.assertRaises(TransportError):
            control.run(Command(Intent.FORWARD, 100, 3))
        self.assertFalse(first.motion_enabled)
        self.assertEqual(self.moving(), 0)

    def test_a_restarted_car_needs_motion_enabled_again(self):
        car = NumberedHttpCar(self.host)
        car.enable_motion()
        Car.gate.reset()
        with self.assertRaises(TransportError):
            car.send(Command(Intent.FORWARD, 100, 3))
        car.enable_motion()
        self.assertTrue(car.send(Command(Intent.FORWARD, 100, 3)))

    def test_older_unnumbered_client_can_stop_but_not_move(self):
        NumberedHttpCar(self.host).enable_motion()
        old = HttpCar(self.host)
        old.enable_motion()
        with self.assertRaises(TransportError):
            old.send(Command(Intent.FORWARD, 100, 3))
        self.assertTrue(old.send(Command(Intent.STOP, 0, 0)))

    def test_a_typo_never_touches_the_car(self):
        with contextlib.redirect_stderr(io.StringIO()):
            self.assertEqual(main(["--host", self.host, "--enable-motion", "--commands", "forward 100; wander"]), 2)
            self.assertEqual(Car.seen, [])
            self.assertEqual(main(["--host", self.host, "--enable-motion", "--commands", "forward 100; stop"]), 0)
        self.assertEqual(Car.seen[0]["var"], "claim")
        self.assertEqual(self.moving(), 0)

    def test_no_car_or_a_strange_reply_leaves_motion_off(self):
        car = NumberedHttpCar("127.0.0.1:9")
        with self.assertRaises(TransportError):
            car.enable_motion()
        self.assertFalse(car.motion_enabled)
        for reply in ("", "0", "-1", "abc", "4294967296"):
            car._post = lambda *a, reply=reply, **k: reply
            with self.assertRaises(TransportError):
                car.enable_motion()
            self.assertFalse(car.motion_enabled)


if __name__ == "__main__":
    unittest.main()
