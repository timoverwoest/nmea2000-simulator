"""The boat, the catalog, the devices and the schedule."""

import math
import statistics

import pytest

from n2ksim.bus import BUS_BITS_PER_SECOND, Bus
from n2ksim.monitor import Monitor
from n2ksim.protocol.message import Message
from n2ksim.protocol.transport import (
    FAST_PACKET_MAX,
    PGN_TP_CONTROL,
    Fragmenter,
    Reassembler,
)
from n2ksim.simulation.boat import Boat
from n2ksim.simulation.catalog import Catalog, Category
from n2ksim.simulation.geometry import KNOT
from n2ksim.simulation.profiles import COMPLETE
from n2ksim.simulation.providers import PROVIDERS
from n2ksim.simulation.simulator import SettingsError, Simulator
from n2ksim.simulation.synthesis import Mode
from n2ksim.simulation.world import Scenario, World
from n2ksim.watchdog import Watchdog


class Bench:
    """A simulator with a clock under control of the test."""

    def __init__(self, database, codec) -> None:
        self.now = 1000.0
        self.events = []
        self.bus = Bus(Fragmenter(database.packet_type), lambda: self.now)
        self.bus.subscribe(self.events.append)
        self.simulator = Simulator(database, codec, self.bus, lambda: self.now)

    def publish(self, message, origin="simulator") -> bool:
        """Publish and wait until the bus is empty again."""
        accepted = self.bus.publish(message, origin)
        self.settle()
        return accepted

    def settle(self) -> None:
        while (delay := self.bus.advance()) < math.inf:
            self.now += delay + 1e-6

    def entry(self, key):
        return self.simulator.catalog.get(key)

    def run(self, seconds: float) -> None:
        end = self.now + seconds
        while self.now < end:
            self.now += self.simulator.advance()

    def count(self, pgn: int) -> int:
        return sum(event.message.pgn == pgn for event in self.events)


@pytest.fixture
def bench(database, codec) -> Bench:
    return Bench(database, codec)


def test_extreme_settings_fill_the_bus_and_no_more(bench):
    bench.simulator.enable_many(None, enabled=True)
    for entry in bench.simulator.catalog:
        if entry.enabled:
            bench.simulator.update_entry(entry, {"interval_ms": 50})
    bench.simulator.start()
    bench.run(2)
    bench.events.clear()
    bench.run(3)
    load = sum(event.bits for event in bench.events) / 3 / BUS_BITS_PER_SECOND
    assert 0.95 < load < 1.02
    assert bench.bus.skipped > 1000


def test_a_silent_simulator_still_listens(bench):
    bench.simulator.start()
    bench.settle()
    bench.simulator.control({"sending": False})
    bench.events.clear()
    data = bytes([0]) + b"\x01" + b"\xff" * 6
    assert bench.bus.publish(Message(127502, 99, data), "server")
    bench.run(2)
    assert bench.simulator.world.switches[0]
    assert [event.message.pgn for event in bench.events] == [127502]
    with pytest.raises(SettingsError, match="off"):
        bench.simulator.send_once(bench.entry("127250:vesselHeading"))


def test_a_flood_of_requests_does_not_become_a_flood_of_answers(bench):
    bench.simulator.enable_many(None, enabled=False)
    request = (126996).to_bytes(3, "little")
    most = 0
    for _ in range(2000):
        bench.bus.publish(Message(59904, 99, request), "server")
        bench.now += 0.002
        bench.bus.advance()
        most = max(most, len(bench.bus._queue))
    # The bus carries about eleven rounds of answers per second.
    assert 200 < bench.count(126996) < 600
    assert most < 1100


