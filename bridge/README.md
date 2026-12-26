# Robot car bridge

`carbridge` is a small Python 3 standard-library endpoint layer for the ESP32 car. It takes only typed commands: `forward`, `back`, `left`, `right`, and `stop`.

```bash
python3 -m carbridge --fake "forward 500; left 300; stop"
python3 -m carbridge --host 192.168.4.1 --enable-motion --commands "forward 500; stop"
```

The real-car command prints a wheels-off-ground warning and can't run without `--enable-motion`. It uses the improved firmware contract: `POST /control?var=car&val=1..5` and `POST /control?var=speed&val=0..8`, each with `X-Car: 1`.

## Safety limits

- Motion starts disabled. `stop` is accepted even while disabled.
- Durations are integers from 1 to 1500 ms. Speeds are integers 1 to 8. `stop` is exactly zero duration.
- Each movement command has a 400 ms dead-man lease. `CarController` refreshes it while an intent is running, and always sends a stop in `finally`.
- Reconnecting leaves motion disabled. Neither transport replays an earlier movement.
- Every command goes through `SafetyGate` first. It refuses bad numbers (infinities, booleans, text, huge integers), repeated or old sequence numbers, and anything after 500 ms of silence.
- A link that drops, even if it comes back between two commands, disarms the car. Someone has to enable motion again, and `run` raises an error so it isn't silent.
- Speed 0 counts as a stop.
- **Known gap:** the firmware can't yet tell an old command from a new one. A move that was stuck in the network could reach a real car after a stop.
- `parse_text_intent` accepts only `forward 500`, optionally `speed 1` through `speed 8`, or `stop`. It won't infer intent from ordinary language. `suggest_intent` can connect a local model, but validates its output through the same rules.
- `FakeCar` is the only test endpoint. Tests never use a real device or network.

Every transport records timestamped command outcomes in memory. Pass a text file object as `log=` to write JSON Lines for later training analysis, borrowing only that general logging idea from Intel OpenBot.

Run tests with `python3 -m unittest discover -v`.
