"""The way to a waypoint around land and shallows, on charts which the test draws."""

from array import array
import asyncio
import contextlib
from dataclasses import replace
from itertools import pairwise
import math
import re
import struct
import sys

import aiohttp
from aiohttp import web
import pytest

from n2ksim.online import routes
from n2ksim.online.depths import (
    CELLS_PER_DEGREE,
    MAX_CELLS,
    MAX_SOURCE_CELLS,
    area_around,
    area_near,
    fetch,
    parts,
    read_tiff,
)
from n2ksim.online.routes import RoutePlanner
from n2ksim.online.source import Addresses, State
from n2ksim.simulation.chart import EDGE, NEVER, OPEN, SHALLOW, Area, Chart
from n2ksim.simulation.geometry import KNOT, NAUTICAL_MILE, distance, move
from n2ksim.simulation.lookout import Halt
from n2ksim.simulation.router import Speeds, Tidetable, find_barrier, find_way
from n2ksim.simulation.tides import Tides
from n2ksim.simulation.world import Scenario, Steering, Tacking, TideUse, World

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
        # The real service refuses an area with more cells of the source.
        self.limit = MAX_SOURCE_CELLS * 1.001
        self.on_refusal = lambda: None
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
        if (north - south) * (east - west) * CELLS_PER_DEGREE**2 > self.limit:
            self.on_refusal()
            return web.Response(status=500)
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


def test_small_area_stays_whole_and_parts_of_a_large_one_fit_together():
    near = area_near(START, 5 * NAUTICAL_MILE)
    (only,) = parts(near)
    assert (only.rows, only.columns) == (near.rows, near.columns)
    assert only.south == pytest.approx(near.south)
    wide = area_around(50, -10, 60, 16)
    bands = parts(wide)
    assert len(bands) > 10
    assert sum(band.rows for band in bands) == wide.rows
    assert (bands[0].north, bands[-1].south) == pytest.approx((60, 50))
    for upper, lower in pairwise(bands):
        assert upper.south == lower.north
    for band in [*bands, *parts(area_around(60, -60, 89, 40))]:
        size = (band.north - band.south) * (band.east - band.west)
        assert size * CELLS_PER_DEGREE**2 < MAX_SOURCE_CELLS * 1.001
    for band in bands:
        assert band.cell_height == pytest.approx(wide.cell_height)


async def test_large_area_comes_in_parts_in_the_right_order(depths):
    area = area_around(51, 1, 55, 11)
    depths.land = (53.5, 2, 54.5, 4)
    async with aiohttp.ClientSession() as session:
        heights = await fetch(session, depths.address, area)
    assert depths.requests == len(parts(area)) > 1
    assert len(heights) == area.rows * area.columns
    for place, height in {(54, 3): 5, (52, 3): -20, (54, 5): -20}.items():
        row, column = area.cell(place)
        assert heights[row * area.columns + column] == height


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
    # It stays there, and the page still tells why.
    assert world.steering is Steering.WAYPOINT
    assert world.lookout.halt is Halt.END
    assert planner.summary()["barrier"] is not None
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
        before = depths.requests
        await planner.update(session)
        assert planner.summary()["state"] == "live"
        assert planner.summary()["places"] == []
        # The chart is still useful: the boat must stop before the land.
        assert world.chart is not None
        assert depths.requests == before
        world.place(-30.0, 20.0)
        world.steer(Steering.WAYPOINT)
        await planner.update(session)
        assert planner.summary()["state"] == "nothing"


async def test_boat_finds_a_way_to_a_far_waypoint(depths):
    world = sailing((56.5, 1.5), 0)
    planner = plan(world, depths)
    async with aiohttp.ClientSession() as session:
        await planner.update(session)
    summary = planner.summary()
    assert (summary["state"], summary["complete"]) == ("live", True)
    assert summary["distance"] > 200


async def test_boat_avoids_what_is_near_when_the_whole_way_fails(depths):
    world = sailing((54.0, 8.5), 0)
    planner = plan(world, depths)
    # Enough for the surroundings, not for the whole way.
    depths.limit = 200_000
    async with aiohttp.ClientSession() as session:
        await planner.update(session)
        summary = planner.summary()
        assert (summary["state"], summary["has_chart"]) == ("error", True)
        assert world.way is None
        assert world.chart.area.holds(START)
        depths.limit = MAX_SOURCE_CELLS
        world.time += 100
        await planner.update(session)
        assert planner.summary()["state"] == "live"
        assert world.way is not None
        # Outside the chart, it is of no use.
        world.latitude += 5
        assert not planner.summary()["has_chart"]