def test_both_directions_share_the_cable(bench):
    bench.simulator.start()
    bench.run(3)
    bench.events.clear()
    end = bench.now + 5
    while bench.now < end:
        bench.now += min(bench.simulator.advance(), 0.002)
        for _ in range(10):
            bench.bus.publish(Message(127250, 99, bytes(8), priority=7), "server")
    load = sum(event.bits for event in bench.events) / 5 / BUS_BITS_PER_SECOND
    assert 0.95 < load < 1.02
    assert bench.bus.refused > 1000
    # Only the variation has an even lower priority than the flood.
    variation = bench.entry("127258:magneticVariation")
    assert variation.interval_ms == 1000
    assert bench.bus.skipped <= 5


def test_a_flood_does_not_stop_what_has_a_higher_priority(bench):
    bench.simulator.start()
    bench.run(3)
    bench.events.clear()
    request = Message(59904, 99, (126996).to_bytes(3, "little"))
    position = Message(129025, 99, bytes(8), priority=2)
    end = bench.now + 5
    while bench.now < end:
        bench.now += min(bench.simulator.advance(), 0.002)
        for _ in range(5):
            bench.bus.publish(request, "server")
            bench.bus.publish(position, "server")
    # Ten times per second; its identifier is lower than that of the flood.
    assert bench.count(127250) >= 49


def test_the_state_of_the_bus(bench):
    assert [bench.bus.state(load) for load in (7, 50, 90)] == [
        "calm",
        "busy",
        "overloaded",
    ]
    bench.bus.skip()
    assert bench.bus.state(7) == "overloaded"
    bench.now += 6
    assert bench.bus.state(7) == "calm"


def test_an_overload_names_the_pgns_which_miss_their_turn(bench):
    entry = bench.entry("127258:magneticVariation")
    bench.simulator.start()
    end = bench.now + 5
    while bench.now < end:
        bench.now += min(bench.simulator.advance(), 0.002)
        for _ in range(10):
            bench.bus.publish(Message(127250, 99, bytes(8), priority=7), "server")
    assert bench.simulator.skipping() == [entry]
    assert max(event.delay for event in bench.events) > 0.1


def _flood(bench, seconds):
    """Fill the bus with messages of the highest priority."""
    end = bench.now + seconds
    while bench.now < end:
        bench.now += min(bench.simulator.advance(), 0.002)
        for _ in range(5):
            bench.bus.publish(Message(127250, 99, bytes(8), priority=0), "server")


def test_what_waits_too_long_expires(bench):
    bench.simulator.enable_many(None, enabled=False)
    entry = bench.entry("127258:magneticVariation")
    bench.simulator.update_entry(entry, {"enabled": True, "interval_ms": 1000})
    bench.simulator.start()
    _flood(bench, 20)
    assert bench.count(127258) == 0
    # Only the value which waits now has not expired.
    assert entry.sent in {0, 1}
    bench.events.clear()
    bench.run(3)
    delays = [event.delay for event in bench.events if event.message.pgn == 127258]
    assert 2 <= len(delays) <= 4
    assert max(delays) < 1.2


def test_late_and_fresh_messages_keep_their_order(bench):
    late = [Message(130000 + n, 1, bytes(8), priority=7) for n in range(5)]
    fresh = [Message(130010 + n, 1, bytes(8), priority=6) for n in range(5)]
    for message in late:
        assert bench.bus.publish(message, buffer="late")
    _flood(bench, 0.9)
    for message in reversed(fresh):
        assert bench.bus.publish(message, buffer="fresh")
    _flood(bench, 0.2)
    bench.events.clear()
    bench.settle()
    assert [e.message for e in bench.events if e.message.pgn >= 130000] == fresh


def test_an_address_waits_as_long_as_it_takes(bench):
    bench.simulator.start()
    _flood(bench, 8)
    bench.run(3)
    assert bench.count(60928) == len(list(bench.simulator.devices))


