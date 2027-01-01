"""The instruments of the user, and how the boat is steered."""

import copy
from dataclasses import replace
import json
import math

import pytest

from n2ksim.bus import Bus
from n2ksim.protocol.transport import Fragmenter
from n2ksim.simulation.boat import Boat, BoatError, generic_instruments
from n2ksim.simulation.catalog import Catalog
from n2ksim.simulation.geometry import KNOT
from n2ksim.simulation.simulator import Simulator
from n2ksim.simulation.traffic import Report, Traffic
from n2ksim.simulation.world import Scenario, Steering, World


class Yacht:
    """A simulator with the example boat, and everything it sends."""

    def __init__(self, database, codec) -> None:
        self.now = 1000.0
        self.events = []
        self.bus = Bus(Fragmenter(database.packet_type), lambda: self.now)
        self.bus.subscribe(self.events.append)
        self.simulator = Simulator(database, codec, self.bus, lambda: self.now)
        self.simulator.control({"profile": "example_boat"})
        self.simulator.start()

    def data(self):
        return copy.deepcopy(self.simulator.boat.data)

    def change(self, name, **changes):
        data = self.data()
        for item in data["instruments"]:
            if item["id"] == name:
                item.update(changes)
        self.simulator.set_boat(data)

    def sent(self, seconds=12):
        """Return PGN and source of what is sent from now on."""
        self.run(1)
        self.events.clear()
        self.run(seconds)
        return {(e.message.pgn, e.message.source) for e in self.events}

    def run(self, seconds):
        end = self.now + seconds
        while self.now < end:
            self.now += self.simulator.advance()


@pytest.fixture
def yacht(database, codec):
    return Yacht(database, codec)


# -- Instruments ----------------------------------------------------------


def test_instrument_can_be_switched_off_and_on(yacht):
    yacht.change("wind", enabled=False)
    sent = yacht.sent()
    assert not any(pgn == 130306 or source == 51 for pgn, source in sent)
    assert (128267, 50) in sent
    assert yacht.simulator.devices.by_address(51) is None
    yacht.change("wind", enabled=True)
    assert (130306, 51) in yacht.sent()


def test_a_second_source_takes_over(yacht):
    yacht.change("plotter", enabled=False)
    positions = {item for item in yacht.sent() if item[0] == 129025}
    assert positions == {(129025, 58)}


def test_added_instrument_gets_its_own_address(yacht):
    data = yacht.data()
    engine = next(
        item
        for item in generic_instruments(yacht.simulator.catalog)
        if item["model"] == "SIM Engine Gateway"
    )
    data["instruments"] += [engine, engine]
    yacht.simulator.set_boat(data)
    added = yacht.simulator.boat.data["instruments"][-2:]
    assert [item["address"] for item in added] == [54, 59]
    assert {(127488, 54), (127488, 59)} <= yacht.sent()


def test_devices_send_different_parts_of_one_pgn(yacht, database, codec):
    data = yacht.data()
    data["instruments"].append(
        {
            "model": "Weather",
            "address": 90,
            "pgns": [{"pgn": "130312:temperature", "only": {"source": [1]}}],
        }
    )
    yacht.simulator.set_boat(data)
    yacht.sent()
    definition = database.get("130312:temperature")
    found = {
        (e.message.source, codec.decode(definition, e.message.data)["source"])
        for e in yacht.events
        if e.message.pgn == 130312
    }
    assert found == {(50, 0), (90, 1)}


def test_the_most_eager_instrument_sets_the_interval(yacht):
    data = yacht.data()
    for number, interval in enumerate((900, 300)):
        data["instruments"].append(
            {
                "model": f"Speed {number}",
                "pgns": [{"pgn": "127250:vesselHeading", "interval_ms": interval}],
            }
        )
    yacht.simulator.set_boat(data)
    entry = yacht.simulator.catalog.get("127250:vesselHeading")
    assert entry.interval_ms == 300


