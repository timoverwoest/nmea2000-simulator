"""Encoding and decoding of any PGN, driven by the database.

Values are plain JSON types, so that they can go to the web interface and into
the state file unchanged:

* numbers are in the unit of the database (SI, with degrees for positions);
* lookups are the raw number; encoding also accepts the name;
* dates are days since 1970, times are seconds since midnight;
* binary fields and ISO NAMEs are hexadecimal strings;
* repeating groups are lists of dictionaries: ``list1`` and ``list2``;
* ``None`` means "not available".
"""

from __future__ import annotations

from collections.abc import Mapping
from dataclasses import dataclass, field, replace
import math
import struct
from typing import Any

from .bits import BitReader, BitWriter
from .database import DynamicType, FieldDef, Group, Layout, PgnDatabase, PgnDef
from .message import is_proprietary
from .transport import FRAME_SIZE, PacketType

type Values = dict[str, Any]

_NUMERIC = frozenset(
    {"NUMBER", "TIME", "DURATION", "DATE", "MMSI", "PGN", "ADDRESS", "FIELD_INDEX"}
)
_LOOKUPS = frozenset({"LOOKUP", "INDIRECT_LOOKUP", "BITLOOKUP"})
_NO_SENTINEL = frozenset({"PGN", "ADDRESS"})
_LAU_HEADER = 2
_LAU_UTF16 = 0
_LAU_ASCII = 1
_MAX_STRING = 253
_AIS_PGNS = range(129038, 129817)


class CodecError(ValueError):
    """A value can not be represented in its field."""


@dataclass(slots=True)
class _Context:
    """What earlier fields say about the fields that follow."""

    definition: PgnDef
    raw: dict[int, int] = field(default_factory=dict)
    pgn: int | None = None
    index: int | None = None
    dynamic: DynamicType | None = None
    dynamic_length: int | None = None

    def skips(self, item: FieldDef) -> bool:
        """Return whether a conditional field is absent."""
        return item.proprietary_only and not is_proprietary(self.pgn or 0)