def test_a_server_which_slows_down_loses_nothing_on_a_busy_bus(bench):
    bench.simulator.enable_many(None, enabled=False)
    message = Message(127250, 99, bytes(8), priority=6)
    own = Message(127251, 1, bytes(8), priority=2)
    for _ in range(4000):
        bench.now += 0.002
        # The boat uses more than half of the bus.
        for _ in range(2):
            bench.bus.publish(own, buffer="own")
        while bench.bus.has_room("gateway"):
            bench.bus.publish(message, "server")
        bench.bus.advance()
    assert bench.count(127250) > 3000
    assert bench.bus.refused == 0


def test_an_expired_value_is_named_as_missing(bench):
    entry = bench.entry("127258:magneticVariation")
    bench.simulator.enable_many(None, enabled=False)
    bench.simulator.update_entry(entry, {"enabled": True, "interval_ms": 4000})
    bench.simulator.start()
    _flood(bench, 6)
    assert bench.simulator.skipping() == [entry]


def test_an_expired_message_of_a_server_counts_as_refused(bench):
    bench.simulator.enable_many(None, enabled=False)
    losses = []
    bench.bus.subscribe_to_losses(lambda *loss: losses.append(loss))
    bench.bus.publish(Message(129029, 98, bytes(43), priority=7), "server")
    for _ in range(3000):
        bench.now += 0.002
        for _ in range(5):
            bench.bus.publish(Message(127250, 1, bytes(8), priority=0), buffer="own")
        bench.bus.advance()
    assert losses[0] == ("server", "gateway")
    assert bench.bus.refused == 1
    assert bench.count(129029) == 0


def test_switching_off_while_waiting_is_no_loss(bench):
    bench.simulator.enable_many(None, enabled=False)
    bench.bus.publish(Message(129029, 1, bytes(43), priority=7), buffer="own")
    _flood(bench, 0.5)
    bench.bus.sending = False
    _flood(bench, 1)
    assert not bench.bus.is_waiting("own")
    assert bench.bus.skipped == 0


def test_the_lowest_identifier_goes_first(bench):
    long = Message(129029, 1, bytes(43), priority=6)
    for message in (long, Message(127250, 1, bytes(8), priority=2)):
        assert bench.bus.publish(message)
    assert not bench.events
    # One frame has 131 bits with 64 bits of data, and a tenth for stuffing.
    frame = 131 * 1.1 / BUS_BITS_PER_SECOND
    bench.now += frame * 1.5
    bench.bus.advance()
    assert [event.message.pgn for event in bench.events] == [127250]
    # An urgent message passes between the frames of a long one.
    bench.now += frame * 2
    bench.bus.advance()
    assert bench.bus.publish(Message(127251, 1, bytes(8), priority=2))
    bench.now += frame * 1.5
    bench.bus.advance()
    assert [event.message.pgn for event in bench.events] == [127250, 127251]
    bench.settle()
    assert bench.events[-1].message is long


def test_default_settings_fit_on_the_bus(bench):
    bench.simulator.start()
    bench.run(20)
    assert bench.bus.skipped == 0
    # Everything at once is only too much during the start.
    bench.simulator.enable_many(None, enabled=True)
    bench.run(5)
    skipped = bench.bus.skipped
    assert skipped < 50
    bench.run(60)
    assert bench.bus.skipped == skipped
    assert not bench.simulator.skipping()


def test_a_message_which_does_not_fit_is_refused(bench):
    assert not bench.bus.publish(Message(129029, 9, bytes(300)), "server")


def test_an_infinite_value_is_refused(bench):
    for entry in bench.simulator.catalog:
        for item in entry.definition.fields:
            if item.type == "DYNAMIC_FIELD_KEY":
                with pytest.raises(SettingsError):
                    bench.simulator.update_entry(
                        entry, {"overrides": {item.id: math.inf}}
                    )


def test_watchdog_stops_only_after_a_long_overload():
    stopped = []
    watchdog = Watchdog(lambda: stopped.append(True))
    for percent in [100] * 4 + [1] * 10:
        watchdog.add(percent)
    assert not stopped
    for _ in range(10):
        watchdog.add(90)
    assert stopped
    assert watchdog.tripped


