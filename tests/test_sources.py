"""Every value on the page tells where it comes from."""

from aiohttp.test_utils import TestClient, TestServer
import pytest

from n2ksim.simulation.sources import _CARRIERS
from n2ksim.simulation.traffic import Traffic
from n2ksim.simulation.world import Conditions


@pytest.fixture
async def simulator(application):
    application.simulator.control(
        {"profile": "example_boat", "real_surroundings": False, "real_ais": False}
    )
    return application.simulator


@pytest.fixture
async def client(application):
    async with TestClient(TestServer(application.web.app)) as test_client:
        yield test_client


def sent(simulator):
    return {name: item["sent"] for name, item in simulator.sources.values().items()}


async def test_example_boat_sends_only_what_its_instruments_measure(simulator):
    found = sent(simulator)
    silent = {name for name, models in found.items() if not models}
    assert silent == {
        "wind_true",
        "current",
        "polar_speed",
        "performance_now",
        "chart_depth",
        "tide",
        "waves",
        "engine",
        "engine_temperature",
        "battery",
        "fuel",
        "water",
        "air_temperature",
        "pressure",
        "switches",
    }
    assert found["wind_apparent"] == ["SIM Garmin GND 10"]
    assert found["water_temperature"] == ["SIM Airmar DST810"]
    assert found["position"] == ["SIM B&G Vulcan 9", "SIM Raymarine AIS700"]


async def test_all_equipment_sends_everything_which_can_be_sent(simulator):
    simulator.control({"profile": "complete"})
    found = sent(simulator)
    assert all(found[name] for name, carriers in _CARRIERS.items() if carriers)


async def test_carriers_exist(simulator):
    fields = {
        entry.definition.id: {item.id for item in entry.definition.fields}
        for entry in simulator.catalog
    }
    for carriers in _CARRIERS.values():
        for carrier in carriers:
            assert carrier.field in fields[carrier.definition]
            assert carrier.selector in {None, *fields[carrier.definition]}


async def test_source_follows_the_instruments_and_the_pgns(simulator):
    boat = simulator.boat.data
    engine = {
        "model": "Engine",
        "pgns": [{"pgn": "127488:engineParametersRapidUpdate"}],
    }
    simulator.set_boat(boat | {"instruments": [*boat["instruments"], engine]})
    assert sent(simulator)["engine"] == ["SIM Engine"]
    entry = simulator.catalog.get("127488:engineParametersRapidUpdate")
    simulator.update_entry(entry, {"enabled": False})
    assert sent(simulator)["engine"] == []


async def test_live_data_is_marked(simulator):
    world = simulator.world
    assert not any(item["internet"] for item in simulator.sources.values().values())
    world.conditions = Conditions(wind_speed=5, water_temperature=280)
    world.traffic = Traffic()
    live = {n for n, i in simulator.sources.values().items() if i["internet"]}
    assert live == {"wind_true", "wind_apparent", "water_temperature", "vessels"}
    message = simulator.sources.message
    assert message("windData", 51) == {"sent": ["SIM Garmin GND 10"], "internet": True}
    assert message("aisClassAPositionReport", 58)["internet"]
    assert not message("vesselHeading", 52)["internet"]
    # This device measures the water, not the air.
    world.conditions = Conditions(air_temperature=280)
    assert not message("temperature", 50)["internet"]
    assert message("windData", 200) == {"sent": [], "internet": False}


async def test_page_gets_the_source_of_messages(application, simulator, client):
    assert set(application.web.status()["sources"]) == set(_CARRIERS)
    simulator.send_once(simulator.catalog.get("127245:rudder"))
    for path in ("streams", "history"):
        rows = await (await client.get(f"/api/{path}")).json()
        senders = [row["sent"] for row in rows if row["pgn"] == 127245]
        assert senders
        assert all(models == ["SIM Garmin Reactor 40"] for models in senders)
