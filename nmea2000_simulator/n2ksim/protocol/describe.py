"""Turning decoded values into rows a person can read."""

from __future__ import annotations

from collections.abc import Mapping
from datetime import UTC, datetime, timedelta
from typing import Any

from .database import FieldDef, Group, Layout, PgnDatabase, PgnDef

type Row = dict[str, Any]

_EPOCH = datetime(1970, 1, 1, tzinfo=UTC)


def describe(
    database: PgnDatabase, definition: PgnDef, values: Mapping[str, Any]
) -> list[Row]:
    """Return one row per field: path, name, value, text and unit."""
    return _rows(database, definition, definition.layout, values, "")


def _rows(
    database: PgnDatabase,
    definition: PgnDef,
    layout: Layout,
    values: Mapping[str, Any],
    prefix: str,
) -> list[Row]:
    rows: list[Row] = []
    for item in layout:
        if isinstance(item, Group):
            for index, entry in enumerate(values.get(item.key) or ()):
                path = f"{prefix}{item.key}.{index}."
                rows.extend(_rows(database, definition, item.items, entry, path))
        elif not item.is_filler and item.id in values:
            value = values[item.id]
            rows.append(
                {
                    "path": f"{prefix}{item.id}",
                    "name": item.name,
                    "value": value,
                    "text": _text(database, definition, item, value, values),
                    "unit": item.unit,
                }
            )
    return rows


def _text(
    database: PgnDatabase,
    definition: PgnDef,
    item: FieldDef,
    value: Any,
    values: Mapping[str, Any],
) -> str | None:
    """Return the meaning of a value, when it has one besides the number."""
    if value is None:
        return None
    match item.type:
        case "LOOKUP":
            return database.lookups.get(item.lookup or "", {}).get(value)
        case "BITLOOKUP":
            table = database.bit_lookups.get(item.lookup or "", {})
            names = [table.get(bit, f"bit {bit}") for bit in _bits(value)]
            return ", ".join(names) or None
        case "INDIRECT_LOOKUP":
            other = definition.fields[(item.indirect_field or 1) - 1]
            table = database.indirect_lookups.get(item.lookup or "", {})
            return table.get((values.get(other.id), value))
        case "DYNAMIC_FIELD_KEY":
            entry = database.dynamic_types.get(item.lookup or "", {}).get(value)
            return entry.name if entry else None
        case "DATE":
            return (_EPOCH + timedelta(days=value)).date().isoformat()
        case "TIME":
            moment = _EPOCH + timedelta(seconds=value)
            return moment.strftime("%H:%M:%S")
        case "PGN":
            variants = database.variants(value)
            return variants[0].description if variants else None
    return None


def _bits(value: int) -> list[int]:
    return [bit for bit in range(value.bit_length()) if value & (1 << bit)]