def test_the_catalog_holds_the_whole_database(database):
    assert len(Catalog(database)) == len(list(database)) > 600


def test_every_provider_belongs_to_a_definition(database):
    assert set(PROVIDERS) <= {definition.id for definition in database}


@pytest.mark.parametrize("provider", sorted(PROVIDERS))
def test_every_provider_uses_existing_fields(database, provider):
    definitions = [item for item in database if item.id == provider]
    names = {item.id for item in definitions[0].fields} | {"list1", "sid"}
    # Shared sets of values serve several AIS messages.
    if not provider.startswith("ais") and provider not in {
        "heave",
        "temperature",
        "rudder",
        "vesselSpeedComponents",
        "tripParametersVessel",
    }:
        for values in PROVIDERS[provider](World()):
            assert set(values) <= names


@pytest.mark.parametrize("mode", list(Mode))
def test_every_pgn_can_be_sent_and_received(bench, database, codec, mode):
    simulator = bench.simulator
    fragmenter = Fragmenter(database.packet_type)
    reassembler = Reassembler(database.packet_type)
    for _ in range(300):
        simulator.world.step(0.1)
    for entry in simulator.catalog:
        entry.mode = mode
        messages = simulator.builder.build(entry)
        assert messages, entry.definition.key
        for message in messages:
            frames = fragmenter.split(message)
            result = [reassembler.add(frame) for frame in frames][-1]
            if entry.definition.pgn == PGN_TP_CONTROL and result is None:
                continue  # The announcement of a transfer that never comes.
            assert result is not None, entry.definition.key
            assert result.data == message.data
            assert len(message.data) <= FAST_PACKET_MAX
            found = database.identify(result.pgn, result.data)
            assert found.pgn == entry.definition.pgn
            if mode is Mode.REALISTIC:
                # A sweep may pass the value which marks a more specific variant.
                assert found is entry.definition
            values = codec.decode(entry.definition, result.data)
            data = codec.encode(entry.definition, values)
            assert data[:FAST_PACKET_MAX] == message.data


@pytest.mark.parametrize("mode", list(Mode))
def test_values_stay_within_the_range_of_the_database(bench, codec, mode):
    for entry in bench.simulator.catalog:
        entry.mode = mode
        for message in bench.simulator.builder.build(entry):
            values = codec.decode(entry.definition, message.data)
            for item in entry.definition.fields:
                value = values.get(item.id)
                if item.type != "NUMBER" or value is None or item.match is not None:
                    continue
                low, high = item.limits
                margin = item.resolution
                assert low - margin <= value <= high + margin, (
                    entry.definition.key,
                    item.id,
                )


def test_all_pgns_together_fit_on_a_real_bus(bench, database, codec):
    monitor = Monitor(database, codec, lambda: bench.now)
    bench.bus.subscribe(monitor.handle)
    bench.simulator.enable_many(None, enabled=True)
    bench.simulator.start()
    bench.run(8)
    assert 10 < monitor.statistics()["bus_load"] < 80
    assert BUS_BITS_PER_SECOND == 250_000


@pytest.mark.parametrize(
    ("scenario", "low", "high"),
    [
        (Scenario.MOORED, 0, 0.1),
        (Scenario.ANCHORED, 0, 0.1),
        (Scenario.SAILING, 3, 9),
        (Scenario.MOTORING, 5, 7.5),
    ],
)
def test_speed_fits_the_scenario(scenario, low, high):
    world = World(scenario=scenario)
    for _ in range(3000):
        world.step(0.1)
    assert low <= world.speed_ground / KNOT <= high
    assert world.engine_running is (scenario is Scenario.MOTORING)


def test_boat_turns_the_short_way_to_the_new_heading():
    world = World(scenario=Scenario.MOTORING, heading=math.radians(350))
    world.target_heading = math.radians(20)
    headings = []
    for _ in range(600):
        world.step(0.1)
        headings.append(math.degrees(world.heading))
    assert not any(60 < heading < 300 for heading in headings)
    assert headings[-1] == pytest.approx(20, abs=5)


