"""A small, coherent model of a boat and its surroundings.

All PGNs take their values from this one model, so that they agree with each
other: the wind instrument, the GPS and the engine describe the same boat.
The units are SI, angles are in radians and positions in degrees.
"""

from __future__ import annotations

from collections.abc import Callable
from dataclasses import dataclass, field, replace
from enum import StrEnum
from functools import lru_cache
import math
import random
import time
from typing import TYPE_CHECKING

from . import sensors
from .chart import EDGE, SHALLOW, Chart, Place
from .geometry import (
    FULL_CIRCLE,
    KNOT,
    NAUTICAL_MILE,
    angle_between,
    bearing,
    clamp,
    distance,
    move,
    wrap,
)
from .pilot import ARRIVAL, LOOK_AHEAD, Pilot
from .polar import Polar, targets
from .yacht import Yacht

if TYPE_CHECKING:
    from .router import Way
    from .tides import Tides
    from .traffic import Traffic

ZERO_CELSIUS = 273.15
SWITCH_COUNT = 28
_CRUISE_RPM = 2200
_IDLE_RPM = 750
_FUEL_CAPACITY_L = 200
_BATTERY_CAPACITY_AH = 400
_GRAVITY = 9.81
_START = (54.0, 8.0)
# The destination, seen from the start: about five nautical miles away.
_LEG = (0.06, 0.08)
_CURRENT = (math.radians(20), 0.15)
_GUSTINESS = 0.12
_MAX_GUSTINESS = 0.35
# Waves shorter than this only shake the boat a little.
_LONG_WAVE = 30
# Water is about 835 times as heavy as air: with as much of the boat below the water
# as above it, a current pushes as hard as a wind of 29 times its speed.
_WIND_TO_CURRENT = 29
_MIN_DEPTH = 0.5
# Under engine, a yacht stays below its hull speed.
_MOTORING = 0.84
# A yacht does not heel at once, because of its weight and its keel.
_HEEL_SECONDS = 3
# How far the wind turns away from its average.
_MAX_WIND_TURN = math.radians(15)
# The rudder needs water flowing past; the sails help a little at a standstill.
_MIN_FLOW = 1.5 * KNOT
# How often the helmsman looks at the chart.
_LOOK_SECONDS = 5
_VERY_NEAR = 30
# How fast the helm turns, and how far an autopilot turns it.
_HELM_RATE = math.radians(15)
_MAX_PILOT_RUDDER = math.radians(20)
# How close to the wind a yacht without a polar diagram sails well.
_CLOSEST = math.radians(42)


class Scenario(StrEnum):
    """What the boat is doing."""

    MOORED = "moored"
    ANCHORED = "anchored"
    SAILING = "sailing"
    MOTORING = "motoring"


class Tacking(StrEnum):
    """When the boat tacks or gybes on its way to a waypoint."""

    # As late as possible, so as few times as possible.
    FASTEST = "fastest"
    FIXED = "fixed"


class Steering(StrEnum):
    """How the boat is steered under way."""

    KEEP_HEADING = "keep_heading"
    WIND_ANGLE = "wind_angle"
    WAYPOINT = "waypoint"
    ZIGZAG = "zigzag"
    FIXED_RUDDER = "fixed_rudder"


@dataclass(slots=True)
class _Wander:
    """A value which drifts between -1 and 1, slowly and at random."""

    value: float = 0
    _goal: float = 0
    _until: float = 0

    def step(self, now: float, seconds: float, chance: random.Random) -> None:
        """Move on, and choose another goal now and then."""
        if now >= self._until:
            self._goal = chance.uniform(-1, 1)
            self._until = now + chance.uniform(10, 40)
        self.value += (self._goal - self.value) * (1 - math.exp(-seconds / 8))


