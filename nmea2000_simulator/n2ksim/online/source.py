"""What all sources share: addresses, state, and patience after an error."""

from __future__ import annotations

from collections.abc import Callable
from dataclasses import dataclass
from enum import StrEnum
from typing import Any

import aiohttp

_FIRST_RETRY_SECONDS = 60
_MAX_RETRY_SECONDS = 900
_MAX_WAIT_SECONDS = 3600

# Everything an answer in an unexpected shape can cause: a number without end or
# a text with endless brackets is an error of the source, not of this app.
SOURCE_ERRORS = (
    aiohttp.ClientError,
    TimeoutError,
    ValueError,
    TypeError,
    ArithmeticError,
    RecursionError,
)


@dataclass(frozen=True, slots=True)
class Addresses:
    """Where the live data comes from."""

    weather: str = "https://api.open-meteo.com/v1/forecast"
    sea: str = "https://marine-api.open-meteo.com/v1/marine"
    depth: str = "https://rest.emodnet-bathymetry.eu/depth_sample"
    ais: str = "https://ais.openwaters.io/v1/stream"
    tide: str = "https://marine-api.open-meteo.com/v1/marine"
    map: str = "https://tile.openstreetmap.org/{z}/{x}/{y}.png"
    seamark: str = "https://tiles.openseamap.org/seamark/{z}/{x}/{y}.png"
    chart: str = "https://ows.emodnet-bathymetry.eu/wcs"


class State(StrEnum):
    """How a source is doing."""

    OFF = "off"
    WAITING = "waiting"
    LIVE = "live"
    # The source works, but knows nothing about this place.
    NOTHING = "nothing"
    ERROR = "error"
    # The source wants to know who asks, and the user has not told that yet.
    CONTACT = "contact"


class Status:
    """The state of one source, and when it may be asked again."""

    def __init__(self, clock: Callable[[], float]) -> None:
        """Start without data."""
        self._clock = clock
        self._failures = 0
        self._updated: float | None = None
        self.state = State.OFF
        self.retry_at = 0.0

    def reset(self, state: State) -> None:
        """Forget the past, for example at another place."""
        self.state = state
        self._failures = 0
        self._updated = None
        self.retry_at = 0.0

    def succeed(self, state: State = State.LIVE) -> None:
        """Note an answer."""
        self.state = state
        self._failures = 0
        self._updated = self._clock()

    def fail(self, wait: float = 0) -> None:
        """Note an error, and wait longer each time."""
        self.state = State.ERROR
        delay = min(_FIRST_RETRY_SECONDS * 2**self._failures, _MAX_RETRY_SECONDS)
        self._failures = min(self._failures + 1, 10)
        self.retry_at = self._clock() + max(delay, min(wait, _MAX_WAIT_SECONDS))

    def summary(self) -> dict[str, Any]:
        """Return what the web interface shows."""
        age = None if self._updated is None else self._clock() - self._updated
        return {"state": self.state.value, "age": age}