async def test_change_after_an_error_does_not_wait(depths):
    world = sailing((54.0, 8.5), 0)
    planner = plan(world, depths)
    depths.limit = 200_000
    async with aiohttp.ClientSession() as session:
        await planner.update(session)
        assert planner.summary()["state"] == "error"
        world.head_for(54.0, 7.95)
        await planner.update(session)
        assert planner.summary()["state"] == "live"
        assert world.way is not None


async def test_boat_has_the_near_chart_while_the_rest_comes(depths, monkeypatch):
    world = sailing((54.0, 8.5), 0)
    planner = plan(world, depths)
    fetch_all, seen = routes.fetch, []

    async def watch(*arguments):
        seen.append(world.chart is not None)
        return await fetch_all(*arguments)

    monkeypatch.setattr("n2ksim.online.routes.fetch", watch)
    async with aiohttp.ClientSession() as session:
        await planner.update(session)
        assert seen == [False, True]
        # The depths stay the same when the yacht needs more water.
        world.keel_clearance += 1
        await planner.update(session)
        assert planner.summary()["state"] == "live"
        assert len(seen) == 2


@pytest.mark.parametrize("fails", [True, False])
async def test_switching_off_and_on_during_a_plan_starts_again(
    depths, monkeypatch, fails
):
    world = sailing((54.0, 8.5), 0)
    planner = plan(world, depths)
    fetch_all = routes.fetch

    async def switch_off(*arguments):
        world.avoid_shallows = False
        if fails:
            raise TimeoutError
        return await fetch_all(*arguments)

    async with aiohttp.ClientSession() as session:
        with monkeypatch.context() as patch:
            patch.setattr("n2ksim.online.routes.fetch", switch_off)
            await planner.update(session)
        # On again, before the planner has seen that it was off.
        world.avoid_shallows = True
        world.time += 100
        await planner.update(session)
    assert planner.summary()["state"] == "live"
    assert world.way is not None


async def test_failure_for_an_old_place_does_not_delay_the_new_one(depths):
    world = sailing((54.0, 8.5), 0)
    planner = plan(world, depths)
    depths.limit = 200_000
    depths.on_refusal = lambda: world.place(54.3, 8.0)
    async with aiohttp.ClientSession() as session:
        await planner.update(session)
        assert world.chart is None
        depths.limit = MAX_SOURCE_CELLS
        await planner.update(session)
    assert world.chart.area.holds((54.3, 8.0))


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


# -- The tide ------------------------------------------------------------------


def tide_of(*levels, step=3600):
    """Return tides from moment zero on, with the lowest tide at zero."""
    return Tides(0, step, levels, [(0, 0)] * len(levels), (0, 4))


def sill(depth=2, *, rows=30, columns=60):
    """Return a sea with a shallow sill from north to south, across the whole chart."""
    area = Area(54.0, 8.0, 54.05, 8.15, rows, columns)
    middle = columns // 2
    heights = array(
        "f",
        [
            -depth if column in (middle, middle + 1) else -20
            for _ in range(rows)
            for column in range(columns)
        ],
    )
    return Chart.draw(area, heights, 3.2)


def on(chart, *, heading=90, **changes):
    """Return a boat under engine on the chart, west of the middle."""
    start = chart.area.place((15, 10))
    options = {"scenario": Scenario.MOTORING, "heading_variation": 0} | changes
    world = World(**options)
    world.place(*start)
    world.clock = lambda: world.time
    world.heading = world.target_heading = math.radians(heading)
    world.follow(chart, None)
    return world


def run(world, seconds):
    for _ in range(round(seconds * 5)):
        world.step(0.2)


