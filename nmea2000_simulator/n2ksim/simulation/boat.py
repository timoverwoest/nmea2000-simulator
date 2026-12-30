"""The instruments of the boat which the user can change, import and export."""

from __future__ import annotations

from collections.abc import Iterator, Mapping
import itertools
import json
import math
from pathlib import Path
import re
from typing import Any
import unicodedata

from .catalog import MAX_INTERVAL_MS, MIN_INTERVAL_MS, Catalog, Entry
from .profiles import (
    COMPLETE,
    EVERYTHING,
    EXAMPLE_BOAT_KEY,
    SIGNAL_K,
    DeviceSpec,
    Measurement,
    Profile,
)
from .world import Target

FORMAT = "nmea2000-simulator-boat"
VERSION = 1
# No name may suggest a real device.
_PREFIX = "SIM "
_DEFAULT = Path(__file__).parent.parent / "data" / "example_boat.json"
_FIRST_ADDRESS = 50
_MAX_ADDRESS = 251
_MAX_INSTRUMENTS = 40
_MAX_PGNS = 150
# The room in an AIS message.
_MAX_VESSEL_NAME = 20
_MAX_CALLSIGN = 7
# The first digits of a vessel are those of its country, from 201 to 775.
_MMSI = (200_000_000, 799_999_999)
# The room for the model in the product information.
_MAX_MODEL = 32
_ID = re.compile(r"[a-z0-9_]{1,40}")
# The instrument which sends what no instrument mentions, when the boat has it.
_FALLBACK = "plotter"
_INSTRUMENT_KEYS = {
    "id",
    "model",
    "enabled",
    "manufacturer",
    "device_class",
    "device_function",
    "address",
    "heartbeat",
    "pgns",
}
_PGN_KEYS = {"pgn", "enabled", "interval_ms", "only", "fixed"}


class BoatError(ValueError):
    """The description of the boat is not valid."""