@dataclass(slots=True)
class _Turbulence:
    """A random deviation around zero, which forgets itself after some time.

    This is an Ornstein-Uhlenbeck process: it never repeats, and it does not depend on
    the length of the steps.
    """

    spread: float
    memory: float
    value: float = 0

    def step(self, seconds: float, chance: random.Random) -> None:
        """Move on; without chance the deviation would fade away."""
        kept = math.exp(-seconds / self.memory)
        fresh = self.spread * math.sqrt(1 - kept * kept)
        self.value = kept * self.value + chance.gauss(0, fresh)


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
    # What only real vessels tell; None is unknown.
    heading: float | None = None
    rate_of_turn: float | None = 0
    nav_status: int = 0
    accurate: bool = True
    # The second of the position; without one it is the present time.
    second: int | None = None
    bow: float | None = None
    starboard: float | None = None
    imo: int = 0
    destination: str = "SIM HARBOR"
    draft: float | None = 3.2
    # Days since 1970 and seconds; None is unknown.
    arrival: tuple[int, int] | None = None
    real: bool = False
    # The boat itself, as its own transponder tells it.
    own: bool = False


@dataclass(frozen=True, slots=True)
class Conditions:
    """The real weather and sea; None is unknown."""

    wind_speed: float | None = None
    wind_direction: float | None = None
    wind_gust: float | None = None
    air_temperature: float | None = None
    pressure: float | None = None
    humidity: float | None = None
    wave_height: float | None = None
    wave_period: float | None = None
    # Where the waves come from.
    wave_direction: float | None = None
    water_temperature: float | None = None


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
    steering: Steering = Steering.KEEP_HEADING
    # From the bow to the true wind; to starboard is positive.
    steer_wind_angle: float = math.radians(50)
    # How far the heading may swing to each side, and the rudder to starboard.
    heading_variation: float = math.radians(3)
    rudder_angle: float = math.radians(10)
    true_wind_speed: float = 14 * KNOT
    true_wind_direction: float = math.radians(330)
    base_depth: float = 4.5

    # How well the yacht is sailed: part of the speed in the polar diagram, and how
    # far that wanders up and down.
    performance: float = 1
    performance_variation: float = 0
    polar: Polar | None = None
    yacht: Yacht = field(default_factory=Yacht)

    # Whether the user wants live data, and that data itself: it replaces the wishes
    # above and the simulated vessels.
    real_surroundings: bool = True
    real_ais: bool = True
    sea_map: bool = True
    traffic: Traffic | None = None
    own_ship: Target | None = None
    conditions: Conditions = Conditions()
    # The depth on the chart, at the lowest astronomical tide; negative falls dry.
    sounding: float | None = None
    tides: Tides | None = None
    clock: Callable[[], float] = time.time

    # Position on open water: the German Bight.
    start: tuple[float, float] = _START
    # Where the user wants to go, and where that leg began.
    destination: tuple[float, float] | None = None
    tacking: Tacking = Tacking.FASTEST
    tack_length: float = NAUTICAL_MILE
    # The water which must stay below the keel at the lowest tide.
    keel_clearance: float = 1
    origin: tuple[float, float] = _START
    latitude: float = _START[0]
    longitude: float = _START[1]

    time: float = 0
    heading: float = math.radians(60)
    # What the helmsman steers for.
    ordered_heading: float = math.radians(60)
    rate_of_turn: float = 0
    rudder: float = 0
    speed_water: float = 0
    roll: float = 0
    pitch: float = 0
    heave: float = 0
    roll_rate: float = 0
    pitch_rate: float = 0
    heel: float = 0
    wind_speed: float = 14 * KNOT
    wind_direction: float = math.radians(330)
    # From the surface to the bottom, and the part of it which is tide.
    depth: float = 4.5
    tide: float | None = None
    # Where the water goes to, and how fast.
    current_set: float = _CURRENT[0]
    current_drift: float = _CURRENT[1]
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
    _shelter: float = field(default=1, init=False, repr=False)
    _random: random.Random = field(init=False, repr=False)
    # Apart, or looking at a restless sensor would change the voyage.
    _sensor_random: random.Random = field(init=False, repr=False)
    _gust: float = field(default=0, init=False, repr=False)
    _form: _Wander = field(default_factory=_Wander, init=False, repr=False)
    _yaw: _Wander = field(default_factory=_Wander, init=False, repr=False)
    # The wind shifts over minutes, and flutters within every gust.
    _shift: _Turbulence = field(
        default_factory=lambda: _Turbulence(math.radians(4), 240),
        init=False,
        repr=False,
    )
    _flutter: _Turbulence = field(
        default_factory=lambda: _Turbulence(math.radians(2.5), 10),
        init=False,
        repr=False,
    )
    pilot: Pilot = field(default_factory=Pilot, init=False, repr=False)
    # The depths around the boat, and the safe way to the waypoint, when known.
    chart: Chart | None = field(default=None, init=False, repr=False)
    way: Way | None = field(default=None, init=False, repr=False)
    # Whether something shallow lies before the next place of that way.
    is_lost: bool = field(default=False, init=False)
    _next_look: float = field(default=0, init=False, repr=False)
    _zigzag_side: int = field(default=1, init=False, repr=False)
    _wave_phase: float = field(default=0, init=False, repr=False)
    _track: float = field(default=0, init=False, repr=False)

    def __post_init__(self) -> None:
        """Seed the noise, so that a run can be repeated."""
        self._random = random.Random(self.seed)
        self._sensor_random = random.Random(self.seed)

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
    def ships(self) -> list[Target]:
        """Return the vessels which the AIS receiver knows."""
        return self.targets if self.traffic is None else self.traffic.ships

    @property
    def current(self) -> tuple[float, float]:
        """Return the velocity of the water to the north and to the east."""
        return (
            self.current_drift * math.cos(self.current_set),
            self.current_drift * math.sin(self.current_set),
        )

    @property
    def leeway(self) -> float:
        """Return how far the boat slips off its heading; to starboard is positive."""
        if self.scenario is not Scenario.SAILING:
            return 0.0
        return self.yacht.design.leeway(self.heel, self.speed_water)

    @property
    def ground_velocity(self) -> tuple[float, float]:
        """Return the velocity over ground to the north and to the east.

        The boat moves through the water, and the water takes the boat along.
        """
        if not self.under_way:
            return 0.0, 0.0
        through_water = self.speed_water / math.cos(self.leeway)
        north, east = self.current
        return (
            north + through_water * math.cos(self.heading + self.leeway),
            east + through_water * math.sin(self.heading + self.leeway),
        )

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
        speed, direction = self._wind_over(*self.ground_velocity)
        return speed, wrap(direction - self.heading)

    @property
    def water_wind(self) -> tuple[float, float]:
        """Return the speed and the direction of the wind over the moving water.

        This is the wind in which a boat sails, and the true wind of the instruments.
        """
        return self._wind_over(*self.current)

    def _wind_over(self, north: float, east: float) -> tuple[float, float]:
        """Return the wind for something which moves over the ground."""
        north += self.wind_speed * math.cos(self.wind_direction)
        east += self.wind_speed * math.sin(self.wind_direction)
        return math.hypot(north, east), wrap(math.atan2(east, north))

    @property
    def true_wind_angle(self) -> float:
        """Return the angle between the bow and the true wind."""
        return wrap(self.water_wind[1] - self.heading)

    @property
    def real_depth(self) -> float | None:
        """Return the depth of the chart with the tide, or None when it is unknown."""
        if self.sounding is None:
            return None
        # What even the highest tide does not reach is land.
        if self.sounding <= -(self.tides.range if self.tides else 0):
            return None
        return max(_MIN_DEPTH, self.sounding + (self.tide or 0))

    @property
    def waypoint(self) -> tuple[float, float]:
        """Return the destination; without a wish it is close to the start."""
        if self.destination is not None:
            return self.destination
        return self.start[0] + _LEG[0], self.start[1] + _LEG[1]

    @property
    def needed_depth(self) -> float:
        """Return how deep the chart must be for this yacht."""
        return self.yacht.design.draft + self.keel_clearance

    @property
    def cruising_speed(self) -> float:
        """Return the speed under engine."""
        return _MOTORING * self.yacht.design.hull_speed

    @property
    def waypoint_distance(self) -> float:
        """Return how far the destination is."""
        return distance(self.latitude, self.longitude, *self.waypoint)

    @property
    def waypoint_bearing(self) -> float:
        """Return the direction of the destination."""
        return bearing(self.latitude, self.longitude, *self.waypoint)

    @property
    def performance_now(self) -> float:
        """Return the part of the polar speed which the yacht reaches now."""
        return max(
            0.0, self.performance + self.performance_variation * self._form.value
        )

    @property
    def polar_speed(self) -> float:
        """Return the speed which the polar diagram promises in this wind."""
        hull_speed = self.yacht.design.hull_speed
        speed, angle = self.water_wind[0], self.true_wind_angle
        return promised_speed(self.polar, hull_speed, speed, angle)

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

    def place(self, latitude: float, longitude: float) -> None:
        """Start again somewhere else; the simulated vessels come along."""
        north, east = latitude - self.latitude, longitude - self.longitude
        for target in self.targets:
            target.latitude = clamp(target.latitude + north, -85, 85)
            target.longitude = (target.longitude + east + 180) % 360 - 180
        self.start = self.latitude, self.longitude = latitude, longitude
        self.traffic = None
        self.origin, self.destination = self.start, None
        self.pilot = Pilot()
        self.follow(None, None)
        self.forget_surroundings()

    def head_for(self, latitude: float, longitude: float) -> None:
        """Choose a waypoint; the leg begins where the boat is now."""
        self.origin = self.latitude, self.longitude
        self.destination = latitude, longitude
        self.pilot.side = 0
        self.follow(None, None)

    def follow(self, chart: Chart | None, way: Way | None) -> None:
        """Sail along this way; without one, straight to the waypoint."""
        self.chart, self.way, self.is_lost = chart, way, False

    def steer(self, steering: Steering) -> None:
        """Steer in another way; the leg to a waypoint begins where the boat is now."""
        if steering is Steering.WAYPOINT and self.steering is not steering:
            self.head_for(*self.waypoint)
        self.steering = steering

    def forget_surroundings(self) -> None:
        """Return to the wishes of the user."""
        self.conditions = Conditions()
        self.sounding = self.tides = None

    def step(self, seconds: float) -> None:
        """Move the boat forward in time."""
        self.time += seconds
        self._step_wind(seconds)
        self.pilot.feel(self.water_wind, seconds, self.speed_ground * seconds)
        self._step_steering(seconds)
        self._form.step(self.time, seconds, self._random)
        self._step_speed(seconds)
        self._step_motion(seconds)
        self._step_position(seconds)
        self._step_engine(seconds)
        self._step_supplies(seconds)
        self._step_surroundings(seconds)

    def noise(self, amplitude: float) -> float:
        """Return a random deviation, as every sensor has."""
        return self._random.uniform(-amplitude, amplitude)

    def chance(self, spread: float) -> float:
        """Return a random error of a sensor, with this standard deviation."""
        return self._sensor_random.gauss(0, spread)

    def _step_wind(self, seconds: float) -> None:
        self._gust += self.noise(0.6) * math.sqrt(seconds)
        self._gust *= math.exp(-seconds / 8)
        real = self.conditions
        speed = _known(real.wind_speed, self.true_wind_speed)
        gustiness = _GUSTINESS
        if real.wind_gust is not None and speed > 1:
            # The strongest gust is about twice the usual deviation.
            gustiness = clamp((real.wind_gust / speed - 1) / 2, 0, _MAX_GUSTINESS)
        self.wind_speed = max(0.0, speed * (1 + gustiness * self._gust))
        for part in (self._shift, self._flutter):
            part.step(seconds, self._random)
        turn = self._shift.value + self._flutter.value
        self.wind_direction = wrap(
            _known(real.wind_direction, self.true_wind_direction)
            + clamp(turn, -_MAX_WIND_TURN, _MAX_WIND_TURN)
        )

    def _step_steering(self, seconds: float) -> None:
        if self.scenario is Scenario.MOORED:
            self.rudder = self.rate_of_turn = 0
            return
        if self.scenario is Scenario.ANCHORED:
            # The wind and the current turn the boat, not the rudder.
            self.rudder = 0
            swing = math.radians(18) * math.sin(self.time / 40)
            error = angle_between(self.heading, self._anchored_direction() + swing)
            wanted_rate = clamp(0.25 * error, -math.radians(6), math.radians(6))
        else:
            self._yaw.step(self.time, seconds, self._random)
            self._check_arrival()
            if self.time >= self._next_look:
                self._next_look = self.time + _LOOK_SECONDS
                self._follow_way()
            self.ordered_heading = self._heading_to_steer()
            helm = _HELM_RATE * seconds
            self.rudder += clamp(self._helm() - self.rudder, -helm, helm)
            # A boat turns faster with more speed and more rudder.
            flow = max(self.speed_water, _MIN_FLOW)
            wanted_rate = flow / self.yacht.design.length * self.rudder
        blend = 1 - math.exp(-seconds / 1.5)
        self.rate_of_turn += (wanted_rate - self.rate_of_turn) * blend
        self.heading = wrap(self.heading + self.rate_of_turn * seconds)

    def _away(self, place: Place) -> float:
        return distance(self.latitude, self.longitude, *place)

    def _follow_way(self) -> None:
        """Leave out the places which the boat has passed, or does not need."""
        if self.way is None or self.chart is None:
            return
        here, chart = (self.latitude, self.longitude), self.chart
        places = self.way.places
        while len(places) > 1:
            one, other = places[:2]
            ahead, away = chart.safety(here, other), self._away(one)
            safest = min(chart.safety(here, one), chart.safety(one, other))
            sees = chart.area.holds(other) and ahead >= max(safest, EDGE)
            # Turning early at a corner of the land would cut it off.
            passes = away < ARRIVAL and (ahead != SHALLOW or away < _VERY_NEAR)
            if not (sees or passes):
                break
            places = places[1:]
        self.way = replace(self.way, places=places)
        self.is_lost = chart.safety(here, places[0]) == SHALLOW

    def _room(self, heading: float, side: int) -> float:
        """Return how far the boat can sail on this heading, up to some limit."""
        if self.chart is None:
            return LOOK_AHEAD
        # The boat slips away from the wind.
        course = heading - side * abs(self.leeway)
        speed = max(self.speed_water, _MIN_FLOW)
        north = speed * math.cos(course) + self.current[0]
        east = speed * math.sin(course) + self.current[1]
        here = self.latitude, self.longitude
        return self.chart.room(here, math.atan2(east, north), LOOK_AHEAD)

    def _check_arrival(self) -> None:
        """At the waypoint, sail on as an autopilot does, and leave it to the crew."""
        if self.steering is not Steering.WAYPOINT:
            return
        # The way can end before a waypoint on land.
        end = self.way.places[-1] if self.way else self.waypoint
        if self._away(end) < ARRIVAL:
            self.steering, self.target_heading = Steering.KEEP_HEADING, self.heading

    def _helm(self) -> float:
        """Return the rudder angle which the helmsman wants."""
        if self.steering is Steering.FIXED_RUDDER:
            return self.rudder_angle
        if self.steering is Steering.ZIGZAG:
            # The zigzag test of ship trials: the rudder goes to the other side as
            # soon as the heading is far enough from the base course.
            error = angle_between(self.heading, self.target_heading)
            if abs(error) >= self.heading_variation:
                self._zigzag_side = 1 if error > 0 else -1
            return self._zigzag_side * abs(self.rudder_angle)
        wanted = self.ordered_heading + self.heading_variation * self._yaw.value
        error = angle_between(self.heading, wanted)
        return clamp(
            1.2 * error - 2.5 * self.rate_of_turn,
            -_MAX_PILOT_RUDDER,
            _MAX_PILOT_RUDDER,
        )

    def _heading_to_steer(self) -> float:
        """Return the heading which leads to what the user wants."""
        if self.steering is Steering.WIND_ANGLE:
            return wrap(self.pilot.wind_direction - self.steer_wind_angle)
        if self.steering is not Steering.WAYPOINT:
            return self.target_heading
        goal = self.way.places[0] if self.way else self.waypoint
        direct = self.pilot.direct(
            bearing(self.latitude, self.longitude, *goal),
            self.speed_water,
            self.current,
            self.leeway,
        )
        if self.scenario is not Scenario.SAILING:
            return direct
        best = best_angles(
            self.polar,
            self.yacht.design.hull_speed,
            max(1, round(self.pilot.wind_speed / KNOT)),
        )
        return self.pilot.sailing(
            direct,
            math.radians(best["up"]["angle"]),
            math.radians(best["down"]["angle"]),
            self.leeway,
            self.tack_length if self.tacking is Tacking.FIXED else math.inf,
            self._room,
        )

    def _anchored_direction(self) -> float:
        """Return where a boat at anchor points: into the wind and the current."""
        north, east = self.current
        wind = (self.wind_speed / _WIND_TO_CURRENT) ** 2
        # The push grows with the square of the speed.
        north = wind * math.cos(self.wind_direction) - north * self.current_drift
        east = wind * math.sin(self.wind_direction) - east * self.current_drift
        return math.atan2(east, north)

    def _step_speed(self, seconds: float) -> None:
        wanted = 0.0
        if self.scenario is Scenario.MOTORING:
            wanted = self.cruising_speed * self.engine_rpm / _CRUISE_RPM
        elif self.scenario is Scenario.SAILING:
            wanted = self.polar_speed * self.performance_now
        elif self.scenario is Scenario.ANCHORED:
            # The boat lies still, and the log measures the water which flows past.
            wanted = max(
                0.0, -self.current_drift * math.cos(self.current_set - self.heading)
            )
        blend = 1 - math.exp(-seconds / self.yacht.design.response)
        self.speed_water += (wanted - self.speed_water) * blend

    def _step_motion(self, seconds: float) -> None:
        wanted = 0.0
        if self.scenario is Scenario.SAILING:
            wanted = self.yacht.design.heel(*self.apparent_wind)
        blend = 1 - math.exp(-seconds / _HEEL_SECONDS)
        self.heel += (wanted - self.heel) * blend
        # In a harbor there are hardly any waves; a sudden change would be a jolt.
        shelter = 0.2 if self.scenario is Scenario.MOORED else 1.0
        self._shelter += (shelter - self._shelter) * blend
        before = self.roll, self.pitch
        roll, self.pitch, self.heave = self._in_waves(seconds, self._shelter)
        self.roll = self.heel + roll
        if seconds > 0:
            self.roll_rate = (self.roll - before[0]) / seconds
            self.pitch_rate = (self.pitch - before[1]) / seconds

    def _in_waves(self, seconds: float, shelter: float) -> tuple[float, float, float]:
        """Return how the waves roll, pitch and lift the boat."""
        real = self.conditions
        if (
            real.wave_height is None
            or real.wave_direction is None
            or not real.wave_period
        ):
            return (
                shelter * math.radians(2.5) * math.sin(self.time * 1.3),
                shelter * math.radians(1.8) * math.sin(self.time * 1.7 + 0.4),
                shelter * 0.18 * math.sin(self.time * 1.1),
            )
        # Deep water: a longer wave is less steep, and head seas come in faster.
        frequency = FULL_CIRCLE / real.wave_period
        number = frequency**2 / _GRAVITY
        ahead = math.cos(real.wave_direction - self.heading)
        aside = math.sin(real.wave_direction - self.heading)
        meeting = abs(frequency + number * self.speed_water * ahead)
        self._wave_phase = wrap(self._wave_phase + max(meeting, 0.2) * seconds)
        # The height is that of the highest third; the usual wave is smaller.
        amplitude = shelter * 0.32 * real.wave_height
        response = min(1.0, FULL_CIRCLE / number / _LONG_WAVE)
        slope = number * amplitude * response
        return (
            clamp(1.5 * slope * aside, -0.35, 0.35) * math.sin(self._wave_phase),
            clamp(slope * ahead, -0.25, 0.25) * math.sin(self._wave_phase + 0.4),
            amplitude * response * math.cos(self._wave_phase),
        )

    def _step_position(self, seconds: float) -> None:
        north, east = self.ground_velocity
        self.latitude, self.longitude = move(
            self.latitude, self.longitude, north * seconds, east * seconds
        )
        distance = sensors.log_speed(self) * seconds
        self.trip_distance += distance
        self.total_distance += distance
        self._track += self.speed_ground * seconds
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

    def _step_surroundings(self, seconds: float) -> None:
        self._step_tide()
        small = 0.3 * math.sin(self._track / 95)
        real_depth = self.real_depth
        if real_depth is None:
            large = 0.8 * math.sin(self._track / 420)
            self.depth = max(1.0, self.base_depth + large + small)
        else:
            # The bottom slopes from one sounding to the next.
            goal = max(_MIN_DEPTH, real_depth + small)
            self.depth += (goal - self.depth) * (1 - math.exp(-seconds / 15))
        real = self.conditions
        self.pressure = _known(
            real.pressure, 101_700 + 350 * math.sin(self.time / 5400)
        )
        self.air_temperature = _known(
            real.air_temperature,
            ZERO_CELSIUS + 19 + 1.5 * math.sin(self.time / 3600),
        )
        self.water_temperature = _known(
            real.water_temperature,
            ZERO_CELSIUS + 16.5 + 0.3 * math.sin(self.time / 2700),
        )
        self.humidity = _known(real.humidity, 68 + 6 * math.sin(self.time / 4100))

    def _step_tide(self) -> None:
        now = self.clock()
        self.tide = None
        self.current_set, self.current_drift = _CURRENT
        if self.tides is not None and self.tides.covers(now):
            self.tide = self.tides.height(now)
            north, east = self.tides.current(now)
            self.current_set = wrap(math.atan2(east, north))
            self.current_drift = math.hypot(north, east)
        if self.scenario is Scenario.MOORED:
            # A harbor has the tide, and shelters from the current.
            self.current_drift = 0.0


