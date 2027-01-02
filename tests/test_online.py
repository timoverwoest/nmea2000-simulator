"""Live weather, sea, depth and AIS, from services which the test imitates."""

import asyncio
from datetime import UTC, date, datetime, timedelta
import json
import math
import time

import aiohttp
from aiohttp import web
from aiohttp.test_utils import TestClient, TestServer
import pytest
from test_simulation import Bench

from n2ksim.application import Application, Ports
from n2ksim.config import ConfigError, Options
from n2ksim.online.ais import _arrival, _rate_of_turn, bounding_box, read_ship
from n2ksim.online.source import Addresses, State, Status
from n2ksim.online.tiles import KEEP_SECONDS, TileError
from n2ksim.simulation.geometry import KNOT
from n2ksim.simulation.simulator import SettingsError
from n2ksim.simulation.traffic import Report, Traffic
from n2ksim.simulation.world import ZERO_CELSIUS, Conditions, World

WEATHER = {
    "temperature_2m": 7.5,
    "relative_humidity_2m": 80,
    "pressure_msl": 1005.0,
    "wind_speed_10m": 8.0,
    "wind_direction_10m": 270,
    "wind_gusts_10m": 11.0,
}
SEA = {
    "wave_height": 1.6,
    "wave_direction": 280,
    "wave_period": 5.5,
    "sea_surface_temperature": 6.5,
}


def tide(level=1.0, speed=0.5, direction=90, hours=8760):
    """Return a steady level of the sea, and a year with a tide of two meters."""
    count, start = 197, int(time.time()) // 900 * 900 - 3600
    return {
        "minutely_15": {
            "time": [start + 900 * index for index in range(count)],
            "sea_level_height_msl": [level] * count,
            "ocean_current_velocity": [speed] * count,
            "ocean_current_direction": [direction] * count,
        },
        "hourly": {
            "sea_level_height_msl": [
                2 * math.cos(2 * math.pi * hour / 12.4206) for hour in range(hours)
            ]
        },
    }


SIZE = {"A": 80, "B": 20, "C": 6, "D": 10}


def position(mmsi=123456789, lat=54.1, lon=8.1, **changes):
    message = {
        "NavigationalStatus": 0,
        "RateOfTurn": 0,
        "Sog": 12.0,
        "PositionAccuracy": True,
        "Cog": 90.0,
        "TrueHeading": 92,
        "Timestamp": 30,
    }
    return _event("PositionReport", mmsi, lat, lon, message | changes)


def static(mmsi=123456789, lat=54.1, lon=8.1, **changes):
    message = {
        "ImoNumber": 0,
        "CallSign": "TEST1@@",
        "Name": "INVENTED SHIP",
        "Type": 70,
        "Dimension": SIZE,
        "Eta": {"Month": 1, "Day": 2, "Hour": 3, "Minute": 4},
        "MaximumStaticDraught": 6.5,
        "Destination": "NOWHERE",
    }
    return _event("ShipStaticData", mmsi, lat, lon, message | changes)


def _event(kind, mmsi, lat, lon, message):
    return {
        "type": "event",
        "attribution": "Invented source",
        "mmsi": mmsi,
        "msg_type": kind,
        "lat": lat,
        "lon": lon,
        "message": message,
    }


PNG = b"\x89PNG\r\n\x1a\n" + bytes(100)


