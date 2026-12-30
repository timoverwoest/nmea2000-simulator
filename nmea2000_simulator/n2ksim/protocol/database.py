"""The PGN database: typed access to the canboat definitions.

The definitions come unchanged from the canboat project (``data/canboat.json``,
Apache License 2.0). Nothing in this package hard-codes the layout of a PGN.
"""

from __future__ import annotations

from bisect import bisect_right
from collections.abc import Iterator, Mapping
from dataclasses import dataclass, field
from functools import cached_property
import json
from pathlib import Path
from typing import Any

from .message import is_proprietary
from .transport import PacketType

DEFAULT_PATH = Path(__file__).parent.parent / "data" / "canboat.json"
FILLER_TYPES = frozenset({"RESERVED", "SPARE"})
_SENTINEL_KEYS = ("UnknownValue", "OutOfRangeValue", "ReservedValue")


@dataclass(frozen=True)
class FieldDef:
    """One field of a PGN."""

    order: int
    id: str
    name: str
    type: str
    bits: int | None = None
    bit_offset: int | None = None
    signed: bool = False
    resolution: float = 1
    offset: float = 0
    unit: str | None = None
    quantity: str | None = None
    minimum: float | None = None
    maximum: float | None = None
    match: int | None = None
    lookup: str | None = None
    length_field: int | None = None
    length_overhead: int = 0
    indirect_field: int | None = None
    proprietary_only: bool = False
    sentinels: tuple[int, ...] = ()
    zero_digit_rule: tuple[int, int] | None = None

    @property
    def is_filler(self) -> bool:
        """Return whether the field carries no information."""
        return self.type in FILLER_TYPES

    @cached_property
    def limits(self) -> tuple[float, float]:
        """Return the lowest and highest valid value of a numeric field."""
        bits = self.bits or 1
        reserved = min(3, (1 << bits) - 2) if bits > 1 else 0
        if self.signed:
            low, high = -(1 << (bits - 1)) + 1, (1 << (bits - 1)) - 1 - reserved
        else:
            low, high = 0, (1 << bits) - 1 - reserved
        minimum = low * self.resolution + self.offset
        maximum = high * self.resolution + self.offset
        if self.minimum is not None:
            minimum = max(minimum, self.minimum)
        if self.maximum is not None:
            maximum = min(maximum, self.maximum)
        return minimum, maximum

    @classmethod
    def from_json(cls, raw: Mapping[str, Any]) -> FieldDef:
        """Create a field from its canboat definition."""
        zero_digit = None
        if "TrailingZeroIsDigitField" in raw:
            zero_digit = (
                raw["TrailingZeroIsDigitField"],
                raw["TrailingZeroIsDigitValue"],
            )
        return cls(
            order=raw["Order"],
            id=raw["Id"],
            name=raw["Name"],
            type=raw["FieldType"],
            bits=raw.get("BitLength"),
            bit_offset=raw.get("BitOffset"),
            signed=raw.get("Signed", False),
            resolution=raw.get("Resolution", 1),
            offset=raw.get("Offset", 0),
            unit=raw.get("Unit"),
            quantity=raw.get("PhysicalQuantity"),
            minimum=raw.get("RangeMin"),
            maximum=raw.get("RangeMax"),
            match=raw.get("Match"),
            lookup=raw.get("LookupEnumeration")
            or raw.get("LookupBitEnumeration")
            or raw.get("LookupIndirectEnumeration")
            or raw.get("LookupFieldTypeEnumeration"),
            length_field=raw.get("BitLengthField"),
            length_overhead=raw.get("DynamicFieldLengthOverhead", 0),
            indirect_field=raw.get("LookupIndirectEnumerationFieldOrder"),
            proprietary_only=raw.get("Condition") == "PGNIsProprietary",
            sentinels=tuple(raw[key] for key in _SENTINEL_KEYS if key in raw),
            zero_digit_rule=zero_digit,
        )