def test_apparent_wind_comes_from_ahead_when_motoring_in_a_calm():
    world = World(scenario=Scenario.MOTORING, true_wind_speed=0)
    for _ in range(1000):
        world.step(0.1)
    speed, angle = world.apparent_wind
    # Without wind, only the movement over the ground can be felt.
    assert speed == pytest.approx(world.speed_ground)
    assert math.cos(angle) == pytest.approx(math.cos(world.course - world.heading))


def test_a_month_of_simulation_stays_plausible():
    world = World(scenario=Scenario.MOTORING)
    for _ in range(30 * 24 * 60):
        world.step(60)
    assert abs(world.latitude) <= 85
    assert -180 <= world.longitude <= 180
    for level in (world.fuel_level, world.water_level, world.waste_level):
        assert 0 <= level <= 100
    assert 20 <= world.battery_charge <= 100
    assert world.depth >= 1


def test_pgns_are_sent_at_their_own_rate(bench):
    bench.simulator.start()
    bench.run(20)
    assert bench.count(127250) == pytest.approx(200, abs=3)
    assert bench.count(128267) == pytest.approx(20, abs=1)
    # Three tanks, every 2.5 seconds.
    assert bench.count(127505) == pytest.approx(24, abs=3)


def test_pausing_stops_all_traffic(bench):
    bench.simulator.start()
    bench.simulator.control({"sending": False})
    bench.events.clear()
    bench.run(5)
    assert bench.events == []
    bench.simulator.control({"sending": True})
    bench.run(2)
    assert bench.count(60928) == 12
    assert bench.count(127250) > 5


def test_a_delay_gives_no_burst(bench):
    bench.simulator.start()
    bench.run(2)
    bench.events.clear()
    bench.now += 60
    bench.simulator.advance()
    assert bench.count(127250) <= 2


def test_overrides_reach_the_message(bench, codec):
    entry = bench.entry("127508:batteryStatus")
    bench.simulator.update_entry(entry, {"overrides": {"voltage": 10.5}})
    bench.simulator.send_once(entry)
    for event in bench.events:
        values = codec.decode(entry.definition, event.message.data)
        assert values["voltage"] == 10.5


def test_override_of_a_repeated_field(bench, codec):
    entry = bench.entry("127503:acInputStatus")
    changes = {"overrides": {"list1.0.voltage": 207}}
    bench.simulator.update_entry(entry, changes)
    message = bench.simulator.builder.build(entry)[0]
    values = codec.decode(entry.definition, message.data)
    assert values["list1"][0]["voltage"] == 207


@pytest.mark.parametrize(
    "changes",
    [
        {"overrides": {"voltage": 1e9}},
        {"overrides": {"nonsense": 1}},
        {"overrides": {"list1.0.voltage": 1}},
        {"overrides": []},
        {"interval_ms": 1},
        {"interval_ms": "fast"},
        {"interval_ms": True},
        {"mode": "random"},
        {"enabled": 1},
        {"color": "red"},
    ],
)
def test_invalid_settings_change_nothing(bench, changes):
    entry = bench.entry("127508:batteryStatus")
    with pytest.raises(SettingsError):
        bench.simulator.update_entry(entry, {"enabled": False, **changes})
    assert entry.settings() == {}
    assert entry.enabled


def test_network_management_is_never_sent_periodically(bench):
    bench.simulator.enable_many(None, enabled=True)
    entries = [e for e in bench.simulator.catalog if e.category is Category.PROTOCOL]
    assert len(entries) > 10
    assert not any(entry.enabled for entry in entries)
    with pytest.raises(SettingsError):
        bench.simulator.update_entry(entries[0], {"enabled": True})


