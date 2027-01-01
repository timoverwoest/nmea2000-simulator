"""The fastest safe way over the water, around land and shallows.

The router only decides where the boat goes. A sailing boat also gets to windward, by
tacking: the speed in such a direction is what it makes good. When to tack is up to the
helmsman.
"""

from __future__ import annotations

from collections.abc import Sequence
from dataclasses import dataclass, replace
import heapq
from itertools import pairwise
import math
import time

from .chart import NARROW, NEVER, SHALLOW, Area, Cell, Chart, Place

type Vector = tuple[float, float]

# To the eight neighbors, and the jumps of a knight for smoother lines.
_MOVES = [
    (row, column)
    for row in range(-2, 3)
    for column in range(-2, 3)
    if math.gcd(row, column) == 1
]
# It is better to stay a little away from the shore.
_EDGE_COST = 3
# A boat in a harbor first goes to open water this near.
_LEAVE_CELLS = 12
# The search runs beside the bus, and rests so much longer than it works: otherwise the
# protection of the computer would stop the traffic.
_BREATHE_CELLS = 300
_REST = 1.5
# The seconds between two levels of the tide, and how many of those are kept as margin.
TIDE_STEP = 600
_MARGIN = 2
# How often a plan to wait may change before it is given up.
_MAX_ATTEMPTS = 500


@dataclass(frozen=True, slots=True)
class Way:
    """The places to sail to, one after the other."""

    places: tuple[Place, ...]
    # Whether it leads to the destination, and not just to a place near it.
    complete: bool
    # Before this moment, the water on the way to each place is not high enough.
    pauses: tuple[float, ...]
    # How long the boat waits in all, in seconds.
    waiting: float
    # Where the first leg starts.
    origin: Place


class Speeds:
    """How fast the boat gets anywhere over the ground, tacking included."""

    def __init__(self, through_water: Sequence[Vector], current: Vector) -> None:
        """Initialize with the velocities the boat can sail, as north and east."""
        self._corners = [
            (north + current[0], east + current[1])
            for north, east in _hull(through_water)
        ]
        self.fastest = max(math.hypot(*corner) for corner in self._corners)

    def towards(self, direction: float) -> float:
        """Return the speed in a direction; zero when the current is too strong."""
        north, east = math.cos(direction), math.sin(direction)
        best = 0.0
        for one, other in pairwise([*self._corners, self._corners[0]]):
            # Where does the line in this direction cross this side?
            side = other[0] - one[0], other[1] - one[1]
            slope = north * side[1] - east * side[0]
            if abs(slope) < 1e-12:
                continue
            part = (one[0] * east - one[1] * north) / slope
            if -1e-9 <= part <= 1 + 1e-9:
                best = max(best, (one[0] * side[1] - one[1] * side[0]) / slope)
        return best


def _hull(points: Sequence[Vector]) -> list[Vector]:
    """Return the corners of the area around all points."""
    ordered = sorted(set(points))

    def half(line: Sequence[Vector]) -> list[Vector]:
        corners: list[Vector] = []
        for point in line:
            while len(corners) > 1 and _turn(corners[-2], corners[-1], point) <= 0:
                corners.pop()
            corners.append(point)
        return corners[:-1]

    return [*half(ordered), *half(ordered[::-1])]


def _turn(one: Vector, two: Vector, three: Vector) -> float:
    return (two[0] - one[0]) * (three[1] - one[1]) - (two[1] - one[1]) * (
        three[0] - one[0]
    )


class _Breather:
    """Lets other work go first during a long search."""

    def __init__(self) -> None:
        self._count = 0
        self._began = time.perf_counter()

    def step(self) -> None:
        """Count a cell, and rest now and then."""
        self._count += 1
        if self._count % _BREATHE_CELLS == 0:
            time.sleep(_REST * (time.perf_counter() - self._began))
            self._began = time.perf_counter()


class Tidetable:
    """The level of the tide at regular times from now on, in the steps of a chart."""

    def __init__(self, levels: Sequence[int] = ()) -> None:
        """Take a level for every ten minutes; after those, count on the lowest tide."""
        # The boat can be a bit early or late.
        margin = range(-_MARGIN, _MARGIN + 1)
        last = len(levels) - 1
        self.levels = [
            min(levels[min(max(index + shift, 0), last)] for shift in margin)
            for index in range(len(levels))
        ]
        self.levels.append(0)
        self.highest = max(self.levels)
        self._openings: dict[int, list[float]] = {}

    def level(self, moment: float) -> int:
        """Return the level after so many seconds."""
        return self.levels[min(int(moment / TIDE_STEP), len(self.levels) - 1)]

    def lowest(self, start: float, end: float) -> int:
        """Return the lowest level in a period."""
        last = len(self.levels) - 1
        first, final = (min(int(item / TIDE_STEP), last) for item in (start, end))
        return min(self.levels[first : final + 1])

    def opening(self, moment: float, rise: int) -> float:
        """Return the first moment from this one with enough tide."""
        if rise not in self._openings:
            following, result = math.inf, []
            for index in reversed(range(len(self.levels))):
                if self.levels[index] >= rise:
                    following = index * TIDE_STEP
                result.append(following)
            self._openings[rise] = result[::-1]
        index = min(int(moment / TIDE_STEP), len(self.levels) - 1)
        return max(moment, self._openings[rise][index])