def test_choices_of_the_user_survive_a_change_of_the_boat(yacht):
    simulator = yacht.simulator
    route = simulator.catalog.get("129283:crossTrackError")
    depth = simulator.catalog.get("128267:waterDepth")
    simulator.update_entry(route, {"enabled": True})
    simulator.update_entry(depth, {"enabled": False})
    yacht.change("wind", enabled=False)
    assert route.enabled
    assert not depth.enabled
    # Two instruments know this PGN; only the plotter sends it.
    assert {item for item in yacht.sent() if item[0] == 129283} == {(129283, 56)}


def test_other_devices_keep_their_address(yacht):
    plotter = yacht.simulator.devices.by_address(56)
    plotter.address = 7
    yacht.change("wind", enabled=False)
    assert yacht.simulator.devices.by_address(7) is plotter


def test_added_instruments_never_share_an_id_or_address(yacht):
    for address in (54, 77, 78):
        data = yacht.data()
        data["instruments"].append({"model": "New"})
        yacht.simulator.set_boat(data)
        # The user gives it another address, so the first one is free again.
        data = yacht.data()
        data["instruments"][-1]["address"] = address + 100
        yacht.simulator.set_boat(data)
    # A device which gave way to another one does not keep a taken address.
    yacht.simulator.devices.by_address(56).address = 90
    data = yacht.data()
    data["instruments"].append({"model": "Newest", "address": 90})
    yacht.simulator.set_boat(data)
    addresses = [device.address for device in yacht.simulator.devices]
    assert len(set(addresses)) == len(addresses)


def test_ais_field_is_checked_while_no_vessel_is_heard(yacht):
    yacht.simulator.world.traffic = Traffic()
    data = yacht.data()
    item = {"pgn": "129038:aisClassAPositionReport", "fixed": {"sog": "fast"}}
    data["instruments"].append({"model": "Bad", "pgns": [item]})
    with pytest.raises(BoatError):
        yacht.simulator.set_boat(data)


def test_a_boat_without_instruments_is_silent(yacht):
    yacht.simulator.set_boat(yacht.data() | {"instruments": []})
    entry = yacht.simulator.catalog.get("127250:vesselHeading")
    yacht.simulator.update_entry(entry, {"enabled": True})
    assert yacht.sent() == set()


def test_exported_boat_can_be_imported(yacht, database):
    yacht.change("ais", enabled=False, model="My AIS")
    text = json.dumps(yacht.simulator.boat.data)
    boat = Boat(json.loads(text), Catalog(database))
    assert boat.data == yacht.simulator.boat.data
    assert boat.data["instruments"][-2]["model"] == "SIM My AIS"


def test_boat_survives_a_restart(yacht, database, codec):
    assert yacht.simulator.export_state()["boat"] is None
    yacht.change("wind", enabled=False)
    state = json.loads(json.dumps(yacht.simulator.export_state()))
    other = Yacht(database, codec)
    other.simulator.import_state(state)
    assert other.simulator.export_state() == state
    assert not any(pgn == 130306 for pgn, _ in other.sent())
    other.simulator.set_boat(None)
    assert (130306, 51) in other.sent()


def test_damaged_boat_in_the_state_is_skipped(yacht):
    yacht.simulator.import_state({"boat": {"format": "other"}})
    assert yacht.simulator.boat is yacht.simulator.example_boat


def test_every_template_can_be_added(yacht):
    instruments = [
        *yacht.data()["instruments"],
        *generic_instruments(yacht.simulator.catalog),
    ]
    yacht.simulator.set_boat(yacht.data() | {"instruments": instruments})
    assert len(list(yacht.simulator.devices)) == len(instruments)


def _pgn(**changes):
    return {"pgn": "130306:windData"} | changes