def test_settings_survive_a_restart(bench, database, codec):
    entry = bench.entry("127508:batteryStatus")
    changes = {"interval_ms": 700, "mode": "sweep", "overrides": {"instance": 3}}
    bench.simulator.update_entry(entry, changes)
    bench.simulator.control({"scenario": "anchored", "wind_speed": 25})
    state = bench.simulator.export_state()

    other = Bench(database, codec)
    other.simulator.import_state(state)
    assert other.simulator.export_state() == state


def test_damaged_state_is_skipped(bench):
    bench.simulator.import_state(
        {
            "controls": {"scenario": "flying", "depth": 12, "sending": "yes"},
            "entries": {"1:gone": {}, "127508:batteryStatus": {"interval_ms": 0}},
        }
    )
    assert bench.simulator.controls()["depth"] == 12
    assert bench.simulator.controls()["sending"] is True
    bench.simulator.import_state({"controls": 3, "entries": []})


def test_control_is_all_or_nothing(bench):
    before = bench.simulator.controls()
    for wrong in ({"depth": -1}, {"switches": [True]}, {"color": 1}, {"profile": []}):
        with pytest.raises(SettingsError):
            bench.simulator.control({"scenario": "moored", **wrong})
    assert bench.simulator.controls() == before


def _names(database, codec, events):
    definition = database.get("60928:isoAddressClaim")
    return {
        e.message.source: codec.decode(definition, e.message.data)["manufacturerCode"]
        for e in events
        if e.message.pgn == 60928
    }


def test_example_boat_sends_only_what_its_sensors_measure(bench, database, codec):
    bench.simulator.start()
    bench.simulator.control({"profile": "example_boat"})
    bench.events.clear()
    bench.run(70)
    network = {60928, 126993}
    sent = {(e.message.pgn, e.message.source) for e in bench.events}
    # Heel and trim come from two devices, as on board.
    assert (127257, 52) in sent
    sent.remove((127257, 52))
    # So does the position: the AIS transceiver has its own GPS.
    for pgn in (126992, 129025, 129026, 129029):
        assert (pgn, 58) in sent
        sent.remove((pgn, 58))
    assert {pgn: source for pgn, source in sent if pgn not in network} == {
        127257: 50,
        128259: 50,
        128267: 50,
        128275: 50,
        130310: 50,
        130311: 50,
        130312: 50,
        130316: 50,
        130306: 51,
        127250: 52,
        127251: 52,
        127245: 52,
        126992: 56,
        129025: 56,
        129026: 56,
        129029: 56,
        129539: 56,
        129540: 56,
        129038: 58,
        129039: 58,
        129040: 58,
        129794: 58,
        129809: 58,
        129810: 58,
    }
    wind = database.get("130306:windData")
    references = {
        codec.decode(wind, e.message.data)["reference"]
        for e in bench.events
        if e.message.pgn == 130306
    }
    assert references == {2}
    beating = {e.message.source for e in bench.events if e.message.pgn == 126993}
    assert beating == {50, 51, 56, 58}


def test_example_boat_follows_the_data_sheet_of_the_dst810(bench, database, codec):
    bench.simulator.control({"profile": "example_boat"})
    bench.simulator.start()
    bench.run(3)
    bench.events.clear()
    bench.run(10)
    for source in (50, 52):
        attitudes = [
            e
            for e in bench.events
            if (e.message.pgn, e.message.source) == (127257, source)
        ]
        assert len(attitudes) == pytest.approx(100, abs=2)
    assert bench.count(128259) == pytest.approx(50, abs=2)
    assert bench.count(128267) == pytest.approx(10, abs=1)
    values = {
        e.message.pgn: codec.decode(
            database.identify(e.message.pgn, e.message.data), e.message.data
        )
        for e in bench.events
    }
    water = pytest.approx(bench.simulator.world.water_temperature, abs=0.2)
    assert values[127257]["yaw"] is None
    assert values[127257]["roll"] is not None
    assert values[128259]["speedGroundReferenced"] is None
    assert values[130310]["waterTemperature"] == water
    assert values[130310]["atmosphericPressure"] is None
    assert values[130311]["temperature"] == water
    assert values[130311]["temperatureSource"] == 0
    assert values[130311]["humidity"] is None
    assert values[130312]["actualTemperature"] == water
    assert values[130316]["temperature"] == water


