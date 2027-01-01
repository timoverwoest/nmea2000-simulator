"""Sailing along the wind, and to a waypoint."""

from itertools import pairwise
import math

import pytest

from n2ksim.simulation.geometry import (
    KNOT,
    NAUTICAL_MILE,
    angle_between,
    bearing,
    distance,
    move,
)
from n2ksim.simulation.pilot import ARRIVAL, Pilot
from n2ksim.simulation.polar import Polar
from n2ksim.simulation.providers import PROVIDERS, cross_track_error
from n2ksim.simulation.world import Scenario, Steering, World, best_angles


def _start(steering, scenario=Scenario.SAILING, **changes):
    world = World(steering=steering, scenario=scenario, heading_variation=0, **changes)
    world.true_wind_direction = world.wind_direction = 0
    return world


def _head(world, miles, degrees):
    """Choose a waypoint at this distance and in this direction."""
    north, east = (
        miles * NAUTICAL_MILE * part(math.radians(degrees))
        for part in (math.cos, math.sin)
    )
    world.head_for(*move(world.latitude, world.longitude, north, east))


def _sail_to_waypoint(world, hours):
    """Return the wind angles on the way, one for every second."""
    angles = []
    for step in range(round(hours * 36_000)):
        world.step(0.1)
        if step % 10 == 0:
            angles.append(math.degrees(angle_between(0, world.true_wind_angle)))
        if world.steering is not Steering.WAYPOINT:
            return angles
    pytest.fail("the boat does not arrive")


def _tacks(angles):
    """Return how often the wind comes from the other side, once the boat sails."""
    sides = [angle > 0 for angle in angles[60:] if 15 < abs(angle) < 165]
    return sum(one is not other for one, other in pairwise(sides))


@pytest.mark.parametrize("angle", [-150, -50, 50, 110])
def test_boat_follows_the_wind(angle):
    world = _start(Steering.WIND_ANGLE, steer_wind_angle=math.radians(angle))
    for turn in (0, 60):
        world.true_wind_direction = math.radians(turn)
        seen = []
        for step in range(6000):
            world.step(0.1)
            if step > 3000:
                seen.append(math.degrees(angle_between(0, world.true_wind_angle)))
        assert sum(seen) / len(seen) == pytest.approx(angle, abs=3)


