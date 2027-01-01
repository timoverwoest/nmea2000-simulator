"""The tide, the current, and what they do to the boat."""

import math

import pytest

from n2ksim.simulation.geometry import KNOT
from n2ksim.simulation.providers import PROVIDERS
from n2ksim.simulation.tides import Tides, tidal_limits
from n2ksim.simulation.world import Scenario, World

STEP = 900
KNOTS_EAST = (0.0, 2 * KNOT)


def steady(world, *, level=0.0, current=(0.0, 0.0), limits=(-2.0, 2.0)):
    """Give a boat a tide which does not change."""
    world.clock = lambda: 1000.0
    world.tides = Tides(0, STEP, [level] * 4, [current] * 4, limits)
    return world


def sail(world, seconds=300):
    for _ in range(seconds * 10):
        world.step(0.1)
    return world


def year(amplitude, *, weather=lambda _hour: 0.0, mean=0.0):
    """Return hourly levels with spring and neap tides."""
    return [
        mean
        + amplitude * math.cos(2 * math.pi * hour / 12.4206)
        + 0.3 * amplitude * math.cos(2 * math.pi * hour / 12)
        + weather(hour)
        for hour in range(8760)
    ]


# -- Predictions ----------------------------------------------------------


def test_height_counts_from_the_lowest_tide():
    tides = Tides(0, STEP, [1.0, 2.0, None], [None] * 3, (-2.5, 3.0))
    assert tides.height(0) == 3.5
    assert tides.height(STEP / 2) == 4.0
    assert tides.height(STEP) is None
    assert tides.range == 5.5


def test_current_turns_the_short_way():
    def flow(degrees):
        return math.cos(math.radians(degrees)), math.sin(math.radians(degrees))

    tides = Tides(0, STEP, [0.0] * 2, [flow(350), flow(10)], None)
    north, east = tides.current(STEP / 2)
    assert north == pytest.approx(0.985, abs=0.001)
    assert east == pytest.approx(0)


def test_predictions_have_an_end():
    tides = Tides(1000, STEP, [0.0] * 3, [None] * 3, None)
    assert [tides.covers(at) for at in (999, 1000, 2799, 2800)] == [
        False,
        True,
        True,
        False,
    ]
    assert tides.height(1000) is None
    assert tides.current(1000) == (0, 0)


def test_lowest_tide_leaves_out_the_weather():
    def storm(hour):
        return -1.5 * math.exp(-(((hour - 4000) / 48) ** 2))

    lowest, highest = tidal_limits(year(2, mean=-0.3))
    assert lowest == pytest.approx(-0.3 - 2.6, abs=0.1)
    assert highest == pytest.approx(-0.3 + 2.6, abs=0.1)
    levels = year(2, mean=-0.3, weather=storm)
    assert min(levels) < lowest - 0.7
    assert tidal_limits(levels)[0] == pytest.approx(lowest, abs=0.1)


def test_too_few_levels_give_no_lowest_tide():
    assert tidal_limits([]) is None
    assert tidal_limits([None] * 8760) is None
    assert tidal_limits(year(2)[:200]) is None


# -- Depth ----------------------------------------------------------------


@pytest.mark.parametrize(
    ("sounding", "level", "expected"),
    [
        (10, -2, 10),
        (10, 1.5, 13.5),
        # A storm can push the water below the lowest tide.
        (10, -3, 9),
        # A flat which falls dry has water when the tide is high.
        (-1, 1.5, 2.5),
        (-1, -1.5, 0.5),
        # Land, also at the highest tide.
        (-4, 1.5, None),
        (None, 1.5, None),
    ],
)
def test_tide_adds_to_the_depth_of_the_chart(sounding, level, expected):
    world = steady(World(scenario=Scenario.MOORED), level=level)
    world.sounding = sounding
    sail(world)
    assert world.real_depth == expected
    if expected is None:
        assert world.depth == pytest.approx(world.base_depth, abs=0.1)
    else:
        assert world.depth == pytest.approx(expected, abs=0.1)


def test_chart_depth_counts_without_a_known_tide():
    world = World(scenario=Scenario.MOORED, sounding=3.0)
    sail(world)
    assert (world.tide, world.real_depth) == (None, 3)