def test_chart_tells_how_much_tide_is_needed():
    chart = sill(2)
    assert chart.rise((15, 30)) == 12
    assert [chart.mark((15, 30), level) for level in (0, 11)] == [SHALLOW, SHALLOW]
    assert chart.mark((15, 30), 12) == OPEN
    assert [chart.mark((15, 29), level) for level in (11, 12)] == [EDGE, OPEN]
    assert draw(["#"]).rise((0, 0)) == 80
    nothing = Chart.draw(Area(54, 8, 55, 9, 1, 1), array("f", [math.nan]), 3)
    assert nothing.rise((0, 0)) == NEVER


def test_plan_waits_for_the_water_and_not_longer():
    chart = sill(2)
    start, goal = chart.area.place((15, 10)), chart.area.place((15, 50))
    speeds = Speeds(circle(3), (0, 0))
    assert not find_way(chart, start, goal, speeds).complete
    # Low for three hours, then high for three hours.
    tides = Tidetable([0] * 18 + [20] * 18)
    way = find_way(chart, start, goal, speeds, tides)
    assert way.complete
    assert len(way.places) == 2
    assert way.pauses[0] == 0
    assert way.pauses[1] == pytest.approx(20 * 600, abs=200)
    there = distance(*start, *way.places[0]) / 3
    assert there + way.waiting == pytest.approx(way.pauses[1], abs=60)
    # The water rises slowly: the boat waits once, until it can cross at a stretch.
    slowly = find_way(chart, start, goal, speeds, Tidetable(range(60)))
    assert sum(pause > 0 for pause in slowly.pauses) == 1
    # High now, but not for long enough to get there.
    assert not find_way(chart, start, goal, speeds, Tidetable([20])).complete
    assert find_way(chart, start, goal, speeds, Tidetable([20] * 30)).waiting == 0


def test_tidetable_ends_with_the_lowest_tide():
    tides = Tidetable([5, 9, 9, 9, 9, 9, 7])
    assert tides.levels == [5, 5, 5, 9, 7, 7, 7, 0]
    assert tides.level(1e9) == 0
    assert tides.opening(0, 9) == 1800
    assert tides.opening(1900, 9) == 1900
    assert tides.opening(2400, 9) == math.inf


def test_barrier_is_the_worst_place_of_the_best_way():
    chart = sill(2)
    start, goal = chart.area.place((15, 10)), chart.area.place((15, 50))
    place, rise = find_barrier(chart, start, goal)
    assert rise == 12
    assert chart.area.cell(place)[1] in (30, 31)
    assert find_barrier(chart, start, (50, 8)) is None


def test_boat_waits_before_the_sill_and_sails_on():
    chart = sill(2)
    world = on(chart, steering=Steering.WAYPOINT, tide_use=TideUse.EXPECTED)
    world.tides = tide_of(0, 0, 2, 4, 4, 4)
    goal = chart.area.place((15, 50))
    world.head_for(*goal)
    start = world.latitude, world.longitude
    speeds = Speeds(circle(3), (0, 0))
    world.follow(chart, find_way(chart, start, goal, speeds, world.tidetable()))
    run(world, 3000)
    assert world.lookout.halt is Halt.TIDE
    # It needs 1.2 meters, with twenty minutes as margin.
    assert world.lookout.until == pytest.approx(3600 + 2160 + 1200, abs=601)
    assert world.activity is Scenario.ANCHORED
    assert world.scenario is Scenario.MOTORING
    assert world.speed_ground == 0
    sill_west = 8.0 + 30 / 60 * 0.15
    assert world.longitude < sill_west
    until = world.lookout.until
    run(world, until + 600 - world.time)
    assert world.lookout.halt is None
    assert world.longitude > sill_west


def test_boat_does_not_wait_when_it_counts_on_the_lowest_tide():
    chart = sill(2)
    world = on(chart, steering=Steering.WAYPOINT)
    world.tides = tide_of(4, 4, 4, 4)
    start, goal = (world.latitude, world.longitude), chart.area.place((15, 50))
    world.head_for(*goal)
    speeds = Speeds(circle(3), (0, 0))
    world.follow(chart, find_way(chart, start, goal, speeds, world.tidetable()))
    assert not world.way.complete
    run(world, 1800)
    assert world.lookout.halt is Halt.END
    assert world.longitude < 8.075


# -- Shallow water without a route ---------------------------------------------