class Service:
    """Imitates every source on this computer."""

    def __init__(self) -> None:
        self.requests = []
        self.weather = WEATHER
        self.depth = {"avg": -21.5}
        self.tide = tide()
        self.image = PNG
        self.image_status = 200
        self.events = [position(), static()]
        self.refusal = None
        self.retry_after = "120"
        self.target = None

    async def serve_weather(self, request):
        self.requests.append(request)
        if self.target:
            raise web.HTTPFound(self.target)
        if isinstance(self.weather, bytes):
            return web.Response(body=self.weather, content_type="application/json")
        return web.json_response({"current": self.weather})

    async def serve_sea(self, request):
        self.requests.append(request)
        return web.json_response({"current": SEA})

    async def serve_tide(self, request):
        self.requests.append(request)
        return web.json_response(self.tide)

    async def serve_tile(self, request):
        self.requests.append(request)
        return web.Response(body=self.image, status=self.image_status)

    async def serve_depth(self, request):
        self.requests.append(request)
        if self.depth is None:
            return web.Response(status=204)
        return web.json_response(self.depth)

    async def serve_ais(self, request):
        self.requests.append(request)
        if self.refusal:
            return web.Response(
                status=self.refusal, headers={"Retry-After": self.retry_after}
            )
        response = web.StreamResponse()
        await response.prepare(request)
        for event in [{"type": "welcome"}, *self.events]:
            text = event if isinstance(event, str) else json.dumps(event)
            await response.write(f"data: {text}\n\n".encode())
        await response.write(b": still here\n\n")
        await asyncio.sleep(30)
        return response

    def seen(self, path):
        return [request for request in self.requests if request.path == path]


@pytest.fixture
async def service():
    imitation = Service()
    app = web.Application()
    for name in ("weather", "sea", "depth", "ais", "tide"):
        app.router.add_get(f"/{name}", getattr(imitation, f"serve_{name}"))
    for name in ("map", "seamark"):
        app.router.add_get(f"/{name}/{{place:.*}}", imitation.serve_tile)
    runner = web.AppRunner(app, shutdown_timeout=0.1)
    await runner.setup()
    site = web.TCPSite(runner, "127.0.0.1", 0)
    await site.start()
    port = site._server.sockets[0].getsockname()[1]
    root = f"http://127.0.0.1:{port}"
    imitation.addresses = Addresses(
        *(f"{root}/{n}" for n in ("weather", "sea", "depth", "ais", "tide")),
        map=f"{root}/map/{{z}}/{{x}}/{{y}}.png",
        seamark=f"{root}/seamark/{{z}}/{{x}}/{{y}}.png",
    )
    yield imitation
    await runner.cleanup()


@pytest.fixture
async def start(service, tmp_path):
    tasks = []

    async def run(**options):
        app = Application(
            tmp_path,
            ports=Ports(0, 0, 0, 0, 0),
            host="127.0.0.1",
            addresses=service.addresses,
            **{"contact": "https://example.org"} | options,
        )
        app.bus.sending = True
        tasks.append(asyncio.create_task(app.run()))
        return app

    yield run
    for task in tasks:
        task.cancel()
    await asyncio.gather(*tasks, return_exceptions=True)


async def until(condition):
    async with asyncio.timeout(8):
        while not condition():
            await asyncio.sleep(0.02)


async def test_same_position_again_gets_new_conditions(service, start):
    app = await start()
    world = app.simulator.world
    await until(lambda: world.tides and world.sounding)
    world.place(*world.start)
    assert world.tides is None
    await until(lambda: world.tides and world.sounding)


async def test_boat_gets_the_real_conditions(service, start):
    app = await start()
    world = app.simulator.world
    await until(lambda: world.sounding and world.conditions.wave_height)
    await until(lambda: world.conditions.wind_speed and world.tides)
    await asyncio.sleep(0.3)
    assert world.sounding == 21.5
    # One meter above the mean sea level is three above the lowest tide.
    assert world.tide == pytest.approx(3, abs=0.05)
    assert world.real_depth == pytest.approx(24.5, abs=0.05)
    assert world.pressure == 100_500
    assert world.air_temperature == ZERO_CELSIUS + 7.5
    assert world.water_temperature == ZERO_CELSIUS + 6.5
    assert world.current_drift == pytest.approx(0.5)
    assert world.current_set == pytest.approx(math.radians(90))
    assert world.wind_speed == pytest.approx(8, abs=3)
    states = {name: item["state"] for name, item in app.online.summary().items()}
    assert states["weather"] == states["sea"] == states["depth"] == "live"
    assert states["tide"] == "live"
    assert app.web.status()["live"] == {"wind": True, "depth": True}
    # The contact address goes to nobody but the AIS service.
    for path in ("/weather", "/sea", "/depth", "/tide"):
        assert "example.org" not in service.seen(path)[0].headers["User-Agent"]