@pytest.mark.parametrize(
    "instrument",
    [
        None,
        {},
        {"model": ""},
        {"model": 5},
        {"model": "x" * 33},
        {"model": "two\nlines"},
        {"model": "\u00e9" * 28},
        {"model": "A", "address": 252},
        {"model": "A", "address": 50},
        {"model": "A", "address": "9"},
        {"model": "A", "address": [9]},
        {"model": "A", "id": "wind"},
        {"model": "A", "id": "../x"},
        {"model": "A", "color": "red"},
        {"model": "A", "heartbeat": 1},
        {"model": "A", "manufacturer": 2047},
        {"model": "A", "pgns": {}},
        {"model": "A", "pgns": [None]},
        {"model": "A", "pgns": [_pgn(), _pgn()]},
        {"model": "A", "pgns": [_pgn(pgn="1:nothing")]},
        {"model": "A", "pgns": [_pgn(pgn=["x"])]},
        # Network management follows its own rules.
        {"model": "A", "pgns": [_pgn(pgn="60928:isoAddressClaim")]},
        {"model": "A", "pgns": [_pgn(interval_ms=1)]},
        {"model": "A", "pgns": [_pgn(only={"wrong": [1]})]},
        {"model": "A", "pgns": [_pgn(only={"reference": 2})]},
        {"model": "A", "pgns": [_pgn(only={"reference": ["2"]})]},
        {"model": "A", "pgns": [_pgn(fixed={"wrong": 1})]},
        {"model": "A", "pgns": [_pgn(fixed={"windSpeed": "fast"})]},
        {"model": "A", "pgns": [_pgn(fixed={"windSpeed": {}})]},
        {"model": "A", "pgns": [_pgn(fixed={"windSpeed": math.inf})]},
    ],
)
def test_invalid_boat_changes_nothing(yacht, instrument):
    data = yacht.data()
    data["instruments"].append(instrument)
    with pytest.raises(BoatError):
        yacht.simulator.set_boat(data)
    assert yacht.simulator.boat is yacht.simulator.example_boat


@pytest.mark.parametrize(
    "changes", [{"format": "x"}, {"version": 2}, {"instruments": None}, {"name": "x"}]
)
def test_invalid_file_is_refused(yacht, changes):
    with pytest.raises(BoatError):
        yacht.simulator.set_boat(yacht.data() | changes)


# -- The vessel itself ----------------------------------------------------


def _own(yacht, database, codec):
    """Return what is told about the boat itself, for each PGN."""
    keys = (
        "129809:aisClassBStaticDataMsg24PartA",
        "129810:aisClassBStaticDataMsg24PartB",
    )
    definitions = {database.get(key).pgn: database.get(key) for key in keys}
    yacht.sent(400)
    decoded = [
        codec.decode(definitions[e.message.pgn], e.message.data)
        for e in yacht.events
        if e.message.pgn in definitions
    ]
    return [item for item in decoded if item["aisTransceiverInformation"] == 4]


def test_boat_is_anonymous_at_first(yacht, database, codec):
    assert yacht.data()["vessel"] == {
        "name": "SIM YACHT",
        "callsign": "SIM",
        "mmsi": None,
    }
    assert _own(yacht, database, codec) == []


@pytest.mark.parametrize("live", [False, True])
def test_transponder_tells_the_name_with_an_mmsi(yacht, database, codec, live):
    if live:
        yacht.simulator.world.traffic = Traffic()
    vessel = {"name": "Zeeën", "callsign": "TEST1", "mmsi": 299999999}
    yacht.simulator.set_boat(yacht.data() | {"vessel": vessel})
    told = _own(yacht, database, codec)
    assert {item["userId"] for item in told} == {299999999}
    # AIS has no accents.
    assert {item["name"] for item in told if "name" in item} == {"ZEEEN"}
    assert {item["callsign"] for item in told if "callsign" in item} == {"TEST1"}
    yacht.simulator.set_boat(None)
    assert _own(yacht, database, codec) == []


def test_long_name_fits_after_the_accents_are_gone(yacht):
    vessel = {"name": "\ufdfa" * 20, "mmsi": 299999999}
    yacht.simulator.set_boat(yacht.data() | {"vessel": vessel})
    assert len(yacht.simulator.world.own_ship.name) <= 20
    yacht.simulator.set_boat(yacht.data())


def test_real_boat_with_the_same_mmsi_is_ignored(yacht):
    vessel = {"name": "A", "mmsi": 299999999}
    yacht.simulator.set_boat(yacht.data() | {"vessel": vessel})
    world = yacht.simulator.world
    traffic = Traffic()
    ship = replace(
        world.own_ship, own=False, latitude=world.latitude, longitude=world.longitude
    )
    assert not traffic.hear(ship, Report.POSITION_B, world, 0)
    assert traffic.hear(replace(ship, mmsi=299999998), Report.POSITION_B, world, 0)


