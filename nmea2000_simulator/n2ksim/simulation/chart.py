"""The depths of an area: where the yacht can sail, and where not."""

from __future__ import annotations

from array import array
from collections.abc import Iterator
from dataclasses import dataclass, field
import math

from .geometry import METERS_PER_DEGREE, move

# The marks of a cell: land or too shallow, next to that, and open water.
SHALLOW, EDGE, OPEN = range(3)

type Cell = tuple[int, int]
type Place = tuple[float, float]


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
    """An area in which every cell tells whether it is deep enough."""

    area: Area
    marks: bytes = field(repr=False)

    @classmethod
    def draw(cls, area: Area, heights: array[float], needed: float) -> Chart:
        """Mark the cells, given the height of the bottom above the lowest tide."""
        columns = area.columns
        # A hole in the data is land. Comparing with it is always false.
        deep = bytes(height <= -needed for height in heights)
        # Every cell with its two neighbors, and then that row with both other rows.
        full = (1 << 8 * columns) - 1
        rows = [
            int.from_bytes(deep[start : start + columns])
            for start in range(0, len(deep), columns)
        ]
        # A bit per cell: the edge of the area counts as open water.
        wide = [
            row & ((row >> 8) | (1 << 8 * (columns - 1))) & (((row << 8) & full) | 1)
            for row in rows
        ]
        marks = bytearray()
        for index, row in enumerate(rows):
            above = wide[max(index - 1, 0)]
            below = wide[min(index + 1, len(wide) - 1)]
            # Each byte is 0 or 1, so the sum is 0, 1 or 2 without a carry.
            marks += (row + (wide[index] & above & below)).to_bytes(columns)
        return cls(area, bytes(marks))

    def mark(self, cell: Cell) -> int:
        """Return how safe a cell is; outside the chart nothing is known."""
        row, column = cell
        if 0 <= row < self.area.rows and 0 <= column < self.area.columns:
            return self.marks[row * self.area.columns + column]
        return OPEN

    def safety(self, start: Place, end: Place) -> int:
        """Return the worst mark on the straight line between two places."""
        worst = OPEN
        for cell in self._between(start, end):
            worst = min(worst, self.mark(cell))
            if worst == SHALLOW:
                break
        return worst

    def _between(self, start: Place, end: Place) -> Iterator[Cell]:
        first, last = self.area.cell(start), self.area.cell(end)
        # Some steps in every cell, so that a line can not slip through a corner.
        steps = 4 * max(abs(last[0] - first[0]), abs(last[1] - first[1]), 1)
        for step in range(steps + 1):
            part = step / steps
            yield self.area.cell(
                (
                    start[0] + (end[0] - start[0]) * part,
                    start[1] + (end[1] - start[1]) * part,
                )
            )

    def room(self, start: Place, track: float, limit: float) -> float:
        """Return how far the water is deep enough along a track, in meters."""
        step = min(self.area.cell_height, self.area.cell_width)
        away = 0.0
        while away < limit:
            away += step
            place = move(*start, away * math.cos(track), away * math.sin(track))
            if self.mark(self.area.cell(place)) == SHALLOW:
                return away - step
        return limit
