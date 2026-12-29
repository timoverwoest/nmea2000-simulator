"""A small, coherent model of a boat and its surroundings.

All PGNs take their values from this one model, so that they agree with each
other: the wind instrument, the GPS and the engine describe the same boat.
The units are SI, angles are in radians and positions in degrees.
"""

from __future__ import annotations

from dataclasses import dataclass, field
from enum import StrEnum
import math
import random

KNOT = 1852 / 3600
METERS_PER_DEGREE = 60 * 1852
FULL_CIRCLE = 2 * math.pi
ZERO_CELSIUS = 273.15
SWITCH_COUNT = 28
_CRUISE_RPM = 2200
_IDLE_RPM = 750
_FUEL_CAPACITY_L = 200
_BATTERY_CAPACITY_AH = 400


class Scenario(StrEnum):
    """What the boat is doing."""

    MOORED = "moored"
    ANCHORED = "anchored"
    SAILING = "sailing"
    MOTORING = "motoring"


@dataclass(slots=True)
class Target:
    """Another vessel, visible on AIS."""

    mmsi: int
    name: str
    callsign: str
    ship_type: int
    length: float
    beam: float
    latitude: float
    longitude: float
    course: float
    speed: float
    class_b: bool = False


def _targets() -> list[Target]:
    return [
        Target(244000101, "SIM TANKER", "SIM1", 80, 110, 11.4, 54.02, 7.97, 0.6, 5.1),
        Target(244000102, "SIM FERRY", "SIM2", 60, 60, 12, 53.98, 8.03, 4.4, 7.2),
        Target(
            244000103, "SIM YACHT", "SIM3", 36, 12, 3.9, 54.01, 8.01, 2.2, 2.8, True
        ),
        Target(
            244000104, "SIM CRUISER", "SIM4", 37, 14, 4.2, 53.99, 7.98, 5.3, 4.0, True
        ),
    ]


