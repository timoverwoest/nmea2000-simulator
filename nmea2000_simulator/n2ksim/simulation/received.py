"""The values of the boat which connected servers and apps send.

They never change the model of the boat; the page shows them next to it.
"""

from __future__ import annotations

from collections.abc import Callable, Iterator, Mapping
import math
from typing import Any

from ..bus import BusEvent
from ..protocol.codec import Codec, CodecError, Values
from ..protocol.database import PgnDatabase
from .geometry import KNOT
from .providers import MAGNETIC, TRUE, WIND_APPARENT, WIND_TRUE_BOAT, WIND_TRUE_NORTH
from .world import ZERO_CELSIUS, World

_VALID_SECONDS = 10
_WIND_TRUE_WATER = 4
# The wind over the ground. It takes the place of the true wind, which is relative to
# the water, only when a sender does not tell that one.
_WIND_NORTH = "wind_north"

# The name of a tile, the name of the value in it, and the value in its unit.
type Reading = tuple[str, str, float]
type Reader = Callable[[Values, World], Iterator[Reading | None]]
type Convert = Callable[[float], float]


def _knots(value: float) -> float:
    return value / KNOT


def _circle(value: float) -> float:
    return math.degrees(value) % 360


def _celsius(value: float) -> float:
    return value - ZERO_CELSIUS


def _hectopascal(value: float) -> float:
    return value / 100


def _same(value: float) -> float:
    return value


def _signed_speed(value: float) -> float:
    # Senders put a negative speed in this field, although it has no sign.
    return _knots(value - 655.36 if value > 327.67 else value)


def _signed_circle(value: float) -> float:
    # The same for an angle to port: 16 bits turn over at 6.5536, not at a full circle.
    return _circle(value - 6.5536 if value > 3.2767 else value)


def _read(tile: str, name: str, value: Any, convert: Convert) -> Reading | None:
    return None if value is None else (tile, name, convert(value))


def _true(value: float | None, reference: Any, world: World) -> float | None:
    """Return a direction relative to true north."""
    if value is None or reference not in {TRUE, MAGNETIC}:
        return None
    return value + world.variation if reference == MAGNETIC else value


def _position(values: Values, _world: World) -> Iterator[Reading | None]:
    if None not in (values.get("latitude"), values.get("longitude")):
        for name in ("latitude", "longitude"):
            yield "position", name, values[name]


def _heading(values: Values, world: World) -> Iterator[Reading | None]:
    heading = _true(values.get("heading"), values.get("reference"), world)
    yield _read("heading", "heading", heading, _circle)


def _course(values: Values, world: World) -> Iterator[Reading | None]:
    course = _true(values.get("cog"), values.get("cogReference"), world)
    yield _read("course", "course", course, _circle)
    yield _read("speed_ground", "speed_ground", values.get("sog"), _knots)


def _speed(values: Values, _world: World) -> Iterator[Reading | None]:
    water, ground = (
        values.get(f"speed{part}Referenced") for part in ("Water", "Ground")
    )
    yield _read("speed_water", "speed_water", water, _knots)
    yield _read("speed_ground", "speed_ground", ground, _knots)


def _depth(values: Values, _world: World) -> Iterator[Reading | None]:
    if values.get("depth") is not None:
        # A positive offset is the distance to the surface, a negative to the keel.
        yield (
            "water_depth",
            "depth",
            values["depth"] + max(0, values.get("offset") or 0),
        )


def _wind(values: Values, world: World) -> Iterator[Reading | None]:
    reference, angle = values.get("reference"), values.get("windAngle")
    tile = "wind_apparent" if reference == WIND_APPARENT else "wind_true"
    kind = tile.removeprefix("wind_")
    if reference in {WIND_TRUE_NORTH, MAGNETIC}:
        # The page shows the angle from the bow.
        angle = _true(angle, reference, world)
        angle = None if angle is None else angle - world.heading
        tile = _WIND_NORTH
    elif reference not in {WIND_APPARENT, WIND_TRUE_BOAT, _WIND_TRUE_WATER}:
        return
    yield _read(tile, f"wind_speed_{kind}", values.get("windSpeed"), _knots)
    yield _read(tile, f"wind_angle_{kind}", angle, _circle)


def _set_drift(values: Values, world: World) -> Iterator[Reading | None]:
    direction = _true(values.get("set"), values.get("setReference"), world)
    yield _read("current", "current_set", direction, _circle)
    yield _read("current", "current_drift", values.get("drift"), _knots)


def _directions(values: Values, world: World) -> Iterator[Reading | None]:
    yield from _course(values, world)
    reference = values.get("cogReference")
    yield from _heading({**values, "reference": reference}, world)
    yield from _set_drift({**values, "setReference": reference}, world)
    speed = values.get("speedThroughWater")
    yield _read("speed_water", "speed_water", speed, _knots)


def _engine(values: Values, _world: World) -> Iterator[Reading | None]:
    if values.get("instance") == 0:
        yield _read("engine", "engine_rpm", values.get("speed"), _same)
        temperature = values.get("temperature")
        yield _read("engine_temperature", "engine_temperature", temperature, _celsius)


def _battery(values: Values, _world: World) -> Iterator[Reading | None]:
    if values.get("instance") == 0:
        yield _read("battery", "battery_voltage", values.get("voltage"), _same)
        yield _read("battery", "battery_charge", values.get("stateOfCharge"), _same)


