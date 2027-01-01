"""The dimensions of the yacht, and the errors of its sensors."""

import math

import pytest

from n2ksim.bus import Bus
from n2ksim.protocol.transport import Fragmenter
from n2ksim.simulation import sensors
from n2ksim.simulation.geometry import KNOT, angle_between
from n2ksim.simulation.performance import polar_table, upwind
from n2ksim.simulation.polar import Polar, targets
from n2ksim.simulation.providers import PROVIDERS
from n2ksim.simulation.simulator import Simulator
from n2ksim.simulation.world import Scenario, World
from n2ksim.simulation.yacht import FORMAT, Design, Yacht, YachtError, limits

EMPTY = {"format": FORMAT, "version": 1}
WINDS = {"port": math.radians(330), "starboard": math.radians(105)}


def yacht(design=None, **errors):
    """Return a yacht on which only these errors are switched on."""
    switched = {name: {"enabled": True, **item} for name, item in errors.items()}
    return Yacht({**EMPTY, "design": design or {}, "errors": switched})


def sail(world, seconds=120):
    """Return the world after every step, once the yacht is up to speed."""
    for _ in range(600):
        world.step(0.1)
    for _ in range(seconds * 10):
        world.step(0.1)
        yield world


# -- The file --------------------------------------------------------------


def test_description_survives_a_round_trip():
    first = yacht({"displacement": 6500}, log={"percent": 7})
    again = Yacht(first.data)
    assert again.data == first.data
    assert again.design.displacement == 6500
    assert again.errors.log.enabled
    assert not again.errors.compass.enabled


@pytest.mark.parametrize(
    ("data", "message"),
    [
        ([], "object"),
        ({}, "not a file"),
        ({**EMPTY, "version": 2}, "not a file"),
        ({**EMPTY, "boat": 1}, "unknown: boat"),
        ({**EMPTY, "name": " "}, "name"),
        ({**EMPTY, "design": {"beam": 0}}, "beam must be between"),
        ({**EMPTY, "design": {"beam": True}}, "beam must be a number"),
        ({**EMPTY, "design": {"helm": "oar"}}, "helm must be one of tiller, wheel"),
        ({**EMPTY, "design": {"helm": ["tiller"]}}, "helm must be one of"),
        ({**EMPTY, "design": {"beam": math.nan}}, "beam must be between"),
        ({**EMPTY, "shape": {"keel": 1}}, "keel must have 2 to 30 rows"),
        ({**EMPTY, "shape": {"deck": [[0, 0]] * 31}}, "deck must have 2 to 30 rows"),
        ({**EMPTY, "shape": {"deck": [[0, 0], [1]]}}, "row 2 must have 2 numbers"),
        ({**EMPTY, "shape": {"deck": [[0, 0], [1, "2"]]}}, "row 2 must be a number"),
        ({**EMPTY, "shape": {"deck": [[0, 0], [1, 101]]}}, "row 2 must be between"),
        ({**EMPTY, "shape": {"deck": [[5, 0], [5, 9]]}}, "must rise"),
        ({**EMPTY, "shape": {"windows": [[50, 40]]}}, "windows, row 1 ends before"),
        ({**EMPTY, "shape": {"cockpit_end": 60}}, "the cockpit ends before"),
        ({**EMPTY, "errors": {"log": {"enabled": 1}}}, "enabled must be true"),
        ({**EMPTY, "errors": {"log": {"heel": "2"}}}, "heel must be a number"),
        ({**EMPTY, "errors": {"sonar": {}}}, "unknown: sonar"),
    ],
)
def test_other_files_are_refused(data, message):
    with pytest.raises(YachtError, match=message):
        Yacht(data)


def test_defaults_are_within_their_own_limits():
    assert Yacht(Yacht().data).data == Yacht().data
    assert limits()["design"]["displacement"]["unit"] == "kg"
    assert limits()["errors"]["mast_heel"] == {}


def test_yacht_is_saved_and_a_wrong_one_is_skipped(database, codec):
    def simulator():
        return Simulator(
            database, codec, Bus(Fragmenter(database.packet_type)), lambda: 0.0
        )

    first = simulator()
    first.set_yacht(yacht({"sail_area": 60}, upwash={}))
    state = first.export_state()
    second = simulator()
    second.import_state(state)
    assert second.world.yacht.data == first.world.yacht.data
    third = simulator()
    third.import_state({**state, "yacht": {"format": "other"}})
    assert third.world.yacht.data == Yacht().data


