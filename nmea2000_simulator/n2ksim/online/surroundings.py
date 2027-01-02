"""The weather, the sea, the tide and the depth at the position of the boat."""

from __future__ import annotations

import asyncio
from collections.abc import Callable, Mapping
from dataclasses import replace
from datetime import UTC, datetime, timedelta
import json
import logging
import math
from typing import Any

import aiohttp

from ..simulation.geometry import NAUTICAL_MILE, distance
from ..simulation.tides import Tides, tidal_limits
from ..simulation.world import ZERO_CELSIUS, World
from .source import SOURCE_ERRORS, Addresses, State, Status

_LOGGER = logging.getLogger(__name__)

_CHECK_SECONDS = 1
_TIMEOUT = aiohttp.ClientTimeout(total=20)
# Open-Meteo renews its values every quarter of an hour, on a grid of kilometers.
_REFRESH_SECONDS = 900
_REFRESH_METERS = 5 * NAUTICAL_MILE
# The grid of EMODnet has cells of about 115 meters.
_DEPTH_METERS = 250
_DEPTH_SECONDS = 15
# A tide is predicted for two days, so that a lost connection does no harm.
_TIDE_REFRESH_SECONDS = 6 * 3600
_TIDE_HOURS = 48
_TIDE_STEP = 900
_WEATHER = {
    "current": "temperature_2m,relative_humidity_2m,pressure_msl,wind_speed_10m,"
    "wind_direction_10m,wind_gusts_10m",
    "wind_speed_unit": "ms",
}
_SEA = {"current": "wave_height,wave_direction,wave_period,sea_surface_temperature"}
# A real answer has a few hundred bytes, and one with a year of tides 150 kilobytes.
_MAX_ANSWER = 512 * 1024


class _Task:
    """When one source was last asked, and where."""

    def __init__(
        self, status: Status, seconds: float, meters: float, refresh: float
    ) -> None:
        self.status = status
        self._refresh = refresh
        self._seconds = seconds
        self._meters = meters
        self._place: tuple[float, float] | None = None
        self._time = 0.0

    def reset(self, state: State) -> None:
        self._place = None
        self.status.reset(state)

    def is_due(self, world: World, now: float) -> bool:
        if now < self.status.retry_at:
            return False
        if self._place is None or self.status.state is State.ERROR:
            return True
        if now - self._time >= self._refresh:
            return True
        away = distance(*self._place, world.latitude, world.longitude)
        return away >= self._meters and now - self._time >= self._seconds

    def note(self, place: tuple[float, float], now: float) -> None:
        self._place, self._time = place, now