@pytest.mark.parametrize(
    "steering",
    [Steering.KEEP_HEADING, Steering.WIND_ANGLE, Steering.ZIGZAG],
)
@pytest.mark.parametrize("scenario", [Scenario.SAILING, Scenario.MOTORING])
def test_boat_stops_before_shallow_water(steering, scenario):
    chart = sill(2)
    world = on(
        chart,
        scenario=scenario,
        steering=steering,
        heading_variation=math.radians(5),
        true_wind_direction=math.radians(0),
        wind_direction=math.radians(0),
        steer_wind_angle=math.radians(-90),
    )
    run(world, 3600)
    assert world.lookout.halt is Halt.SHALLOW
    assert world.speed_ground == 0
    assert chart.mark(chart.area.cell((world.latitude, world.longitude))) != SHALLOW
    place = world.longitude
    run(world, 600)
    assert world.longitude == place
    # Another course into the shallow water changes nothing, and one away does.
    world.target_heading = math.radians(80)
    world.steer_wind_angle = math.radians(-80)
    run(world, 30)
    assert world.lookout.halt is Halt.SHALLOW
    world.target_heading = math.radians(270)
    world.steer_wind_angle = math.radians(90)
    run(world, 300)
    assert world.lookout.halt is None
    assert world.longitude < place


def test_circles_near_the_shore_are_fine_until_the_current_brings_the_boat_there():
    chart = sill(2)
    world = on(chart, steering=Steering.FIXED_RUDDER)
    run(world, 900)
    assert world.lookout.halt is None
    # A current of a knot to the east.
    world.tides = Tides(0, 1e6, (0, 0), [(0, 0.5)] * 2, (0, 4))
    run(world, 3 * 3600)
    assert world.lookout.halt is Halt.SHALLOW
    assert chart.mark(chart.area.cell((world.latitude, world.longitude))) != SHALLOW


def test_tide_opens_the_sill_for_a_fixed_heading():
    world = on(sill(2), tide_use=TideUse.EXPECTED)
    world.tides = tide_of(4, 4, 4, 4)
    run(world, 2400)
    assert world.lookout.halt is None
    assert world.longitude > 8.085


def test_boat_may_leave_a_place_which_the_chart_does_not_know():
    area = Area(54.0, 8.0, 54.05, 8.15, 30, 60)
    chart = Chart.draw(area, array("f", [math.nan] * 1800), 3)
    world = on(chart)
    run(world, 300)
    assert world.lookout.halt is None
    assert world.speed_ground > 1


def test_boat_at_anchor_is_not_watched():
    world = on(sill(2))
    run(world, 3600)
    assert world.lookout.halt is Halt.SHALLOW
    world.scenario = Scenario.MOORED
    run(world, 1)
    assert world.lookout.halt is None
    assert world.activity is Scenario.MOORED


def test_boat_evades_on_its_way_without_a_route():
    # A small island right before the waypoint, and no plan which avoids it.
    rows = ["." * 60] * 12 + ["." * 30 + "##" + "." * 28] * 6 + ["." * 60] * 12
    area = Area(54.0, 8.0, 54.05, 8.15, 30, 60)
    heights = array("f", [5 if cell == "#" else -20 for row in rows for cell in row])
    chart = Chart.draw(area, heights, 3)
    world = on(chart, steering=Steering.WAYPOINT)
    world.head_for(*area.place((15, 50)))
    for _ in range(3600):
        run(world, 1)
        here = chart.area.cell((world.latitude, world.longitude))
        assert chart.mark(here) != SHALLOW
        if world.longitude > 8.09:
            break
    assert world.longitude > 8.09


async def test_page_tells_what_the_boat_lacks(depths):
    # Only a sill leads to the waypoint behind the island.
    world = sailing((54.0, 8.075), 0)
    planner = plan(world, depths)
    async with aiohttp.ClientSession() as session:
        await planner.update(session)
    barrier = planner.summary()["barrier"]
    assert barrier["depth"] == pytest.approx(-5, abs=0.1)
    assert barrier["needed"] == world.needed_depth
    assert barrier["tide_helps"] is False


