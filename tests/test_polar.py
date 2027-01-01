"""The polar diagram, and sailing with it."""

from itertools import pairwise
import math

import pytest

from n2ksim.simulation.geometry import KNOT
from n2ksim.simulation.polar import Polar, PolarError
from n2ksim.simulation.world import Scenario, World

TABLE = "twa/tws;6;10;20\n0;0;0;0\n40;3;5;6\n90;5;7;9\n180;3;5;8\n"


@pytest.mark.parametrize(
    ("wind", "angle", "speed"),
    [
        (10, 90, 7),
        (10, -90, 7),
        (10, 270, 7),
        (8, 90, 6),
        (10, 65, 6),
        (10, 20, 2.5),
        (3, 90, 2.5),
        (0, 90, 0),
        (45, 180, 8),
        (10, 0, 0),
    ],
)
def test_speed_lies_on_a_straight_line_between_the_points(wind, angle, speed):
    assert Polar("yacht", TABLE).speed(wind, angle) == pytest.approx(speed)


@pytest.mark.parametrize(
    "text",
    [
        TABLE.replace(";", ","),
        TABLE.replace(";", "\t"),
        TABLE.replace("5;", "5,0;"),
        "\ufeff" + TABLE.replace("\n", "\r\n"),
        TABLE.replace("\n", ";\n"),
        TABLE.replace("0;0;0;0\n", ""),
    ],
    ids=["comma", "tab", "decimal comma", "windows", "empty column", "no zero row"],
)
def test_usual_variants_of_the_file_are_read(text):
    assert Polar("yacht", text).speed(10, 90) == pytest.approx(7)


@pytest.mark.parametrize(
    ("text", "message"),
    [
        ("", "heading"),
        ("hello\nworld\nagain\n", "wind speeds"),
        (TABLE.replace("40;3", "40;x"), "Line 3"),
        (TABLE.replace("40;3", "40;nan"), "Line 3"),
        (TABLE.replace("40;3;", "40;"), "Line 3 needs"),
        (TABLE.replace("40;", "95;"), "wind angles must go up"),
        (TABLE.replace(";10;", ";30;"), "wind speeds must go up"),
        (TABLE.replace("180;", "190;"), "between"),
        (TABLE + "x" * 60_000, "too large"),
    ],
)
def test_other_files_are_refused(text, message):
    with pytest.raises(PolarError, match=message):
        Polar("yacht", text)


def test_yacht_sails_as_fast_as_its_polar_and_performance_say():
    world = World(polar=Polar("yacht", TABLE), performance=0.8)
    for _ in range(3000):
        world.step(0.1)
    assert world.scenario is Scenario.SAILING
    expected = world.polar.speed(
        world.wind_speed / KNOT, math.degrees(world.true_wind_angle)
    )
    assert world.speed_water / KNOT == pytest.approx(0.8 * expected, rel=0.05)


def test_performance_wanders_within_its_limits():
    world = World(performance=0.9, performance_variation=0.05)
    seen = []
    for _ in range(20_000):
        world.step(0.1)
        seen.append(world.performance_now)
    assert 0.85 <= min(seen) < 0.87
    assert 0.93 < max(seen) <= 0.95
    steps = [abs(after - before) for before, after in pairwise(seen)]
    assert max(steps) < 0.002


def test_name_and_text_can_always_be_saved():
    table = "a;5;10\n0;0;0\n90;5;7\n"
    assert Polar("my\ud800 \npolar", table).name == "my polar"
    with pytest.raises(PolarError, match="valid text"):
        Polar("mine", "\ud800" + table)
