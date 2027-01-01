"""Real vessels around the boat, from the live stream of Open Waters AIS.

The messages have the names and values of the radio messages (ITU-R M.1371).
"""

from __future__ import annotations

import asyncio
from collections.abc import Callable, Mapping
from dataclasses import replace
from datetime import UTC, date, datetime, timedelta
import json
import logging
import math
from typing import Any

import aiohttp

from ..simulation.geometry import KNOT, NAUTICAL_MILE, distance
from ..simulation.traffic import RANGE, Report, Traffic
from ..simulation.world import Target, World
from .source import SOURCE_ERRORS, Addresses, State, Status

_LOGGER = logging.getLogger(__name__)

_CHECK_SECONDS = 1
# Ask for a wider area, and move it along with the boat.
_MARGIN = 5 * NAUTICAL_MILE
_DEGREE = 60 * NAUTICAL_MILE
# An idle stream still sends a comment every thirty seconds.
_TIMEOUT = aiohttp.ClientTimeout(total=None, sock_connect=20, sock_read=90)
# After this long without a connection, the simulated vessels return.
_LOST_SECONDS = 300
_BREATHE_LINES = 100
# The first answer also has vessels which left hours ago.
_MAX_AGE = timedelta(minutes=30)
_MAX_CREDITS = 6
_REPORTS = {
    "PositionReport": Report.POSITION_A,
    "ShipStaticData": Report.STATIC_A,
    "StandardClassBPositionReport": Report.POSITION_B,
    "StaticDataReport": Report.STATIC_B,
    "ExtendedClassBPositionReport": Report.EXTENDED_B,
}
_EPOCH = date(1970, 1, 1)


