"""The depths of an area: where the yacht can sail, and where not."""

from __future__ import annotations

from array import array
from collections.abc import Callable, Iterator
from dataclasses import dataclass, field
import math

from .geometry import METERS_PER_DEGREE, bearing, distance, move

# The marks of a cell: land or too shallow, next to that, and open water.
SHALLOW, EDGE, OPEN = range(3)
# A leg with something shallow on it, or so close beside it that the boat needs care.
IMPASSABLE, NARROW, GOOD = range(3)
# The room which the boat wants at both sides, in meters.
BERTH = 20
# The steps of the tide in a meter, and the number for a place without water.
STEPS = 10
NEVER = 255
_HIGH = 25

type Cell = tuple[int, int]
type Place = tuple[float, float]
# The tide which the boat meets after so many meters.
type Level = Callable[[float], int]


def always_lowest(_: float) -> int:
    """Count on no more water than the chart promises."""
    return 0


@dataclass(frozen=True, slots=True)
class Area:
    """A part of the map, divided into cells. The first row is the north."""

    south: float
    west: float
    north: float
    east: float
    rows: int
    columns: int

    @property
    def cell_height(self) -> float:
        """Return the size of a cell from south to north, in meters."""
        return (self.north - self.south) / self.rows * METERS_PER_DEGREE

    @property
    def cell_width(self) -> float:
        """Return the size of a cell from west to east, in meters."""
        scale = METERS_PER_DEGREE * math.cos(math.radians(self.south + self.north) / 2)
        return (self.east - self.west) / self.columns * scale

    def cell(self, place: Place) -> Cell:
        """Return the row and the column of a place; they can be outside the area."""
        latitude, longitude = place
        down = (self.north - latitude) / (self.north - self.south)
        along = (longitude - self.west) / (self.east - self.west)
        return math.floor(down * self.rows), math.floor(along * self.columns)

    def place(self, cell: Cell) -> Place:
        """Return the center of a cell."""
        row, column = cell
        return (
            self.north - (row + 0.5) / self.rows * (self.north - self.south),
            self.west + (column + 0.5) / self.columns * (self.east - self.west),
        )

    def holds(self, place: Place, edge: int = 0) -> bool:
        """Return whether a place is in this area, and not within its edge."""
        row, column = self.cell(place)
        return edge <= row < self.rows - edge and edge <= column < self.columns - edge


@dataclass(frozen=True, slots=True)
class Chart:
    """An area in which every cell tells how much tide the yacht needs there.

    The unit is a step of ten centimeters. Zero is always deep enough.
    """

    area: Area
    rises: bytes = field(repr=False)
    # The same for a cell with everything next to it.
    around: bytes = field(repr=False)

    @classmethod
    def draw(cls, area: Area, heights: array[float], needed: float) -> Chart:
        """Measure the cells, given the bottom above the lowest tide, in meters."""
        columns = area.columns
        rises = bytes(_rise(height, needed) for height in heights)
        rows = [
            rises[start : start + columns] for start in range(0, len(rises), columns)
        ]
        # Every cell with its two neighbors, and then that row with both other rows.
        # Outside the area, nothing is known to be shallow.
        wide = [
            bytes(map(max, row, row[1:] + b"\0", b"\0" + row[:-1], strict=True))
            for row in rows
        ]
        around = b"".join(
            bytes(
                map(
                    max,
                    row,
                    wide[max(index - 1, 0)],
                    wide[min(index + 1, len(wide) - 1)],
                    strict=True,
                )
            )
            for index, row in enumerate(wide)
        )
        return cls(area, rises, around)

    def rise(self, cell: Cell) -> int:
        """Return how much tide a cell needs; outside the chart nothing is known."""
        row, column = cell
        if 0 <= row < self.area.rows and 0 <= column < self.area.columns:
            return self.rises[row * self.area.columns + column]
        return 0

    def mark(self, cell: Cell, level: int = 0) -> int:
        """Return how safe a cell is when the tide has reached this level."""
        row, column = cell
        if 0 <= row < self.area.rows and 0 <= column < self.area.columns:
            index = row * self.area.columns + column
            return (self.rises[index] <= level) + (self.around[index] <= level)
        return OPEN

    def safety(
        self,
        start: Place,
        end: Place,
        level: Level = always_lowest,
        limit: float = math.inf,
    ) -> int:
        """Return the worst mark on the (first) meters of a line between two places."""
        worst = OPEN
        for away, cell in self._between(start, end):
            if away > limit:
                break
            worst = min(worst, self.mark(cell, level(away)))
            if worst == SHALLOW:
                break
        return worst

    def leg(self, start: Place, end: Place, level: Level = always_lowest) -> int:
        """Return how good a leg is: impassable, narrow, or the worst mark beside it."""
        if self.safety(start, end, level) == SHALLOW:
            return IMPASSABLE
        track = bearing(*start, *end)
        north, east = -BERTH * math.sin(track), BERTH * math.cos(track)
        beside = min(
            self.safety(
                move(*start, side * north, side * east),
                move(*end, side * north, side * east),
                level,
            )
            for side in (1, -1)
        )
        return NARROW + beside

    def _between(self, start: Place, end: Place) -> Iterator[tuple[float, Cell]]:
        """Return the cells on a line in the area, and how far they are from its start."""
        first, last = self.area.cell(start), self.area.cell(end)
        length = distance(*start, *end)
        # Some steps in every cell, so that a line can not slip through a corner.
        steps = 4 * max(abs(last[0] - first[0]), abs(last[1] - first[1]), 1)
        for step in range(steps + 1):
            part = step / steps
            place = (
                start[0] + (end[0] - start[0]) * part,
                start[1] + (end[1] - start[1]) * part,
            )
            if not self.area.holds(place):
                # Outside it nothing is known, and a line can be hundreds of miles long.
                return
            yield part * length, self.area.cell(place)

    def room(
        self, start: Place, track: float, limit: float, level: Level = always_lowest
    ) -> float:
        """Return how far the water is deep enough along a track, in meters."""
        step = min(self.area.cell_height, self.area.cell_width)
        away = 0.0
        while away < limit:
            away += step
            place = move(*start, away * math.cos(track), away * math.sin(track))
            if self.mark(self.area.cell(place), level(away)) == SHALLOW:
                return away - step
        return limit


def _rise(height: float, needed: float) -> int:
    if height <= -needed:
        return 0
    # A hole in the data is land. Comparing with it is always false.
    if height + needed < _HIGH:
        # Without rounding, a tiny error of the numbers would cost a whole step.
        return math.ceil(round((height + needed) * STEPS, 3))
    return NEVER