@dataclass(frozen=True, slots=True)
class _Stop:
    """A place on the way, with the lowest tide on the leg which leads to it."""

    place: Place
    level: int = 0
    # How long the boat waits before that leg, and until when.
    wait: float = 0
    until: float = 0


def find_way(
    chart: Chart,
    start: Place,
    goal: Place,
    speeds: Speeds,
    tides: Tidetable | None = None,
) -> Way | None:
    """Return the fastest way, or None when the boat can not go anywhere.

    Without a way to the goal, it ends at the nearest place which the boat can reach.
    """
    area, tides = chart.area, tides or Tidetable()
    first = nearest_water(chart, area.cell(start), tides.level(0))
    if first is None:
        return None
    last = area.cell(goal)
    cells, stops = _search(chart, first, last, speeds, tides)
    complete = cells[-1] == last
    # The middle of the first and the last cell stay on the way when they are needed.
    stops.insert(0, replace(stops[0], place=start))
    if complete:
        stops.append(_Stop(goal, stops[-1].level))
    # A second time, because the first one stops at the first obstacle.
    stops = _straighten(chart, _straighten(chart, stops))
    return Way(
        tuple(stop.place for stop in stops[1:]),
        complete,
        tuple(stop.until for stop in stops[1:]),
        sum(stop.wait for stop in stops),
        start,
    )


def find_barrier(
    chart: Chart, start: Place, goal: Place, level: int = 0
) -> tuple[Place, int] | None:
    """Return the worst place on the deepest way, and how much tide it needs."""
    area, rises = chart.area, chart.rises
    first = nearest_water(chart, area.cell(start), level)
    if first is None or not area.holds(goal):
        return None
    rows, columns = area.rows, area.columns
    begin = first[0] * columns + first[1]
    row, column = area.cell(goal)
    end = row * columns + column
    came = {begin: begin}
    # Flood the chart, and let the water rise only when it can not go on.
    waiting: list[list[int]] = [[] for _ in range(NEVER + 1)]
    waiting[rises[begin]].append(begin)
    breather = _Breather()
    for height, cells in enumerate(waiting):
        while cells and end not in came:
            index = cells.pop()
            breather.step()
            row, column = divmod(index, columns)
            for following, exists in (
                (index - columns, row > 0),
                (index + columns, row < rows - 1),
                (index - 1, column > 0),
                (index + 1, column < columns - 1),
            ):
                if exists and following not in came:
                    came[following] = index
                    waiting[max(height, rises[following])].append(following)
    worst = index = end
    while index != begin:
        index = came[index]
        if rises[index] > rises[worst]:
            worst = index
    return area.place(divmod(worst, columns)), rises[worst]


def nearest_water(chart: Chart, cell: Cell, level: int) -> Cell | None:
    """Return the nearest cell which is deep enough, or None when it is far away."""
    for radius in range(_LEAVE_CELLS + 1):
        ring = [
            (cell[0] + row, cell[1] + column)
            for row in range(-radius, radius + 1)
            for column in range(-radius, radius + 1)
            if max(abs(row), abs(column)) == radius
        ]
        found = [
            place
            for place in ring
            if 0 <= place[0] < chart.area.rows
            and 0 <= place[1] < chart.area.columns
            and chart.mark(place, level) != SHALLOW
        ]
        if found:
            return min(found, key=lambda place: math.dist(place, cell))
    return None


def _moves(area: Area, speeds: Speeds) -> list[tuple[int, int, float, list[Cell]]]:
    """Return the steps to other cells, how long they take, and what they pass."""
    result = []
    for down, along in _MOVES:
        north, east = -down * area.cell_height, along * area.cell_width
        speed = speeds.towards(math.atan2(east, north))
        if speed > 0:
            # A diagonal step must not cut a corner of the land.
            passed = {
                (round(down * part), round(along * other))
                for part in (0.49, 0.51)
                for other in (0.49, 0.51)
            } - {(0, 0)}
            result.append((down, along, math.hypot(north, east) / speed, [*passed]))
    return result