@dataclass(slots=True)
class World:
    """The state of the boat; ``step`` moves it forward in time."""

    scenario: Scenario = Scenario.SAILING
    seed: int = 1

    # The wishes of the person at the controls.
    target_heading: float = math.radians(60)
    true_wind_speed: float = 14 * KNOT
    true_wind_direction: float = math.radians(330)
    base_depth: float = 4.5

    # Position on open water: the German Bight.
    latitude: float = 54.0
    longitude: float = 8.0

    time: float = 0
    heading: float = math.radians(60)
    rate_of_turn: float = 0
    rudder: float = 0
    speed_water: float = 0
    roll: float = 0
    pitch: float = 0
    heave: float = 0
    wind_speed: float = 14 * KNOT
    wind_direction: float = math.radians(330)
    depth: float = 4.5
    current_set: float = math.radians(20)
    current_drift: float = 0.15
    variation: float = math.radians(2.5)
    deviation: float = math.radians(0.8)
    engine_rpm: float = 0
    engine_temperature: float = ZERO_CELSIUS + 18
    engine_hours: float = 1250 * 3600
    fuel_level: float = 72
    water_level: float = 64
    waste_level: float = 21
    battery_charge: float = 88
    battery_current: float = -6
    trip_distance: float = 0
    total_distance: float = 4321 * 1852
    water_temperature: float = ZERO_CELSIUS + 16.5
    air_temperature: float = ZERO_CELSIUS + 19
    cabin_temperature: float = ZERO_CELSIUS + 21.5
    pressure: float = 101_700
    humidity: float = 68
    switches: list[bool] = field(default_factory=lambda: [False] * SWITCH_COUNT)
    targets: list[Target] = field(default_factory=_targets)
    _random: random.Random = field(init=False, repr=False)
    _gust: float = field(default=0, init=False, repr=False)

    def __post_init__(self) -> None:
        """Seed the noise, so that a run can be repeated."""
        self._random = random.Random(self.seed)

    # -- Derived values ---------------------------------------------------

    @property
    def under_way(self) -> bool:
        """Return whether the boat moves through the water."""
        return self.scenario in {Scenario.SAILING, Scenario.MOTORING}

    @property
    def engine_running(self) -> bool:
        """Return whether the engine runs."""
        return self.engine_rpm > 0

    @property
    def ground_velocity(self) -> tuple[float, float]:
        """Return the velocity over ground to the north and to the east."""
        north = self.speed_water * math.cos(self.heading)
        east = self.speed_water * math.sin(self.heading)
        if self.under_way:
            north += self.current_drift * math.cos(self.current_set)
            east += self.current_drift * math.sin(self.current_set)
        return north, east

    @property
    def speed_ground(self) -> float:
        """Return the speed over ground."""
        return math.hypot(*self.ground_velocity)

    @property
    def course(self) -> float:
        """Return the course over ground."""
        north, east = self.ground_velocity
        return wrap(math.atan2(east, north)) if self.under_way else self.heading

    @property
    def magnetic_heading(self) -> float:
        """Return the heading a magnetic compass shows."""
        return wrap(self.heading - self.variation - self.deviation)

    @property
    def apparent_wind(self) -> tuple[float, float]:
        """Return the speed and the angle of the wind as felt on board."""
        angle = self.wind_direction - self.heading
        ahead = self.wind_speed * math.cos(angle) + self.speed_water
        aside = self.wind_speed * math.sin(angle)
        return math.hypot(ahead, aside), wrap(math.atan2(aside, ahead))

    @property
    def true_wind_angle(self) -> float:
        """Return the angle between the bow and the true wind."""
        return wrap(self.wind_direction - self.heading)

    @property
    def battery_voltage(self) -> float:
        """Return the voltage of the house battery."""
        resting = 11.8 + 1.0 * self.battery_charge / 100
        return resting + 0.012 * self.battery_current

    @property
    def fuel_rate(self) -> float:
        """Return the fuel consumption in liters per hour."""
        return 8.5 * (self.engine_rpm / _CRUISE_RPM) ** 2.4

    # -- Movement ---------------------------------------------------------

    def step(self, seconds: float) -> None:
        """Move the boat forward in time."""
        self.time += seconds
        self._step_wind(seconds)
        self._step_steering(seconds)
        self._step_speed(seconds)
        self._step_position(seconds)
        self._step_engine(seconds)
        self._step_supplies(seconds)
        self._step_surroundings()

    def noise(self, amplitude: float) -> float:
        """Return a random deviation, as every sensor has."""
        return self._random.uniform(-amplitude, amplitude)

    def _step_wind(self, seconds: float) -> None:
        self._gust += self.noise(0.6) * math.sqrt(seconds)
        self._gust *= math.exp(-seconds / 8)
        self.wind_speed = max(0.0, self.true_wind_speed * (1 + 0.12 * self._gust))
        self.wind_direction = wrap(
            self.true_wind_direction + math.radians(6) * math.sin(self.time / 47)
        )

    def _step_steering(self, seconds: float) -> None:
        if self.scenario is Scenario.MOORED:
            self.rudder = self.rate_of_turn = 0
            return
        if self.scenario is Scenario.ANCHORED:
            swing = math.radians(18) * math.sin(self.time / 40)
            error = angle_between(self.heading, self.wind_direction + swing)
        else:
            yaw = math.radians(3) * math.sin(self.time / 11)
            error = angle_between(self.heading, self.target_heading + yaw)
        limit = math.radians(30)
        self.rudder = clamp(1.2 * error - 2.5 * self.rate_of_turn, -limit, limit)
        wanted_rate = clamp(0.25 * error, -math.radians(6), math.radians(6))
        blend = 1 - math.exp(-seconds / 1.5)
        self.rate_of_turn += (wanted_rate - self.rate_of_turn) * blend
        self.heading = wrap(self.heading + self.rate_of_turn * seconds)

    def _step_speed(self, seconds: float) -> None:
        wanted = 0.0
        if self.scenario is Scenario.MOTORING:
            wanted = 6.2 * KNOT * self.engine_rpm / _CRUISE_RPM
        elif self.scenario is Scenario.SAILING:
            wanted = sailing_speed(self.wind_speed, self.true_wind_angle)
        self.speed_water += (wanted - self.speed_water) * (1 - math.exp(-seconds / 12))
        waves = 0.2 if self.scenario is Scenario.MOORED else 1.0
        heel = 0.0
        if self.scenario is Scenario.SAILING:
            heel = -math.radians(1.6) * self.wind_speed * math.sin(self.true_wind_angle)
        self.roll = clamp(heel, -0.45, 0.45)
        self.roll += waves * math.radians(2.5) * math.sin(self.time * 1.3)
        self.pitch = waves * math.radians(1.8) * math.sin(self.time * 1.7 + 0.4)
        self.heave = waves * 0.18 * math.sin(self.time * 1.1)

    def _step_position(self, seconds: float) -> None:
        north, east = self.ground_velocity
        self.latitude, self.longitude = move(
            self.latitude, self.longitude, north * seconds, east * seconds
        )
        distance = self.speed_water * seconds
        self.trip_distance += distance
        self.total_distance += distance
        for target in self.targets:
            target.latitude, target.longitude = move(
                target.latitude,
                target.longitude,
                target.speed * math.cos(target.course) * seconds,
                target.speed * math.sin(target.course) * seconds,
            )
            # Vessels turn back before they leave the area.
            distance_away = math.hypot(
                target.latitude - self.latitude,
                (target.longitude - self.longitude)
                * math.cos(math.radians(self.latitude)),
            )
            if distance_away > 0.08:
                target.course = bearing(
                    target.latitude, target.longitude, self.latitude, self.longitude
                )

    def _step_engine(self, seconds: float) -> None:
        wanted = _CRUISE_RPM if self.scenario is Scenario.MOTORING else 0
        self.engine_rpm += (wanted - self.engine_rpm) * (1 - math.exp(-seconds / 4))
        if wanted == 0 and self.engine_rpm < _IDLE_RPM / 2:
            self.engine_rpm = 0
        goal = ZERO_CELSIUS + 82 if self.engine_running else self.water_temperature + 2
        self.engine_temperature += (goal - self.engine_temperature) * (
            1 - math.exp(-seconds / 180)
        )
        if self.engine_running:
            self.engine_hours += seconds

    def _step_supplies(self, seconds: float) -> None:
        hours = seconds / 3600
        self.fuel_level -= self.fuel_rate * hours / _FUEL_CAPACITY_L * 100
        self.water_level -= 0.3 * hours
        self.waste_level += 0.2 * hours
        # A simulation can run for weeks: fill and empty the tanks in time.
        if self.fuel_level < 5:
            self.fuel_level = 95
        if self.water_level < 5:
            self.water_level = 95
        if self.waste_level > 95:
            self.waste_level = 5
        charging = self.engine_running or self.scenario is Scenario.MOORED
        load = 5 + sum(self.switches) * 0.8
        supply = 45 * clamp((100 - self.battery_charge) / 20, 0.12, 1)
        self.battery_current = (supply if charging else 0) - load
        self.battery_charge = clamp(
            self.battery_charge
            + self.battery_current * hours / _BATTERY_CAPACITY_AH * 100,
            20,
            100,
        )

    def _step_surroundings(self) -> None:
        self.depth = max(
            1.0,
            self.base_depth
            + 0.8 * math.sin(self.trip_distance / 420)
            + 0.3 * math.sin(self.trip_distance / 95),
        )
        self.pressure = 101_700 + 350 * math.sin(self.time / 5400)
        self.air_temperature = ZERO_CELSIUS + 19 + 1.5 * math.sin(self.time / 3600)
        self.water_temperature = ZERO_CELSIUS + 16.5 + 0.3 * math.sin(self.time / 2700)
        self.humidity = 68 + 6 * math.sin(self.time / 4100)


