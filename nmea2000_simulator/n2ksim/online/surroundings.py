"""The weather, the sea and the depth at the position of the boat."""

from __future__ import annotations

import asyncio
from collections.abc import Callable, Mapping
from dataclasses import replace
import json
import logging
import math
from typing import Any

import aiohttp

from ..simulation.world import NAUTICAL_MILE, ZERO_CELSIUS, World, distance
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
_WEATHER = {
    "current": "temperature_2m,relative_humidity_2m,pressure_msl,wind_speed_10m,"
    "wind_direction_10m,wind_gusts_10m",
    "wind_speed_unit": "ms",
}
_SEA = {
    "current": "wave_height,wave_direction,wave_period,sea_surface_temperature,"
    "ocean_current_velocity,ocean_current_direction"
}
_KMH = 1 / 3.6
# A real answer has a few hundred bytes.
_MAX_ANSWER = 64 * 1024


class _Task:
    """When one source was last asked, and where."""

    def __init__(self, status: Status, seconds: float, meters: float) -> None:
        self.status = status
        self._seconds = seconds
        self._meters = meters
        self._place: tuple[float, float] | None = None
        self._time = 0.0

    def reset(self, state: State) -> None:
        self._place = None
        self.status.reset(state)

    def is_due(self, world: World, now: float, refresh: float) -> bool:
        if now < self.status.retry_at:
            return False
        if self._place is None or self.status.state is State.ERROR:
            return True
        if now - self._time >= refresh:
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
        is_wanted: Callable[[], bool],
        addresses: Addresses,
        clock: Callable[[], float],
    ) -> None:
        """Initialize without data."""
        self._world = world
        self._is_wanted = is_wanted
        self._addresses = addresses
        self._clock = clock
        self._start: tuple[float, float] | None = None
        self.weather = _Task(Status(clock), 60, _REFRESH_METERS)
        self.sea = _Task(Status(clock), 60, _REFRESH_METERS)
        self.depth = _Task(Status(clock), _DEPTH_SECONDS, _DEPTH_METERS)

    async def run(self, session: aiohttp.ClientSession) -> None:
        """Follow the boat until cancelled."""
        while True:
            await self.update(session)
            await asyncio.sleep(_CHECK_SECONDS)

    async def update(self, session: aiohttp.ClientSession) -> None:
        """Ask every source which is due."""
        tasks = (self.weather, self.sea, self.depth)
        if not self._is_wanted():
            if self._start is not None:
                self._start = None
                self._world.forget_surroundings()
                for task in tasks:
                    task.reset(State.OFF)
            return
        if self._start != self._world.start:
            self._start = self._world.start
            for task in tasks:
                task.reset(State.WAITING)
        await asyncio.gather(
            self._ask(
                session, self.weather, self._addresses.weather, _WEATHER, self._weather
            ),
            self._ask(session, self.sea, self._addresses.sea, _SEA, self._sea),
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
        refresh = math.inf if parameters is None else _REFRESH_SECONDS
        if not task.is_due(world, now, refresh):
            return
        start, place = world.start, (world.latitude, world.longitude)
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
            if world.start != start or not self._is_wanted():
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
        velocity = read("ocean_current_velocity", 0, 40)
        self._world.conditions = replace(
            self._world.conditions,
            wave_height=read("wave_height", 0, 30),
            wave_period=read("wave_period", 0, 40),
            wave_direction=_radians(read("wave_direction", 0, 360)),
            water_temperature=_kelvin(read("sea_surface_temperature", -5, 45)),
            current_set=_radians(read("ocean_current_direction", 0, 360)),
            current_drift=None if velocity is None else velocity * _KMH,
        )
        return self._world.conditions.wave_height is not None

    def _depth(self, data: Any) -> bool:
        average = None if data is None else _value(data, "avg", -12_000, 9000)
        # Below the lowest tide is negative; the rest is land.
        self._world.sounding = -average if average is not None and average < 0 else None
        return self._world.sounding is not None


async def _read(answer: aiohttp.ClientResponse) -> Any:
    """Return the JSON of an answer, unless it is much too long."""
    text = bytearray()
    async for part in answer.content.iter_any():
        text += part
        if len(text) > _MAX_ANSWER:
            raise ValueError("the answer is too long")
    return json.loads(text)


def _reader(data: Any) -> Callable[[str, float, float], float | None]:
    current = data["current"] if isinstance(data, dict) and "current" in data else None
    if not isinstance(current, dict):
        raise TypeError("unexpected answer")
    return lambda name, low, high: _value(current, name, low, high)


def _value(data: Any, name: str, low: float, high: float) -> float | None:
    """Return a value, or None when it is missing or impossible."""
    if not isinstance(data, dict):
        raise TypeError("unexpected answer")
    value = data.get(name)
    if isinstance(value, bool) or not isinstance(value, int | float):
        return None
    return float(value) if low <= value <= high else None


def _radians(degrees: float | None) -> float | None:
    return None if degrees is None else math.radians(degrees % 360)


def _kelvin(celsius: float | None) -> float | None:
    return None if celsius is None else celsius + ZERO_CELSIUS