async def test_wishes_return_when_live_data_is_switched_off(service, start):
    app = await start()
    world = app.simulator.world
    await until(lambda: world.sounding and world.conditions.wind_speed)
    app.simulator.control({"real_surroundings": False})
    await until(lambda: world.sounding is None)
    assert world.conditions == Conditions()
    assert world.tides is None
    assert app.online.summary()["weather"] == {"state": "off", "age": None}


async def test_nothing_is_asked_while_sending_is_off(service, start):
    app = await start()
    app.bus.sending = False
    await asyncio.sleep(1.3)
    assert service.requests == []


async def test_surroundings_stay_while_sending_is_off(service, start):
    app = await start()
    world = app.simulator.world
    await until(lambda: world.sounding and world.conditions.wave_height)
    await until(lambda: world.conditions.wind_speed and world.tides)
    app.bus.sending = False
    await asyncio.sleep(1.3)
    before = len(service.requests)
    assert world.sounding == 21.5
    assert world.conditions.wind_speed
    assert world.tides
    # Somewhere else, nothing is known until the boat sends again.
    world.place(54.5, 7.5)
    await asyncio.sleep(1.3)
    assert app.online.summary()["weather"]["state"] == "off"
    assert world.sounding is None
    assert len(service.requests) == before
    app.bus.sending = True
    await until(lambda: world.sounding and world.conditions.wind_speed)


async def test_lake_without_tide_has_the_depth_of_the_chart(service, start):
    service.tide = tide(None, None, None)
    service.tide["hourly"]["sea_level_height_msl"] = [None] * 8760
    app = await start()
    world = app.simulator.world
    await until(lambda: app.online.summary()["tide"]["state"] == "nothing")
    await until(lambda: world.sounding and world.current_drift == 0)
    assert (world.tide, world.real_depth) == (None, 21.5)


@pytest.mark.parametrize(
    "change",
    [
        {"time": [0, 1, 2]},
        {"time": []},
        {"time": None},
        {"ocean_current_direction": [90]},
        {"sea_level_height_msl": "high"},
    ],
)
async def test_unexpected_tide_is_an_error_and_nothing_more(service, start, change):
    service.tide["minutely_15"] |= change
    app = await start()
    await until(lambda: app.online.summary()["tide"]["state"] == "error")
    assert app.simulator.world.tides is None
    await until(lambda: app.simulator.world.sounding)


async def test_unknown_depth_leaves_the_choice_of_the_user(service, start):
    service.depth = None
    app = await start()
    await until(lambda: app.online.summary()["depth"]["state"] == "nothing")
    assert app.simulator.world.sounding is None


@pytest.mark.parametrize("answer", [None, "text", [1], {}])
async def test_unexpected_answer_is_an_error_and_nothing_more(service, start, answer):
    service.weather = answer
    app = await start()
    world = app.simulator.world
    await until(lambda: world.conditions.wave_height)
    if answer == {}:
        assert world.conditions.wind_speed is None
    else:
        await until(lambda: app.online.summary()["weather"]["state"] == "error")
    assert len(service.seen("/weather")) == 1


@pytest.mark.parametrize(
    "answer",
    [b"[" * 60_000, b'{"current": "' + b"x" * 600_000 + b'"}', b"\xff"],
    ids=["endless brackets", "too long", "no text"],
)
async def test_harmful_answer_does_not_stop_the_app(service, start, answer):
    service.weather = answer
    app = await start()
    await until(lambda: app.online.summary()["weather"]["state"] == "error")
    # The other sources go on.
    await until(lambda: app.simulator.world.sounding)


