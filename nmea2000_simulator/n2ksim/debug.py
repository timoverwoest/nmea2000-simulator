"""The debug log: what happened recently, to download in the web interface.

It lives in memory and has a fixed size, so that it can stay on without filling
or wearing out the disk of Home Assistant.
"""

from __future__ import annotations

from collections import deque
from datetime import datetime
import heapq
import logging
import re
from typing import override

from .bus import BusEvent

_MAX_EVENTS = 5000
_MAX_TRAFFIC = 20_000
_IP_ADDRESS = re.compile(r"(?<![\d.])\d{1,3}(?:\.\d{1,3}){3}(?![\d.])")
_APP_LOGGER = logging.getLogger("n2ksim")

type _Line = tuple[float, str]


class DebugLog(logging.Handler):
    """Keeps recent log lines and, when switched on, all details and bus traffic.

    The two have their own space: otherwise the traffic would push out the one
    line that matters.
    """

    def __init__(self) -> None:
        """Start with only the normal log lines."""
        super().__init__()
        self.setFormatter(logging.Formatter("%(levelname)s %(name)s: %(message)s"))
        self._events: deque[_Line] = deque(maxlen=_MAX_EVENTS)
        self._traffic: deque[_Line] = deque(maxlen=_MAX_TRAFFIC)
        self.enabled = False

    def attach(self) -> None:
        """Start to receive the log lines of the whole app."""
        logging.getLogger().addHandler(self)
        self._set_level()

    def detach(self) -> None:
        """Stop to receive log lines."""
        logging.getLogger().removeHandler(self)
        _APP_LOGGER.setLevel(logging.NOTSET)

    def switch(self, *, enabled: bool) -> None:
        """Switch the details on or off; what was recorded stays available."""
        if enabled == self.enabled:
            return
        self.enabled = enabled
        if enabled:
            self._traffic.clear()
        self._set_level()
        _APP_LOGGER.info("The debug log is %s", "on" if enabled else "off")

    def _set_level(self) -> None:
        normal = min(logging.INFO, logging.getLogger().level)
        _APP_LOGGER.setLevel(logging.DEBUG if self.enabled else normal)

    @override
    def emit(self, record: logging.LogRecord) -> None:
        try:
            self._events.append((record.created, self.format(record)))
        except Exception:  # noqa: BLE001 -- as every handler of the standard library
            self.handleError(record)

    def handle_bus(self, event: BusEvent) -> None:
        """Record a message on the bus."""
        if not self.enabled:
            return
        message = event.message
        text = (
            f"BUS {event.origin} PGN {message.pgn} from {message.source} "
            f"to {message.destination} priority {message.priority} "
            f"delay {event.delay * 1000:.1f} ms: {message.data.hex()}"
        )
        self._traffic.append((event.timestamp, text))

    def summary(self) -> dict[str, bool | int]:
        """Return what the web interface shows."""
        return {
            "enabled": self.enabled,
            "lines": len(self._events) + len(self._traffic),
        }

    def lines(self) -> list[_Line]:
        """Return a copy of everything recorded, the oldest first."""
        return list(heapq.merge(sorted(self._events), sorted(self._traffic)))


def render(header: str, lines: list[_Line]) -> str:
    """Return the text of the download, without network addresses."""
    names: dict[str, str] = {}

    def hide(match: re.Match[str]) -> str:
        # The same address keeps the same name, so that it can be followed.
        return names.setdefault(match[0], f"<ip-{len(names) + 1}>")

    text = "\n".join(
        [
            header,
            "",
            *(
                f"{datetime.fromtimestamp(at).astimezone().isoformat(' ', 'milliseconds')}"
                f" {line}"
                for at, line in lines
            ),
            "",
        ]
    )
    return _IP_ADDRESS.sub(hide, text)