class Surroundings:
    """Keeps the real conditions of the boat up to date."""

    def __init__(
        self,
        world: World,
        is_sending: Callable[[], bool],
        addresses: Addresses,
        clock: Callable[[], float],
    ) -> None:
        """Initialize without data."""
        self._world = world
        self._is_sending = is_sending
        self._addresses = addresses
        self._clock = clock
        self._voyage: int | None = None
        self.weather = _Task(Status(clock), 60, _REFRESH_METERS, _REFRESH_SECONDS)
        self.sea = _Task(Status(clock), 60, _REFRESH_METERS, _REFRESH_SECONDS)
        self.tide = _Task(Status(clock), 60, _REFRESH_METERS, _TIDE_REFRESH_SECONDS)
        self.depth = _Task(Status(clock), _DEPTH_SECONDS, _DEPTH_METERS, math.inf)

    async def run(self, session: aiohttp.ClientSession) -> None:
        """Follow the boat until cancelled."""
        while True:
            await self.update(session)
            await asyncio.sleep(_CHECK_SECONDS)

    async def update(self, session: aiohttp.ClientSession) -> None:
        """Ask every source which is due."""
        world = self._world
        tasks = (self.weather, self.sea, self.tide, self.depth)
        is_sending, is_elsewhere = self._is_sending(), self._voyage != world.voyage
        if not world.real_surroundings or (is_elsewhere and not is_sending):
            if self._voyage is not None:
                self._voyage = None
                world.forget_surroundings()
                for task in tasks:
                    task.reset(State.OFF)
            return
        if not is_sending:
            # The boat lies still: what is known here stays true for a while.
            return
        if is_elsewhere:
            self._voyage = world.voyage
            for task in tasks:
                task.reset(State.WAITING)
        await asyncio.gather(
            self._ask(
                session, self.weather, self._addresses.weather, _WEATHER, self._weather
            ),
            self._ask(session, self.sea, self._addresses.sea, _SEA, self._sea),
            self._ask(
                session,
                self.tide,
                self._addresses.tide,
                _tide_query(datetime.now(UTC)),
                self._tide,
            ),
            self._ask(session, self.depth, self._addresses.depth, None, self._depth),
        )

    async def _ask(
        self,
        session: aiohttp.ClientSession,
        task: _Task,
        address: str,
        parameters: Mapping[str, str] | None,
        use: Callable[[Any], bool],
    ) -> None:
        world, now = self._world, self._clock()
        if not task.is_due(world, now):
            return
        voyage, place = world.voyage, (world.latitude, world.longitude)
        latitude, longitude = (f"{value:.4f}" for value in place)
        if parameters is None:
            query = {"geom": f"POINT({longitude} {latitude})"}
        else:
            query = {"latitude": latitude, "longitude": longitude, **parameters}
        try:
            async with session.get(
                address, params=query, timeout=_TIMEOUT, allow_redirects=False
            ) as answer:
                answer.raise_for_status()
                data = None if answer.status == 204 else await _read(answer)
            if world.voyage != voyage or not world.real_surroundings:
                return
            found = use(data)
        except SOURCE_ERRORS as err:
            _LOGGER.info("No answer from %s: %s", address, err or type(err).__name__)
            task.status.fail()
            return
        task.note(place, now)
        task.status.succeed(State.LIVE if found else State.NOTHING)

    def _weather(self, data: Any) -> bool:
        read = _reader(data)
        temperature = read("temperature_2m", -90, 60)
        pressure = read("pressure_msl", 800, 1100)
        direction = read("wind_direction_10m", 0, 360)
        self._world.conditions = replace(
            self._world.conditions,
            wind_speed=read("wind_speed_10m", 0, 100),
            wind_direction=_radians(direction),
            wind_gust=read("wind_gusts_10m", 0, 150),
            air_temperature=_kelvin(temperature),
            pressure=None if pressure is None else pressure * 100,
            humidity=read("relative_humidity_2m", 0, 100),
        )
        return self._world.conditions.wind_speed is not None

    def _sea(self, data: Any) -> bool:
        read = _reader(data)
        self._world.conditions = replace(
            self._world.conditions,
            wave_height=read("wave_height", 0, 30),
            wave_period=read("wave_period", 0, 40),
            wave_direction=_radians(read("wave_direction", 0, 360)),
            water_temperature=_kelvin(read("sea_surface_temperature", -5, 45)),
        )
        return self._world.conditions.wave_height is not None

    def _tide(self, data: Any) -> bool:
        times = _series(data, "minutely_15", "time", 0, 1e11)
        levels = _series(data, "minutely_15", "sea_level_height_msl", -20, 20)
        speeds = _series(data, "minutely_15", "ocean_current_velocity", 0, 12)
        directions = _series(data, "minutely_15", "ocean_current_direction", 0, 360)
        year = _series(data, "hourly", "sea_level_height_msl", -20, 20)
        if len(times) < 2 or not len(times) == len(levels) == len(speeds):
            raise ValueError("the series differ in length")
        start = times[0] or 0
        if times != [start + _TIDE_STEP * index for index in range(len(times))]:
            raise ValueError("the times are not regular")
        # Directions can not be averaged, but north and east can.
        currents = [
            None
            if speed is None or direction is None
            else (
                speed * math.cos(math.radians(direction)),
                speed * math.sin(math.radians(direction)),
            )
            for speed, direction in zip(speeds, directions, strict=True)
        ]
        self._world.tides = Tides(
            start, _TIDE_STEP, levels, currents, tidal_limits(year)
        )
        return levels[0] is not None

    def _depth(self, data: Any) -> bool:
        # The chart counts from the lowest astronomical tide, and below it is negative.
        average = None if data is None else _value(data, "avg", -12_000, 9000)
        self._world.sounding = None if average is None else -average
        return self._world.real_depth is not None


async def _read(answer: aiohttp.ClientResponse) -> Any:
    """Return the JSON of an answer, unless it is much too long."""
    text = bytearray()
    async for part in answer.content.iter_any():
        text += part
        if len(text) > _MAX_ANSWER:
            raise ValueError("the answer is too long")
    return json.loads(text)


def _tide_query(now: datetime) -> dict[str, str]:
    """Ask for the coming days, and for a year to find the lowest tide in."""
    hour = now.replace(minute=0, second=0, microsecond=0, tzinfo=None)

    def at(**distance: int) -> str:
        return (hour + timedelta(**distance)).isoformat(timespec="minutes")

    return {
        "hourly": "sea_level_height_msl",
        "start_hour": at(days=-367),
        "end_hour": at(days=-2),
        "minutely_15": "sea_level_height_msl,ocean_current_velocity,"
        "ocean_current_direction",
        "start_minutely_15": at(hours=-1),
        "end_minutely_15": at(hours=_TIDE_HOURS),
        "timeformat": "unixtime",
        "wind_speed_unit": "ms",
    }


def _series(
    data: Any, group: str, name: str, low: float, high: float
) -> list[float | None]:
    values = data.get(group) if isinstance(data, dict) else None
    values = values.get(name) if isinstance(values, dict) else None
    if not isinstance(values, list):
        raise TypeError("unexpected answer")
    return [_checked(value, low, high) for value in values]


def _reader(data: Any) -> Callable[[str, float, float], float | None]:
    current = data["current"] if isinstance(data, dict) and "current" in data else None
    if not isinstance(current, dict):
        raise TypeError("unexpected answer")
    return lambda name, low, high: _value(current, name, low, high)


def _value(data: Any, name: str, low: float, high: float) -> float | None:
    """Return a value, or None when it is missing or impossible."""
    if not isinstance(data, dict):
        raise TypeError("unexpected answer")
    return _checked(data.get(name), low, high)


def _checked(value: Any, low: float, high: float) -> float | None:
    """Return a number within its limits, or None."""
    if isinstance(value, bool) or not isinstance(value, int | float):
        return None
    return float(value) if low <= value <= high else None


def _radians(degrees: float | None) -> float | None:
    return None if degrees is None else math.radians(degrees % 360)


def _kelvin(celsius: float | None) -> float | None:
    return None if celsius is None else celsius + ZERO_CELSIUS