@pytest.mark.parametrize("after", [0, 3, 6, 9, 11])
def test_boat_never_waits_where_it_falls_dry(after):
    # A plateau which needs one meter of tide, and behind it a ridge which needs two.
    area = Area(54.0, 8.0, 54.05, 8.15, 30, 60)
    depths = [20] * 20 + [2.2] * 20 + [1.2] * 2 + [20] * 18
    chart = Chart.draw(area, array("f", [-depth for depth in depths] * 30), 3.2)
    levels = [
        round(15 - 14 * math.cos(2 * math.pi * (index / 75 + 0.5 - after / 12.5)))
        for index in range(200)
    ]
    tides = Tidetable(levels)
    start, goal = area.place((15, 10)), area.place((15, 50))
    way = find_way(chart, start, goal, Speeds(circle(3), (0, 0)), tides)
    assert way.complete
    moment, place = 0.0, start
    for following, pause in zip(way.places, way.pauses, strict=True):
        if pause:
            assert chart.rise(area.cell(place)) <= tides.lowest(moment, pause)
        moment = max(moment, pause) + distance(*place, *following) / 3
        place = following


@pytest.mark.parametrize("scenario", [Scenario.SAILING, Scenario.MOTORING])
@pytest.mark.parametrize("wind", [0, 90])
def test_boat_gets_through_a_narrow_channel(scenario, wind):
    rows = ["." * 60] * 30
    for row in range(30):
        if row != 15:
            rows[row] = "." * 25 + "#" * 10 + "." * 25
    area = Area(54.0, 8.0, 54.05, 8.15, 30, 60)
    heights = array("f", [5 if cell == "#" else -20 for row in rows for cell in row])
    chart = Chart.draw(area, heights, 3)
    world = on(
        chart,
        scenario=scenario,
        steering=Steering.WAYPOINT,
        true_wind_direction=math.radians(wind),
        wind_direction=math.radians(wind),
    )
    start, goal = area.place((10, 10)), area.place((15, 50))
    world.latitude, world.longitude = start
    world.head_for(*goal)
    world.follow(chart, find_way(chart, start, goal, Speeds(circle(3), (0, 0))))
    run(world, 2 * 3600)
    assert world.steering is Steering.KEEP_HEADING


def test_less_water_below_the_keel_frees_the_boat():
    world = on(sill(2))
    run(world, 3600)
    assert world.lookout.halt is Halt.SHALLOW
    world.keel_clearance = 0
    # The lookout sees the order before the new chart is there.
    run(world, 10)
    assert world.lookout.halt is Halt.SHALLOW
    world.follow(sill(20), None)
    run(world, 60)
    assert world.lookout.halt is None


def test_first_prediction_of_the_tide_frees_the_boat():
    world = on(sill(2), tide_use=TideUse.EXPECTED)
    run(world, 3600)
    assert world.lookout.halt is Halt.SHALLOW
    world.tides = tide_of(*[4] * 9)
    run(world, 60)
    assert world.lookout.halt is None


async def test_late_tide_and_a_stop_lead_to_another_plan(depths):
    world = sailing((54.0, 8.17), 0, tide_use=TideUse.EXPECTED)
    world.clock = lambda: world.time
    planner = plan(world, depths)
    async with aiohttp.ClientSession() as session:
        await planner.update(session)
        first, before = world.way, depths.requests
        world.tides = tide_of(*[1] * 9)
        await planner.update(session)
        assert world.way is not first
        assert all(pause == 0 for pause in world.way.pauses)
        second = world.way
        world.lookout.halt = Halt.SHALLOW
        world.time += 50
        await planner.update(session)
        assert world.way is second
        world.time += 50
        await planner.update(session)
        assert world.way is not second
        # The boat is still on the same charts.
        assert depths.requests <= before + 1


async def test_new_tide_after_a_long_pause_leads_to_another_plan(depths):
    world = sailing((54.0, 8.17), 0, tide_use=TideUse.EXPECTED)
    world.clock = lambda: 1e6
    world.tides = tide_of(*[1] * 9)
    planner = plan(world, depths)
    async with aiohttp.ClientSession() as session:
        await planner.update(session)
        first = world.way
        await planner.update(session)
        assert world.way is first
        world.tides = Tides(1e6, 3600, [1] * 9, [(0, 0)] * 9, (0, 4))
        await planner.update(session)
        assert world.way is not None
        assert world.way is not first