def test_transponder_tells_the_dimensions(database, codec):
    simulator = Simulator(
        database, codec, Bus(Fragmenter(database.packet_type)), lambda: 0.0
    )
    boat = simulator.boat.data | {
        "vessel": {"name": "SIM YACHT", "callsign": "", "mmsi": 244000999}
    }
    simulator.set_yacht(yacht({"length": 14}))
    simulator.set_boat(boat)
    assert simulator.world.own_ship.length == 14
    simulator.set_yacht(yacht({"length": 9}))
    assert simulator.world.own_ship.length == 9


# -- The dimensions --------------------------------------------------------


def test_heel_follows_from_weight_sails_and_wind():
    design = Design()
    angle = math.radians(28)

    def heel(yacht_design, knots, wind_angle=angle):
        return math.degrees(yacht_design.heel(knots * KNOT, wind_angle))

    assert heel(design, 20) < 0 < heel(design, 20, -angle)
    assert 10 < abs(heel(design, 12)) < 20
    assert abs(heel(design, 12)) < abs(heel(design, 18)) < 25
    assert abs(heel(design, 60)) <= 25
    assert abs(heel(design, 18, math.radians(170))) < 2
    heavy = Design(displacement=9000)
    small = Design(sail_area=40)
    assert abs(heel(heavy, 12)) < abs(heel(design, 12))
    assert abs(heel(small, 12)) < abs(heel(design, 12))


@pytest.mark.parametrize(
    ("wind", "angle", "speed", "heel", "leeway"),
    [
        (12.61, 25.3, 5.57, 9.9, 3.31),
        (17.06, 25.9, 6.27, 18.4, 4.08),
        (21.0, 26.8, 6.42, 21.8, 4.44),
        (29.41, 31.9, 6.53, 23.0, 5.44),
    ],
)
def test_default_yacht_sails_as_its_designer_predicts(wind, angle, speed, heel, leeway):
    design = Design()
    found = design.heel(wind * KNOT, -math.radians(angle))
    assert math.degrees(found) == pytest.approx(heel, abs=1.6)
    slip = math.degrees(design.leeway(math.radians(heel), speed * KNOT))
    assert slip == pytest.approx(leeway, abs=0.7)


def test_leeway_grows_with_heel_and_shrinks_with_speed():
    design = Design()
    heel = math.radians(-20)
    assert math.degrees(design.leeway(heel, 6 * KNOT)) == pytest.approx(-5)
    assert design.leeway(heel, 7 * KNOT) > design.leeway(heel, 6 * KNOT)
    # At a standstill the rule has no meaning, and may not run away.
    assert abs(design.leeway(heel, 0)) <= math.radians(10)


def test_longer_yacht_is_faster_under_engine():
    speeds = []
    for waterline in (7, 9.23, 12):
        world = World(scenario=Scenario.MOTORING, yacht=yacht({"waterline": waterline}))
        *_, last = sail(world)
        speeds.append(last.speed_water / KNOT)
    assert speeds == sorted(speeds)
    assert speeds[1] == pytest.approx(6.2, abs=0.1)


def test_best_angles_give_the_highest_progress():
    table = "twa/tws;6;10\n0;0;0\n30;3;4\n45;5;6\n90;6;7\n150;5;6.5\n180;4;5\n"
    polar = Polar("yacht", table)
    best = targets(lambda angle: polar.speed(10, angle))
    for name, sign in (("up", 1), ("down", -1)):
        progress = [
            sign * polar.speed(10, angle) * math.cos(math.radians(angle))
            for angle in range(181)
        ]
        assert best[name]["vmg"] == pytest.approx(max(progress), abs=0.02)
    assert best["up"]["angle"] < 90 < best["down"]["angle"]


@pytest.mark.parametrize("polar", [None, "a;5;10\n0;0;0\n90;5;7\n180;3;4\n"])
def test_diagrams_have_values_with_and_without_a_polar(polar):
    world = World(polar=polar and Polar("mine", polar))
    table = polar_table(world)
    assert len(table["speeds"][0]) == len(table["winds"]) == len(table["targets"])
    points = upwind(world)
    assert all(0 <= point["heel"] <= 25 for point in points)
    assert points[0]["heel"] < points[-1]["heel"]


# -- The errors ------------------------------------------------------------


