"""The list of everything the simulator can send, and how often."""

from __future__ import annotations

from collections.abc import Iterator, Mapping
from dataclasses import dataclass, field
from enum import StrEnum
from typing import Any

from ..protocol.database import PgnDatabase, PgnDef
from ..protocol.message import is_proprietary
from .synthesis import Mode

MIN_INTERVAL_MS = 50
MAX_INTERVAL_MS = 3_600_000


class Category(StrEnum):
    """Groups of related PGNs."""

    PROTOCOL = "protocol"
    NAVIGATION = "navigation"
    STEERING = "steering"
    ENVIRONMENT = "environment"
    PROPULSION = "propulsion"
    ELECTRICAL = "electrical"
    TANKS = "tanks"
    AIS = "ais"
    COMMUNICATION = "communication"
    EQUIPMENT = "equipment"
    ENTERTAINMENT = "entertainment"
    PROPRIETARY = "proprietary"


# These PGNs keep the network running. Sending them with made-up content at a
# fixed rate would disturb it, so they are only sent on request or by a device.
_PROTOCOL_PGNS = frozenset(
    {
        59392,
        59904,
        60160,
        60416,
        60928,
        65240,
        126208,
        126464,
        126993,
        126996,
        126998,
    }
)

# The first range that holds the PGN gives the category.
_RANGES: tuple[tuple[int, int, Category], ...] = (
    (65001, 65030, Category.ELECTRICAL),
    (126983, 126988, Category.EQUIPMENT),
    (127233, 127233, Category.NAVIGATION),
    (127237, 127245, Category.STEERING),
    (127488, 127498, Category.PROPULSION),
    (127505, 127505, Category.TANKS),
    (127500, 127751, Category.ELECTRICAL),
    (128002, 128003, Category.PROPULSION),
    (128006, 128008, Category.STEERING),
    (128538, 128780, Category.EQUIPMENT),
    (129038, 129041, Category.AIS),
    (129799, 129799, Category.COMMUNICATION),
    (129808, 129808, Category.COMMUNICATION),
    (129792, 129816, Category.AIS),
    (130060, 130061, Category.EQUIPMENT),
    (130306, 130324, Category.ENVIRONMENT),
    (130329, 130330, Category.EQUIPMENT),
    (130567, 130567, Category.EQUIPMENT),
    (130576, 130576, Category.STEERING),
    (130577, 130578, Category.NAVIGATION),
    (130560, 130566, Category.EQUIPMENT),
    (130568, 130586, Category.ENTERTAINMENT),
)

# Intervals which the database does not know. The AIS values follow the
# reporting rates of ITU-R M.1371 for vessels at a moderate speed.
_INTERVALS_MS = {
    127252: 1000,
    127490: 1500,
    127494: 10_000,
    127501: 2500,
    128001: 100,
    128002: 100,
    129038: 10_000,
    129039: 30_000,
    129040: 60_000,
    129041: 180_000,
    129793: 10_000,
    129794: 360_000,
    129809: 360_000,
    129810: 360_000,
}
_INTERVAL_IRREGULAR_MS = 10_000
_INTERVAL_PROPRIETARY_MS = 5000
_INTERVAL_SINGLE_MS = 1000
_INTERVAL_FAST_MS = 2500


def categorize(definition: PgnDef) -> Category:
    """Return the category of a PGN."""
    if definition.pgn in _PROTOCOL_PGNS:
        return Category.PROTOCOL
    if is_proprietary(definition.pgn):
        return Category.PROPRIETARY
    for first, last, category in _RANGES:
        if first <= definition.pgn <= last:
            return category
    return Category.NAVIGATION


def default_interval(definition: PgnDef) -> int:
    """Return how often a PGN is normally sent, in milliseconds."""
    if definition.interval_ms:
        return max(MIN_INTERVAL_MS, definition.interval_ms)
    if definition.pgn in _INTERVALS_MS:
        return _INTERVALS_MS[definition.pgn]
    if is_proprietary(definition.pgn):
        return _INTERVAL_PROPRIETARY_MS
    if definition.irregular:
        return _INTERVAL_IRREGULAR_MS
    if definition.packet_type.value == "Single":
        return _INTERVAL_SINGLE_MS
    return _INTERVAL_FAST_MS


@dataclass(slots=True)
class Entry:
    """One PGN variant with its transmission settings."""

    definition: PgnDef
    category: Category
    interval_ms: int
    enabled: bool = False
    default_enabled: bool = False
    default_interval_ms: int = 0
    mode: Mode = Mode.REALISTIC
    overrides: dict[str, Any] = field(default_factory=dict)
    sent: int = 0
    error: str | None = None

    @property
    def periodic(self) -> bool:
        """Return whether the PGN may be sent at a fixed rate."""
        return self.category is not Category.PROTOCOL

    @property
    def documented_interval(self) -> bool:
        """Return whether the default interval comes from the database."""
        return self.definition.interval_ms is not None

    def settings(self) -> dict[str, Any]:
        """Return the settings which differ from the defaults."""
        result: dict[str, Any] = {}
        if self.enabled != self.default_enabled:
            result["enabled"] = self.enabled
        if self.interval_ms != self.default_interval_ms:
            result["interval_ms"] = self.interval_ms
        if self.mode is not Mode.REALISTIC:
            result["mode"] = self.mode.value
        if self.overrides:
            result["overrides"] = self.overrides
        return result

    def reset(self) -> None:
        """Restore the default settings."""
        self.enabled = self.default_enabled
        self.interval_ms = self.default_interval_ms
        self.mode = Mode.REALISTIC
        self.overrides = {}
        self.error = None


class Catalog:
    """All PGN variants which can be sent."""

    def __init__(self, database: PgnDatabase) -> None:
        """Create an entry for every definition in the database."""
        self._entries = {
            definition.key: Entry(
                definition,
                categorize(definition),
                default_interval(definition),
                default_interval_ms=default_interval(definition),
            )
            for definition in database
        }

    def __iter__(self) -> Iterator[Entry]:
        """Iterate over all entries."""
        return iter(self._entries.values())

    def __len__(self) -> int:
        """Return the number of entries."""
        return len(self._entries)

    def set_defaults(
        self,
        enabled: frozenset[str],
        intervals: Mapping[str, int],
        *,
        keep_choices: bool = False,
    ) -> None:
        """Switch on only these definitions; keep the intervals of the user.

        With ``keep_choices``, a PGN which the user switched on or off stays so.
        """
        for entry in self:
            definition = entry.definition
            usual = intervals.get(definition.id, default_interval(definition))
            if entry.interval_ms == entry.default_interval_ms:
                entry.interval_ms = usual
            entry.default_interval_ms = usual
            chosen = keep_choices and entry.enabled != entry.default_enabled
            entry.default_enabled = definition.id in enabled
            if not chosen:
                entry.enabled = entry.default_enabled

    def get(self, key: str) -> Entry | None:
        """Return an entry by its key."""
        return self._entries.get(key)