async def test_error_is_no_news_during_a_pause(depths):
    world, sending = sailing((54.0, 8.17), 0), True
    planner = RoutePlanner(
        world,
        lambda: sending,
        Addresses(chart=depths.address),
        lambda: world.time,
    )
    depths.broken = True
    async with aiohttp.ClientSession() as session:
        await planner.update(session)
        summary = planner.summary()
        assert (summary["state"], summary["paused"]) == ("error", False)
        sending = False
        await planner.update(session)
        assert planner.summary()["paused"]


async def test_user_who_ignores_the_depth_saves_the_work(depths):
    world = sailing((54.0, 8.17), 0)
    world.avoid_shallows = False
    planner = plan(world, depths)
    async with aiohttp.ClientSession() as session:
        await planner.update(session)
        assert depths.requests == 0
        assert world.chart is None
        world.avoid_shallows = True
        await planner.update(session)
        assert world.way is not None
        world.avoid_shallows = False
        await planner.update(session)
    assert world.chart is None
    assert world.way is None
    assert planner.summary()["state"] == "off"


async def test_stopped_boat_sails_on_when_the_depth_is_ignored():
    world = on(sill(2))
    run(world, 3600)
    assert world.lookout.halt is Halt.SHALLOW
    place = world.latitude, world.longitude
    world.avoid_shallows = False
    async with aiohttp.ClientSession() as session:
        planner = RoutePlanner(world, lambda: True, Addresses(), lambda: world.time)
        planner.status.succeed(State.LIVE)
        await planner.update(session)
    run(world, 60)
    assert world.lookout.halt is None
    assert distance(*place, world.latitude, world.longitude) > 50


async def test_switching_off_during_a_plan_stops_the_work(depths, monkeypatch):
    world = sailing((54.0, 8.17), 0)
    world.lookout.halt = Halt.SHALLOW
    searches = []
    monkeypatch.setattr("n2ksim.online.routes.find_way", searches.append)
    fetch = routes.fetch

    async def slow(*args):
        heights = await fetch(*args)
        # The user does this during the first download.
        world.avoid_shallows = False
        return heights

    monkeypatch.setattr(routes, "fetch", slow)
    world.follow(sill(2), None)
    run(world, 4)
    async with aiohttp.ClientSession() as session:
        await plan(world, depths).update(session)
    assert depths.requests == 1
    assert not searches
    run(world, 4)
    assert world.lookout.halt is None


async def test_way_survives_a_pause_without_sending(depths):
    world, sending = sailing((54.0, 8.17), 0), True
    planner = RoutePlanner(
        world,
        lambda: sending,
        Addresses(chart=depths.address),
        lambda: world.time,
    )
    async with aiohttp.ClientSession() as session:
        await planner.update(session)
        way, requests = world.way, depths.requests
        assert len(way.places) > 1
        sending = False
        await planner.update(session)
        summary = planner.summary()
        assert world.way is way
        assert (summary["state"], summary["paused"]) == ("live", False)
        # The wind and the tide can have changed: a new plan, from the charts it has.
        sending = True
        await planner.update(session)
        assert world.way is not None
        assert world.way is not way
        assert depths.requests == requests
        # A new waypoint has to wait.
        sending = False
        world.head_for(54.0, 8.4)
        await planner.update(session)
        assert planner.summary()["paused"]
        assert depths.requests == requests
        sending = True
        await planner.update(session)
        assert not planner.summary()["paused"]
        assert world.way is not None
        # Who ignores the depth during a pause needs no way.
        sending = False
        world.avoid_shallows = False
        await planner.update(session)
        assert world.way is None
        assert not planner.summary()["paused"]


async def test_pause_during_a_plan_keeps_the_old_way(depths, monkeypatch):
    world, sending = sailing((54.0, 8.17), 0), True
    planner = RoutePlanner(
        world,
        lambda: sending,
        Addresses(chart=depths.address),
        lambda: world.time,
    )
    fetch_all = routes.fetch

    async def pause(*arguments):
        nonlocal sending
        sending = False
        return await fetch_all(*arguments)

    async with aiohttp.ClientSession() as session:
        await planner.update(session)
        way = world.way
        # Far enough for another plan, with another chart.
        world.latitude += 0.05
        with monkeypatch.context() as patch:
            patch.setattr("n2ksim.online.routes.fetch", pause)
            await planner.update(session)
        assert world.way is way
        sending = True
        await planner.update(session)
        assert world.way is not None
        assert world.way is not way