class Codec:
    """Converts between bytes and values."""

    def __init__(self, database: PgnDatabase) -> None:
        """Initialize with the PGN database."""
        self._database = database

    # -- Encoding ---------------------------------------------------------

    def encode(self, definition: PgnDef, values: Mapping[str, Any]) -> bytes:
        """Return the payload of a message.

        Fixed values, counters and lengths are filled in automatically.
        """
        writer = BitWriter()
        try:
            self._encode_layout(definition.layout, values, writer, _Context(definition))
        except (TypeError, AttributeError, OverflowError) as err:
            raise CodecError(f"A value has the wrong type: {err}") from err
        data = writer.to_bytes()
        if definition.packet_type is PacketType.SINGLE:
            data = data.ljust(FRAME_SIZE, b"\xff")
        return data

    def _encode_layout(
        self,
        layout: Layout,
        values: Mapping[str, Any],
        writer: BitWriter,
        context: _Context,
    ) -> None:
        automatic = self._automatic_values(layout, values)
        for item in layout:
            if isinstance(item, Group):
                for entry in values.get(item.key) or ():
                    self._encode_layout(item.items, entry, writer, context)
                continue
            if context.skips(item):
                continue
            value = automatic.get(item.order, values.get(item.id))
            try:
                self._encode_field(item, value, writer, context)
            except (TypeError, ValueError, OverflowError) as err:
                raise CodecError(f"{item.id}: {err}") from err

    def _automatic_values(
        self, layout: Layout, values: Mapping[str, Any]
    ) -> dict[int, int]:
        """Return counters and lengths which follow from the other values."""
        result: dict[int, int] = {}
        dynamic: DynamicType | None = None
        length: FieldDef | None = None
        for item in layout:
            if isinstance(item, Group):
                if item.count_field is not None:
                    result[item.count_field] = len(values.get(item.key) or ())
            elif item.length_field is not None:
                result[item.length_field] = len(_from_hex(values.get(item.id))) * 8
            elif item.type == "DYNAMIC_FIELD_KEY":
                dynamic = self._dynamic_type(item, values.get(item.id))
            elif item.type == "DYNAMIC_FIELD_LENGTH":
                length = item
            elif item.type == "DYNAMIC_FIELD_VALUE" and length is not None:
                size = (
                    ((dynamic.field.bits or 0) + 7) // 8
                    if dynamic
                    else len(_from_hex(values.get(item.id)))
                )
                result[length.order] = size + length.length_overhead
        return result

    def _encode_field(
        self, item: FieldDef, value: Any, writer: BitWriter, context: _Context
    ) -> None:
        if item.match is not None:
            value = item.match
        match item.type:
            case "RESERVED" | "SPARE" if item.match is None:
                bits = item.bits or 0
                writer.write((1 << bits) - 1 if item.type == "RESERVED" else 0, bits)
            case "STRING_LAU":
                writer.write_bytes(_encode_lau(value))
            case "STRING_LZ":
                writer.write_bytes(_encode_lz(value, item.bits))
            case "STRING_FIX":
                writer.write_bytes(
                    _encode_fixed(value, item, context.definition.pgn in _AIS_PGNS)
                )
            case "BINARY":
                data = _from_hex(value)
                bits = len(data) * 8 if item.bits is None else item.bits
                raw = int.from_bytes(data, "little")
                if raw >> bits:
                    raise CodecError(f"does not fit in {bits} bits")
                writer.write(raw, bits)
            case "FLOAT":
                number = math.nan if value is None else float(value)
                writer.write_bytes(struct.pack("<f", number))
            case "DECIMAL":
                writer.write_bytes(_encode_decimal(value, item))
            case "ISO_NAME":
                data = b"\xff" * 8 if value is None else _from_hex(value)
                writer.write(int.from_bytes(data, "little"), item.bits or 64)
            case "VARIABLE":
                self._encode_reference(
                    self._referenced_field(context), value, writer, context
                )
            case "DYNAMIC_FIELD_VALUE":
                target = context.dynamic.field if context.dynamic else None
                self._encode_reference(target, value, writer, context)
            case _:
                raw = self._to_raw(item, value)
                self._remember(item, raw, context)
                writer.write(raw, item.bits or 0)

    def _encode_reference(
        self,
        target: FieldDef | None,
        value: Any,
        writer: BitWriter,
        context: _Context,
    ) -> None:
        """Write a value whose type another field determines, in whole bytes."""
        if target is None or target.type in {"VARIABLE", "DYNAMIC_FIELD_VALUE"}:
            writer.write_bytes(_from_hex(value))
            return
        self._encode_field(target, value, writer, context)
        padding = -(target.bits or 0) % 8
        writer.write(0, padding)

    def _to_raw(self, item: FieldDef, value: Any) -> int:
        bits = item.bits or 0
        if value is None:
            return _unknown(item)
        if item.type in _NUMERIC:
            number = float(value) if item.resolution != 1 else value
            if isinstance(number, float) and not math.isfinite(number):
                raise CodecError("is not a finite number")
            raw = round((number - item.offset) / item.resolution)
            if item.resolution == 1:
                raw = round(number - item.offset)
        else:
            raw = self._lookup_number(item, value)
        low = -(1 << (bits - 1)) if item.signed else 0
        high = (1 << (bits - 1)) - 1 if item.signed else (1 << bits) - 1
        if not low <= raw <= high:
            raise CodecError(f"{value} does not fit in {bits} bits")
        return raw

    def _lookup_number(self, item: FieldDef, value: Any) -> int:
        if not isinstance(value, str):
            return int(value)
        tables = (
            self._database.dynamic_types.get(item.lookup or "", {}).items()
            if item.type == "DYNAMIC_FIELD_KEY"
            else self._database.lookups.get(item.lookup or "", {}).items()
        )
        for number, entry in tables:
            if value == (entry.name if isinstance(entry, DynamicType) else entry):
                return number
        raise CodecError(f"unknown name {value!r}")

    # -- Decoding ---------------------------------------------------------

    def decode(self, definition: PgnDef, data: bytes) -> Values:
        """Return the values in a payload; missing fields are None."""
        reader = BitReader(data)
        return self._decode_layout(definition.layout, reader, _Context(definition))

    def _decode_layout(
        self, layout: Layout, reader: BitReader, context: _Context
    ) -> Values:
        values: Values = {}
        for item in layout:
            if isinstance(item, Group):
                values[item.key] = self._decode_group(item, reader, context)
            elif not context.skips(item):
                value = self._decode_field(item, reader, context)
                if not item.is_filler:
                    values[item.id] = value
        return values

    def _decode_group(
        self, group: Group, reader: BitReader, context: _Context
    ) -> list[Values]:
        count = (
            None if group.count_field is None else context.raw.get(group.count_field, 0)
        )
        entries: list[Values] = []
        needed = max(group.minimum_bits, 1)
        while reader.remaining >= needed and (count is None or len(entries) < count):
            before = reader.position
            entries.append(self._decode_layout(group.items, reader, context))
            if reader.position == before:
                break
        return entries

    def _decode_field(
        self, item: FieldDef, reader: BitReader, context: _Context
    ) -> Any:
        match item.type:
            case "STRING_LAU":
                return _decode_lau(reader)
            case "STRING_LZ":
                return _decode_lz(reader, item.bits)
            case "STRING_FIX":
                # A message can end halfway a long text; keep what did arrive.
                size = min((item.bits or 0), reader.remaining) // 8
                data = reader.read_bytes(size)
                return _clean_text(data) if data else None
            case "BINARY":
                return self._decode_binary(item, reader, context)
            case "FLOAT":
                data = reader.read_bytes(4)
                number = math.nan if data is None else struct.unpack("<f", data)[0]
                return number if math.isfinite(number) else None
            case "DECIMAL":
                return _decode_decimal(
                    reader.read_bytes((item.bits or 0) // 8), item, context.raw
                )
            case "ISO_NAME":
                raw = reader.read(item.bits or 64)
                return None if raw is None else raw.to_bytes(8, "little").hex()
            case "VARIABLE":
                return self._decode_reference(
                    self._referenced_field(context), reader, context
                )
            case "DYNAMIC_FIELD_VALUE":
                return self._decode_dynamic(reader, context)
            case _:
                raw = reader.read(item.bits or 0)
                if raw is None:
                    return None
                self._remember(item, raw, context)
                return self._from_raw(item, raw)

    @staticmethod
    def _decode_binary(
        item: FieldDef, reader: BitReader, context: _Context
    ) -> str | None:
        bits = item.bits
        if bits is None:
            bits = reader.remaining
            if item.length_field is not None:
                bits = min(context.raw.get(item.length_field, 0), bits)
        raw = reader.read(bits)
        return None if raw is None else raw.to_bytes((bits + 7) // 8, "little").hex()

    def _decode_reference(
        self, target: FieldDef | None, reader: BitReader, context: _Context
    ) -> Any:
        if target is None or target.type in {"VARIABLE", "DYNAMIC_FIELD_VALUE"}:
            data = reader.read_bytes(reader.remaining // 8)
            return data.hex() if data else None
        value = self._decode_field(target, reader, context)
        reader.read(-(target.bits or 0) % 8)
        return value

    def _decode_dynamic(self, reader: BitReader, context: _Context) -> Any:
        target = context.dynamic.field if context.dynamic else None
        length = context.dynamic_length
        if length is not None and (target is None or (target.bits or 0) > length * 8):
            data = reader.read_bytes(min(length, reader.remaining // 8))
            return data.hex() if data else None
        start = reader.position
        value = self._decode_reference(target, reader, context)
        if length is not None:
            reader.read(max(0, length * 8 - (reader.position - start)))
        return value

    @staticmethod
    def _from_raw(item: FieldDef, raw: int) -> int | float | None:
        bits = item.bits or 0
        if item.signed and raw >> (bits - 1):
            raw -= 1 << bits
        if item.type in _LOOKUPS:
            return raw
        if raw in item.sentinels:
            return None
        if not item.sentinels and bits > 32 and raw == _unknown(item):
            return None
        if item.resolution == 1:
            return raw + (item.offset or 0)
        return _tidy(raw * item.resolution + item.offset, item.resolution)

    # -- Shared -----------------------------------------------------------

    def _remember(self, item: FieldDef, raw: int, context: _Context) -> None:
        """Keep what later fields need to know."""
        context.raw[item.order] = raw
        match item.type:
            case "PGN":
                context.pgn = raw
            case "FIELD_INDEX":
                context.index = raw
            case "DYNAMIC_FIELD_KEY":
                context.dynamic = self._dynamic_type(item, raw)
                context.dynamic_length = None
            case "DYNAMIC_FIELD_LENGTH":
                context.dynamic_length = max(0, raw - item.length_overhead)

    def _dynamic_type(self, item: FieldDef, value: Any) -> DynamicType | None:
        if value is None:
            return None
        table = self._database.dynamic_types.get(item.lookup or "", {})
        return table.get(self._lookup_number(item, value))

    def _referenced_field(self, context: _Context) -> FieldDef | None:
        if context.pgn is None or context.index is None:
            return None
        found = self._database.referenced_field(context.pgn, context.index)
        # A fixed value belongs to the referenced PGN, not to this message.
        return None if found is None else replace(found, match=None, order=0)


def _unknown(item: FieldDef) -> int:
    """Return the raw value which means "not available"."""
    if item.sentinels and item.type not in _NO_SENTINEL:
        return item.sentinels[0]
    bits = item.bits or 0
    if item.type in {"BITLOOKUP"} or bits < 2:
        return 0
    return (1 << (bits - 1 if item.signed else bits)) - 1


def _tidy(value: float, resolution: float) -> float:
    """Remove digits which are an artefact of floating point arithmetic."""
    digits = max(0, math.ceil(-math.log10(resolution)) + 2)
    return round(value, digits)


def _from_hex(value: Any) -> bytes:
    if value is None:
        return b""
    if isinstance(value, bytes):
        return value
    return bytes.fromhex(value)


def _encode_lau(value: Any) -> bytes:
    text = "" if value is None else str(value)
    if text.isascii():
        data, kind = text.encode("ascii"), _LAU_ASCII
    else:
        data, kind = text.encode("utf-16-le"), _LAU_UTF16
    if len(data) > _MAX_STRING:
        raise CodecError("text is too long")
    return bytes([len(data) + _LAU_HEADER, kind]) + data


def _decode_lau(reader: BitReader) -> str | None:
    header = reader.read_bytes(_LAU_HEADER)
    if header is None or header[0] < _LAU_HEADER:
        return None
    data = reader.read_bytes(min(header[0] - _LAU_HEADER, reader.remaining // 8))
    if data is None:
        return None
    if header[1] == _LAU_UTF16:
        return data.decode("utf-16-le", errors="replace")
    return _clean_text(data)


def _encode_lz(value: Any, bits: int | None) -> bytes:
    data = ("" if value is None else str(value)).encode("utf-8")
    if len(data) > (_MAX_STRING if bits is None else bits // 8 - 2):
        raise CodecError("text is too long")
    result = bytes([len(data)]) + data + b"\0"
    return result if bits is None else result.ljust(bits // 8, b"\0")


def _decode_lz(reader: BitReader, bits: int | None) -> str | None:
    if bits is not None:
        area = reader.read_bytes(bits // 8)
        return None if area is None else _clean_text(area[1 : 1 + area[0]])
    length = reader.read_bytes(1)
    if length is None:
        return None
    data = reader.read_bytes(min(length[0], reader.remaining // 8))
    reader.read(min(8, reader.remaining))
    return None if data is None else _clean_text(data)


def _encode_fixed(value: Any, item: FieldDef, ais: bool) -> bytes:
    size = (item.bits or 0) // 8
    data = ("" if value is None else str(value)).encode("utf-8")
    if len(data) > size:
        raise CodecError(f"text is longer than {size} bytes")
    return data.ljust(size, b"@" if ais else b"\xff")


def _clean_text(data: bytes) -> str:
    text = data.split(b"\0", 1)[0].rstrip(b"\xff@ ")
    return text.decode("utf-8", errors="replace")


def _encode_decimal(value: Any, item: FieldDef) -> bytes:
    size = (item.bits or 0) // 8
    if value is None:
        return b"\xff" * size
    digits = str(value)
    if not digits.isdecimal() or len(digits) > size * 2:
        raise CodecError(f"expected at most {size * 2} digits")
    digits = digits.ljust(size * 2, "0")
    return bytes(int(digits[i : i + 2]) for i in range(0, size * 2, 2))


def _decode_decimal(
    data: bytes | None, item: FieldDef, raw: Mapping[int, int]
) -> str | None:
    if data is None or any(byte > 99 for byte in data):
        return None
    digits = "".join(f"{byte:02d}" for byte in data)
    keep = (
        item.zero_digit_rule
        and raw.get(item.zero_digit_rule[0]) == (item.zero_digit_rule[1])
    )
    return digits if keep else digits.removesuffix("0")