class AisReceiver:
    """Passes the vessels within range on to the boat."""

    def __init__(
        self,
        world: World,
        is_wanted: Callable[[], bool],
        addresses: Addresses,
        clock: Callable[[], float],
        *,
        user_agent: str | None,
        token: str = "",
    ) -> None:
        """Initialize without a connection."""
        self._world = world
        self._is_wanted = is_wanted
        self._address = addresses.ais
        self._clock = clock
        self._headers = {"User-Agent": user_agent or ""}
        if token:
            self._headers["Authorization"] = f"Bearer {token}"
        self._identified = user_agent is not None
        self._lost: float | None = None
        self._credits: dict[str, None] = {}
        self.status = Status(clock)

    def summary(self) -> dict[str, Any]:
        """Return what the web interface shows."""
        traffic = self._world.traffic
        ships = 0 if traffic is None else len(traffic)
        summary = self.status.summary()
        if self.status.state is State.LIVE and not ships:
            # The connection works, but the source has no receiver near this place.
            summary["state"] = State.NOTHING.value
        return {
            **summary,
            "ships": ships,
            "credits": list(self._credits),
        }

    async def run(self, session: aiohttp.ClientSession) -> None:
        """Stay connected while the user wants that, until cancelled."""
        while True:
            if not self._is_wanted():
                self._stop(State.OFF)
            elif not self._identified:
                self._stop(State.CONTACT)
            elif self._clock() >= self.status.retry_at:
                await self._follow(session)
                continue
            elif self._lost is not None and self._clock() - self._lost > _LOST_SECONDS:
                self._world.traffic = None
            await asyncio.sleep(_CHECK_SECONDS)

    def _stop(self, state: State) -> None:
        if self.status.state is not state:
            self.status.reset(state)
            self._world.traffic = None
            self._lost = None
            self._credits.clear()

    async def _follow(self, session: aiohttp.ClientSession) -> None:
        """Listen around this place, until the boat is somewhere else."""
        world = self._world
        voyage, place = world.voyage, (world.latitude, world.longitude)
        stream = asyncio.create_task(self._listen(session, place))
        try:
            while not stream.done():
                await asyncio.wait({stream}, timeout=_CHECK_SECONDS)
                if world.traffic is not None:
                    world.traffic.expire(self._clock())
                if not self._is_wanted():
                    return
                if world.voyage != voyage:
                    world.traffic = None
                    return
                if distance(*place, world.latitude, world.longitude) > _MARGIN:
                    return
            await stream
        except aiohttp.ClientResponseError as err:
            wait = (err.headers or {}).get("Retry-After", "")
            is_number = wait.isdecimal() and len(wait) < 10
            self._fail(f"{err.status} {err.message}", int(wait) if is_number else 0)
        except SOURCE_ERRORS as err:
            self._fail(str(err) or type(err).__name__, 0)
        finally:
            stream.cancel()
            await asyncio.gather(stream, return_exceptions=True)

    def _fail(self, reason: str, wait: float) -> None:
        _LOGGER.info("No live AIS: %s", reason)
        if self._lost is None:
            self._lost = self._clock()
        self.status.fail(wait)

    async def _listen(
        self, session: aiohttp.ClientSession, place: tuple[float, float]
    ) -> None:
        if self.status.state is not State.LIVE:
            self.status.state = State.WAITING
        query = {"bbox": bounding_box(*place), "snapshot": "1"}
        async with session.get(
            self._address,
            params=query,
            headers=self._headers,
            timeout=_TIMEOUT,
            allow_redirects=False,
        ) as answer:
            answer.raise_for_status()
            count = 0
            async for line in answer.content:
                if line.startswith(b"data:"):
                    self._handle(json.loads(line[5:]))
                count += 1
                if count % _BREATHE_LINES == 0:
                    # The first answer is long; the bus must not wait for it.
                    await asyncio.sleep(0)
        raise aiohttp.ClientError("the stream ended")

    def _handle(self, event: Any) -> None:
        if not isinstance(event, dict):
            raise TypeError("unexpected answer")
        if event.get("type") == "error":
            raise aiohttp.ClientError(str(event.get("error"))[:200])
        if self._world.traffic is None:
            self._world.traffic = Traffic()
        self._lost = None
        self.status.succeed()
        report = _REPORTS.get(str(event.get("msg_type")))
        if event.get("type") != "event" or report is None:
            return
        traffic = self._world.traffic
        try:
            if _is_old(event, datetime.now(UTC)):
                return
            ship = read_ship(event, report, traffic.find(event["mmsi"]))
        except (LookupError, AttributeError, *SOURCE_ERRORS) as err:
            _LOGGER.debug("Unreadable AIS message: %r", err)
            return
        if traffic.hear(ship, report, self._world, self._clock()):
            credit = event.get("attribution")
            if isinstance(credit, str) and len(self._credits) < _MAX_CREDITS:
                self._credits[credit[:300]] = None


def bounding_box(latitude: float, longitude: float) -> str:
    """Return the area around a place: south, west, north, east."""
    height = (RANGE + _MARGIN) / _DEGREE
    width = height / math.cos(math.radians(latitude))
    corners = (
        latitude - height,
        max(-180.0, longitude - width),
        latitude + height,
        min(180.0, longitude + width),
    )
    return ",".join(f"{corner:.3f}" for corner in corners)


def _is_old(event: Mapping[str, Any], now: datetime) -> bool:
    """Return whether the position is too old to be of use."""
    text = event.get("position_at") or event.get("time")
    if text is None:
        return False
    moment = datetime.fromisoformat(text)
    if moment.tzinfo is None:
        moment = moment.replace(tzinfo=UTC)
    return now - moment > _MAX_AGE