async def test_source_can_not_send_the_app_to_another_address(service, start):
    service.target = service.addresses.sea + "?elsewhere=1"
    app = await start()
    await until(lambda: app.online.summary()["weather"]["state"] == "error")
    assert not any("elsewhere" in str(item.url) for item in service.requests)


async def test_another_position_asks_again(service, start):
    app = await start()
    world = app.simulator.world
    await until(lambda: world.sounding and world.traffic)
    app.simulator.control({"position": [52.5, 4.0]})
    assert (world.sounding, world.traffic) == (None, None)
    await until(lambda: world.sounding and world.traffic is not None)
    assert service.seen("/weather")[-1].query["latitude"].startswith("52.5")
    assert service.seen("/ais")[-1].query["bbox"].startswith("51.583,")
    # The ships of the test are out of range here.
    assert len(world.traffic) == 0


async def test_real_ships_take_the_place_of_the_simulated_ones(service, start, codec):
    events = []
    app = await start(ais_token="secret")  # noqa: S106 -- invented
    app.bus.subscribe(events.append)
    await until(
        lambda: {129038, 129794} <= {e.message.pgn for e in events if _is_real(e)}
    )
    summary = app.online.summary()["ais"]
    assert (summary["state"], summary["ships"]) == ("live", 1)
    assert summary["credits"] == ["Invented source"]
    headers = service.seen("/ais")[0].headers
    assert headers["Authorization"] == "Bearer secret"
    assert headers["User-Agent"].endswith("(https://example.org)")
    values = {
        e.message.pgn: codec.decode(
            app.database.identify(e.message.pgn, e.message.data), e.message.data
        )
        for e in events
        if _is_real(e)
    }
    assert values[129038]["sog"] == pytest.approx(12 * KNOT, abs=0.01)
    assert values[129038]["heading"] == pytest.approx(math.radians(92), abs=1e-3)
    assert values[129794]["name"].rstrip("@ ") == "INVENTED SHIP"
    assert values[129794]["length"] == 100
    assert "secret" not in json.dumps(app.web.status())


async def test_sea_without_known_ships_is_not_called_live(service, start):
    service.events = []
    app = await start()
    await until(lambda: app.online.summary()["ais"]["age"] is not None)
    summary = app.online.summary()["ais"]
    assert (summary["state"], summary["ships"]) == ("nothing", 0)


def _is_real(event):
    return event.message.data[1:5] == (123456789).to_bytes(4, "little")


async def test_live_ais_waits_for_a_contact_address(service, start):
    app = await start(contact="")
    await until(lambda: app.online.summary()["ais"]["state"] == "contact")
    await until(lambda: app.simulator.world.sounding)
    assert service.seen("/ais") == []
    assert app.simulator.world.traffic is None


async def test_refusal_keeps_the_simulated_ships(service, start):
    service.refusal = 429
    app = await start()
    await until(lambda: app.online.summary()["ais"]["state"] == "error")
    await asyncio.sleep(1.2)
    assert len(service.seen("/ais")) == 1
    assert app.simulator.world.traffic is None


async def test_unreadable_messages_are_skipped(service, start):
    service.events = [
        position(mmsi="x"),
        position(lat=None),
        position(Sog=None),
        static(Dimension=None),
        {"type": "event", "msg_type": "PositionReport"},
        position(),
    ]
    app = await start()
    await until(lambda: app.simulator.world.traffic)
    assert app.online.summary()["ais"]["ships"] == 1


# -- Parts ----------------------------------------------------------------


async def test_harmful_ais_messages_do_not_stop_the_app(service, start):
    huge = 10**400
    service.events = [
        position(Sog=huge),
        static(Eta={"Month": huge, "Day": 1, "Hour": 1, "Minute": 1}),
        position() | {"lat": huge},
        position(222222222),
        "[" * 60_000,
    ]
    app = await start()
    await until(lambda: app.online.summary()["ais"]["state"] == "error")
    traffic = app.simulator.world.traffic
    assert traffic.find(222222222) is not None
    # The last message is an error of the source, and the rest goes on.
    await until(lambda: app.simulator.world.sounding)