def _known(real: float | None, simulated: float) -> float:
    return simulated if real is None else real


def promised_speed(
    polar: Polar | None, hull_speed: float, wind_speed: float, wind_angle: float
) -> float:
    """Return the speed of a yacht in a true wind, with or without a polar."""
    if polar is None:
        return sailing_speed(wind_speed, wind_angle, hull_speed)
    return polar.speed(wind_speed / KNOT, math.degrees(wind_angle)) * KNOT


# The search takes long enough to delay the bus; an error of a sensor changes nothing.
@lru_cache(maxsize=128)
def best_angles(
    polar: Polar | None, hull_speed: float, wind: float
) -> dict[str, dict[str, float]]:
    """Return the best angles to windward and to leeward, in degrees and knots."""
    return targets(
        lambda angle: (
            promised_speed(polar, hull_speed, wind * KNOT, math.radians(angle)) / KNOT
        )
    )


def sailing_speed(wind_speed: float, wind_angle: float, hull_speed: float) -> float:
    """Return the speed of a yacht without a polar diagram."""
    off_wind = abs(angle_between(0, wind_angle))
    sailed = clamp(off_wind, _CLOSEST, math.radians(150))
    efficiency = 0.55 + 0.45 * math.sin(sailed)
    speed = 0.98 * hull_speed * efficiency * math.tanh(wind_speed / 7)
    # Closer to the wind, the speed goes down little by little, as in a polar diagram.
    return max(0.4 * KNOT, speed * min(1.0, off_wind / _CLOSEST))
