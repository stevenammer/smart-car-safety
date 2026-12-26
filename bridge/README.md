# Robot car bridge

`carbridge` is a small Python 3 standard-library endpoint layer for the ESP32 car. It takes only typed commands: `forward`, `back`, `left`, `right`, and `stop`.

```bash
python3 -m carbridge --fake "forward 500; left 300; stop"
python3 -m carbridge --host 192.168.4.1 --enable-motion --commands "forward 500; stop"
```

The real-car command prints a wheels-off-ground warning and can't run without `--enable-motion`. It uses the improved firmware contract: `POST /control?var=claim&val=1` returns a session number, then `POST /control?var=car&val=1..5&s=SESSION&n=NUMBER` and `POST /control?var=speed&val=0..8`, each with `X-Car: 1`.

## Safety limits

- Motion starts disabled. `stop` is accepted even while disabled.
- Durations are integers from 1 to 1500 ms. Speeds are integers 1 to 8. `stop` is exactly zero duration.
- Each movement command has a 400 ms dead-man lease. `CarController` refreshes it while an intent is running, and always sends a stop in `finally`.
- Reconnecting leaves motion disabled. Neither transport replays an earlier movement.
- Every command goes through `SafetyGate` first. It refuses bad numbers (infinities, booleans, text, huge integers), repeated or old sequence numbers, and anything after 500 ms of silence.
- A link that drops, even if it comes back between two commands, disarms the car. Someone has to enable motion again, and `run` raises an error so it isn't silent.
- Speed 0 counts as a stop.
- Enabling motion on a real car claims it (`NumberedHttpCar`). The car then refuses a move that is repeated, older than one it has already seen, or from an earlier claim. Anyone's stop always works. A dropped link or a restart ends the claim.
- **Known gaps:** if a stop is lost, a move the car hasn't seen yet can still run for up to 500 ms. There is no password, so anyone on the car's network can claim it. None of this has been tried on a physical car.
- `HttpCar` is the older, unnumbered client. Firmware with claims refuses its moves and accepts its stops.
- `parse_text_intent` accepts only `forward 500`, optionally `speed 1` through `speed 8`, or `stop`. It won't infer intent from ordinary language. `suggest_intent` can connect a local model, but validates its output through the same rules.
- `FakeCar` is the only test endpoint. Tests never use a real device or network.

Every transport records timestamped command outcomes in memory. Pass a text file object as `log=` to write JSON Lines for later training analysis, borrowing only that general logging idea from Intel OpenBot.

Run tests with `python3 -m unittest discover -v`.