@pytest.mark.parametrize("wait", ["\u00b2", "9" * 5000, "soon"])
async def test_strange_waiting_time_does_not_stop_the_app(service, start, wait):
    service.refusal = 503
    service.retry_after = wait
    app = await start()
    await until(lambda: app.online.summary()["ais"]["state"] == "error")
    await until(lambda: app.simulator.world.sounding)


async def test_ships_from_hours_ago_are_left_out(service, start):
    now = datetime.now(UTC)
    old = (now - timedelta(hours=3)).isoformat()
    recent = (now - timedelta(minutes=5)).strftime("%Y-%m-%dT%H:%M:%SZ")
    service.events = [
        position(111111111) | {"time": old},
        static(222222222) | {"time": recent, "position_at": old},
        position(333333333) | {"time": "yesterday"},
        position(444444444) | {"time": recent},
    ]
    app = await start()
    await until(lambda: app.simulator.world.traffic)
    await asyncio.sleep(0.2)
    traffic = app.simulator.world.traffic
    assert [traffic.find(n * 111111111) is not None for n in range(1, 5)] == [
        False,
        False,
        False,
        True,
    ]


def test_name_does_not_move_a_ship():
    known = read_ship(position(), Report.POSITION_A, None)
    named = read_ship(static(lat=54.0), Report.STATIC_A, known)
    assert (named.latitude, named.name) == (known.latitude, "INVENTED SHIP")


def test_forgotten_ship_has_nothing_waiting():
    world, traffic = World(), Traffic()
    here = {"lat": world.latitude, "lon": world.longitude}
    ship = read_ship(position(**here), Report.POSITION_A, None)
    assert traffic.hear(ship, Report.POSITION_A, world, 0)
    assert traffic.waiting == 1
    traffic.expire(10_000)
    assert (len(traffic), traffic.waiting, traffic.next_report()) == (0, 0, None)


def test_every_kind_of_message_adds_to_the_ship():
    ship = read_ship(position(), Report.POSITION_A, None)
    ship = read_ship(static(), Report.STATIC_A, ship)
    assert (ship.name, ship.callsign, ship.speed) == (
        "INVENTED SHIP",
        "TEST1",
        12 * KNOT,
    )
    assert (ship.length, ship.beam, ship.bow, ship.starboard) == (100, 16, 80, 10)
    part_a = _event(
        "StaticDataReport",
        1,
        54,
        8,
        {"ReportA": {"Valid": True, "Name": "YACHT"}, "ReportB": {"Valid": False}},
    )
    part_b = _event(
        "StaticDataReport",
        1,
        54,
        8,
        {
            "ReportA": {"Valid": False, "Name": ""},
            "ReportB": {
                "Valid": True,
                "ShipType": 36,
                "CallSign": "X",
                "Dimension": SIZE,
            },
        },
    )
    yacht = read_ship(part_a, Report.STATIC_B, None)
    yacht = read_ship(part_b, Report.STATIC_B, yacht)
    assert (yacht.name, yacht.ship_type, yacht.class_b) == ("YACHT", 36, True)


def test_values_which_a_ship_does_not_know_stay_unknown():
    event = position(Sog=102.3, Cog=360, TrueHeading=511, RateOfTurn=-128)
    ship = read_ship(event, Report.POSITION_A, None)
    assert (ship.speed, ship.course, ship.heading, ship.rate_of_turn) == (None,) * 4
    empty = {"A": 0, "B": 0, "C": 0, "D": 0}
    ship = read_ship(
        static(Dimension=empty, MaximumStaticDraught=0, Eta={}), Report.STATIC_A, ship
    )
    assert (ship.length, ship.beam, ship.draft, ship.arrival) == (None,) * 4


