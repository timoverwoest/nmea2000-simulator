"""Start the simulator."""

from __future__ import annotations

import argparse
import asyncio
import contextlib
import logging
from pathlib import Path
import signal
import sys

from .application import Application
from .config import ConfigError, Options
from .online.source import Addresses
from .web.server import INGRESS_ADDRESS

_LOGGER = logging.getLogger("n2ksim")


def _arguments() -> argparse.Namespace:
    parser = argparse.ArgumentParser(prog="n2ksim", description=__doc__)
    parser.add_argument("--data", type=Path, default=Path("/data"))
    parser.add_argument(
        "--dev",
        action="store_true",
        help="listen on this computer only and allow a local browser",
    )
    return parser.parse_args()


async def _run(application: Application) -> None:
    loop = asyncio.get_running_loop()
    task = asyncio.current_task()
    if task is not None:
        for number in (signal.SIGINT, signal.SIGTERM):
            loop.add_signal_handler(number, task.cancel)
    with contextlib.suppress(asyncio.CancelledError):
        await application.run()


def main() -> int:
    """Run the application until it is stopped."""
    arguments = _arguments()
    try:
        options = Options.load(arguments.data / "options.json")
    except (ConfigError, OSError) as err:
        sys.stderr.write(f"Invalid options: {err}\n")
        return 1
    # The level belongs to this output only; the debug log can ask for more.
    output = logging.StreamHandler()
    output.setLevel(options.log_level.upper())
    logging.basicConfig(
        level=options.log_level.upper(),
        handlers=[output],
        format="%(asctime)s %(levelname)s %(name)s: %(message)s",
    )
    local = frozenset({"127.0.0.1", "::1"})
    application = Application(
        arguments.data,
        host="127.0.0.1" if arguments.dev else "0.0.0.0",  # noqa: S104 -- see Application
        allowed=local if arguments.dev else frozenset({INGRESS_ADDRESS}),
        addresses=Addresses(),
        contact=options.contact,
        ais_token=options.ais_token,
    )
    try:
        asyncio.run(_run(application))
    except OSError as err:
        _LOGGER.error("The simulator can not start: %s", err)
        return 1
    return 0


if __name__ == "__main__":
    sys.exit(main())
