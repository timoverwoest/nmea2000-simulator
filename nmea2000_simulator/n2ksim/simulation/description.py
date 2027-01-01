"""How the parts of a yacht are described, and how a description is checked.

Each field of a dataclass has its limits as metadata: a number, one of some choices, or a
table. The page makes its inputs from the same limits.
"""

from __future__ import annotations

from dataclasses import field, fields
from itertools import pairwise
from typing import Any


class YachtError(ValueError):
    """The description of the yacht is not valid."""


def number(default: float, low: float, high: float, unit: str = "") -> Any:
    """Describe a number with its limits."""
    return field(default=default, metadata={"low": low, "high": high, "unit": unit})


def choice(default: str, *others: str) -> Any:
    """Describe a text which is one of some choices."""
    return field(default=default, metadata={"choices": (default, *others)})


def table(
    default: Any,
    columns: list[tuple[float, float]],
    least: int = 2,
    span: int | None = None,
) -> Any:
    """Describe rows of numbers, each column with its limits; the first one rises.

    From the column ``span`` to the next one, something begins and ends.
    """
    return field(
        default=tuple(map(tuple, default)),
        metadata={"columns": columns, "least": least, "most": 30, "span": span},
    )


def limits_of(kind: Any) -> dict[str, Any]:
    """Return the limits of each field."""
    return {item.name: dict(item.metadata) for item in fields(kind) if item.metadata}


def read(kind: Any, data: Any, name: str) -> Any:
    """Check a part of the description; what it leaves out gets the default."""
    items = {item.name: item.metadata for item in fields(kind)}
    content = known(data, name, set(items))
    return kind(
        **{
            key: _checked(value, items[key], f"{name}: {key}")
            for key, value in content.items()
        }
    )


def known(value: Any, name: str, names: set[str]) -> dict[str, Any]:
    """Check that a part is an object with only these names."""
    if not isinstance(value, dict):
        raise YachtError(f"{name} must be an object")
    if unknown := set(value) - names:
        shown = ", ".join(sorted(str(item)[:40] for item in unknown)[:5])
        raise YachtError(f"{name} has something unknown: {shown}")
    return value


def _checked(value: Any, limit: Any, where: str) -> Any:
    if not limit:
        if not isinstance(value, bool):
            raise YachtError(f"{where} must be true or false")
        return value
    if choices := limit.get("choices"):
        if value not in choices:
            raise YachtError(f"{where} must be one of {', '.join(choices)}")
        return value
    if "columns" in limit:
        return _checked_table(value, limit, where)
    _check_number(value, limit["low"], limit["high"], where)
    return value


def _checked_table(value: Any, limit: Any, where: str) -> tuple[tuple[float, ...], ...]:
    least, most, columns = limit["least"], limit["most"], limit["columns"]
    if not isinstance(value, list | tuple) or not least <= len(value) <= most:
        raise YachtError(f"{where} must have {least} to {most} rows")
    for index, row in enumerate(value, 1):
        if not isinstance(row, list | tuple) or len(row) != len(columns):
            raise YachtError(f"{where}, row {index} must have {len(columns)} numbers")
        for item, (low, high) in zip(row, columns, strict=True):
            _check_number(item, low, high, f"{where}, row {index}")
        if (span := limit["span"]) is not None and row[span] >= row[span + 1]:
            raise YachtError(f"{where}, row {index} ends before it begins")
    if any(row[0] <= last[0] for last, row in pairwise(value)):
        raise YachtError(f"{where}: the first number of each row must rise")
    return tuple(map(tuple, value))


def _check_number(value: Any, low: float, high: float, where: str) -> None:
    if isinstance(value, bool) or not isinstance(value, int | float):
        raise YachtError(f"{where} must be a number")
    if not low <= value <= high:
        raise YachtError(f"{where} must be between {low} and {high}")