def corrected(world, names):
    """Return the apparent wind after the corrections which a server can make.

    This is how a sensor on a moving mast has to be corrected: the errors backwards,
    with the attitude of that moment and the same settings.
    """
    errors, height = world.yacht.errors, world.yacht.design.sensor_height
    speed, angle = sensors.wind(world)
    if "wind_angle" in names:
        angle -= math.radians(errors.wind_angle.offset)
    ahead, aside = speed * math.cos(angle), speed * math.sin(angle)
    if "mast_heel" in names:
        ahead, aside = ahead / math.cos(world.pitch), aside / math.cos(world.roll)
    if "mast_movement" in names:
        ahead += world.pitch_rate * height
        aside -= world.roll_rate * height
    speed, angle = math.hypot(ahead, aside), math.atan2(aside, ahead)
    if "upwash" in names:
        bend = errors.upwash.slope * abs(angle) + math.radians(errors.upwash.offset)
        angle -= math.copysign(bend * max(0, math.cos(angle)), angle)
    return speed, angle


@pytest.mark.parametrize("tack", WINDS)
@pytest.mark.parametrize(
    "names",
    [
        ("wind_angle",),
        ("mast_heel",),
        ("mast_movement",),
        ("upwash",),
        ("wind_angle", "mast_heel", "mast_movement", "upwash"),
    ],
    ids="+".join,
)
def test_server_with_the_same_settings_finds_the_real_wind(names, tack):
    world = World(
        true_wind_direction=WINDS[tack], yacht=yacht(**{name: {} for name in names})
    )
    wrong = 0.0
    for moment in sail(world):
        speed, angle = moment.apparent_wind
        measured = sensors.wind(moment)
        wrong = max(
            wrong,
            abs(measured[0] - speed) / KNOT,
            abs(math.degrees(angle_between(measured[1], angle))),
        )
        found = corrected(moment, names)
        assert found[0] == pytest.approx(speed, abs=0.01)
        assert math.degrees(angle_between(found[1], angle)) == pytest.approx(
            0, abs=0.05
        )
    assert wrong > 0.5


def test_mast_top_moves_against_the_bow():
    world = World(yacht=yacht(mast_movement={}))
    *_, _ = sail(world, 1)
    speed, angle = world.apparent_wind
    # The bow comes up: the mast top goes aft, and feels less wind from ahead.
    world.roll_rate, world.pitch_rate = 0, 0.05
    measured = sensors.wind(world)
    ahead = speed * math.cos(angle) - measured[0] * math.cos(measured[1])
    assert ahead == pytest.approx(0.05 * Design().sensor_height)
    # It rolls to starboard: the mast top meets the wind from there.
    world.roll_rate, world.pitch_rate = 0.05, 0
    measured = sensors.wind(world)
    aside = measured[0] * math.sin(measured[1]) - speed * math.sin(angle)
    assert aside == pytest.approx(0.05 * Design().sensor_height)


def test_another_scenario_gives_no_jolt():
    world = World()
    *_, _ = sail(world)
    for scenario in (Scenario.MOORED, Scenario.SAILING) * 10:
        world.scenario = scenario
        for _ in range(37):
            world.step(0.1)
            # The boat may come upright in seconds, but not within one step.
            assert abs(world.roll_rate) < 0.2


def test_upwash_is_the_same_on_both_tacks():
    turns = []
    for sign in (1, -1):
        world = World(yacht=yacht(upwash={}), scenario=Scenario.MOORED)
        world.true_wind_direction = world.heading + sign * math.radians(30)
        world.wind_direction = world.true_wind_direction
        world.current_drift = 0
        measured = sensors.wind(world)[1]
        real = angle_between(0, world.apparent_wind[1])
        turns.append(math.degrees(angle_between(0, measured) - real))
    assert turns[0] == pytest.approx(-turns[1])
    assert 2 < turns[0] < 3


def test_wind_gradient_adds_wind_at_the_masthead():
    world = World(yacht=yacht(wind_gradient={}), scenario=Scenario.MOORED)
    world.current_drift = 0
    more = sensors.wind(world)[0] / world.apparent_wind[0]
    assert more == pytest.approx((Design().sensor_height / 10) ** 0.14)


def test_log_error_depends_on_heel_and_tack():
    log = {"percent": -5, "heel": -2, "side": 3}
    world = World(yacht=yacht(log=log), speed_water=3)
    for roll, percent in ((0, -5), (-20, -5 - 4 - 3), (20, -5 - 4 + 3)):
        world.roll = math.radians(roll)
        assert sensors.log_speed(world) == pytest.approx(3 * (1 + percent / 100))


