"""The fastest safe way over the water, around land and shallows.

The router only decides where the boat goes. A sailing boat also gets to windward, by
tacking: the speed in such a direction is what it makes good. When to tack is up to the
helmsman.
"""

from __future__ import annotations

from collections.abc import Sequence
from dataclasses import dataclass
import heapq
from itertools import pairwise
import math
import time

from .chart import OPEN, SHALLOW, Cell, Chart, Place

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


@dataclass(frozen=True, slots=True)
class Way:
    """The places to sail to, one after the other."""

    places: tuple[Place, ...]
    # Whether it leads to the destination, and not just to a place near it.
    complete: bool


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


def find_way(chart: Chart, start: Place, goal: Place, speeds: Speeds) -> Way | None:
    """Return the fastest way, or None when the boat can not go anywhere.

    Without a way to the goal, it ends at the nearest place which the boat can reach.
    """
    area = chart.area
    first = _nearest_water(chart, area.cell(start))
    if first is None:
        return None
    last = area.cell(goal)
    cells = _search(chart, first, last, speeds)
    complete = cells[-1] == last
    places = [start, *map(area.place, cells[1:])]
    if complete:
        places = [*places[:-1], goal] if len(places) > 1 else [start, goal]
    elif len(places) == 1:
        places.append(area.place(first))
    # A second time, because the first one stops at the first obstacle.
    places = _straighten(chart, _straighten(chart, places))
    return Way(tuple(places[1:]), complete)


def _nearest_water(chart: Chart, cell: Cell) -> Cell | None:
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
            and chart.mark(place) != SHALLOW
        ]
        if found:
            return min(found, key=lambda place: math.dist(place, cell))
    return None


def _search(chart: Chart, first: Cell, last: Cell, speeds: Speeds) -> list[Cell]:
    """Return the cells on the fastest way (A*), to the goal or close to it."""
    rows, columns, marks = chart.area.rows, chart.area.columns, chart.marks
    height, width = chart.area.cell_height, chart.area.cell_width
    moves = []
    for down, along in _MOVES:
        north, east = -down * height, along * width
        speed = speeds.towards(math.atan2(east, north))
        if speed > 0:
            # A diagonal step must not cut a corner of the land.
            passed = {
                (round(down * part), round(along * other))
                for part in (0.49, 0.51)
                for other in (0.49, 0.51)
            } - {(0, 0)}
            moves.append((down, along, math.hypot(north, east) / speed, [*passed]))

    def away(row: int, column: int) -> float:
        return math.hypot((row - last[0]) * height, (column - last[1]) * width)

    start = first[0] * columns + first[1]
    times = {start: 0.0}
    came = {start: start}
    done = bytearray(rows * columns)
    queue = [(away(*first) / speeds.fastest, start)]
    closest, nearest = away(*first), start
    count, began = 0, time.perf_counter()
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
        count += 1
        if count % _BREATHE_CELLS == 0:
            time.sleep(_REST * (time.perf_counter() - began))
            began = time.perf_counter()
        for down, along, cost, passed in moves:
            below, beside = row + down, column + along
            if not (0 <= below < rows and 0 <= beside < columns):
                continue
            following = below * columns + beside
            mark = marks[following]
            if done[following] or mark == SHALLOW:
                continue
            if any(
                marks[(row + part) * columns + column + other] == SHALLOW
                for part, other in passed
            ):
                continue
            moment = times[index] + (cost if mark == OPEN else cost * _EDGE_COST)
            if moment < times.get(following, math.inf):
                times[following] = moment
                came[following] = index
                estimate = moment + away(below, beside) / speeds.fastest
                heapq.heappush(queue, (estimate, following))
    cells = [nearest]
    while cells[-1] != start:
        cells.append(came[cells[-1]])
    return [divmod(index, columns) for index in reversed(cells)]


def _straighten(chart: Chart, places: list[Place]) -> list[Place]:
    """Leave out the places which the boat does not need to pass."""
    result = [places[0]]
    index = 0
    while index < len(places) - 1:
        allowed = chart.safety(places[index], places[index + 1])
        following = index + 1
        while following < len(places) - 1:
            allowed = min(
                allowed, chart.safety(places[following], places[following + 1])
            )
            if chart.safety(places[index], places[following + 1]) < allowed:
                break
            following += 1
        result.append(places[following])
        index = following
    return result