def _search(
    chart: Chart, first: Cell, last: Cell, speeds: Speeds, tides: Tidetable
) -> tuple[list[Cell], list[_Stop]]:
    """Return the fastest way (A*), to the goal or close to it, and the stops there.

    The boat may wait anywhere, so arriving earlier is never a disadvantage. Where it
    really waits is decided afterwards.
    """
    rows, columns = chart.area.rows, chart.area.columns
    rises, around = chart.rises, chart.around
    height, width = chart.area.cell_height, chart.area.cell_width
    moves = _moves(chart.area, speeds)

    def away(row: int, column: int) -> float:
        return math.hypot((row - last[0]) * height, (column - last[1]) * width)

    start = first[0] * columns + first[1]
    costs = {start: 0.0}
    # The real time, without the extra cost of sailing near the shore.
    moments = {start: 0.0}
    waits: dict[int, float] = {}
    came = {start: start}
    done = bytearray(rows * columns)
    queue = [(away(*first) / speeds.fastest, start)]
    closest, nearest = away(*first), start
    breather = _Breather()
    while queue:
        index = heapq.heappop(queue)[1]
        if done[index]:
            continue
        done[index] = 1
        row, column = divmod(index, columns)
        if (distance := away(row, column)) < closest:
            closest, nearest = distance, index
        if (row, column) == last:
            break
        breather.step()
        for down, along, seconds, passed in moves:
            below, beside = row + down, column + along
            if not (0 <= below < rows and 0 <= beside < columns):
                continue
            following = below * columns + beside
            rise = rises[following]
            if done[following] or rise > tides.highest:
                continue
            for part, other in passed:
                rise = max(rise, rises[(row + part) * columns + column + other])
            moment, wait = moments[index] + seconds, 0.0
            if rise > tides.level(moment):
                wait = tides.opening(moment, rise) - moment
                if wait == math.inf:
                    continue
                moment += wait
            near = around[following] > tides.level(moment)
            cost = costs[index] + wait + (seconds * _EDGE_COST if near else seconds)
            if cost < costs.get(following, math.inf):
                costs[following], moments[following] = cost, moment
                waits[following] = wait
                came[following] = index
                estimate = cost + away(below, beside) / speeds.fastest
                heapq.heappush(queue, (estimate, following))
    way = [nearest]
    while way[-1] != start:
        way.append(came[way[-1]])
    way.reverse()
    waiting = _wait_once(
        [waits.get(index, 0.0) for index in way],
        [moments[index] for index in way],
        [rises[index] for index in way],
        tides,
    )
    cells = [divmod(index, columns) for index in way]
    return cells, [
        _Stop(chart.area.place(cell), tides.level(moment), wait, until)
        for cell, (wait, until, moment) in zip(cells, waiting, strict=True)
    ]


def _wait_once(
    waits: list[float], moments: list[float], rises: list[int], tides: Tidetable
) -> list[tuple[float, float, float]]:
    """Return per cell how long and until when to wait for it, and the arrival.

    The search crosses a shallow area step by step, as soon as each cell is deep enough.
    The boat rather waits once, in front of it all, where it does not fall dry. Only when
    the water falls too soon for that, the steps of the search stay.
    """
    sailing = [
        moment - before - wait
        for (before, moment), wait in zip(pairwise([0.0, *moments]), waits, strict=True)
    ]
    plan, arrivals = [0.0] * len(waits), [0.0] * len(waits)
    index, attempts = 1, 0
    while index < len(waits):
        arrival = arrivals[index - 1] + plan[index] + sailing[index]
        extra = tides.opening(arrival, rises[index]) - arrival
        if extra <= 0:
            arrivals[index] = arrival
            index += 1
            continue
        attempts += 1
        if extra == math.inf or attempts > _MAX_ATTEMPTS:
            # The water falls too soon: cross it step by step after all.
            plan, arrivals = waits, moments
            break
        # Wait longer where the boat already waits, or else at the last good place.
        fine = [
            place
            for place in range(1, index + 1)
            if rises[place - 1]
            <= tides.lowest(
                arrivals[place - 1], arrivals[place - 1] + plan[place] + extra
            )
        ] or [1]
        index = next((place for place in reversed(fine) if plan[place]), fine[-1])
        plan[index] += extra
    return [
        (wait, arrival - sailed if wait else 0.0, arrival)
        for wait, arrival, sailed in zip(plan, arrivals, sailing, strict=True)
    ]


def _straighten(chart: Chart, stops: list[_Stop]) -> list[_Stop]:
    """Leave out the places which the boat does not need to pass."""

    def leg(one: int, other: int) -> tuple[int, int]:
        level = min(stop.level for stop in stops[one + 1 : other + 1])
        line = stops[one].place, stops[other].place
        return chart.leg(*line, lambda _: level), level

    result = [stops[0]]
    index = 0
    while index < len(stops) - 1:
        following = index + 1
        allowed, level = leg(index, following)
        while following < len(stops) - 1 and not stops[following + 1].wait:
            allowed = min(allowed, leg(following, following + 1)[0])
            reached, lowest = leg(index, following + 1)
            if reached < max(allowed, NARROW):
                break
            following, level = following + 1, lowest
        # Only the first leg can have a pause, and it stays there.
        first = stops[index + 1]
        result.append(
            replace(stops[following], level=level, wait=first.wait, until=first.until)
        )
        index = following
    return result
