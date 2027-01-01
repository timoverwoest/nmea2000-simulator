"""The way to a waypoint around land and shallows, on charts which the test draws."""

from array import array
import asyncio
import contextlib
from itertools import pairwise
import math
import re
import struct
import sys

import aiohttp
from aiohttp import web
import pytest

from n2ksim.online.depths import MAX_CELLS, area_around, area_near, read_tiff
from n2ksim.online.routes import RoutePlanner
from n2ksim.online.source import Addresses
from n2ksim.simulation.chart import EDGE, OPEN, SHALLOW, Area, Chart
from n2ksim.simulation.geometry import KNOT, NAUTICAL_MILE, distance, move
from n2ksim.simulation.router import Speeds, find_way
from n2ksim.simulation.world import Steering, Tacking, World

START = (54.0, 8.0)


@pytest.fixture(autouse=True)
def _no_rest(monkeypatch):
    monkeypatch.setattr("n2ksim.simulation.router._REST", 0)


def circle(speed):
    return [
        (speed * math.cos(math.radians(angle)), speed * math.sin(math.radians(angle)))
        for angle in range(0, 360, 5)
    ]


def draw(rows):
    """Return a chart of ten minutes square; # is land."""
    heights = array("f", [5 if cell == "#" else -20 for row in rows for cell in row])
    area = Area(54.0, 8.0, 54.1, 8.1, len(rows), len(rows[0]))
    return Chart.draw(area, heights, 3)


def tiff(rows, columns, values, *, order="<", tile=None):
    """Return an image as the service sends it, in one strip or in square tiles."""
    size = tile or max(rows, columns)
    if tile:
        parts = [
            [
                values[row * columns + column] if row < rows and column < columns else 0
                for row in range(top, top + size)
                for column in range(left, left + size)
            ]
            for top in range(0, rows, size)
            for left in range(0, columns, size)
        ]
        tags = {322: size, 323: size, 324: None}
    else:
        parts = [list(values)]
        tags = {273: None, 278: rows}
    tags |= {256: columns, 257: rows, 258: 32, 259: 1, 277: 1, 339: 3}
    data = [struct.pack(f"{order}{len(part)}f", *part) for part in parts]
    table = 8 + 2 + 12 * len(tags) + 4
    first = table + 4 * len(data)
    offsets = [first + sum(map(len, data[:index])) for index in range(len(data))]
    result = (b"II*\0" if order == "<" else b"MM\0*") + struct.pack(f"{order}I", 8)
    result += struct.pack(f"{order}H", len(tags))
    for tag, value in sorted(tags.items()):
        if value is None:
            where = table if len(offsets) > 1 else offsets[0]
            result += struct.pack(f"{order}HHII", tag, 4, len(offsets), where)
        else:
            result += struct.pack(f"{order}HHII", tag, 4, 1, value)
    result += bytes(4) + struct.pack(f"{order}{len(offsets)}I", *offsets)
    return result + b"".join(data)


class Depths:
    """Imitates the service: a flat sea with an island."""

    def __init__(self):
        self.requests = 0
        self.broken = False
        # South, west, north and east of the land.
        self.land = (53.95, 8.05, 54.05, 8.1)

    async def serve(self, request):
        self.requests += 1
        if self.broken:
            return web.Response(body=b"II*\0")
        edges = [
            [float(number) for number in re.findall(r"[\d.]+", text)]
            for text in request.query.getall("subset")
        ]
        columns, rows = map(int, re.findall(r"\d+", request.query["scaleSize"]))
        (south, north), (west, east) = edges
        area = Area(south, west, north, east, rows, columns)
        low, left, high, right = self.land
        values = [
            5 if low < place[0] < high and left < place[1] < right else -20
            for row in range(rows)
            for column in range(columns)
            for place in [area.place((row, column))]
        ]
        return web.Response(body=tiff(rows, columns, values, order=">"))


@pytest.fixture
async def depths(aiohttp_server):
    service = Depths()
    app = web.Application()
    app.router.add_get("/chart", service.serve)
    server = await aiohttp_server(app)
    service.address = str(server.make_url("/chart"))
    return service


def sailing(goal, wind=270, **changes):
    world = World(
        heading_variation=0,
        true_wind_speed=15 * KNOT,
        true_wind_direction=math.radians(wind),
        wind_direction=math.radians(wind),
        steering=Steering.WAYPOINT,
        **changes,
    )
    world.head_for(*goal)
    world.step(0.1)
    return world