def test_stuck_log_is_exactly_zero_while_the_boat_sails():
    world = World(yacht=yacht(log_stuck={}))
    before = world.total_distance
    *_, _ = sail(world)
    assert world.speed_water > 2
    assert PROVIDERS["speed"](world)[0]["speedWaterReferenced"] == 0
    assert world.total_distance == before


def test_errors_change_the_messages_and_not_the_voyage():
    def voyage(errors):
        world = World(yacht=yacht(**errors))
        *_, _ = sail(world)
        return world

    right = voyage({})
    wrong = voyage(
        {
            "wind_angle": {"offset": 10},
            "log": {"percent": 20},
            "compass": {"offset": 5, "deviation": 0},
            "attitude": {"roll": 4, "pitch": 3},
        }
    )
    assert (wrong.latitude, wrong.longitude) == (right.latitude, right.longitude)
    assert wrong.speed_water == right.speed_water
    apparent = [PROVIDERS["windData"](w)[0]["windAngle"] for w in (right, wrong)]
    assert math.degrees(angle_between(*apparent)) == pytest.approx(10)
    attitude = [PROVIDERS["attitude"](w)[0] for w in (right, wrong)]
    for name, degrees in (("roll", 4), ("pitch", 3)):
        gap = attitude[1][name] - attitude[0][name]
        assert math.degrees(gap) == pytest.approx(degrees)
    headings = [PROVIDERS["vesselHeading"](w)[0]["heading"] for w in (right, wrong)]
    assert math.degrees(angle_between(*headings)) == pytest.approx(5, abs=0.4)
    assert sorted(sensors.readings(wrong)) == [
        "heading",
        "roll",
        "speed_water",
        "wind_apparent",
    ]
    assert sensors.readings(right) == {}


def test_looking_at_a_restless_sensor_does_not_change_the_voyage():
    places = []
    for looks in (0, 3):
        world = World(yacht=yacht(wind_noise={}))
        for _ in range(300):
            world.step(0.1)
            for _ in range(looks):
                sensors.readings(world)
        places.append((world.latitude, world.longitude, world.wind_speed))
    assert places[0] == places[1]


@pytest.mark.parametrize("slope", [0.05, 0.3])
def test_upwash_agrees_with_its_rule_at_every_angle(slope):
    for degrees in range(1, 180):
        real = math.radians(degrees)
        found = real + sensors._upwash(real, slope, 4)
        bend = (slope * found + math.radians(4)) * max(0, math.cos(found))
        assert math.degrees(found - bend) == pytest.approx(degrees, abs=0.001)


def test_noise_of_the_wind_sensor_is_random_around_the_real_wind():
    world = World(yacht=yacht(wind_noise={}))
    *_, _ = sail(world, 1)
    speed, angle = world.apparent_wind
    found = [sensors.wind(world) for _ in range(4000)]
    mean = sum(item[0] for item in found) / len(found)
    assert mean == pytest.approx(speed, rel=0.01)
    turns = [math.degrees(angle_between(angle, item[1])) for item in found]
    assert sum(turns) / len(turns) == pytest.approx(0, abs=0.2)
    assert math.sqrt(sum(turn**2 for turn in turns) / len(turns)) == pytest.approx(
        2, rel=0.1
    )


def test_yacht_from_an_older_version_gets_the_new_defaults_unless_changed():
    design = {"length": 10.68, "waterline": 9.23, "beam": 3.45, "draft": 2.2}
    design |= {"displacement": 5870, "sail_area": 77.4, "metacentric_height": 1.07}
    design |= {"max_heel": 25, "leeway_factor": 9, "sensor_height": 16.5}
    errors = {"log": {"enabled": True}}
    untouched = Yacht.restore({**EMPTY, "design": design, "errors": errors})
    assert untouched.design == Design()
    assert untouched.errors.log.enabled
    changed = Yacht.restore({**EMPTY, "design": {**design, "draft": 1.8}})
    assert changed.design.sail_area == 77.4
    assert changed.design.helm == "tiller"


def test_only_another_yacht_borrows_the_shape():
    assert not Yacht().has_borrowed_shape
    assert not yacht({"sail_area": 70}).has_borrowed_shape
    assert yacht({"length": 14}).has_borrowed_shape
    own = {**EMPTY, "design": {"length": 14}, "shape": {"mast": 40}}
    assert not Yacht(own).has_borrowed_shape