@dataclass(frozen=True, slots=True)
class Group:
    """A set of fields which repeats, possibly with a nested group."""

    key: str
    count_field: int | None
    items: tuple[FieldDef | Group, ...]

    @property
    def minimum_bits(self) -> int:
        """Return the size of one repetition without its variable fields."""
        return sum(item.bits or 0 for item in self.items if isinstance(item, FieldDef))


type Layout = tuple[FieldDef | Group, ...]


@dataclass(frozen=True)
class PgnDef:
    """One definition of a PGN; a PGN number can have several variants."""

    pgn: int
    id: str
    description: str
    packet_type: PacketType
    priority: int
    fields: tuple[FieldDef, ...]
    layout: Layout
    interval_ms: int | None
    irregular: bool
    complete: bool
    fallback: bool
    explanation: str

    @property
    def key(self) -> str:
        """Return the unique key of this variant."""
        return f"{self.pgn}:{self.id}"

    @cached_property
    def matches(self) -> tuple[FieldDef, ...]:
        """Return the fields whose fixed value identifies this variant."""
        return tuple(item for item in self.fields if item.match is not None)

    def accepts(self, data: bytes) -> bool:
        """Return whether the data carries the fixed values of this variant."""
        value = int.from_bytes(data, "little")
        size = len(data) * 8
        for item in self.matches:
            if item.bit_offset is None or item.bits is None:
                return False
            if item.bit_offset + item.bits > size:
                return False
            if (value >> item.bit_offset) & ((1 << item.bits) - 1) != item.match:
                return False
        return True

    @classmethod
    def from_json(cls, raw: Mapping[str, Any]) -> PgnDef:
        """Create a definition from its canboat form."""
        fields = tuple(FieldDef.from_json(item) for item in raw["Fields"])
        kind = raw["Type"]
        return cls(
            pgn=raw["PGN"],
            id=raw["Id"],
            description=raw["Description"],
            packet_type=PacketType(kind) if kind != "Mixed" else PacketType.FAST,
            priority=raw.get("Priority", 6),
            fields=fields,
            layout=_build_layout(fields, raw),
            interval_ms=raw.get("TransmissionInterval"),
            irregular=raw.get("TransmissionIrregular", False),
            complete=raw["Complete"],
            fallback=raw.get("Fallback", False),
            explanation=raw.get("Explanation", ""),
        )


def _build_layout(fields: tuple[FieldDef, ...], raw: Mapping[str, Any]) -> Layout:
    """Turn the flat canboat field list into fields and (nested) groups."""
    spans = []
    for number in (1, 2):
        prefix = f"RepeatingFieldSet{number}"
        if f"{prefix}Size" in raw:
            start = raw[f"{prefix}StartField"]
            end = start + raw[f"{prefix}Size"]
            spans.append((f"list{number}", start, end, raw.get(f"{prefix}CountField")))

    def build(start: int, end: int, open_spans: list[tuple]) -> Layout:
        items: list[FieldDef | Group] = []
        order = start
        while order < end:
            span = next((item for item in open_spans if item[1] == order), None)
            if span is None:
                items.append(fields[order - 1])
                order += 1
                continue
            key, _, span_end, count_field = span
            inner = [item for item in open_spans if item is not span]
            items.append(Group(key, count_field, build(order, span_end, inner)))
            order = span_end
        return tuple(items)

    return build(1, len(fields) + 1, spans)


@dataclass(frozen=True)
class DynamicType:
    """The type of a value which is chosen by a key field."""

    name: str
    field: FieldDef


