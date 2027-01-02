"""Draws a chart with the real depths, and plans the way to the waypoint on it.

A chart of the whole way has large cells, so a narrow channel can be missing. That is
why the first miles are planned again on a detailed chart, which moves with the boat.
"""

from __future__ import annotations

from array import array
import asyncio
from collections.abc import Callable
from dataclasses import replace
from itertools import pairwise
import logging
import math
from typing import Any

import aiohttp

from ..simulation.chart import NEVER, STEPS, Area, Chart, Place
from ..simulation.geometry import (
    METERS_PER_DEGREE,
    NAUTICAL_MILE,
    angle_between,
    distance,
)
from ..simulation.lookout import Halt
from ..simulation.performance import velocities
from ..simulation.router import Speeds, Way, find_barrier, find_way
from ..simulation.world import Steering, TideUse, World
from .depths import area_around, area_near, fetch
from .source import SOURCE_ERRORS, Addresses, State, Status

_LOGGER = logging.getLogger(__name__)

_CHECK_SECONDS = 1
_NEAR = 5 * NAUTICAL_MILE
# Plan again after this distance, and when another way can be faster.
_REFRESH = 2 * NAUTICAL_MILE
_WIND_TURN = math.radians(25)
_LOST_SECONDS = 60
# At the end of a way, the tide can open the rest later.
_END_SECONDS = 1800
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
    """Gives the boat a chart, and a safe way when it sails to a waypoint."""

    def __init__(
        self,
        world: World,
        is_sending: Callable[[], bool],
        addresses: Addresses,
        clock: Callable[[], float],
    ) -> None:
        """Initialize without a way."""
        self._world = world
        self._is_sending = is_sending
        self._address = addresses.chart
        self._clock = clock
        self._key: tuple[Any, ...] | None = None
        # After a pause, the wind and the tide can ask for another way.
        self._again = False
        self._planned = 0.0
        self._place: Place = (0.0, 0.0)
        self._wind = 0.0
        self._wide: _Heights | None = None
        # The voyage and the waypoint for which the wide chart was made.
        self._wide_goal: tuple[int, Place] | None = None
        self._near: _Heights | None = None
        self._near_place: Place = (0.0, 0.0)
        # Why there is no way to the waypoint.
        self._barrier: dict[str, Any] | None = None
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
            # Nothing is known yet, and that stays so until the boat sends.
            "paused": self._is_on()
            and not self._is_sending()
            and (
                self._key != self._wishes()
                or self.status.state in {State.WAITING, State.ERROR}
            ),
            "complete": way is None or way.complete,
            "places": places,
            "distance": sum(
                distance(*one, *other) for one, other in pairwise([here, *places])
            )
            / NAUTICAL_MILE,
            "waiting": 0 if way is None else way.waiting / 3600,
            "barrier": self._barrier,
            # Without a way, the boat can still avoid what it sees on the chart.
            "has_chart": world.chart is not None and world.chart.area.holds(here),
        }

    def _wishes(self) -> tuple[Any, ...]:
        """Return everything which makes the present way useless when it changes."""
        world = self._world
        if world.steering is not Steering.WAYPOINT:
            return world.voyage, world.needed_depth
        return (
            world.voyage,
            world.needed_depth,
            world.waypoint,
            world.origin,
            world.scenario,
            world.polar,
            world.tide_use,
            world.misses_tide,
        )

    def _is_on(self) -> bool:
        return self._world.avoid_shallows and self._world.real_surroundings

    def _is_working(self) -> bool:
        return self._is_on() and self._is_sending()

    def _is_current(self) -> bool:
        """Return whether the user still wants what the planner is working on."""
        return self._is_working() and self._key == self._wishes()

    def _is_due(self) -> bool:
        world, now = self._world, self._clock()
        if world.is_at_rest:
            return False
        if self._key != self._wishes():
            # Something new does not have to wait for the next try.
            return True
        if now < self.status.retry_at:
            return False
        if self._again or self.status.state is State.ERROR:
            return True
        here = (world.latitude, world.longitude)
        if distance(*self._place, *here) > _REFRESH:
            return True
        if self.status.state is not State.LIVE or world.way is None:
            return False
        halt, waited = world.lookout.halt, now - self._planned
        if halt is Halt.END:
            return waited > _END_SECONDS
        if (world.is_lost or halt is Halt.SHALLOW) and waited > _LOST_SECONDS:
            return True
        turn = abs(angle_between(self._wind, world.pilot.wind_direction))
        return turn > _WIND_TURN

    async def update(self, session: aiohttp.ClientSession) -> None:
        """Draw the chart and plan the way, when that is needed."""
        world = self._world
        if not self._is_on():
            if self.status.state is not State.OFF:
                self.status.reset(State.OFF)
                self._key = self._wide = self._near = self._barrier = None
                world.follow(None, None)
            return
        if not self._is_sending():
            # The boat lies still, and keeps its way for later.
            self._again = True
            return
        if not self._is_due():
            return
        self._again = False
        key = self._wishes()
        if key != self._key:
            self._key, self._barrier = key, None
            self.status.reset(State.WAITING)
            # The old chart is better than none, until the new one is there.
            world.follow(world.chart, None)
        try:
            chart, way = await self._plan(session)
        except SOURCE_ERRORS as err:
            _LOGGER.info("No chart: %s", err or type(err).__name__)
            self.status.fail()
            return
        if not self._is_current():
            # The user changed something in the meantime: once more.
            self._again = True
            return
        world.follow(chart, way)
        is_ready = chart is not None and (
            way is not None or world.steering is not Steering.WAYPOINT
        )
        self.status.succeed(State.LIVE if is_ready else State.NOTHING)

    async def _plan(
        self, session: aiohttp.ClientSession
    ) -> tuple[Chart | None, Way | None]:
        """Return a chart of the surroundings and the way, as far as they are known."""
        world = self._world
        here, goal = (world.latitude, world.longitude), world.waypoint
        needed = world.needed_depth
        self._place, self._planned = here, self._clock()
        self._wind = world.pilot.wind_direction
        near = await self._surroundings(session, here)
        if near is None:
            return None, None
        area = near[0]
        chart = await asyncio.to_thread(Chart.draw, *near, needed)
        if (
            world.steering is not Steering.WAYPOINT
            or distance(*here, *goal) > _FARTHEST
        ):
            return chart, None
        speeds, tides = Speeds(*velocities(world)), world.tidetable()
        now = world.clock()

        async def find(chart: Chart, end: Place) -> Way | None:
            if not self._is_working():
                # Switched off in the meantime: no more work.
                return None
            way = await asyncio.to_thread(find_way, chart, here, end, speeds, tides)
            if way is None:
                return None
            pauses = tuple(pause and now + pause for pause in way.pauses)
            return replace(way, pauses=pauses)

        self._barrier = None
        if area.holds(goal, _EDGE_CELLS):
            way = await find(chart, goal)
            if way is not None and way.complete:
                return chart, way
        if not self._is_working():
            return chart, None
        if self._is_current():
            # The rest can take a while, or fail: the boat already avoids what is near.
            world.follow(chart, world.way)
        wide = await self._whole_way(session, here, goal)
        if wide is None:
            return chart, None
        whole = await asyncio.to_thread(Chart.draw, *wide, needed)
        far = await find(whole, goal)
        if far is None:
            return chart, None
        if not far.complete:
            await self._explain(whole, here, goal)
        end, rest = _leave(area, here, far.places)
        way = await find(chart, end)
        if way is None:
            return chart, None
        if rest and (way.complete or distance(*way.places[-1], *end) < _CLOSE):
            pauses = (*way.pauses, *far.pauses[-len(rest) :])
            return chart, replace(far, places=(*way.places, *rest), pauses=pauses)
        if far.complete and not way.complete:
            # Only the detailed chart shows what is in the way.
            await self._explain(chart, here, end)
        return chart, replace(way, complete=way.complete and not rest and far.complete)

    async def _explain(self, chart: Chart, here: Place, goal: Place) -> None:
        """Find out how much water is missing on the best way to the waypoint."""
        world = self._world
        found = await asyncio.to_thread(
            find_barrier, chart, here, goal, world.tide_level()
        )
        if found is None:
            return
        place, rise = found
        high = world.highest_level()
        counted = high if world.tide_use is TideUse.EXPECTED else 0
        self._barrier = {
            "place": list(place),
            # With the highest tide the boat counts on; unknown when it is high land.
            "depth": None
            if rise == NEVER
            else world.needed_depth + (counted - rise) / STEPS,
            "needed": world.needed_depth,
            "tide_helps": world.tide_use is TideUse.LOWEST and 0 < rise <= high,
        }

    async def _surroundings(
        self, session: aiohttp.ClientSession, here: Place
    ) -> _Heights | None:
        """Return the depths around the boat, and keep them for the next plan."""
        if self._near is None or distance(*self._near_place, *here) > _REFRESH:
            area = area_near(here, _NEAR)
            if area is None:
                return None
            self._near = area, await fetch(session, self._address, area)
            self._near_place = here
        return self._near

    async def _whole_way(
        self, session: aiohttp.ClientSession, here: Place, goal: Place
    ) -> _Heights | None:
        wanted = self._world.voyage, goal
        if (
            self._wide is None
            or self._wide_goal != wanted
            or not self._wide[0].holds(here)
        ):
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
            self._wide_goal = wanted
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