async def sail(world, planner, hours):
    """Sail with new plans; return the positions, one for every ten seconds."""
    places = []
    async with aiohttp.ClientSession() as session:
        while world.time < hours * 3600 and world.steering is Steering.WAYPOINT:
            await planner.update(session)
            for _ in range(50):
                world.step(0.2)
            places.append((world.latitude, world.longitude))
    return places


def plan(world, depths):
    return RoutePlanner(
        world, lambda: True, Addresses(chart=depths.address), lambda: world.time
    )


# -- The chart -----------------------------------------------------------------


def test_chart_knows_land_its_edge_and_open_water():
    chart = draw([".......", ".......", "...#...", ".......", "......."])
    marks = [[chart.mark((row, column)) for column in range(7)] for row in range(5)]
    for row in range(5):
        for column in range(7):
            away = max(abs(row - 2), abs(column - 3))
            assert marks[row][column] == (SHALLOW, EDGE, OPEN)[min(away, 2)]
    assert chart.mark((-1, 0)) == OPEN


def test_hole_in_the_data_is_land():
    area = Area(54.0, 8.0, 54.1, 8.1, 1, 3)
    chart = Chart.draw(area, array("f", [-20, math.nan, -2.9]), 3)
    assert [chart.mark((0, column)) for column in range(3)] == [EDGE, SHALLOW, SHALLOW]


def test_room_ends_at_the_shore():
    chart = draw(["." * 50 + "#" * 50] * 100)
    place = chart.area.place((50, 30))
    width = chart.area.cell_width
    assert chart.room(place, math.radians(90), 5000) == pytest.approx(
        20 * width, abs=2 * width
    )
    assert chart.room(place, math.radians(270), 1000) == 1000


# -- The router ----------------------------------------------------------------


def test_speed_to_windward_is_what_the_boat_makes_good():
    # Two tacks of 45 degrees, and nothing better.
    speeds = Speeds([(1, 1), (1, -1), (-1, 1), (-1, -1)], (0, 0))
    assert speeds.towards(0) == pytest.approx(1)
    assert speeds.towards(math.radians(45)) == pytest.approx(math.sqrt(2))
    drifting = Speeds(circle(3), (1, 0))
    assert drifting.towards(0) == pytest.approx(4, rel=0.01)
    assert drifting.towards(math.pi) == pytest.approx(2, rel=0.01)
    assert Speeds(circle(1), (2, 0)).towards(math.pi) == 0


def test_open_water_needs_no_detour():
    chart = draw(["." * 40] * 40)
    start, goal = chart.area.place((35, 3)), chart.area.place((4, 30))
    way = find_way(chart, start, goal, Speeds(circle(3), (0, 0)))
    assert (way.places, way.complete) == ((goal,), True)


def test_way_goes_around_land_and_not_through_a_corner():
    rows = ["." * 40] * 10 + ["." * 10 + "#" * 30] * 3 + ["." * 40] * 20
    chart = draw(rows)
    start, goal = chart.area.place((25, 35)), chart.area.place((3, 35))
    way = find_way(chart, start, goal, Speeds(circle(3), (0, 0)))
    assert way.complete
    assert len(way.places) > 1
    places = [start, *way.places]
    assert all(chart.safety(*pair) != SHALLOW for pair in pairwise(places))
    diagonal = draw(["....", "..#.", ".#..", "#..."])
    there = find_way(
        diagonal,
        diagonal.area.place((0, 0)),
        diagonal.area.place((3, 3)),
        Speeds(circle(3), (0, 0)),
    )
    corner = diagonal.area.place((0, 0))
    assert all(
        diagonal.safety(*pair) != SHALLOW for pair in pairwise([corner, *there.places])
    )


def test_waypoint_on_land_ends_at_the_shore():
    chart = draw(["." * 20 + "#" * 20] * 30)
    start, goal = chart.area.place((15, 3)), chart.area.place((15, 35))
    way = find_way(chart, start, goal, Speeds(circle(3), (0, 0)))
    assert not way.complete
    assert chart.area.cell(way.places[-1]) == (15, 19)
    nowhere = draw(["#" * 40] * 40)
    assert find_way(nowhere, start, goal, Speeds(circle(3), (0, 0))) is None


# -- The image -----------------------------------------------------------------