def _tank(values: Values, _world: World) -> Iterator[Reading | None]:
    name = {0: "fuel", 1: "water"}.get(values.get("type"))
    if name is not None and values.get("instance") == 0:
        yield _read(name, name, values.get("level"), _same)


def _temperature(source: str, field: str) -> Reader:
    def read(values: Values, _world: World) -> Iterator[Reading | None]:
        name = {0: "water_temperature", 1: "air_temperature"}.get(values.get(source))
        if name is not None:
            yield _read(name, name, values.get(field), _celsius)
        pressure = values.get("atmosphericPressure")
        yield _read("pressure", "pressure", pressure, _hectopascal)

    return read


def _environment(values: Values, _world: World) -> Iterator[Reading | None]:
    for name, field in (
        ("water_temperature", "waterTemperature"),
        ("air_temperature", "outsideAmbientAirTemperature"),
    ):
        yield _read(name, name, values.get(field), _celsius)
    pressure = values.get("atmosphericPressure")
    yield _read("pressure", "pressure", pressure, _hectopascal)


def _simple(tile: str, field: str, convert: Convert) -> Reader:
    def read(values: Values, _world: World) -> Iterator[Reading | None]:
        yield _read(tile, tile, values.get(field), convert)

    return read


# The performance data of B&G, by the number of the key. Key 89 is left out: Signal K
# fills it with a direction from the north, and others with an angle from the bow.
_KEYS: Mapping[int, tuple[str, str, Convert]] = {
    53: ("optimum_wind_angle", "optimum_wind_angle", _signed_circle),
    83: ("target_wind_angle", "target_wind_angle", _signed_circle),
    124: ("performance_now", "performance", _same),
    125: ("target_speed", "target_speed", _knots),
    126: ("polar_speed", "polar_speed", _knots),
    127: ("vmg", "vmg", _signed_speed),
    157: ("mast_wind_angle", "mast_wind_angle", _signed_circle),
    285: ("vmg_performance", "vmg_performance", _same),
    336: ("mean_wind_direction", "mean_wind_direction", _circle),
}


def _performance(values: Values, _world: World) -> Iterator[Reading | None]:
    for item in values.get("list1", []):
        value = item.get("value")
        if item.get("key") in _KEYS and isinstance(value, int | float):
            yield _read(*_KEYS[item["key"]][:2], value, _KEYS[item["key"]][2])


_READERS: Mapping[str, Reader] = {
    "positionRapidUpdate": _position,
    "gnssPositionData": _position,
    "vesselHeading": _heading,
    "cogSogRapidUpdate": _course,
    "directionData": _directions,
    "speed": _speed,
    "rudder": _simple("rudder", "position", math.degrees),
    "waterDepth": _depth,
    "windData": _wind,
    "setDriftRapidUpdate": _set_drift,
    "attitude": _simple("roll", "roll", math.degrees),
    "engineParametersRapidUpdate": _engine,
    "engineParametersDynamic": _engine,
    "batteryStatus": _battery,
    "dcDetailedStatus": _battery,
    "fluidLevel": _tank,
    "temperature": _temperature("source", "actualTemperature"),
    "temperatureExtendedRange": _temperature("source", "temperature"),
    "environmentalParameters": _temperature("temperatureSource", "temperature"),
    "environmentalParametersObsolete": _environment,
    "actualPressure": _simple("pressure", "pressure", _hectopascal),
    "bGKeyValueData": _performance,
}


class Received:
    """Remembers for a short time what other devices tell about the boat."""

    def __init__(
        self,
        database: PgnDatabase,
        codec: Codec,
        world: World,
        clock: Callable[[], float],
    ) -> None:
        """Initialize without values."""
        self._database = database
        self._codec = codec
        self._world = world
        self._clock = clock
        self._pgns = {item.pgn for item in database if item.id in _READERS}
        # By the tile and the address, then by the name of the value.
        self._values: dict[tuple[str, int], dict[str, tuple[float, float]]] = {}

    def handle(self, event: BusEvent) -> None:
        """Take the values from a message which came from outside."""
        message = event.message
        if not event.received or message.pgn not in self._pgns:
            return
        definition = self._database.identify(message.pgn, message.data)
        reader = _READERS.get(definition.id)
        if reader is None:
            return
        try:
            values = self._codec.decode(definition, message.data)
        except CodecError:
            return
        now = self._clock()
        for reading in reader(values, self._world):
            if reading is not None:
                tile, name, value = reading
                self._values.setdefault((tile, message.source), {})[name] = now, value

    def _fresh(
        self, key: tuple[str, int], oldest: float
    ) -> dict[str, tuple[float, float]]:
        values = self._values.get(key, {})
        return {name: item for name, item in values.items() if item[0] > oldest}

    def values(self) -> dict[str, list[dict[str, Any]]]:
        """Return for each tile the recent values, by the address of the sender."""
        oldest = self._clock() - _VALID_SECONDS
        result: dict[str, list[dict[str, Any]]] = {}
        for key in sorted(self._values):
            recent = self._fresh(key, oldest)
            if not recent:
                del self._values[key]
                continue
            self._values[key] = recent
            tile, address = key
            if tile == _WIND_NORTH:
                tile = "wind_true"
                if self._fresh((tile, address), oldest):
                    continue
            shown = {name: value for name, (_, value) in recent.items()}
            result.setdefault(tile, []).append({"address": address, "values": shown})
        return result