def clamp(value: float, low: float, high: float) -> float:
    """Limit a value to a range."""
    return max(low, min(high, value))


def wrap(angle: float) -> float:
    """Return an angle between zero and a full circle."""
    return angle % FULL_CIRCLE


def angle_between(start: float, end: float) -> float:
    """Return the shortest turn from one direction to another."""
    return (end - start + math.pi) % FULL_CIRCLE - math.pi


def sailing_speed(wind_speed: float, wind_angle: float) -> float:
    """Return the speed of a cruising yacht, a simple polar diagram."""
    off_wind = abs(angle_between(0, wind_angle))
    if off_wind < math.radians(35):
        return 0.4 * KNOT
    efficiency = 0.55 + 0.45 * math.sin(min(off_wind, math.radians(150)))
    return 7.2 * KNOT * efficiency * math.tanh(wind_speed / 7)


def move(
    latitude: float, longitude: float, north: float, east: float
) -> tuple[float, float]:
    """Return the position after a displacement in meters."""
    new_latitude = clamp(latitude + north / METERS_PER_DEGREE, -85, 85)
    scale = METERS_PER_DEGREE * math.cos(math.radians(new_latitude))
    return new_latitude, (longitude + east / scale + 180) % 360 - 180


def bearing(lat1: float, lon1: float, lat2: float, lon2: float) -> float:
    """Return the direction from one position to another nearby position."""
    east = (lon2 - lon1) * math.cos(math.radians((lat1 + lat2) / 2))
    return wrap(math.atan2(east, lat2 - lat1))


def distance(lat1: float, lon1: float, lat2: float, lon2: float) -> float:
    """Return the distance in meters between two nearby positions."""
    east = (lon2 - lon1) * math.cos(math.radians((lat1 + lat2) / 2))
    return math.hypot(lat2 - lat1, east) * METERS_PER_DEGREE
