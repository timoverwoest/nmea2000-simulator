"""The yacht itself, and the errors of its sensors, which the user can change.

``data`` is the complete description in the units of the user, as in the file: meters,
kilograms, degrees and percents.
"""

from __future__ import annotations

from dataclasses import asdict, dataclass, field, fields
import math
from typing import Any

FORMAT = "nmea2000-simulator-yacht"
VERSION = 1
_MAX_NAME = 40
_AIR_DENSITY = 1.225
_GRAVITY = 9.81
_KNOT = 1852 / 3600
# The sideways force of sails which are trimmed well, as part of the wind pressure.
_SIDE_FORCE = 1.2
# Closer to the wind than this, the sails begin to flap.
_LUFFING = math.sin(math.radians(25))
# The centers of the sails and of the keel, as part of the mast and of the draft.
_SAIL_CENTER = 0.4
_KEEL_CENTER = 0.4
_MIN_LEEWAY_KNOTS = 3
_MAX_LEEWAY = math.radians(10)


class YachtError(ValueError):
    """The description of the yacht is not valid."""


def _value(default: float, low: float, high: float, unit: str = "") -> Any:
    return field(default=default, metadata={"low": low, "high": high, "unit": unit})


@dataclass(frozen=True, slots=True)
class Design:
    """The dimensions of the yacht; the default is a Beneteau First 36.7."""

    length: float = _value(10.68, 4, 40, "m")
    waterline: float = _value(9.23, 3, 40, "m")
    beam: float = _value(3.45, 1, 15, "m")
    draft: float = _value(2.2, 0.3, 8, "m")
    displacement: float = _value(5870, 200, 100_000, "kg")
    sail_area: float = _value(77.4, 5, 1000, "m²")
    metacentric_height: float = _value(1.07, 0.2, 5, "m")
    max_heel: float = _value(25, 5, 45, "°")
    leeway_factor: float = _value(9, 0, 30)
    sensor_height: float = _value(16.5, 2, 60, "m")

    @property
    def hull_speed(self) -> float:
        """Return the speed at which the bow wave is as long as the yacht."""
        return math.sqrt(_GRAVITY * self.waterline / (2 * math.pi))

    @property
    def response(self) -> float:
        """Return in how many seconds the speed follows the wind."""
        return 12 * (self.displacement / 5870) ** (1 / 3)

    def heel(self, wind_speed: float, wind_angle: float) -> float:
        """Return the heel in this apparent wind; to starboard is positive.

        The sails push the yacht over and its weight brings it back. Towards the
        maximum, the crew reefs and eases the sails.
        """
        side = math.sin(wind_angle)
        trimmed = min(1.0, abs(side) / _LUFFING) * math.cos(wind_angle / 2) ** 2
        pressure = 0.5 * _AIR_DENSITY * wind_speed**2
        force = pressure * self.sail_area * _SIDE_FORCE * trimmed
        arm = _SAIL_CENTER * self.sensor_height + _KEEL_CENTER * self.draft
        righting = self.displacement * _GRAVITY * self.metacentric_height
        limit = math.radians(self.max_heel)
        heel = limit * math.tanh(force * arm / righting / limit)
        return -math.copysign(heel, side)

    def leeway(self, heel: float, speed: float) -> float:
        """Return how far the yacht slips sideways; to starboard is positive.

        This is the usual rule of sailing instruments, with degrees and knots.
        """
        knots = max(speed / _KNOT, _MIN_LEEWAY_KNOTS)
        leeway = self.leeway_factor * heel / knots**2
        return max(-_MAX_LEEWAY, min(_MAX_LEEWAY, leeway))


@dataclass(frozen=True, slots=True)
class Switch:
    """An error without settings."""

    enabled: bool = False


@dataclass(frozen=True, slots=True)
class WindAngle(Switch):
    """The wind vane is not in line with the boat; to starboard is positive."""

    offset: float = _value(3, -30, 30, "°")


@dataclass(frozen=True, slots=True)
class WindSpeed(Switch):
    """The cups turn too fast or too slowly."""

    percent: float = _value(5, -50, 50, "%")


@dataclass(frozen=True, slots=True)
class WindNoise(Switch):
    """Each measurement differs a little; the standard deviations."""

    percent: float = _value(4, 0, 30, "%")
    angle: float = _value(2, 0, 20, "°")