def test_depth_message_adds_up_to_the_depth_from_the_surface():
    world = steady(World(scenario=Scenario.MOORED), level=1)
    world.sounding = 10
    sail(world)
    values = PROVIDERS["waterDepth"](world)[0]
    assert values["depth"] + values["offset"] == pytest.approx(world.depth, abs=0.04)


# -- Current --------------------------------------------------------------


def test_current_takes_the_boat_along():
    # Six knots to the north, and two knots of current to the east.
    world = steady(World(scenario=Scenario.MOTORING), current=KNOTS_EAST)
    world.heading, world.speed_water = 0, 6 * KNOT
    world.step(0)
    assert world.speed_ground / KNOT == pytest.approx(math.sqrt(40))
    assert math.degrees(world.course) == pytest.approx(18.43, abs=0.01)
    assert world.speed_water == 6 * KNOT


def test_log_and_position_differ_by_the_current():
    world = steady(World(scenario=Scenario.MOTORING), current=(-2 * KNOT, 0.0))
    world.heading = world.target_heading = 0
    world.true_wind_speed = 0
    sail(world, 600)
    start, logged = world.latitude, world.trip_distance
    sail(world, 360)
    over_ground = (world.latitude - start) * 60
    through_water = (world.trip_distance - logged) / 1852
    assert through_water - over_ground == pytest.approx(0.2, abs=0.01)


def test_instruments_can_find_the_current_back():
    world = steady(World(scenario=Scenario.SAILING), current=KNOTS_EAST)
    sail(world)
    values = PROVIDERS["vesselSpeedComponents"](world)[0]
    ahead = (
        values["longitudinalSpeedGroundReferenced"]
        - values["longitudinalSpeedWaterReferenced"]
    )
    aside = (
        values["transverseSpeedGroundReferenced"]
        - values["transverseSpeedWaterReferenced"]
    )
    assert math.hypot(ahead, aside) / KNOT == pytest.approx(2)
    direction = world.heading + math.atan2(aside, ahead)
    assert math.degrees(direction) % 360 == pytest.approx(90)


def test_boat_slips_away_from_the_wind():
    world = World(scenario=Scenario.SAILING, true_wind_direction=math.radians(150))
    sail(world)
    # The wind comes from starboard, so the boat heels and slips to port.
    assert world.heel < 0
    assert -math.radians(6) < world.leeway < 0


def test_boat_feels_the_wind_over_the_water():
    # The current runs with the wind: there is less wind to sail in.
    world = steady(World(true_wind_speed=10 * KNOT), current=KNOTS_EAST)
    world.wind_speed, world.wind_direction = 10 * KNOT, math.radians(270)
    world.step(0)
    world.wind_speed, world.wind_direction = 10 * KNOT, math.radians(270)
    speed, direction = world.water_wind
    assert speed / KNOT == pytest.approx(8)
    assert math.degrees(direction) == pytest.approx(270)


def test_a_drifting_boat_feels_the_wind_over_the_water():
    world = steady(World(scenario=Scenario.MOTORING), current=KNOTS_EAST)
    world.step(0)
    world.speed_water = 0
    assert world.apparent_wind[0] == pytest.approx(world.water_wind[0])


def test_boat_at_anchor_lies_in_the_current_and_logs_it():
    world = steady(World(scenario=Scenario.ANCHORED), current=KNOTS_EAST)
    world.true_wind_speed = 2 * KNOT
    place = world.latitude, world.longitude
    sail(world, 600)
    assert (world.latitude, world.longitude) == place
    assert world.speed_ground == 0
    # The bow points into the current, to the west, with a swing of 18 degrees.
    assert math.degrees(world.heading) == pytest.approx(270, abs=25)
    assert world.speed_water / KNOT == pytest.approx(2, abs=0.2)


def test_wind_decides_at_anchor_without_current():
    world = steady(World(scenario=Scenario.ANCHORED))
    sail(world, 600)
    assert math.degrees(world.heading) == pytest.approx(330, abs=30)
    assert world.speed_water == pytest.approx(0, abs=0.01)


def test_harbor_shelters_from_the_current():
    world = steady(World(scenario=Scenario.MOORED), level=1, current=KNOTS_EAST)
    sail(world)
    assert (world.current_drift, world.tide) == (0, 3)
    assert world.speed_water == pytest.approx(0, abs=0.01)
