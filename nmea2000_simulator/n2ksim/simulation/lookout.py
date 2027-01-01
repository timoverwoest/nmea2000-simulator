"""Keeps the boat away from shallow water, on the chart and with the tide.

The lookout predicts where the boat goes in the next minute. On the way to a waypoint it
then chooses another heading, or waits for higher water. Otherwise it stops the boat:
only the user knows where to go instead.
"""

from __future__ import annotations

from dataclasses import dataclass, field
from enum import StrEnum
import math
from typing import TYPE_CHECKING, Any

from .chart import BERTH, SHALLOW, STEPS, Chart
from .geometry import KNOT, angle_between, bearing, clamp, move, wrap

if TYPE_CHECKING:
    from .world import World

# The lookout sees this far ahead, and a boat at anchor wants more room.
_AHEAD_SECONDS = 60
_RESUME_SECONDS = 90
# In a narrow channel, the boat makes short tacks.
_NARROW_SECONDS = 20
_STEP_SECONDS = 5
# After a stop the boat has no speed yet.
_MIN_SPEED = 3 * KNOT
_MAX_TURN = math.radians(6)
# Going to the next place, as far as the current allows.
_DIRECT = math.radians(45)
# The headings to try, each time a bit farther from the wanted one. Turning back is the
# last thing to do.
_FORWARD, _BACK = (
    [side * angle for angle in angles for side in (1, -1)]
    for angles in (range(10, 101, 10), range(110, 181, 10))
)


class Halt(StrEnum):
    """Why the boat does not sail on."""

    SHALLOW = "shallow"
    TIDE = "tide"
    # The boat can not come closer to its waypoint.
    END = "end"


@dataclass(slots=True)
class Lookout:
    """What the lookout has decided."""

    halt: Halt | None = None
    # When the water is high enough, in seconds since 1970.
    until: float | None = None
    # Another heading than the wanted one.
    detour: float | None = None
    _orders: tuple[Any, ...] | None = field(default=None, repr=False)
    _chart: Chart | None = field(default=None, repr=False)

    def relax(self) -> None:
        """Let the boat go: there is nothing to look out for."""
        self.halt = self.until = self.detour = self._orders = self._chart = None

    def watch_course(self, world: World, chart: Chart, heading: float) -> None:
        """Stop before shallow water; only after another order the boat may go on."""
        # Another chart or the first prediction of the tide can change the answer.
        orders = (*world.orders, world.misses_tide)
        if self.halt is not None and self._orders == orders and self._chart is chart:
            return
        seconds, speed = _AHEAD_SECONDS, max(world.speed_water, _MIN_SPEED)
        if self.halt is not None:
            # At anchor, the log only measures the current.
            seconds, speed = _RESUME_SECONDS, world.cruising_speed
        self.relax()
        self._orders, self._chart = orders, chart
        if not _is_clear(world, chart, heading, seconds, speed):
            self.halt = Halt.SHALLOW

    def watch_way(
        self, world: World, chart: Chart, heading: float, closest: float
    ) -> None:
        """Wait for the tide, or find a way around shallow water.

        The closest angle to the wind is the one at which the boat still sails.
        """
        speed = max(world.speed_water, _MIN_SPEED)
        self.relax()
        way = world.way
        if way is not None and world.clock() < way.pauses[0]:
            self.halt, self.until = Halt.TIDE, way.pauses[0]
        elif world.is_at_end:
            self.halt = Halt.END
        elif not self._is_free(world, chart, heading, speed):
            self.detour = _find_detour(world, chart, heading, closest, speed)
            if self.detour is None:
                self.halt = Halt.SHALLOW

    def _is_free(
        self, world: World, chart: Chart, heading: float, speed: float
    ) -> bool:
        # Behind the next place, the boat goes another way.
        seconds = min(_AHEAD_SECONDS, world.next_distance / speed)
        if _is_clear(world, chart, heading, seconds, speed):
            return True
        if not _is_clear(
            world, chart, heading, min(seconds, _NARROW_SECONDS), speed, 0
        ):
            return False
        here = world.latitude, world.longitude
        direction = bearing(*here, *world.next_place)
        # The planned way can lead through a channel without room at both sides.
        return (
            max(
                abs(angle_between(heading, direction)),
                abs(angle_between(world.heading, direction)),
            )
            < _DIRECT
            and chart.safety(here, world.next_place, world.level_ahead, seconds * speed)
            != SHALLOW
        )


def _find_detour(
    world: World, chart: Chart, heading: float, closest: float, speed: float
) -> float | None:
    """Return the nearest heading on which the boat can sail on."""
    for turns in (_FORWARD, _BACK):
        for seconds, berth in (
            (_AHEAD_SECONDS, BERTH),
            (_AHEAD_SECONDS, 0),
            (_NARROW_SECONDS, 0),
        ):
            for turn in turns:
                other = wrap(heading + math.radians(turn))
                off = abs(angle_between(other, world.pilot.wind_direction))
                if off >= closest and _is_clear(
                    world, chart, other, seconds, speed, berth
                ):
                    return other
    return None


def _is_clear(
    world: World,
    chart: Chart,
    wanted: float,
    seconds: float,
    speed: float,
    berth: float = BERTH,
) -> bool:
    """Return whether the water is deep enough where the boat goes."""
    most = min(_MAX_TURN, speed / world.yacht.design.length * math.radians(20))
    latitude, longitude, heading = world.latitude, world.longitude, world.heading
    north, east = world.current
    fixed = world.fixed_turn(speed)
    wind = world.pilot.wind_direction
    for step in range(1, math.ceil(seconds / _STEP_SECONDS) + 1):
        if fixed is None:
            error = angle_between(heading, wanted)
            turn = clamp(error / _STEP_SECONDS, -most, most)
        else:
            turn = fixed
        heading = wrap(heading + turn * _STEP_SECONDS)
        # The boat slips away from the wind.
        side = 1 if angle_between(heading, wind) > 0 else -1
        course = heading - side * abs(world.leeway)
        ahead, aside = math.cos(course), math.sin(course)
        latitude, longitude = move(
            latitude,
            longitude,
            (north + speed * ahead) * _STEP_SECONDS,
            (east + speed * aside) * _STEP_SECONDS,
        )
        level = world.level_ahead(step * _STEP_SECONDS * speed)
        for side in (0, -berth, berth) if berth else (0,):
            place = move(latitude, longitude, -side * aside, side * ahead)
            if chart.rise(chart.area.cell(place)) > level:
                return False
    return True


def in_steps(height: float | None) -> int:
    """Return a tide in the steps of the chart, rounded down; unknown is the lowest."""
    return 0 if height is None else max(0, math.floor(height * STEPS))
