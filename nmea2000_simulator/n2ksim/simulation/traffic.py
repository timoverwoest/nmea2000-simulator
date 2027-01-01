"""The vessels which an AIS receiver hears, and what it still has to pass on."""

from __future__ import annotations

from enum import Enum

from .geometry import NAUTICAL_MILE, distance
from .world import Target, World

RANGE = 50 * NAUTICAL_MILE
_MAX_SHIPS = 3000
_KEEP_SECONDS = 1800


class Report(Enum):
    """An AIS message, with the definitions which carry it on the network."""

    POSITION_A = ("aisClassAPositionReport",)
    STATIC_A = ("aisClassAStaticAndVoyageRelatedData",)
    POSITION_B = ("aisClassBPositionReport",)
    STATIC_B = ("aisClassBStaticDataMsg24PartA", "aisClassBStaticDataMsg24PartB")
    EXTENDED_B = ("aisClassBExtendedPositionReport",)


class Traffic:
    """Real vessels around the boat.

    Reports wait until there is room on the network. A newer report of the same
    vessel takes the place of the one which still waits.
    """

    def __init__(self) -> None:
        """Start with an empty sea."""
        self._ships: dict[int, Target] = {}
        self._heard: dict[int, float] = {}
        self._waiting: dict[tuple[int, Report], None] = {}

    def __len__(self) -> int:
        """Return the number of vessels."""
        return len(self._ships)

    @property
    def ships(self) -> list[Target]:
        """Return all vessels."""
        return list(self._ships.values())

    @property
    def waiting(self) -> int:
        """Return how many reports still wait."""
        return len(self._waiting)

    def find(self, mmsi: int) -> Target | None:
        """Return a vessel."""
        return self._ships.get(mmsi)

    def hear(self, ship: Target, report: Report, world: World, now: float) -> bool:
        """Take in a report; return whether the vessel is within range."""
        if world.own_ship and ship.mmsi == world.own_ship.mmsi:
            # The real boat is somewhere else than the simulated one.
            return False
        away = distance(world.latitude, world.longitude, ship.latitude, ship.longitude)
        if away > RANGE or (
            ship.mmsi not in self._ships and len(self._ships) >= _MAX_SHIPS
        ):
            self._forget(ship.mmsi)
            return False
        self._ships[ship.mmsi] = ship
        # The last one heard comes last.
        self._heard.pop(ship.mmsi, None)
        self._heard[ship.mmsi] = now
        self._waiting[ship.mmsi, report] = None
        return True

    def next_report(self) -> tuple[Target, Report] | None:
        """Return the report which waits longest."""
        if not self._waiting:
            return None
        mmsi, report = next(iter(self._waiting))
        return self._ships[mmsi], report

    def done(self, ship: Target, report: Report) -> None:
        """Remove a report which has been passed on."""
        self._waiting.pop((ship.mmsi, report), None)

    def latest(self, count: int, *, class_b: bool) -> list[Target]:
        """Return the vessels which were heard last."""
        result: list[Target] = []
        for mmsi in reversed(self._heard):
            if len(result) == count:
                break
            if self._ships[mmsi].class_b is class_b:
                result.append(self._ships[mmsi])
        return result

    def expire(self, now: float) -> None:
        """Forget vessels which have been silent for long."""
        while self._heard:
            mmsi, heard = next(iter(self._heard.items()))
            if now - heard < _KEEP_SECONDS:
                break
            self._forget(mmsi)

    def _forget(self, mmsi: int) -> None:
        self._ships.pop(mmsi, None)
        self._heard.pop(mmsi, None)
        for report in Report:
            self._waiting.pop((mmsi, report), None)