class Boat:
    """A list of instruments, each with the PGNs which it can send.

    ``data`` is the complete description, as in the file of the user.
    """

    def __init__(self, data: Any, catalog: Catalog) -> None:
        """Check a description, and fill in what it leaves out."""
        content = _object(
            data, "The file", {"format", "version", "vessel", "instruments"}
        )
        if content.get("format") != FORMAT or content.get("version") != VERSION:
            raise BoatError(f"This is not a file of {FORMAT}, version {VERSION}")
        self._catalog = catalog
        instruments = _list(content.get("instruments"), "instruments", _MAX_INSTRUMENTS)
        taken = {
            item["address"]
            for item in instruments
            if isinstance(item, dict) and isinstance(item.get("address"), int)
        }
        names = {
            item["id"]
            for item in instruments
            if isinstance(item, dict) and isinstance(item.get("id"), str)
        }
        self.data: dict[str, Any] = {
            "format": FORMAT,
            "version": VERSION,
            "vessel": _vessel(content.get("vessel", {})),
            "instruments": [
                self._instrument(item, taken, names) for item in instruments
            ],
        }
        for name in ("id", "address"):
            values = [item[name] for item in self.data["instruments"]]
            if len(set(values)) < len(values):
                raise BoatError(f"Every instrument needs its own {name}")
        self.profile = self._profile()
        self.own_ship = _own_ship(self.data["vessel"])

    @classmethod
    def default(cls, catalog: Catalog) -> Boat:
        """Return the example boat."""
        return cls(json.loads(_DEFAULT.read_text(encoding="utf-8")), catalog)

    def measurements(self) -> Iterator[tuple[Entry, Measurement]]:
        """Return every PGN of every instrument, with what is sent of it."""
        for instrument in self.data["instruments"]:
            for item in instrument["pgns"]:
                yield self._entry(item["pgn"]), _measurement(item)

    def _instrument(
        self, data: Any, taken: set[int], names: set[str]
    ) -> dict[str, Any]:
        content = _object(data, "An instrument", _INSTRUMENT_KEYS)
        model = _text(content.get("model"), "model", _MAX_MODEL)
        if not model.isascii():
            # Other characters may not fit in the product information.
            raise BoatError("model must have plain letters, without accents")
        if not model.startswith(_PREFIX):
            model = f"{_PREFIX}{model}"[:_MAX_MODEL]
        address = content.get("address")
        if address is None:
            address = next(
                number
                for number in range(_FIRST_ADDRESS, _MAX_ADDRESS + 1)
                if number not in taken
            )
            taken.add(address)
        name = content.get("id")
        if name is None:
            name = next(
                name
                for number in itertools.count(1)
                if (name := f"instrument_{number}") not in names
            )
            names.add(name)
        if not isinstance(name, str) or not _ID.fullmatch(name):
            raise BoatError(f"{model}: id must have small letters, digits and _ only")
        pgns = [
            self._pgn(item, model)
            for item in _list(content.get("pgns", []), "pgns", _MAX_PGNS)
        ]
        if len({item["pgn"] for item in pgns}) < len(pgns):
            raise BoatError(f"{model}: a PGN is mentioned twice")
        return {
            "id": name,
            "model": model,
            "enabled": _boolean(content.get("enabled", True), "enabled"),
            "manufacturer": _integer(
                content.get("manufacturer", SIGNAL_K), "manufacturer", 0, 2046
            ),
            "device_class": _integer(
                content.get("device_class", 80), "device_class", 0, 127
            ),
            "device_function": _integer(
                content.get("device_function", 130), "device_function", 0, 254
            ),
            "address": _integer(address, "address", 0, _MAX_ADDRESS),
            "heartbeat": _boolean(content.get("heartbeat", True), "heartbeat"),
            "pgns": pgns,
        }

    def _entry(self, key: Any) -> Entry:
        entry = self._catalog.get(key) if isinstance(key, str) else None
        if entry is None or not entry.periodic:
            raise BoatError(f"An instrument can not send this PGN: {str(key)[:80]}")
        return entry

    def _pgn(self, data: Any, model: str) -> dict[str, Any]:
        content = _object(data, f"{model}: a PGN", _PGN_KEYS)
        definition = self._entry(content.get("pgn")).definition
        fields = {item.id for item in definition.fields if item.match is None}
        result: dict[str, Any] = {
            "pgn": definition.key,
            "enabled": _boolean(content.get("enabled", True), "enabled"),
        }
        if content.get("interval_ms") is not None:
            result["interval_ms"] = _integer(
                content["interval_ms"], "interval_ms", MIN_INTERVAL_MS, MAX_INTERVAL_MS
            )
        only = _object(content.get("only", {}), "only", fields)
        if len(only) > 1:
            raise BoatError(f"{definition.key}: only can have one field")
        if only:
            result["only"] = {
                name: [_integer(value, name, 0, 0xFFFFFFFF) for value in values]
                for name, values in only.items()
                if _list(values, name, 256)
            }
        fixed = _object(content.get("fixed", {}), "fixed", fields)
        for name, value in fixed.items():
            if not isinstance(value, bool | int | float | str | None) or (
                isinstance(value, float) and not math.isfinite(value)
            ):
                raise BoatError(f"{definition.key}: {name} has an invalid value")
        if fixed:
            result["fixed"] = fixed
        return result

    def _profile(self) -> Profile:
        """Return the devices which are switched on, with what they send."""
        devices = []
        senders: dict[str, list[str]] = {}
        able: dict[str, list[str]] = {}
        measurements = {}
        intervals: dict[str, int] = {}
        for instrument in self.data["instruments"]:
            if not instrument["enabled"]:
                continue
            key = instrument["id"]
            devices.append(
                DeviceSpec(
                    key,
                    instrument["model"],
                    instrument["address"],
                    instrument["device_class"],
                    instrument["device_function"],
                    instrument["manufacturer"],
                    instrument["heartbeat"],
                )
            )
            for item in instrument["pgns"]:
                name = self._entry(item["pgn"]).definition.id
                measurements[key, name] = _measurement(item)
                able.setdefault(name, []).append(key)
                if not item["enabled"]:
                    continue
                senders.setdefault(name, []).append(key)
                if "interval_ms" in item:
                    # A PGN has one interval: the most eager instrument decides.
                    intervals[name] = min(
                        item["interval_ms"], intervals.get(name, MAX_INTERVAL_MS)
                    )
        keys = [device.key for device in devices]
        return Profile(
            key=EXAMPLE_BOAT_KEY,
            devices=tuple(devices),
            enabled=frozenset(senders),
            senders={
                name: tuple(senders.get(name) or [_one_of(known)])
                for name, known in able.items()
            },
            measurements=measurements,
            intervals=intervals,
            fallback=_FALLBACK if _FALLBACK in keys else next(iter(keys), None),
        )


