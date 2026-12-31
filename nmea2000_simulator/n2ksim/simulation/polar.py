"""A polar diagram: how fast a yacht sails at each wind speed and wind angle."""

from __future__ import annotations

from bisect import bisect_right
from collections.abc import Callable, Sequence
from itertools import pairwise
import math
from operator import itemgetter

_MAX_CHARACTERS = 50_000
_MAX_ROWS = 181
_MAX_COLUMNS = 60
_MAX_KNOTS = 100
_MAX_NAME = 80


class PolarError(ValueError):
    """The file is not a polar diagram."""


class Polar:
    """A table of boat speeds, with straight lines between its points.

    Angles are in degrees and speeds in knots, as in the file.
    """

    def __init__(self, name: str, text: str) -> None:
        """Read a table with a wind speed per column and a wind angle per row."""
        if len(text) > _MAX_CHARACTERS:
            raise PolarError("The polar is too large")
        shown = "".join(sign for sign in name if sign.isprintable())
        self.name = shown.strip()[:_MAX_NAME] or "polar"
        try:
            text.encode()
        except UnicodeEncodeError as err:
            raise PolarError("The polar is not a valid text") from err
        self.text = text
        lines = [line for line in text.lstrip("\ufeff").splitlines() if line.strip()]
        if not 3 <= len(lines) <= _MAX_ROWS + 1:
            raise PolarError(f"A polar needs a heading and 2 to {_MAX_ROWS} rows")
        separator = next((sign for sign in ";\t," if sign in lines[0]), None)
        header, *rows = (
            [cell.strip() for cell in line.split(separator)] for line in lines
        )
        # Spreadsheets like to add an empty column at the end.
        while header and not header[-1]:
            header.pop()
        if not 3 <= len(header) <= _MAX_COLUMNS + 1:
            raise PolarError(f"A polar needs 2 to {_MAX_COLUMNS} wind speeds")
        self.winds = [_number(cell, 1, _MAX_KNOTS) for cell in header[1:]]
        self.angles: list[float] = []
        # The boat speeds, a row per wind angle.
        self.speeds: list[list[float]] = []
        for number, row in enumerate(rows, start=2):
            if len(row) < len(header) or any(row[len(header) :]):
                raise PolarError(f"Line {number} needs {len(header)} values")
            angle, *speeds = (
                _number(cell, number, _MAX_KNOTS if index else 180)
                for index, cell in enumerate(row[: len(header)])
            )
            self.angles.append(angle)
            self.speeds.append(speeds)
        for values, name_of_values in (
            (self.winds, "wind speeds"),
            (self.angles, "wind angles"),
        ):
            if any(high <= low for low, high in pairwise(values)):
                raise PolarError(f"The {name_of_values} must go up")
        self.fastest = max(max(row) for row in self.speeds)

    def speed(self, wind_speed: float, wind_angle: float) -> float:
        """Return the boat speed in knots for knots of wind and degrees off the bow."""
        angle = abs((wind_angle + 180) % 360 - 180)
        row, part = _locate(self.angles, angle)
        after = self._at(row, wind_speed)
        # Closer to the wind than the first row, the speed drops to zero.
        before = self._at(row - 1, wind_speed) if row else 0.0
        return before + part * (after - before)

    def _at(self, row: int, wind_speed: float) -> float:
        column, part = _locate(self.winds, wind_speed)
        speeds = self.speeds[row]
        before = speeds[column - 1] if column else 0.0
        return before + part * (speeds[column] - before)


def targets(speed: Callable[[float], float]) -> dict[str, dict[str, float]]:
    """Return the best angles to sail to windward and to leeward.

    The function gives the speed at an angle to the true wind in degrees.
    """

    def progress(angle: float) -> float:
        return speed(angle) * math.cos(math.radians(angle))

    halves = [(progress(number / 2), number / 2) for number in range(361)]
    best = {
        "up": max(halves, key=itemgetter(0)),
        "down": min(halves, key=itemgetter(0)),
    }
    return {
        name: {"angle": angle, "speed": speed(angle), "vmg": abs(vmg)}
        for name, (vmg, angle) in best.items()
    }


def _locate(points: Sequence[float], value: float) -> tuple[int, float]:
    """Return the point after a value, and how far the value is on its way there.

    Before the first point the way starts at zero; the last point is the end.
    """
    if value >= points[-1]:
        return len(points) - 1, 1.0
    index = bisect_right(points, value)
    start = points[index - 1] if index else 0.0
    return index, (value - start) / (points[index] - start)


def _number(cell: str, line: int, limit: float) -> float:
    try:
        value = float(cell.replace(",", "."))
    except ValueError as err:
        raise PolarError(f"Line {line}: {cell[:20]!r} is not a number") from err
    if not (math.isfinite(value) and 0 <= value <= limit):
        raise PolarError(f"Line {line}: {value:g} must be between 0 and {limit}")
    return value