@pytest.mark.parametrize("order", ["<", ">"])
@pytest.mark.parametrize("tile", [None, 4])
def test_image_gives_every_height(order, tile):
    values = [float(number) for number in range(6 * 10)]
    image = tiff(6, 10, values, order=order, tile=tile)
    assert list(read_tiff(image, 6, 10)) == values


def test_harmful_images_are_refused():
    image = tiff(6, 10, [1.0] * 60)
    for data in (b"", b"<xml/>", b"II*\0", image[:-5], image[:60]):
        with pytest.raises(ValueError, match="chart"):
            read_tiff(data, 6, 10)
    with pytest.raises(ValueError, match="size"):
        read_tiff(image, 10, 6)
    for at in range(len(image) - 240):
        for byte in (0, 255):
            with contextlib.suppress(ValueError):
                read_tiff(image[:at] + bytes([byte]) + image[at + 1 :], 6, 10)


def test_area_has_whole_cells_and_a_limit():
    near = area_near(START, 5 * NAUTICAL_MILE)
    assert near.cell_height == pytest.approx(115.75, rel=0.01)
    assert near.holds(START)
    wide = area_around(50, 0, 56, 8)
    assert wide.rows * wide.columns <= MAX_CELLS
    assert area_around(54, 42, 55, 44) is None
    assert sys.getsizeof(wide) < 200


# -- The boat ------------------------------------------------------------------


@pytest.mark.parametrize("wind", [0, 90, 250])
@pytest.mark.parametrize("tacking", list(Tacking))
async def test_boat_sails_around_the_island(depths, wind, tacking):
    goal = (54.0, 8.17)
    world = sailing(goal, wind, tacking=tacking)
    places = await sail(world, plan(world, depths), 8)
    assert world.steering is Steering.KEEP_HEADING
    assert distance(world.latitude, world.longitude, *goal) < 150
    south, west, north, east = depths.land
    assert not any(south < lat < north and west < lon < east for lat, lon in places)


async def test_boat_stops_before_land_when_the_waypoint_is_there(depths):
    world = sailing((54.0, 8.06), 0)
    planner = plan(world, depths)
    places = await sail(world, planner, 3)
    assert world.steering is Steering.KEEP_HEADING
    assert max(longitude for _, longitude in places) < 8.05


async def test_summary_and_errors(depths):
    world = sailing((54.0, 8.17), 0)
    planner = plan(world, depths)
    assert planner.summary()["state"] == "off"
    async with aiohttp.ClientSession() as session:
        depths.broken = True
        await planner.update(session)
        assert planner.summary()["state"] == "error"
        assert world.way is None
        before = depths.requests
        await planner.update(session)
        assert depths.requests == before
        depths.broken = False
        world.time += 100
        await planner.update(session)
        summary = planner.summary()
        assert (summary["state"], summary["complete"]) == ("live", True)
        assert summary["distance"] > distance(*START, 54.0, 8.17) / NAUTICAL_MILE
        # Another waypoint needs another way, and another steering none.
        world.head_for(54.0, 7.95)
        assert world.way is None
        await planner.update(session)
        assert planner.summary()["places"] == [[54.0, 7.95]]
        world.steer(Steering.KEEP_HEADING)
        await planner.update(session)
        assert planner.summary()["state"] == "off"
        assert world.chart is None
        world.place(-30.0, 20.0)
        world.steer(Steering.WAYPOINT)
        await planner.update(session)
        assert planner.summary()["state"] == "nothing"


async def test_answer_for_an_old_waypoint_is_not_used(depths):
    world = sailing((54.0, 8.17), 0)
    planner = plan(world, depths)
    async with aiohttp.ClientSession() as session:
        task = asyncio.create_task(planner.update(session))
        await asyncio.sleep(0)
        world.head_for(54.0, 7.9)
        await task
        assert world.way is None


def test_boat_tacks_after_the_maximum_length():
    def tacks(**changes):
        goal = move(*START, 0, -6 * NAUTICAL_MILE)
        world = sailing(goal, 270, **changes)
        count, side = 0, 0
        while world.steering is Steering.WAYPOINT and world.time < 6 * 3600:
            world.step(0.2)
            if world.pilot.side and world.pilot.side != side:
                count, side = count + 1, world.pilot.side
        assert world.steering is Steering.KEEP_HEADING
        return count

    few = tacks()
    many = tacks(tacking=Tacking.FIXED, tack_length=NAUTICAL_MILE)
    assert few <= 4
    assert 7 <= many <= 14
