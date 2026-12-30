"""Plausible values for any field, based on its unit and its name.

This is the general layer below the boat model in ``providers``: it makes sure
that every PGN of the database can be sent with sensible content.
"""

from __future__ import annotations

from collections.abc import Callable, Mapping
from datetime import UTC, datetime
from enum import StrEnum
import math
from typing import Any
import zlib

from ..protocol.codec import Values
from ..protocol.database import FieldDef, Group, Layout, PgnDatabase, PgnDef
from .world import KNOT, ZERO_CELSIUS, World, clamp

OWN_MMSI = 244000100
_EXAMPLE_PGN = 127250
_EXAMPLE_FIELD = 2
_SWEEP_SECONDS = 60
_LOOKUP_SECONDS = 5
_AVOIDED = (
    "abort",
    "alarm",
    "emergency",
    "error",
    "fail",
    "fault",
    "invalid",
    "not available",
    "reserved",
    "unavailable",
    "unknown",
)


type _Choices = tuple[list[int], int]


class Mode(StrEnum):
    """How the values of a PGN are chosen."""

    REALISTIC = "realistic"
    SWEEP = "sweep"


def utc_date_time() -> tuple[int, float]:
    """Return the days since 1970 and the seconds since midnight."""
    seconds = datetime.now(UTC).timestamp()
    return int(seconds // 86400), round(seconds % 86400, 4)


class Synthesizer:
    """Creates values for every field of a definition."""

    def __init__(self, database: PgnDatabase, world: World) -> None:
        """Initialize with the database and the boat."""
        self._database = database
        self._world = world
        self._choices: dict[tuple[str | None, int | None], _Choices] = {}

    def create(
        self, definition: PgnDef, mode: Mode = Mode.REALISTIC, repeat: int = 2
    ) -> Values:
        """Return values for all fields; groups get ``repeat`` entries."""
        return self._create(definition, definition.layout, mode, repeat, 0)

    def _create(
        self,
        definition: PgnDef,
        layout: Layout,
        mode: Mode,
        repeat: int,
        index: int,
    ) -> Values:
        values: Values = {}
        dynamic: FieldDef | None = None
        reference: FieldDef | None = None
        for item in layout:
            if isinstance(item, Group):
                values[item.key] = [
                    self._create(definition, item.items, mode, repeat, number)
                    for number in range(repeat)
                ]
                continue
            if item.is_filler:
                continue
            target = item
            if item.type == "DYNAMIC_FIELD_VALUE" and dynamic:
                target = dynamic
            elif item.type == "VARIABLE" and reference:
                target = reference
            seed = zlib.crc32(f"{definition.key}.{item.id}".encode()) + index
            value = item.match
            if value is None:
                value = self.value(target, seed, mode)
            if item.type == "DYNAMIC_FIELD_KEY" and item.lookup:
                dynamic = self._database.dynamic_types[item.lookup][value].field
            elif item.type == "FIELD_INDEX":
                reference = self._database.referenced_field(_EXAMPLE_PGN, value)
            values[item.id] = value
        return values

    def value(self, item: FieldDef, seed: int, mode: Mode) -> Any:
        """Return one value for a field."""
        phase = seed % 997
        match item.type:
            case "LOOKUP" | "INDIRECT_LOOKUP":
                return self._pick(item, phase, mode)
            case "DYNAMIC_FIELD_KEY":
                types = self._database.dynamic_types[item.lookup or ""]
                step = self._sweep_step() if mode is Mode.SWEEP else 0
                return sorted(types)[(phase + step) % len(types)]
            case "BITLOOKUP":
                bits = min(item.bits or 1, 32)
                return 1 << self._sweep_step() % bits if mode is Mode.SWEEP else 0
            case "STRING_FIX" | "STRING_LZ" | "STRING_LAU":
                return _text(item)
            case "BINARY":
                size = 4 if item.bits is None else (item.bits + 7) // 8
                return bytes(size).hex()
            case "DECIMAL":
                return str(OWN_MMSI)
            case "ISO_NAME":
                return (0x_C050_8200_7CE0_0000 | phase).to_bytes(8, "little").hex()
            case "MMSI":
                return OWN_MMSI
            case "PGN":
                return _EXAMPLE_PGN
            case "FIELD_INDEX":
                return _EXAMPLE_FIELD
            case "ADDRESS":
                return 1 + phase % 200
            case "DATE":
                return utc_date_time()[0]
            case "TIME":
                return utc_date_time()[1]
            case "VARIABLE" | "DYNAMIC_FIELD_VALUE":
                return "00"
        return self._number(item, phase, mode)

    def _sweep_step(self) -> int:
        return int(self._world.time // _LOOKUP_SECONDS)

    def _pick(self, item: FieldDef, phase: int, mode: Mode) -> int:
        key = (item.lookup, item.bits)
        if key not in self._choices:
            self._choices[key] = self._find_choices(item)
        numbers, sensible = self._choices[key]
        if mode is Mode.SWEEP:
            return numbers[(phase + self._sweep_step()) % len(numbers)]
        return sensible

    def _find_choices(self, item: FieldDef) -> _Choices:
        """Return all values of a lookup, and the first one of a healthy boat."""
        table = self._database.lookups.get(item.lookup or "", {})
        limit = 1 << (item.bits or 1)
        numbers = [number for number in sorted(table) if number < limit] or [0]
        sensible = (
            number
            for number in numbers
            if not any(word in table.get(number, "").lower() for word in _AVOIDED)
        )
        return numbers, next(sensible, numbers[0])

    def _number(self, item: FieldDef, phase: int, mode: Mode) -> float | int:
        low, high = value_range(item)
        if mode is Mode.SWEEP:
            position = (self._world.time / _SWEEP_SECONDS + phase / 997) % 1
            return fit(item, low + (high - low) * position)
        center, amplitude = _typical(item, phase, self._world)
        wave = math.sin(self._world.time / (7 + phase % 23) + phase)
        return fit(item, center + amplitude * wave)


def value_range(item: FieldDef) -> tuple[float, float]:
    """Return the lowest and highest valid value of a numeric field."""
    bits = item.bits or 1
    reserved = min(3, (1 << bits) - 2) if bits > 1 else 0
    if item.signed:
        low, high = -(1 << (bits - 1)) + 1, (1 << (bits - 1)) - 1 - reserved
    else:
        low, high = 0, (1 << bits) - 1 - reserved
    minimum = low * item.resolution + item.offset
    maximum = high * item.resolution + item.offset
    if item.minimum is not None:
        minimum = max(minimum, item.minimum)
    if item.maximum is not None:
        maximum = min(maximum, item.maximum)
    return minimum, maximum


def fit(item: FieldDef, value: float) -> float | int:
    """Limit a value to what its field can hold."""
    low, high = value_range(item)
    limited = clamp(value, low, high)
    return round(limited) if item.resolution == 1 else limited


def _text(item: FieldDef) -> str:
    size = 16 if item.bits is None else min(16, item.bits // 8)
    name = item.id.lower()
    if "channel" in name or "phone" in name or "pin" in name:
        return "16"[:size]
    return f"SIM {item.name}".upper()[:size].strip()


type _Rule = tuple[tuple[str, ...], Callable[[World], tuple[float, float]]]

# The first rule of which a word occurs in the field name applies; each gives
# the average and the variation.
_TEMPERATURES: tuple[_Rule, ...] = (
    (("sea", "water", "loop"), lambda w: (w.water_temperature, 0.1)),
    (("outside", "ambient", "air"), lambda w: (w.air_temperature, 0.2)),
    (("oil", "motor", "engine", "gear"), lambda _: (ZERO_CELSIUS + 78, 3)),
    (("inverter", "controller"), lambda _: (ZERO_CELSIUS + 45, 3)),
    (("cell", "battery"), lambda _: (ZERO_CELSIUS + 24, 1)),
    (("coolant",), lambda _: (ZERO_CELSIUS + 68, 2)),
)
_PRESSURES: tuple[_Rule, ...] = (
    (("oil",), lambda _: (350_000, 15_000)),
    (("fuel",), lambda _: (300_000, 5_000)),
    (("coolant", "boost"), lambda _: (120_000, 4_000)),
    (("filter", "feed"), lambda _: (250_000, 10_000)),
    (("high",), lambda _: (5_500_000, 50_000)),
)
_VOLTAGES: tuple[_Rule, ...] = (
    (("line to line", "line-line"), lambda _: (400, 3)),
    (("ripple",), lambda _: (0.02, 0.01)),
    (("ac ", "line", "neutral"), lambda _: (230, 2)),
    (("alternator",), lambda _: (14.2, 0.1)),
    (("motor",), lambda _: (48, 0.5)),
)
_BY_NAME: tuple[_Rule, ...] = (
    (("latitude",), lambda w: (w.latitude, 0)),
    (("longitude",), lambda w: (w.longitude, 0)),
)
_BY_UNIT: Mapping[str, tuple[tuple[_Rule, ...], tuple[float, float]]] = {
    "K": (_TEMPERATURES, (ZERO_CELSIUS + 20, 1)),
    "Pa": (_PRESSURES, (101_300, 200)),
    "V": (_VOLTAGES, (12.7, 0.1)),
    "A": ((), (6, 2)),
    "Ah": ((), (400, 0)),
    "%": ((), (60, 10)),
    "Hz": (
        (
            (("radio", "rx", "tx", "frequency 1"), lambda _: (156_800_000, 0)),
            (("filter",), lambda _: (120, 0)),
        ),
        (50, 0.05),
    ),
    "L": ((), (150, 2)),
    "L/h": ((), (6, 0.8)),
    "Pa/hr": ((), (-20, 5)),
    "VA": ((), (1200, 80)),
    "VAR": ((), (150, 20)),
    "W": ((), (1100, 80)),
    "kWh": ((), (1240, 0)),
    "rpm": ((), (1800, 40)),
    "m/s": (
        (
            (("wind", "gust"), lambda w: (w.wind_speed, 0.4)),
            (("drift", "current"), lambda w: (w.current_drift, 0.02)),
            (("transverse",), lambda _: (0.05, 0.03)),
        ),
        (5 * KNOT, 0.3),
    ),
    "km/h": ((), (12, 1)),
    "m": (
        (
            (("depth",), lambda w: (w.depth, 0.1)),
            (("height", "heave", "tide"), lambda _: (0.6, 0.1)),
            (("length",), lambda _: (12, 0)),
            (("beam",), lambda _: (3.9, 0)),
        ),
        (25, 2),
    ),
    "rad/s": ((), (0, math.radians(1.5))),
    "s": ((), (3600, 0)),
    "dB": ((), (42, 3)),
    "ppm": ((), (250, 10)),
    "ppt": ((), (32, 0.5)),
}


def _typical(item: FieldDef, phase: int, world: World) -> tuple[float, float]:
    """Return the usual value of a field and how much it varies."""
    name = item.name.lower()
    if (found := _find(_BY_NAME, name, world)) is not None:
        return found
    if item.unit == "rad":
        if item.signed:
            return 0, math.radians(4)
        return world.heading, math.radians(2)
    if item.unit in _BY_UNIT:
        rules, default = _BY_UNIT[item.unit]
        return _find(rules, name, world) or default
    if name in {"sid", "sequence id", "sequence counter"}:
        return int(world.time) % 253, 0
    if "instance" in name or "identifier" in name or name.endswith(" id"):
        return 0, 0
    if item.resolution != 1:
        low, high = value_range(item)
        return low + (high - low) * 0.4, 0
    return phase % 5, 0


def _find(
    rules: tuple[_Rule, ...], name: str, world: World
) -> tuple[float, float] | None:
    for words, values in rules:
        if any(word in name for word in words):
            return values(world)
    return None
