"""The height of the tide and the current, from a series of predictions.

Charts count depths from the lowest astronomical tide (LAT), and a tidal model
counts water levels from the mean sea level. The distance between those two
differs from place to place, so it comes from a year of levels of that same model.
"""

from __future__ import annotations

from collections.abc import Sequence
from itertools import accumulate
import math

# Two tides take almost 25 hours: over that time they cancel each other out, and
# what remains is the weather and the season.
_HOURS = 25
_MIN_HOURS = 28 * 24

type Vector = tuple[float, float]


class Tides:
    """Predictions at regular times; None is unknown."""

    def __init__(
        self,
        start: float,
        step: float,
        levels: Sequence[float | None],
        currents: Sequence[Vector | None],
        limits: tuple[float, float] | None,
    ) -> None:
        """Take levels, currents to the north and east, and the lowest and highest tide.

        The start is in seconds since 1970. All levels have the same zero.
        """
        self._start = start
        self._step = step
        self._levels = levels
        self._currents = currents
        self._lowest, self._highest = limits or (None, None)

    @property
    def range(self) -> float:
        """Return how far the highest tide is above the lowest one."""
        if self._lowest is None or self._highest is None:
            return 0.0
        return self._highest - self._lowest

    def covers(self, moment: float) -> bool:
        """Return whether there are predictions for a moment."""
        return 0 <= moment - self._start < (len(self._levels) - 1) * self._step

    def height(self, moment: float) -> float | None:
        """Return the height of the water above the lowest astronomical tide."""
        index, part = self._locate(moment)
        before, after = self._levels[index : index + 2]
        if before is None or after is None or self._lowest is None:
            return None
        return before + part * (after - before) - self._lowest

    def current(self, moment: float) -> Vector:
        """Return the current to the north and to the east; unknown is none."""
        index, part = self._locate(moment)
        before, after = self._currents[index : index + 2]
        if before is None or after is None:
            return 0.0, 0.0
        north, east = (
            low + part * (high - low) for low, high in zip(before, after, strict=True)
        )
        return north, east

    def _locate(self, moment: float) -> tuple[int, float]:
        steps = (moment - self._start) / self._step
        index = math.floor(steps)
        return index, steps - index


def tidal_limits(levels: Sequence[float | None]) -> tuple[float, float] | None:
    """Return the lowest and the highest tide of hourly levels, without the weather."""
    known = [level for level in levels if level is not None]
    if len(known) < max(_MIN_HOURS, len(levels) * 0.9):
        return None
    sums = list(accumulate(known, initial=0.0))
    half = _HOURS // 2
    tides = [
        known[index] - (sums[index + half + 1] - sums[index - half]) / _HOURS
        for index in range(half, len(known) - half)
    ]
    mean = sums[-1] / len(known)
    return mean + min(tides), mean + max(tides)