def read_ship(event: Mapping[str, Any], report: Report, known: Target | None) -> Target:
    """Return the vessel with the news of one message."""
    message = event["message"]
    class_b = report not in {Report.POSITION_A, Report.STATIC_A}
    ship = known or Target(
        mmsi=_whole(event["mmsi"], 1, 999_999_999),
        name="",
        callsign="",
        ship_type=0,
        length=None,
        beam=None,
        latitude=0,
        longitude=0,
        course=None,
        speed=None,
        real=True,
    )
    ship = replace(ship, class_b=class_b)
    moves = report in {Report.POSITION_A, Report.POSITION_B, Report.EXTENDED_B}
    # The place with a name is one from before, so it does not move the vessel.
    if moves or known is None:
        ship = replace(
            ship,
            latitude=_between(event["lat"], -90, 90),
            longitude=_between(event["lon"], -180, 180),
        )
    if moves:
        ship = replace(ship, **_movement(message))
    if report is Report.STATIC_A:
        ship = replace(ship, **_voyage(message), **_identity(message))
    elif report is Report.EXTENDED_B:
        ship = replace(ship, **_identity(message))
    elif report is Report.STATIC_B:
        first, second = message.get("ReportA") or {}, message.get("ReportB") or {}
        if first.get("Valid") and (name := _text(first.get("Name"), 20)):
            ship = replace(ship, name=name)
        if second.get("Valid"):
            second = {**second, "Type": second.get("ShipType"), "Name": ship.name}
            ship = replace(ship, **_identity(second))
    return ship


def _movement(message: Mapping[str, Any]) -> dict[str, Any]:
    speed, course = float(message["Sog"]), float(message["Cog"])
    heading, second = message["TrueHeading"], message["Timestamp"]
    return {
        "speed": speed * KNOT if 0 <= speed < 102.3 else None,
        "course": math.radians(course) if 0 <= course < 360 else None,
        "heading": math.radians(heading) if 0 <= heading < 360 else None,
        "rate_of_turn": _rate_of_turn(message.get("RateOfTurn", -128)),
        "nav_status": _whole(message.get("NavigationalStatus", 15), 0, 15),
        "accurate": message["PositionAccuracy"] is True,
        "second": _whole(second, 0, 63),
    }


def _rate_of_turn(value: int) -> float | None:
    """Return radians per second; AIS sends 4.733 times the root of degrees/minute."""
    if abs(value) > 126:
        return None
    return math.copysign(math.radians((value / 4.733) ** 2) / 60, value)


def _identity(message: Mapping[str, Any]) -> dict[str, Any]:
    size = message["Dimension"]
    bow, stern, port, starboard = (_whole(size[side], 0, 511) for side in "ABCD")
    return {
        "name": _text(message.get("Name"), 20),
        "callsign": _text(message.get("CallSign"), 7),
        "ship_type": _whole(message["Type"], 0, 255),
        "length": bow + stern or None,
        "beam": port + starboard or None,
        "bow": bow if bow + stern else None,
        "starboard": starboard if port + starboard else None,
    }


def _voyage(message: Mapping[str, Any]) -> dict[str, Any]:
    draft = float(message["MaximumStaticDraught"])
    return {
        "imo": _whole(message["ImoNumber"], 0, 2**30 - 1),
        "destination": _text(message.get("Destination"), 20),
        "draft": draft if 0 < draft <= 25.5 else None,
        "arrival": _arrival(message.get("Eta") or {}, datetime.now(UTC).date()),
    }


def _arrival(eta: Mapping[str, Any], today: date) -> tuple[int, int] | None:
    """Return days since 1970 and seconds; the message itself has no year."""
    try:
        day = date(today.year, eta["Month"], eta["Day"])
        if (today - day).days > 183:
            day = day.replace(year=today.year + 1)
        hour, minute = _whole(eta["Hour"], 0, 23), _whole(eta["Minute"], 0, 59)
    except KeyError, TypeError, ValueError, OverflowError:
        return None
    return (day - _EPOCH).days, hour * 3600 + minute * 60


def _text(value: Any, size: int) -> str:
    if not isinstance(value, str):
        return ""
    return "".join(sign for sign in value if " " <= sign <= "_").rstrip("@ ")[:size]


def _whole(value: Any, low: int, high: int) -> int:
    if isinstance(value, bool) or not isinstance(value, int):
        raise TypeError("not a whole number")
    return int(_between(value, low, high))


def _between(value: float, low: float, high: float) -> float:
    if not low <= value <= high:
        raise ValueError(f"{value} is out of range")
    return value