async def test_boat_at_rest_needs_no_chart(depths):
    world = sailing((54.0, 8.17), 0)
    world.scenario = Scenario.MOORED
    async with aiohttp.ClientSession() as session:
        await plan(world, depths).update(session)
    assert depths.requests == 0


@pytest.mark.parametrize(("wind", "current"), [(80, -0.3), (100, 0.3)])
def test_boat_which_tacks_in_a_channel_stays_off_the_land(wind, current):
    rows = ["." * 20 + "#" * 45 + "." * 25] * 48
    rows[20] = "." * 90
    area = Area(54.0, 8.0, 54.05, 8.15, 48, 90)
    heights = array("f", [5 if cell == "#" else -20 for row in rows for cell in row])
    chart = Chart.draw(area, heights, 3)
    world = on(
        chart,
        steering=Steering.WAYPOINT,
        true_wind_direction=math.radians(wind),
        wind_direction=math.radians(wind),
        heading_variation=math.radians(3),
    )
    world.tides = Tides(0, 1e6, [0, 0], [(current, 0)] * 2, (0, 3))
    start, goal = area.place((20, 8)), area.place((20, 80))
    world.latitude, world.longitude = start
    world.head_for(*goal)
    world.follow(chart, find_way(chart, start, goal, Speeds(circle(3), (0, 0))))
    middle = start[0]
    for _ in range(3600):
        run(world, 4)
        if world.steering is not Steering.WAYPOINT:
            break
        # Half a cell, and the accuracy of a wheel in a narrow channel.
        if 8.034 < world.longitude < 8.108:
            aside = distance(world.latitude, world.longitude, middle, world.longitude)
            assert aside < area.cell_height / 2 + 30
    assert world.steering is Steering.KEEP_HEADING


def test_first_tide_changes_nothing_when_the_boat_does_not_count_on_it():
    world = on(sill(2))
    run(world, 3600)
    assert world.lookout.halt is Halt.SHALLOW
    place = world.latitude, world.longitude
    # The current sets away from the sill.
    world.tides = Tides(0, 1e6, [4, 4], [(0, -0.8)] * 2, (0, 4))
    run(world, 300)
    assert world.lookout.halt is Halt.SHALLOW
    assert distance(*place, world.latitude, world.longitude) < 1


def test_first_leg_over_a_corner_does_not_lead_the_way_over_land():
    # From the edge of its cell, the boat can not go straight to the next one.
    rows = ["." * 60] * 30
    for row in range(5, 30):
        rows[row] = "." * 20 + "#" * 20 + "." * 20
    area = Area(54.0, 8.0, 54.05, 8.15, 30, 60)
    heights = array("f", [5 if cell == "#" else -20 for row in rows for cell in row])
    chart = Chart.draw(area, heights, 3)
    south, west = area.place((5, 19))
    start = south - 0.4 * 0.05 / 30, west + 0.45 * 0.15 / 60
    way = find_way(chart, start, area.place((15, 50)), Speeds(circle(3), (0, 0)))
    assert way.complete
    for one, other in pairwise([start, *way.places]):
        assert chart.safety(one, other) != SHALLOW


def test_boat_beside_its_line_goes_back_to_it():
    rows = ["." * 60] * 30
    for row in range(30):
        if row != 15:
            rows[row] = "." * 15 + "#" * 30 + "." * 15
    area = Area(54.0, 8.0, 54.05, 8.15, 30, 60)
    heights = array("f", [5 if cell == "#" else -20 for row in rows for cell in row])
    chart = Chart.draw(area, heights, 3)
    world = on(chart, scenario=Scenario.MOTORING, steering=Steering.WAYPOINT)
    start, goal = area.place((15, 12)), area.place((15, 50))
    world.latitude, world.longitude = start
    world.head_for(*goal)
    world.follow(chart, find_way(chart, start, goal, Speeds(circle(3), (0, 0))))
    # A gust or the current moved the boat to the edge of the channel, far from the end.
    world.latitude += 0.4 * 0.05 / 30
    world.longitude += 0.01
    world.way = replace(world.way, places=(area.place((14, 50)),), pauses=(0,))
    run(world, 3)
    assert not world.is_lost
    assert world.next_distance < 300