def test_ship_without_values_can_be_sent(database, codec):
    bench = Bench(database, codec)
    bench.simulator.control({"profile": "example_boat"})
    bench.simulator.start()
    world = bench.simulator.world
    world.traffic = Traffic()
    event = position(Sog=102.3, Cog=360, TrueHeading=511, RateOfTurn=-128)
    ship = read_ship(event, Report.POSITION_A, None)
    for report in Report:
        ship.class_b = report not in {Report.POSITION_A, Report.STATIC_A}
        assert world.traffic.hear(ship, report, world, 0)
        bench.run(1)
    sent = {e.message.pgn for e in bench.events if _is_real(e)}
    assert sent == {129038, 129039, 129040, 129794, 129809, 129810}
    report = next(e for e in bench.events if e.message.pgn == 129038 and _is_real(e))
    values = codec.decode(
        database.identify(129038, report.message.data), report.message.data
    )
    assert values["sog"] is values["cog"] is values["heading"] is None


def test_crowd_of_ships_does_not_fill_the_bus(database, codec):
    bench = Bench(database, codec)
    bench.simulator.start()
    world = bench.simulator.world
    world.traffic = Traffic()
    for number in range(700):
        ship = read_ship(position(mmsi=1000 + number), Report.POSITION_A, None)
        world.traffic.hear(ship, Report.POSITION_A, world, bench.now)
    bench.events.clear()
    bench.run(10)
    assert bench.count(129038) == pytest.approx(200, abs=5)
    assert bench.simulator.skipping() == []
    bench.run(30)
    assert bench.count(129038) == 700


def test_receiver_forgets_ships():
    world, traffic = World(), Traffic()
    ship = read_ship(position(), Report.POSITION_A, None)
    assert traffic.hear(ship, Report.POSITION_A, world, 0)
    traffic.expire(1000)
    assert len(traffic) == 1
    traffic.expire(1900)
    assert len(traffic) == 0
    assert traffic.next_report() is None
    far = read_ship(position(lat=55.0), Report.POSITION_A, None)
    assert not traffic.hear(far, Report.POSITION_A, world, 0)


def test_area_is_wide_enough_for_fifty_miles():
    south, west, north, east = map(float, bounding_box(60, 5).split(","))
    assert north - 60 == pytest.approx(55 / 60, abs=0.01)
    assert (east - 5) * math.cos(math.radians(60)) == pytest.approx(55 / 60, abs=0.01)
    assert (south + north, west + east) == (120, 10)


def test_source_can_not_ask_for_endless_patience():
    status = Status(lambda: 0.0)
    status.fail(10**9)
    assert status.retry_at == 3600


def test_time_and_turn_are_converted():
    epoch = date(1970, 1, 1)
    eta = {"Month": 1, "Day": 2, "Hour": 3, "Minute": 4}
    day, seconds = _arrival(eta, date(2026, 12, 30))
    assert (day, seconds) == ((date(2027, 1, 2) - epoch).days, 3 * 3600 + 240)
    assert _arrival(eta | {"Hour": 24}, date(2026, 12, 30)) is None
    assert _rate_of_turn(127) is None
    # 4.733 times the root of 9 degrees per minute is 14.2.
    assert _rate_of_turn(-14) == pytest.approx(-math.radians(8.75) / 60, rel=0.01)


def test_patience_grows_after_each_error():
    now = [0.0]
    status = Status(lambda: now[0])
    waits = []
    for _ in range(6):
        status.fail()
        waits.append(status.retry_at)
    assert waits == [60, 120, 240, 480, 900, 900]
    status.fail(3600)
    assert status.retry_at == 3600
    status.succeed()
    status.fail()
    assert (status.retry_at, status.state) == (60, State.ERROR)


