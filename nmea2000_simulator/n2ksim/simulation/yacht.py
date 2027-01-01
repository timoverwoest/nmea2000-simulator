"""The yacht itself, its shape in the 3D view, and the errors of its sensors, which the user can change.

``data`` is the complete description in the units of the user, as in the file: meters,
kilograms, degrees and percents.
"""

from __future__ import annotations

from dataclasses import asdict, dataclass, fields
import math
from typing import Any

from .description import YachtError, choice, known, limits_of, number, read
from .shape import Shape

FORMAT = "nmea2000-simulator-yacht"
VERSION = 1
_MAX_NAME = 40
_NAME = "Beneteau First 36.7"
# What a version before 0.13.0 saved when nobody had changed the dimensions.
_FORMER_DESIGN = {
    "length": 10.68,
    "waterline": 9.23,
    "beam": 3.45,
    "draft": 2.2,
    "displacement": 5870,
    "sail_area": 77.4,
    "metacentric_height": 1.07,
    "max_heel": 25,
    "leeway_factor": 9,
    "sensor_height": 16.5,
}
_PARTS = ("design", "shape", "errors")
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


@dataclass(frozen=True, slots=True)
class Design:
    """The dimensions of the yacht; the default is a Beneteau First 36.7.

    The stability and the largest heel fit the heel which the designer predicts for that
    yacht close to the wind, in 4 to 30 knots of true wind.
    """

    length: float = number(10.68, 4, 40, "m")
    waterline: float = number(9.23, 3, 40, "m")
    beam: float = number(3.45, 1, 15, "m")
    draft: float = number(2.2, 0.3, 8, "m")
    displacement: float = number(5870, 200, 100_000, "kg")
    sail_area: float = number(78.5, 5, 1000, "m²")
    metacentric_height: float = number(1.45, 0.2, 5, "m")
    max_heel: float = number(24, 5, 45, "°")
    leeway_factor: float = number(9, 0, 30)
    sensor_height: float = number(17.2, 2, 60, "m")
    helm: str = choice("tiller", "wheel")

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

    offset: float = number(3, -30, 30, "°")


@dataclass(frozen=True, slots=True)
class WindSpeed(Switch):
    """The cups turn too fast or too slowly."""

    percent: float = number(5, -50, 50, "%")


@dataclass(frozen=True, slots=True)
class WindNoise(Switch):
    """Each measurement differs a little; the standard deviations."""

    percent: float = number(4, 0, 30, "%")
    angle: float = number(2, 0, 20, "°")


@dataclass(frozen=True, slots=True)
class Upwash(Switch):
    """The sails bend the wind before it reaches the sensor."""

    slope: float = number(0.05, 0, 0.3)
    offset: float = number(1.5, 0, 4, "°")


@dataclass(frozen=True, slots=True)
class Gradient(Switch):
    """At the top of the mast there is more wind than at ten meters."""

    exponent: float = number(0.14, 0, 0.5)


@dataclass(frozen=True, slots=True)
class Log(Switch):
    """The paddle wheel is wrong, also depending on the heel and the tack."""

    percent: float = number(-5, -50, 50, "%")
    heel: float = number(-2, -20, 20, "%")
    side: float = number(0, -20, 20, "%")


@dataclass(frozen=True, slots=True)
class Compass(Switch):
    """The compass is mounted askew, and iron on board pulls at it."""

    offset: float = number(2, -30, 30, "°")
    deviation: float = number(3, 0, 20, "°")


@dataclass(frozen=True, slots=True)
class Attitude(Switch):
    """The sensor of heel and trim is not mounted level."""

    roll: float = number(2, -20, 20, "°")
    pitch: float = number(1, -20, 20, "°")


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
    """The dimensions of the yacht, its shape, and the errors of its sensors."""

    def __init__(self, data: Any = None) -> None:
        """Check a description; what it leaves out gets the default."""
        content = {"format": FORMAT, "version": VERSION} if data is None else data
        known(content, "The file", {"format", "version", "name", *_PARTS})
        if content.get("format") != FORMAT or content.get("version") != VERSION:
            raise YachtError(f"This is not a file of {FORMAT}, version {VERSION}")
        name = content.get("name", _NAME)
        if (
            not isinstance(name, str)
            or not 0 < len(name.strip()) <= _MAX_NAME
            or not name.isprintable()
        ):
            raise YachtError(f"name must be a text of 1 to {_MAX_NAME} characters")
        self.name = name.strip()
        self.design: Design = read(Design, content.get("design", {}), "design")
        self.shape: Shape = read(Shape, content.get("shape", {}), "shape")
        self.shape.check()
        groups = known(
            content.get("errors", {}), "errors", {item.name for item in fields(Errors)}
        )
        self.errors = Errors(
            **{
                item.name: read(
                    type(item.default), groups.get(item.name, {}), item.name
                )
                for item in fields(Errors)
            }
        )

    @classmethod
    def restore(cls, saved: Any) -> Yacht:
        """Return a saved yacht; dimensions nobody changed get the new defaults."""
        if isinstance(saved, dict) and saved.get("design") == _FORMER_DESIGN:
            saved = {key: value for key, value in saved.items() if key != "design"}
        return cls(saved)

    @property
    def has_borrowed_shape(self) -> bool:
        """Return whether another yacht is drawn with the lines of the default one."""
        usual, design = Design(), self.design
        is_other = self.name != _NAME or any(
            getattr(design, key) != getattr(usual, key)
            for key in ("length", "beam", "draft")
        )
        return is_other and self.shape == Shape()

    @property
    def data(self) -> dict[str, Any]:
        """Return the complete description."""
        return {
            "format": FORMAT,
            "version": VERSION,
            "name": self.name,
            "design": asdict(self.design),
            "shape": self.shape.data,
            "errors": asdict(self.errors),
        }


def limits() -> dict[str, Any]:
    """Return the unit and the limits of each number, and the choices of the rest."""
    return {
        "design": limits_of(Design),
        "shape": limits_of(Shape),
        "errors": {item.name: limits_of(type(item.default)) for item in fields(Errors)},
    }