@dataclass(frozen=True, slots=True)
class Upwash(Switch):
    """The sails bend the wind before it reaches the sensor."""

    slope: float = _value(0.05, 0, 0.3)
    offset: float = _value(1.5, 0, 4, "°")


@dataclass(frozen=True, slots=True)
class Gradient(Switch):
    """At the top of the mast there is more wind than at ten meters."""

    exponent: float = _value(0.14, 0, 0.5)


@dataclass(frozen=True, slots=True)
class Log(Switch):
    """The paddle wheel is wrong, also depending on the heel and the tack."""

    percent: float = _value(-5, -50, 50, "%")
    heel: float = _value(-2, -20, 20, "%")
    side: float = _value(0, -20, 20, "%")


@dataclass(frozen=True, slots=True)
class Compass(Switch):
    """The compass is mounted askew, and iron on board pulls at it."""

    offset: float = _value(2, -30, 30, "°")
    deviation: float = _value(3, 0, 20, "°")


@dataclass(frozen=True, slots=True)
class Attitude(Switch):
    """The sensor of heel and trim is not mounted level."""

    roll: float = _value(2, -20, 20, "°")
    pitch: float = _value(1, -20, 20, "°")


@dataclass(frozen=True, slots=True)
class Errors:
    """What the sensors measure wrongly; everything is off by default."""

    wind_angle: WindAngle = WindAngle()
    wind_speed: WindSpeed = WindSpeed()
    wind_noise: WindNoise = WindNoise()
    mast_heel: Switch = Switch()
    mast_movement: Switch = Switch()
    upwash: Upwash = Upwash()
    wind_gradient: Gradient = Gradient()
    log: Log = Log()
    log_stuck: Switch = Switch()
    compass: Compass = Compass()
    attitude: Attitude = Attitude()


class Yacht:
    """The dimensions of the yacht and the errors of its sensors."""

    def __init__(self, data: Any = None) -> None:
        """Check a description; what it leaves out gets the default."""
        content = {"format": FORMAT, "version": VERSION} if data is None else data
        _known(content, "The file", {"format", "version", "name", "design", "errors"})
        if content.get("format") != FORMAT or content.get("version") != VERSION:
            raise YachtError(f"This is not a file of {FORMAT}, version {VERSION}")
        name = content.get("name", "Beneteau First 36.7")
        if (
            not isinstance(name, str)
            or not 0 < len(name.strip()) <= _MAX_NAME
            or not name.isprintable()
        ):
            raise YachtError(f"name must be a text of 1 to {_MAX_NAME} characters")
        self.name = name.strip()
        self.design: Design = _read(Design, content.get("design", {}), "design")
        groups = _known(
            content.get("errors", {}), "errors", {item.name for item in fields(Errors)}
        )
        self.errors = Errors(
            **{
                item.name: _read(
                    type(item.default), groups.get(item.name, {}), item.name
                )
                for item in fields(Errors)
            }
        )

    @property
    def data(self) -> dict[str, Any]:
        """Return the complete description."""
        return {
            "format": FORMAT,
            "version": VERSION,
            "name": self.name,
            "design": asdict(self.design),
            "errors": asdict(self.errors),
        }


def limits() -> dict[str, Any]:
    """Return the unit and the limits of everything which has a number."""
    return {
        "design": _limits(Design),
        "errors": {item.name: _limits(type(item.default)) for item in fields(Errors)},
    }


def _limits(kind: Any) -> dict[str, Any]:
    return {item.name: dict(item.metadata) for item in fields(kind) if item.metadata}


def _read(kind: Any, data: Any, name: str) -> Any:
    known = {item.name: item for item in fields(kind)}
    content = _known(data, name, set(known))
    for key, value in content.items():
        where = f"{name}: {key}"
        if key == "enabled":
            if not isinstance(value, bool):
                raise YachtError(f"{where} must be true or false")
            continue
        low, high = known[key].metadata["low"], known[key].metadata["high"]
        if isinstance(value, bool) or not isinstance(value, int | float):
            raise YachtError(f"{where} must be a number")
        if not low <= value <= high:
            raise YachtError(f"{where} must be between {low} and {high}")
    return kind(**content)


def _known(value: Any, name: str, known: set[str]) -> dict[str, Any]:
    if not isinstance(value, dict):
        raise YachtError(f"{name} must be an object")
    if unknown := set(value) - known:
        shown = ", ".join(sorted(str(item)[:40] for item in unknown)[:5])
        raise YachtError(f"{name} has something unknown: {shown}")
    return value