def test_waves_move_the_boat():
    def motion(height):
        world = World(wind_speed=0, true_wind_speed=0)
        world.conditions = Conditions(
            wave_height=height, wave_period=6, wave_direction=world.heading
        )
        heaves, pitches = [], []
        for _ in range(2000):
            world.step(0.1)
            heaves.append(world.heave)
            pitches.append(world.pitch)
        return max(heaves), max(pitches)

    low, high = motion(0.5), motion(2)
    assert high[0] == pytest.approx(4 * low[0], rel=0.05)
    assert 0 < low[1] < high[1] < math.radians(15)
    assert motion(0) == (0, 0)


def test_new_settings_survive_a_restart(database, codec):
    bench = Bench(database, codec)
    wishes = {
        "position": [52.5, -4.25],
        "waypoint": [52.75, -4.5],
        "steering": "waypoint",
        "steer_wind_angle": -45,
        "tacking": "fixed",
        "tack_length": 1.5,
        "keel_clearance": 2,
        "tide_use": "expected",
        "avoid_shallows": False,
        "performance": 85,
        "performance_variation": 5,
        "real_surroundings": False,
        "real_ais": False,
    }
    bench.simulator.control(wishes)
    state = json.loads(json.dumps(bench.simulator.export_state()))
    other = Bench(database, codec)
    other.simulator.import_state(state)
    assert other.simulator.controls() | wishes == other.simulator.controls()
    assert other.simulator.world.latitude == 52.5
    assert other.simulator.export_state() == state


@pytest.mark.parametrize(
    "wish",
    [
        {"position": [90, 0]},
        {"position": [1]},
        {"position": "here"},
        {"position": [None, 0]},
        {"performance": 5},
        {"performance_variation": 51},
        {"real_ais": 1},
        {"avoid_shallows": "no"},
        {"waypoint": [91, 0]},
        {"waypoint": None},
        {"steer_wind_angle": 181},
        {"tacking": "never"},
        {"tack_length": 0},
        {"keel_clearance": -1},
        {"tide_use": "highest"},
    ],
)
def test_impossible_settings_are_refused(database, codec, wish):
    with pytest.raises(SettingsError):
        Bench(database, codec).simulator.control(wish)


def test_simulated_ships_come_along_to_another_place():
    world = World()
    before = [(t.latitude - world.latitude) for t in world.targets]
    world.place(-33.0, 179.99)
    after = [(t.latitude - world.latitude) for t in world.targets]
    assert after == pytest.approx(before)
    assert all(-180 <= t.longitude <= 180 for t in world.targets)
    assert world.waypoint[0] == pytest.approx(-32.94)


async def test_polar_can_be_uploaded_and_removed(application):
    port = application.web._runner.addresses[0][1]
    root = f"http://127.0.0.1:{port}/api"
    table = "twa/tws;6;10\n0;0;0\n90;5;7\n"
    async with aiohttp.ClientSession() as session:
        body = {"name": "yacht.csv", "text": table}
        async with session.put(f"{root}/polar", json=body) as answer:
            assert answer.status == 200
        assert application.web.status()["polar"] == {
            "name": "yacht.csv",
            "winds": 2,
            "angles": 2,
            "fastest": 7,
        }
        state = application.simulator.export_state()
        assert state["polar"] == body
        async with session.put(f"{root}/polar", json={**body, "text": "x"}) as answer:
            assert answer.status == 400
        assert application.simulator.world.polar is not None
        async with session.delete(f"{root}/polar") as answer:
            assert answer.status == 200
    assert application.web.status()["polar"] is None


def test_options_for_live_ais():
    options = Options.from_mapping({"contact": " a@example.org ", "ais_token": "key"})
    assert (options.contact, options.ais_token) == ("a@example.org", "key")
    assert "key" not in repr(options)
    with pytest.raises(ConfigError):
        Options.from_mapping({"contact": "a\r\nX: y"})


# -- The map --------------------------------------------------------------


@pytest.fixture
async def tiles(start):
    app = await start()
    await until(lambda: app.online.tiles.session)
    return app.online.tiles