def test_helmsman_does_not_follow_every_gust():
    pilot = Pilot()
    pilot.feel((10, 0), 0.1)
    for step in range(600):
        pilot.feel((10, math.radians(10 if step // 10 % 2 else -10)), 0.1)
    assert abs(math.degrees(angle_between(0, pilot.wind_direction))) < 1


@pytest.mark.parametrize("direction", [90, 130, 250])
@pytest.mark.parametrize("scenario", [Scenario.SAILING, Scenario.MOTORING])
def test_boat_sails_straight_to_a_waypoint(scenario, direction):
    world = _start(Steering.WAYPOINT, scenario)
    _head(world, 2, direction)
    origin, waypoint = world.origin, world.waypoint
    angles = _sail_to_waypoint(world, 1)
    assert _tacks(angles) == 0
    assert world.waypoint_distance < ARRIVAL
    assert world.trip_distance < 2.15 * NAUTICAL_MILE
    assert distance(*origin, *waypoint) == pytest.approx(2 * NAUTICAL_MILE, rel=0.01)


def test_engine_goes_straight_into_the_wind():
    world = _start(Steering.WAYPOINT, Scenario.MOTORING)
    _head(world, 1, 0)
    assert _tacks(_sail_to_waypoint(world, 0.5)) == 0


@pytest.mark.parametrize("direction", [-20, 0, 15])
def test_boat_tacks_to_a_waypoint_to_windward(direction):
    world = _start(Steering.WAYPOINT)
    _head(world, 2, direction)
    angles = _sail_to_waypoint(world, 2)
    best = best_angles(None, world.yacht.design.hull_speed, 14)["up"]["angle"]
    # Both tacks, but not again and again.
    assert 1 <= _tacks(angles) <= 6
    steady = sorted(abs(angle) for angle in angles)[len(angles) // 2]
    assert steady == pytest.approx(best, abs=5)
    # Two long legs: the way is longer, but no more than the angle asks for.
    assert world.trip_distance < 2 * NAUTICAL_MILE / math.cos(math.radians(best)) * 1.25


def test_boat_gybes_to_a_waypoint_straight_to_leeward():
    world = _start(Steering.WAYPOINT)
    # A polar diagram of a boat which is slow with the wind from behind.
    world.polar = Polar("slow", "twa;10;20\n40;5;6\n90;7;8\n140;7;8\n160;5;6\n180;3;4")
    _head(world, 2, 180)
    angles = _sail_to_waypoint(world, 1)
    assert 1 <= _tacks(angles) <= 6
    steady = sorted(abs(angle) for angle in angles)[len(angles) // 2]
    assert steady == pytest.approx(140, abs=5)


@pytest.mark.parametrize("direction", [0, 30, 90, 180])
@pytest.mark.parametrize("towards", [0, 90, 180])
def test_boat_arrives_in_a_strong_current(monkeypatch, direction, towards):
    monkeypatch.setattr(
        "n2ksim.simulation.world._CURRENT", (math.radians(towards), 1.5 * KNOT)
    )
    world = _start(Steering.WAYPOINT)
    _head(world, 2, direction)
    _sail_to_waypoint(world, 3)


def test_boat_sails_on_after_arrival():
    world = _start(Steering.WAYPOINT)
    _head(world, 0.5, 90)
    _sail_to_waypoint(world, 0.5)
    assert world.steering is Steering.KEEP_HEADING
    assert world.target_heading == pytest.approx(world.ordered_heading)
    for _ in range(1200):
        world.step(0.1)
    assert world.waypoint_distance > ARRIVAL


def test_another_position_forgets_the_waypoint():
    world = World()
    default = world.waypoint
    world.head_for(54.5, 7.5)
    assert world.waypoint == (54.5, 7.5)
    world.place(54, 8)
    assert world.waypoint == pytest.approx(default)
    assert world.origin == (54, 8)


def test_network_tells_about_the_waypoint():
    world = _start(Steering.WAYPOINT)
    for _ in range(600):
        world.step(0.1)
    _head(world, 3, 90)
    world.step(0.1)
    (navigation,) = PROVIDERS["navigationData"](world)
    assert navigation["distanceToWaypoint"] == pytest.approx(3 * 1852, rel=0.01)
    assert navigation["destinationLatitude"] == world.waypoint[0]
    assert math.degrees(
        navigation["bearingOriginToDestinationWaypoint"]
    ) == pytest.approx(90, abs=1)
    (steering,) = PROVIDERS["headingTrackControl"](world)
    assert steering["steeringMode"] == 5
    assert steering["headingToSteerCourse"] == pytest.approx(
        world.ordered_heading - world.variation
    )
    world.steering = Steering.WIND_ANGLE
    (steering,) = PROVIDERS["headingTrackControl"](world)
    assert steering["steeringMode"] == 4


def test_short_way_around_the_world():
    assert distance(10, 179.9, 10, -179.9) == pytest.approx(21_900, rel=0.01)
    assert math.degrees(bearing(10, 179.9, 10, -179.9)) == pytest.approx(90)


async def test_leg_begins_where_the_boat_is(application):
    simulator = application.simulator
    world = simulator.world
    world.heading_variation = 0
    world.latitude, world.longitude = move(*world.start, -5000, 0)
    simulator.control({"steering": "waypoint"})
    assert abs(cross_track_error(world)) < 1
    world.step(0.1)
    began = world.origin
    world.latitude, world.longitude = move(*began, 500, 0)
    simulator.control({"steering": "waypoint"})
    assert world.origin == began