@pytest.mark.parametrize("address", [53, 55, 57])
def test_example_boat_some_devices_send_only_network_management(bench, address):
    bench.simulator.control({"profile": "example_boat"})
    bench.simulator.start()
    bench.run(70)
    sent = {e.message.pgn for e in bench.events if e.message.source == address}
    assert 60928 in sent
    assert sent <= {59392, 59904, 60928, 126208, 126464, 126996}


def test_change_of_profile_keeps_a_chosen_interval(bench):
    speed = bench.entry("128259:speed")
    attitude = bench.entry("127257:attitude")
    bench.simulator.update_entry(speed, {"interval_ms": 700})
    bench.simulator.control({"profile": "example_boat"})
    assert (speed.interval_ms, attitude.interval_ms) == (700, 100)
    bench.simulator.control({"profile": "complete"})
    assert (speed.interval_ms, attitude.interval_ms) == (700, 1000)


def test_devices_of_a_profile_introduce_themselves(bench, database, codec):
    bench.simulator.control({"profile": "example_boat"})
    bench.settle()
    names = _names(database, codec, bench.events)
    assert names == {
        50: 135,
        51: 229,
        52: 229,
        53: 229,
        55: 229,
        56: 381,
        57: 717,
        58: 1851,
    }


@pytest.mark.parametrize("name", ["complete", "example_boat"])
def test_profile_refers_to_its_own_devices(database, name):
    boat = Boat.default(Catalog(database))
    profile = COMPLETE if name == "complete" else boat.profile
    keys = {device.key for device in profile.devices}
    assert {*profile.by_pgn.values(), *profile.by_category.values()} <= keys
    assert {key for senders in profile.senders.values() for key in senders} <= keys
    assert {key for key, _ in profile.measurements} <= keys
    assert profile.fallback in keys
    assert profile.enabled <= {definition.id for definition in database}
    assert len({device.address for device in profile.devices}) == len(keys)


def test_change_of_profile_keeps_fixed_values(bench, database, codec):
    entry = bench.entry("128267:waterDepth")
    bench.simulator.update_entry(entry, {"overrides": {"depth": 1.5}})
    bench.simulator.control({"profile": "example_boat"})
    assert entry.overrides == {"depth": 1.5}
    engine = bench.entry("127488:engineParametersRapidUpdate")
    bench.simulator.update_entry(engine, {"enabled": True})
    state = bench.simulator.export_state()
    other = Bench(database, codec)
    other.simulator.import_state(state)
    assert other.simulator.export_state() == state
    assert len(list(other.simulator.devices)) == 8


# -- Network management ---------------------------------------------------


def _request(pgn: int, destination: int = 255) -> Message:
    return Message(59904, 254, pgn.to_bytes(3, "little"), destination)


def test_every_device_answers_a_global_request(bench, codec, database):
    for pgn in (60928, 126996, 126998):
        bench.events.clear()
        bench.publish(_request(pgn), "client")
        assert bench.count(pgn) == 12
    definition = database.get("126996:productInformation")
    bench.events.clear()
    bench.publish(_request(126996, 35), "client")
    answer = bench.events[1].message
    assert answer.source == 35
    values = codec.decode(definition, answer.data)
    assert values["modelId"] == "SIM GNSS"
    assert values["nmea2000Version"] == 2.1


def test_unknown_request_to_one_device_is_refused(bench):
    bench.publish(_request(130000), "client")
    assert bench.count(59392) == 0
    bench.publish(_request(130000, 35), "client")
    assert bench.count(59392) == 1