async def test_tile_comes_from_the_service_once(service, tiles):
    for _ in range(3):
        assert await tiles.get("map", 12, 2100, 1300) == PNG
    (request,) = service.seen("/map/12/2100/1300.png")
    # The map services want to know which app asks.
    assert request.headers["User-Agent"].startswith("nmea2000-simulator/")
    assert "Referer" not in request.headers


async def test_old_tile_is_fetched_again(service, tiles):
    now = 0.0
    tiles._clock = lambda: now
    await tiles.get("map", 5, 1, 1)
    now = KEEP_SECONDS + 1.0
    await tiles.get("map", 5, 1, 1)
    assert len(service.requests) >= 2
    assert len(service.seen("/map/5/1/1.png")) == 2


async def test_place_without_seamarks_is_empty(service, tiles):
    service.image_status = 404
    assert await tiles.get("seamark", 5, 1, 1) == b""
    assert await tiles.get("seamark", 5, 1, 1) == b""
    assert len(service.seen("/seamark/5/1/1.png")) == 1


@pytest.mark.parametrize(
    ("status", "image"),
    [(500, PNG), (302, PNG), (200, b"<html>"), (200, PNG + bytes(400_000))],
)
async def test_bad_tile_gives_the_service_a_rest(service, tiles, status, image):
    service.image_status, service.image = status, image
    with pytest.raises(TileError):
        await tiles.get("map", 5, 1, 1)
    service.image_status, service.image = 200, PNG
    with pytest.raises(TileError):
        await tiles.get("map", 5, 1, 2)
    assert not service.seen("/map/5/1/2.png")
    # The other service does not suffer from it.
    assert await tiles.get("seamark", 5, 1, 2) == PNG


async def test_memory_for_tiles_has_a_limit(service, tiles, monkeypatch):
    monkeypatch.setattr("n2ksim.online.tiles._MAX_TILES", 3)
    for x in range(5):
        await tiles.get("map", 5, x, 1)
    assert [key[2] for key in tiles._tiles] == [2, 3, 4]


async def test_memory_for_tiles_has_a_limit_in_bytes(service, tiles, monkeypatch):
    monkeypatch.setattr("n2ksim.online.tiles._MAX_MEMORY", 2 * len(PNG))
    for x in (0, 1, 1, 2):
        await tiles.get("map", 5, x, 1)
    assert [key[2] for key in tiles._tiles] == [1, 2]
    assert tiles._memory == 2 * len(PNG)


async def test_tile_in_memory_does_not_wait_for_others(service, tiles):
    await tiles.get("map", 5, 1, 1)
    async with asyncio.timeout(1):
        for _ in range(4):
            await tiles._turn.acquire()
        assert await tiles.get("map", 5, 1, 1) == PNG


async def test_pages_share_one_download(service, tiles):
    await asyncio.gather(*(tiles.get("map", 5, 1, 1) for _ in range(20)))
    assert len(service.seen("/map/5/1/1.png")) <= 4


async def test_switched_off_map_asks_nothing(service, start):
    app = await start(allowed=frozenset({"127.0.0.1"}))
    app.simulator.control({"sea_map": False})
    async with TestClient(TestServer(app.web.app)) as client:
        assert (await client.get("/api/tiles/map/5/1/1")).status == 503
    assert not service.seen("/map/5/1/1.png")


def test_a_new_start_can_keep_the_waypoint(application):
    simulator = application.simulator
    simulator.control({"waypoint": [52.6, 4.1], "steering": "waypoint"})
    # As the map does it, in one request.
    simulator.control({"position": [52.5, 4.0], "waypoint": [52.6, 4.1]})
    controls = simulator.controls()
    assert controls["position"] == [52.5, 4.0]
    assert controls["waypoint"] == [52.6, 4.1]
    assert controls["steering"] == "waypoint"
    assert simulator.world.origin == (52.5, 4.0)
