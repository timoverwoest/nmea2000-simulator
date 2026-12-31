"""What servers and apps send is shown with the boat, and changes nothing."""

import math

import pytest

from n2ksim.bus import SIMULATOR, BusEvent
from n2ksim.protocol.message import Message
from n2ksim.simulation.providers import PROVIDERS
from n2ksim.simulation.received import _READERS, Received
from n2ksim.simulation.sources import _CARRIERS
from n2ksim.simulation.world import World

SIGNAL_K = 1


class Setup:
    """A receiver with a boat and a clock of its own."""

    def __init__(self, database, codec):
        self.now = 100.0
        self.world = World()
        self.world.step(0.1)
        self.codec = codec
        self.definitions = {item.id: item for item in database}
        self.received = Received(database, codec, self.world, lambda: self.now)

    def hear(self, name, values, source=SIGNAL_K, origin="server2-1"):
        definition = self.definitions[name]
        data = self.codec.encode(definition, values)
        self.received.handle(
            BusEvent(Message(definition.pgn, source, data), [], origin)
        )

    def value(self, tile):
        return [item["values"] for item in self.received.values().get(tile, [])]


@pytest.fixture
def setup(database, codec):
    return Setup(database, codec)


async def test_received_values_equal_those_of_the_page(setup, application):
    """Every message gives the value which the simulator itself put in it."""
    setup.world = application.simulator.world
    setup.received._world = setup.world
    setup.world.engine_rpm = 1800
    for name in _READERS:
        for values in PROVIDERS.get(name, lambda _: [])(setup.world):
            setup.hear(name, values)
    boat = application.web.status()["boat"]
    found = setup.received.values()
    # Without AIS, the panel, and what nothing on the network tells.
    silent = {"vessels", "switches", "polar_speed", "performance_now"}
    silent |= {"chart_depth", "tide", "waves"}
    assert set(found) == set(_CARRIERS) - silent
    for tile, senders in found.items():
        for name, value in senders[0]["values"].items():
            if "angle" in name or name in {"heading", "course", "current_set"}:
                assert abs((value - boat[name] + 180) % 360 - 180) < 3, name
            else:
                assert value == pytest.approx(boat[name], abs=0.5, rel=0.01), tile


def test_true_wind_from_the_north_becomes_an_angle_from_the_bow(setup):
    setup.world.heading = math.radians(300)
    values = {"windSpeed": 5.3, "windAngle": 3.54, "reference": 0}
    setup.hear("windData", values)
    (wind,) = setup.value("wind_true")
    assert wind["wind_angle_true"] == pytest.approx(math.degrees(3.54) + 60, abs=0.1)
    assert wind["wind_speed_true"] == pytest.approx(10.3, abs=0.1)
    # A reference which does not exist says nothing.
    setup.hear("windData", values | {"reference": 6}, source=9)
    assert len(setup.value("wind_true")) == 1


def test_true_wind_from_the_bow_wins(setup):
    setup.world.heading = math.radians(270)
    bow = {"windSpeed": 10, "windAngle": 5.5, "reference": 3}
    north = {"windSpeed": 9, "windAngle": 3.8, "reference": 0}
    for order in ((bow, north), (north, bow)):
        for values in order:
            setup.hear("windData", values)
        (wind,) = setup.value("wind_true")
        assert wind["wind_angle_true"] == pytest.approx(math.degrees(5.5), abs=0.1)
        assert wind["wind_speed_true"] == pytest.approx(19.4, abs=0.1)
    assert "wind_north" not in setup.received.values()
    # Another sender which only knows the direction still counts.
    setup.hear("windData", north, source=9)
    assert len(setup.value("wind_true")) == 2
    # And so does this one, once it stops telling the angle.
    setup.now += 6
    setup.hear("windData", north)
    setup.now += 6
    (wind,) = setup.value("wind_true")
    assert wind["wind_angle_true"] == pytest.approx(math.degrees(3.8) + 90, abs=0.1)


@pytest.mark.parametrize(
    ("key", "tile"),
    [(53, "optimum_wind_angle"), (83, "target_wind_angle"), (157, "mast_wind_angle")],
)
@pytest.mark.parametrize("angle", [-41.9, 41.9, -170, 170, 0])
def test_angle_of_signal_k_to_port(setup, key, tile, angle):
    # What a sender puts in 16 bits with a sign.
    raw = round(math.radians(angle) * 1e4) % 65536 / 1e4
    entries = [{"key": key, "length": 2, "value": raw}]
    values = {"manufacturerCode": 381, "industryCode": 4, "list1": entries}
    setup.hear("bGKeyValueData", values)
    assert setup.value(tile)[0][tile] == pytest.approx(angle % 360, abs=0.01)


def test_performance_of_signal_k(setup):
    keys = {126: 3.98, 124: 95.9, 125: 3.33, 127: 655.06, 89: 3.54, 336: 3.66}
    entries = [{"key": key, "length": 2, "value": v} for key, v in keys.items()]
    values = {"manufacturerCode": 381, "industryCode": 4, "list1": entries}
    setup.hear("bGKeyValueData", values)
    assert setup.value("polar_speed")[0]["polar_speed"] == pytest.approx(7.74, abs=0.01)
    assert setup.value("performance_now")[0]["performance"] == pytest.approx(95.9)
    assert setup.value("target_speed")[0]["target_speed"] == pytest.approx(
        6.47, abs=0.01
    )
    # Sailing away from the wind is a negative speed.
    assert setup.value("vmg")[0]["vmg"] == pytest.approx(-0.58, abs=0.01)
    # This key means different things for different senders.
    assert not setup.value("wind_true")


def test_senders_stay_apart_and_disappear(setup):
    setup.hear("rudder", {"position": 0.1}, source=7)
    setup.now += 6
    setup.hear("rudder", {"position": -0.1}, source=3)
    assert [item["address"] for item in setup.received.values()["rudder"]] == [3, 7]
    setup.now += 6
    assert [item["address"] for item in setup.received.values()["rudder"]] == [3]
    setup.now += 6
    assert setup.received.values() == {}
    assert not setup.received._values


def test_only_messages_from_outside_count(setup):
    setup.hear("rudder", {"position": 0.1}, origin=SIMULATOR)
    setup.hear("rudder", {"position": None})
    setup.hear("heave", {"heave": 1})
    setup.hear("fluidLevel", {"instance": 3, "type": 0, "level": 50})
    assert setup.received.values() == {}


async def test_page_gets_received_values(application, codec):
    simulator = application.simulator
    definition = simulator.catalog.get("127245:rudder").definition
    message = Message(127245, SIGNAL_K, codec.encode(definition, {"position": 0.2}))
    simulator.received.handle(BusEvent(message, [], "server2-1"))
    (item,) = application.web.status()["received"]["rudder"]
    assert item["address"] == SIGNAL_K
    assert item["values"]["rudder"] == pytest.approx(math.degrees(0.2), abs=0.01)
    assert simulator.world.rudder != pytest.approx(0.2)