@dataclass(frozen=True)
class PgnDatabase:
    """All PGN definitions and lookup tables."""

    version: str
    definitions: tuple[PgnDef, ...]
    lookups: Mapping[str, Mapping[int, str]]
    bit_lookups: Mapping[str, Mapping[int, str]]
    indirect_lookups: Mapping[str, Mapping[tuple[int, int], str]]
    dynamic_types: Mapping[str, Mapping[int, DynamicType]]
    _by_pgn: dict[int, list[PgnDef]] = field(init=False, default_factory=dict)
    _by_key: dict[str, PgnDef] = field(init=False, default_factory=dict)
    _fallbacks: list[PgnDef] = field(init=False, default_factory=list)

    def __post_init__(self) -> None:
        """Build the indexes."""
        for definition in self.definitions:
            self._by_key[definition.key] = definition
            if definition.fallback:
                self._fallbacks.append(definition)
            else:
                self._by_pgn.setdefault(definition.pgn, []).append(definition)
        self._fallbacks.sort(key=lambda item: item.pgn)

    @classmethod
    def load(cls, path: Path = DEFAULT_PATH) -> PgnDatabase:
        """Read the database from a canboat JSON file."""
        raw = json.loads(path.read_text(encoding="utf-8"))
        return cls(
            version=raw["Version"],
            definitions=tuple(PgnDef.from_json(item) for item in raw["PGNs"]),
            lookups={
                table["Name"]: {
                    item["Value"]: item["Name"] for item in table["EnumValues"]
                }
                for table in raw["LookupEnumerations"]
            },
            bit_lookups={
                table["Name"]: {
                    item["Bit"]: item["Name"] for item in table["EnumBitValues"]
                }
                for table in raw["LookupBitEnumerations"]
            },
            indirect_lookups={
                table["Name"]: {
                    (item["Value1"], item["Value2"]): item["Name"]
                    for item in table["EnumValues"]
                }
                for table in raw["LookupIndirectEnumerations"]
            },
            dynamic_types={
                table["Name"]: {
                    item["value"]: DynamicType(item["name"], _dynamic_field(item))
                    for item in table["EnumFieldTypeValues"]
                }
                for table in raw["LookupFieldTypeEnumerations"]
            },
        )

    def __iter__(self) -> Iterator[PgnDef]:
        """Iterate over every real definition, without the catch-all ranges."""
        return (item for item in self.definitions if not item.fallback)

    def get(self, key: str) -> PgnDef | None:
        """Return a definition by its unique key."""
        return self._by_key.get(key)

    def variants(self, pgn: int) -> list[PgnDef]:
        """Return the known variants of a PGN."""
        return self._by_pgn.get(pgn, [])

    def fallback(self, pgn: int) -> PgnDef:
        """Return the catch-all definition of the range a PGN lies in."""
        position = bisect_right(self._fallbacks, pgn, key=lambda item: item.pgn)
        return self._fallbacks[max(position - 1, 0)]

    def identify(self, pgn: int, data: bytes) -> PgnDef:
        """Return the variant which fits the data."""
        for definition in self.variants(pgn):
            if definition.accepts(data):
                return definition
        return self.fallback(pgn)

    def packet_type(self, pgn: int) -> PacketType:
        """Return how a PGN is carried on the bus."""
        variants = self.variants(pgn)
        return variants[0].packet_type if variants else self.fallback(pgn).packet_type

    def referenced_field(self, pgn: int, index: int) -> FieldDef | None:
        """Return the field which a group function parameter refers to."""
        for definition in self.variants(pgn):
            if is_proprietary(pgn) and not definition.matches:
                continue
            if 1 <= index <= len(definition.fields):
                return definition.fields[index - 1]
        return None


def _dynamic_field(item: Mapping[str, Any]) -> FieldDef:
    """Create the field for one entry of a dynamic type table."""
    return FieldDef(
        order=0,
        id="value",
        name=item["name"],
        type=item["FieldType"],
        bits=int(item["Bits"]),
        signed=item.get("Signed", False),
        resolution=item.get("Resolution", 1),
        unit=item.get("Unit"),
        lookup=item.get("LookupEnumeration") or item.get("LookupBitEnumeration"),
    )