def _vessel(data: Any) -> dict[str, Any]:
    content = _object(data, "vessel", {"name", "callsign", "mmsi"})
    callsign = content.get("callsign", "")
    mmsi = content.get("mmsi")
    return {
        "name": _text(content.get("name", "SIM YACHT"), "name", _MAX_VESSEL_NAME),
        "callsign": ""
        if callsign == ""
        else _text(callsign, "callsign", _MAX_CALLSIGN),
        "mmsi": None if mmsi is None else _integer(mmsi, "mmsi", *_MMSI),
    }


def _own_ship(vessel: Mapping[str, Any]) -> Target | None:
    """Return what the AIS transponder tells about the boat itself.

    Without an MMSI it is silent, or a server would see a second boat.
    """
    if vessel["mmsi"] is None:
        return None
    return Target(
        mmsi=vessel["mmsi"],
        name=_ais_text(vessel["name"], _MAX_VESSEL_NAME),
        callsign=_ais_text(vessel["callsign"], _MAX_CALLSIGN),
        ship_type=36,
        length=11,
        beam=3.6,
        latitude=0,
        longitude=0,
        course=0,
        speed=0,
        class_b=True,
        own=True,
    )


def _ais_text(text: str, limit: int) -> str:
    """Return the text in the characters of AIS, which has no accents."""
    plain = unicodedata.normalize("NFKD", text).encode("ascii", "ignore")
    # One character can become several.
    return plain.decode("ascii").upper()[:limit]


def _one_of(able: list[str]) -> str:
    """Return who sends a PGN when it is switched on under Send only."""
    return _FALLBACK if _FALLBACK in able else able[0]


def generic_instruments(catalog: Catalog) -> list[dict[str, Any]]:
    """Return instruments without a brand, to add to a boat."""
    result = []
    for spec in COMPLETE.devices:
        pgns = [
            {"pgn": entry.definition.key, "enabled": True}
            | _description(COMPLETE.measurement(spec.key, entry.definition.id))
            for entry in catalog
            if entry.definition.id in COMPLETE.enabled
            and spec.key in COMPLETE.senders_of(entry)
        ]
        if pgns:
            result.append(
                {
                    "model": spec.model,
                    "manufacturer": spec.manufacturer,
                    "device_class": spec.device_class,
                    "device_function": spec.device_function,
                    "heartbeat": spec.heartbeat,
                    "pgns": pgns,
                }
            )
    return result


def _description(measurement: Measurement) -> dict[str, Any]:
    if measurement.only is None:
        return {}
    name, allowed = measurement.only
    return {"only": {name: sorted(allowed)}}


def _measurement(item: Mapping[str, Any]) -> Measurement:
    if not item.keys() & {"only", "fixed"}:
        return EVERYTHING
    only = next(iter(item.get("only", {}).items()), None)
    return Measurement(
        only=None if only is None else (only[0], frozenset(only[1])),
        fixed=item.get("fixed", {}),
    )


def _object(value: Any, name: str, known: set[str]) -> dict[str, Any]:
    if not isinstance(value, dict):
        raise BoatError(f"{name} must be an object")
    if unknown := set(value) - known:
        shown = ", ".join(sorted(str(item)[:40] for item in unknown)[:5])
        raise BoatError(f"{name} has something unknown: {shown}")
    return value


def _list(value: Any, name: str, limit: int) -> list[Any]:
    if not isinstance(value, list) or len(value) > limit:
        raise BoatError(f"{name} must be a list of at most {limit}")
    return value


def _text(value: Any, name: str, limit: int) -> str:
    text = value.strip() if isinstance(value, str) else ""
    if not 0 < len(text) <= limit or not text.isprintable():
        raise BoatError(f"{name} must be a text of 1 to {limit} characters")
    return text


def _boolean(value: Any, name: str) -> bool:
    if not isinstance(value, bool):
        raise BoatError(f"{name} must be true or false")
    return value


def _integer(value: Any, name: str, low: int, high: int) -> int:
    if isinstance(value, bool) or not isinstance(value, int):
        raise BoatError(f"{name} must be a whole number")
    if not low <= value <= high:
        raise BoatError(f"{name} must be between {low} and {high}")
    return value