@pytest.mark.parametrize(
    "vessel",
    [
        None,
        {"name": ""},
        {"name": "x" * 21},
        {"callsign": "TOO LONG"},
        {"callsign": 5},
        {"callsign": []},
        {"callsign": False},
        {"mmsi": 12},
        {"mmsi": "299999999"},
        {"owner": "x"},
    ],
)
def test_invalid_vessel_is_refused(yacht, vessel):
    with pytest.raises(BoatError):
        yacht.simulator.set_boat(yacht.data() | {"vessel": vessel})


# -- Steering -------------------------------------------------------------


def sail(world, seconds):
    """Return the heading of every step, without jumps at north."""
    headings = [math.degrees(world.heading)]
    for _ in range(seconds * 10):
        world.step(0.1)
        turn = math.degrees(world.heading) - headings[-1]
        headings.append(headings[-1] + (turn + 180) % 360 - 180)
    return headings


@pytest.fixture
def motorboat():
    world = World(scenario=Scenario.MOTORING, heading_variation=0)
    sail(world, 120)
    return world


def test_heading_is_steady_without_variation(motorboat):
    headings = sail(motorboat, 300)
    assert max(headings) - min(headings) < 0.1
    assert headings[-1] == pytest.approx(60, abs=0.1)
    assert motorboat.rudder == pytest.approx(0, abs=0.01)


@pytest.mark.parametrize("variation", [5, 30])
def test_heading_wanders_within_the_variation(motorboat, variation):
    motorboat.heading_variation = math.radians(variation)
    headings = sail(motorboat, 1800)
    assert min(headings) < 60 - variation / 2
    assert max(headings) > 60 + variation / 2
    assert all(abs(heading - 60) < variation * 1.1 for heading in headings)


@pytest.mark.parametrize("angle", [-20, 10])
def test_fixed_rudder_makes_a_circle(motorboat, angle):
    motorboat.steering = Steering.FIXED_RUDDER
    motorboat.rudder_angle = math.radians(angle)
    sail(motorboat, 10)
    start = motorboat.latitude, motorboat.longitude
    around = motorboat.yacht.design.length * 2 * math.pi
    turn = around / (motorboat.speed_water * abs(math.radians(angle)))
    motorboat.tides = None
    headings = sail(motorboat, round(turn))
    assert headings[-1] - headings[0] == pytest.approx(math.copysign(360, angle), abs=5)
    # Only the current moves the boat away from where the circle began.
    drift = motorboat.current_drift * turn
    away = math.hypot(
        motorboat.latitude - start[0],
        (motorboat.longitude - start[1]) * math.cos(math.radians(54)),
    )
    assert away * 60 * 1852 == pytest.approx(drift, abs=5)


def test_more_rudder_and_more_speed_turn_faster():
    def rate(knots, angle):
        world = World(steering=Steering.FIXED_RUDDER, scenario=Scenario.MOTORING)
        world.rudder_angle = math.radians(angle)
        for _ in range(100):
            world.speed_water = knots * KNOT
            world.step(0.1)
        return world.rate_of_turn

    assert rate(6, 20) == pytest.approx(2 * rate(6, 10), rel=0.01)
    assert rate(6, 10) == pytest.approx(2 * rate(3, 10), rel=0.01)
    assert rate(6, -10) == pytest.approx(-rate(6, 10))
    assert rate(6, 0) == 0


def test_zigzag_goes_from_side_to_side(motorboat):
    motorboat.steering = Steering.ZIGZAG
    motorboat.heading_variation = math.radians(20)
    motorboat.rudder_angle = math.radians(-15)
    headings = sail(motorboat, 300)[600:]
    assert min(headings) < 40
    assert max(headings) > 80
    # The boat turns on a little after the rudder has changed sides.
    assert all(15 < heading < 105 for heading in headings)
    assert abs(math.degrees(motorboat.rudder)) == pytest.approx(15, abs=15)


@pytest.mark.parametrize("scenario", [Scenario.MOORED, Scenario.ANCHORED])
def test_rudder_does_not_turn_a_boat_which_lies_still(scenario):
    world = World(scenario=scenario, steering=Steering.FIXED_RUDDER)
    sail(world, 60)
    assert world.rudder == 0
