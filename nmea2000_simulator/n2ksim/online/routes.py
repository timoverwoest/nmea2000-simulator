"""Plans the way to the waypoint, on a chart with the real depths.

A chart of the whole way has large cells, so a narrow channel can be missing. That is
why the first miles are planned again on a detailed chart, which moves with the boat.
"""

from __future__ import annotations

from array import array
import asyncio
from collections.abc import Callable
from itertools import pairwise
import logging
import math
from typing import Any

import aiohttp

from ..simulation.chart import Area, Chart, Place
from ..simulation.geometry import (
    METERS_PER_DEGREE,
    NAUTICAL_MILE,
    angle_between,
    distance,
)
from ..simulation.performance import velocities
from ..simulation.router import Speeds, Way, find_way
from ..simulation.world import Steering, World
from .depths import area_around, area_near, fetch
from .source import SOURCE_ERRORS, Addresses, State, Status

_LOGGER = logging.getLogger(__name__)

_CHECK_SECONDS = 1
_NEAR = 5 * NAUTICAL_MILE
# Plan again after this distance, and when another way can be faster.
_REFRESH = 2 * NAUTICAL_MILE
_WIND_TURN = math.radians(25)
_LOST_SECONDS = 60
# Room for a detour on the chart of the whole way.
_MIN_MARGIN = 10 * NAUTICAL_MILE
_MARGIN = 0.3
_FARTHEST = 500 * NAUTICAL_MILE
# So many cells before the edge, the detailed chart ends.
_EDGE_CELLS = 8
# An end this near is good enough, when the way goes on from there.
_CLOSE = 500

type _Heights = tuple[Area, array[float]]


class RoutePlanner:
    """Gives the boat a chart and a safe way, as long as it sails to a waypoint."""

    def __init__(
        self,
        world: World,
        is_wanted: Callable[[], bool],
        addresses: Addresses,
        clock: Callable[[], float],
    ) -> None:
        """Initialize without a way."""
        self._world = world
        self._is_wanted = is_wanted
        self._address = addresses.chart
        self._clock = clock
        self._key: tuple[Any, ...] | None = None
        self._planned = 0.0
        self._place: Place = (0.0, 0.0)
        self._wind = 0.0
        self._wide: _Heights | None = None
        self.status = Status(clock)

    async def run(self, session: aiohttp.ClientSession) -> None:
        """Follow the boat until cancelled."""
        while True:
            await self.update(session)
            await asyncio.sleep(_CHECK_SECONDS)

    def summary(self) -> dict[str, Any]:
        """Return what the web interface shows."""
        world = self._world
        way = world.way
        places = [] if way is None else [list(place) for place in way.places]
        here = (world.latitude, world.longitude)
        return {
            "state": self.status.state.value,
            "complete": way is None or way.complete,
            "places": places,
            "distance": sum(
                distance(*one, *other) for one, other in pairwise([here, *places])
            )
            / NAUTICAL_MILE,
        }

    def _wishes(self) -> tuple[Any, ...]:
        """Return everything which makes the present way useless when it changes."""
        world = self._world
        return (
            world.start,
            world.waypoint,
            world.origin,
            world.needed_depth,
            world.scenario,
            world.polar,
        )

    def _is_due(self) -> bool:
        world, now = self._world, self._clock()
        if now < self.status.retry_at:
            return False
        if self._key != self._wishes() or self.status.state is State.ERROR:
            return True
        if self.status.state is not State.LIVE:
            return False
        if world.is_lost and now - self._planned > _LOST_SECONDS:
            return True
        here = (world.latitude, world.longitude)
        turn = abs(angle_between(self._wind, world.pilot.wind_direction))
        return distance(*self._place, *here) > _REFRESH or turn > _WIND_TURN

    async def update(self, session: aiohttp.ClientSession) -> None:
        """Plan the way, when that is needed."""
        world = self._world
        if not self._is_wanted() or world.steering is not Steering.WAYPOINT:
            if self.status.state is not State.OFF:
                self.status.reset(State.OFF)
                self._key = self._wide = None
                world.follow(None, None)
            return
        if not self._is_due():
            return
        key = self._wishes()
        if key != self._key:
            self._key, self._wide = key, None
            self.status.reset(State.WAITING)
            world.follow(None, None)
        try:
            found = await self._plan(session)
        except SOURCE_ERRORS as err:
            _LOGGER.info("No chart: %s", err or type(err).__name__)
            self.status.fail()
            return
        if key != self._wishes():
            # The user changed something in the meantime: once more.
            return
        if found is None:
            world.follow(None, None)
            self.status.succeed(State.NOTHING)
            return
        world.follow(*found)
        self.status.succeed()

    async def _plan(self, session: aiohttp.ClientSession) -> tuple[Chart, Way] | None:
        """Return a chart of the surroundings and the way, or None when unknown."""
        world = self._world
        here, goal = (world.latitude, world.longitude), world.waypoint
        needed = world.needed_depth
        self._place, self._planned = here, self._clock()
        self._wind = world.pilot.wind_direction
        speeds = Speeds(*velocities(world))
        area = area_near(here, _NEAR)
        if area is None or distance(*here, *goal) > _FARTHEST:
            return None
        heights = await fetch(session, self._address, area)
        chart = await asyncio.to_thread(Chart.draw, area, heights, needed)
        if area.holds(goal, _EDGE_CELLS):
            way = await asyncio.to_thread(find_way, chart, here, goal, speeds)
            if way is not None and way.complete:
                return chart, way
        wide = await self._whole_way(session, here, goal)
        if wide is None:
            return None
        whole = await asyncio.to_thread(Chart.draw, *wide, needed)
        far = await asyncio.to_thread(find_way, whole, here, goal, speeds)
        if far is None:
            return None
        end, rest = _leave(area, here, far.places)
        way = await asyncio.to_thread(find_way, chart, here, end, speeds)
        if way is None:
            return None
        if not rest:
            return chart, Way(way.places, way.complete and far.complete)
        if way.complete or distance(*way.places[-1], *end) < _CLOSE:
            return chart, Way((*way.places, *rest), far.complete)
        return chart, way

    async def _whole_way(
        self, session: aiohttp.ClientSession, here: Place, goal: Place
    ) -> _Heights | None:
        if self._wide is None or not self._wide[0].holds(here):
            margin = (
                max(_MIN_MARGIN, _MARGIN * distance(*here, *goal)) / METERS_PER_DEGREE
            )
            south, north = sorted((here[0], goal[0]))
            west, east = sorted((here[1], goal[1]))
            aside = margin / math.cos(math.radians(max(abs(south), abs(north))))
            area = area_around(
                south - margin, west - aside, north + margin, east + aside
            )
            if area is None:
                return None
            self._wide = area, await fetch(session, self._address, area)
        return self._wide


def _leave(
    area: Area, here: Place, places: tuple[Place, ...]
) -> tuple[Place, tuple[Place, ...]]:
    """Return where a way leaves the area, and the places after that."""
    before = here
    for index, place in enumerate(places):
        if not area.holds(place, _EDGE_CELLS):
            inside, outside = 0.0, 1.0
            for _ in range(12):
                middle = (inside + outside) / 2
                if area.holds(_part(before, place, middle), _EDGE_CELLS):
                    inside = middle
                else:
                    outside = middle
            return _part(before, place, inside), places[index:]
        before = place
    return before, ()


def _part(start: Place, end: Place, part: float) -> Place:
    return (
        start[0] + (end[0] - start[0]) * part,
        start[1] + (end[1] - start[1]) * part,
    )
