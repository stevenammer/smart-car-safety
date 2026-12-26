from __future__ import annotations

import argparse
import sys

from .controller import CarController
from .intents import IntentError, parse_text_intent
from .transport import FakeCar, HttpCar, TransportError


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Safe robot-car command bridge")
    target = parser.add_mutually_exclusive_group(required=True)
    target.add_argument("--fake", metavar="COMMANDS", help='e.g. "forward 500; left 300; stop"')
    target.add_argument("--host", help="firmware hostname or IP")
    parser.add_argument("--commands", help="commands for --host, separated by semicolons")
    parser.add_argument("--enable-motion", action="store_true", help="explicitly arm movement")
    args = parser.parse_args(argv)
    if args.host and not args.enable_motion:
        parser.error("--host requires --enable-motion. Wheels must be off the ground before testing.")
    if args.host and not args.commands:
        parser.error("--host requires --commands")
    commands = args.fake if args.fake is not None else args.commands
    car = FakeCar() if args.fake is not None else HttpCar(args.host)
    controller = CarController(car)
    if args.enable_motion or args.fake is not None:
        controller.enable_motion()
    if args.host:
        print("WARNING: wheels must be off the ground before motion is enabled.", file=sys.stderr)
    try:
        for part in commands.split(";"):
            controller.run(parse_text_intent(part.strip()))
    except (IntentError, TransportError) as exc:
        print(f"refused: {exc}", file=sys.stderr)
        return 2
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