def test_pgn_list_names_what_the_device_sends(bench, codec, database):
    bench.publish(_request(126464, 36), "client")
    messages = [e.message for e in bench.events if e.message.pgn == 126464]
    definition = database.get("126464:pgnListTransmitAndReceive")
    values = codec.decode(definition, messages[0].data)
    assert values["functionCode"] == 0
    assert {"pgn": 127250} in values["list1"]


def test_names_are_unique(bench):
    names = {device.name for device in bench.simulator.devices}
    assert len(names) == 12


def test_device_with_the_lower_name_keeps_its_address(bench):
    bench.publish(Message(60928, 35, b"\xff" * 8), "client")
    assert bench.simulator.devices.by_address(35).key == "gnss"
    assert [e.message.source for e in bench.events[1:] or bench.events[:1]] == [35]


def test_device_with_the_higher_name_moves(bench):
    bench.publish(Message(60928, 0, bytes(8)), "client")
    bench.publish(Message(60928, 35, bytes(8)), "client")
    device = next(item for item in bench.simulator.devices if item.key == "gnss")
    assert device.address == 1
    entry = bench.entry("129025:positionRapidUpdate")
    assert bench.simulator.builder.build(entry)[0].source == 1


def test_a_device_without_an_address_is_silent_and_tries_again(bench):
    manager = bench.simulator.network
    for address in range(254):
        manager.handle(Message(60928, address, bytes(8)))
    assert not any(device.online for device in bench.simulator.devices)
    bench.settle()
    bench.events.clear()
    bench.run(3)
    assert not bench.events
    manager.announce()
    bench.settle()
    addresses = {device.address for device in bench.simulator.devices}
    assert len(addresses) == 12
    assert 254 not in addresses


def test_the_time_of_a_message_is_when_it_passes(bench):
    # Offered from the lowest to the highest priority: they pass the other way round.
    for priority in range(7, -1, -1):
        bench.bus.publish(Message(127250, 1, bytes(8), priority=priority))
    bench.settle()
    assert [event.message.priority for event in bench.events] == list(range(8))
    times = [event.timestamp for event in bench.events]
    assert times == sorted(times)


def test_switches_follow_a_command(bench, codec, database):
    definition = database.get("127502:switchBankControl")
    data = codec.encode(definition, {"instance": 0, "switch2": 1, "switch3": 0})
    bench.simulator.world.switches[4] = True
    bench.publish(Message(127502, 100, data), "client")
    assert bench.simulator.world.switches[:5] == [False, True, False, False, True]
    assert bench.count(127501) == 1
    # Another switch bank is none of our business.
    data = codec.encode(definition, {"instance": 1, "switch1": 1})
    bench.publish(Message(127502, 100, data), "client")
    assert bench.simulator.world.switches[0] is False


def _wind_turns(world, count, seconds):
    """Return how far the wind is from its average, after every step."""
    turns = []
    for _ in range(count):
        world.step(seconds)
        turn = math.degrees(world.wind_direction - world.true_wind_direction)
        turns.append((turn + 180) % 360 - 180)
    return turns


def test_wind_turns_at_random_around_its_average():
    turns = _wind_turns(World(), 40_000, 1)
    assert statistics.mean(turns) == pytest.approx(0, abs=1)
    assert 3.5 < statistics.pstdev(turns) < 6
    assert max(map(abs, turns)) <= 15.001
    # A wave would look like itself again after its period.
    for lag in range(600, 3600, 150):
        assert abs(statistics.correlation(turns[:-lag], turns[lag:])) < 0.35
    # Another seed gives another wind; the same one repeats it.
    assert _wind_turns(World(), 50, 1) == turns[:50]
    assert _wind_turns(World(seed=2), 50, 1) != turns[:50]


def test_wind_does_not_depend_on_the_length_of_the_steps():
    spreads = [
        statistics.pstdev(_wind_turns(World(), 20_000, seconds)) for seconds in (0.5, 2)
    ]
    assert spreads[0] == pytest.approx(spreads[1], rel=0.35)
