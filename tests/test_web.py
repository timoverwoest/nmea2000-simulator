"""The API, the storage and the options."""

import asyncio
import json
from pathlib import Path
import re

from aiohttp import WSServerHandshakeError
from aiohttp.test_utils import TestClient, TestServer
import pytest
import yaml

from n2ksim import __version__
from n2ksim.application import Application, Ports
from n2ksim.bus import BusEvent
from n2ksim.config import ConfigError, Options
from n2ksim.protocol.message import Message
from n2ksim.web.server import STATIC

APP = Path(__file__).parent.parent / "nmea2000_simulator"
YACHT = {"format": "nmea2000-simulator-yacht", "version": 1}


@pytest.fixture
async def client(application):
    async with TestClient(TestServer(application.web.app)) as test_client:
        yield test_client


async def test_catalog_and_details(client):
    catalog = await (await client.get("/api/catalog")).json()
    info = await (await client.get("/api/info")).json()
    assert len(catalog) == info["definitions"] > 600
    details = await (await client.get("/api/catalog/127250:vesselHeading")).json()
    reference = next(f for f in details["fields"] if f["path"] == "reference")
    assert reference["text"] == "Magnetic"
    assert {"value": 0, "name": "True"} in reference["options"]


async def test_every_pgn_has_details(client, application):
    for entry in application.simulator.catalog:
        response = await client.get(f"/api/catalog/{entry.definition.key}")
        assert response.status == 200, entry.definition.key


async def test_change_and_send_a_pgn(client, application):
    path = "/api/catalog/127508:batteryStatus"
    response = await client.patch(path, json={"overrides": {"voltage": 11.1}})
    assert response.status == 200
    response = await client.post(f"{path}/send")
    assert await response.json() == {"messages": 2}
    assert application.simulator.export_state()["entries"]


@pytest.mark.parametrize(
    ("method", "path", "body", "status"),
    [
        ("PATCH", "catalog/127508:batteryStatus", {"interval_ms": 1}, 400),
        ("PATCH", "catalog/127508:batteryStatus", [], 400),
        ("PATCH", "catalog/1:nothing", {}, 404),
        ("POST", "catalog", {"action": "explode"}, 400),
        ("POST", "catalog", {"action": "enable", "category": []}, 400),
        ("PATCH", "controls", {"scenario": "flying"}, 400),
        ("POST", "raw", {"pgn": 127250, "data": "xyz"}, 400),
        ("POST", "raw", {"pgn": 127250, "data": "00" * 9}, 400),
        ("POST", "raw", {"pgn": 59905, "data": "00"}, 400),
        ("POST", "raw", {"pgn": True, "data": "00"}, 400),
        ("PATCH", "controls", {"steering": "wild"}, 400),
        ("PATCH", "controls", {"rudder_angle": 36}, 400),
        ("PATCH", "controls", {"heading_variation": -1}, 400),
        ("PUT", "boat", {"instruments": []}, 400),
        ("PUT", "boat", [], 400),
        ("PUT", "yacht", {"errors": {}}, 400),
        ("PUT", "yacht", {**YACHT, "design": {"length": 500}}, 400),
        ("PUT", "yacht", {**YACHT, "polar": "twa"}, 400),
        ("GET", "tiles/map/2/0/0", None, 404),
        ("GET", "tiles/map/5/32/0", None, 404),
        ("GET", "tiles/other/5/0/0", None, 404),
        # The tests have no internet.
        ("GET", "tiles/map/5/0/0", None, 503),
        ("PATCH", "gateway/servers/4", {"enabled": True}, 404),
        ("PATCH", "gateway/servers/1", {"protocol": "seatalk"}, 400),
        ("PATCH", "gateway/servers/1", {"direction": "both"}, 400),
        ("PATCH", "gateway/servers/2", {"max_clients": 0}, 400),
        ("PATCH", "gateway/servers/2", {"enabled": 1}, 400),
        ("PATCH", "gateway/servers/2", {"port": 1}, 400),
        ("PATCH", "gateway/udp", {"protocol": "ebyte"}, 400),
        ("PATCH", "gateway/udp", {"targets": "boat:2000"}, 400),
        ("PATCH", "gateway/udp", {"targets": ["boat"]}, 400),
        ("PATCH", "gateway/udp", {"targets": ["boat:0"]}, 400),
        ("PATCH", "gateway/udp", {"targets": [":2000"]}, 400),
        ("GET", "history?after=x", None, 400),
        ("GET", "streams/x", None, 404),
        ("GET", "streams/999999", None, 404),
    ],
)
async def test_invalid_requests_get_a_readable_answer(
    client, method, path, body, status
):
    response = await client.request(method, f"/api/{path}", json=body)
    assert response.status == status
    assert (await response.json())["error"]


async def test_raw_message_shows_up_in_the_history(client):
    body = {"pgn": 130000, "data": "01 02", "source": 99}
    assert (await client.post("/api/raw", json=body)).status == 200
    # The message first has to pass over the bus.
    await asyncio.sleep(0.3)
    history = await (await client.get("/api/history")).json()
    assert any(item["pgn"] == 130000 for item in history)
    streams = await (await client.get("/api/streams")).json()
    stream = next(item for item in streams if item["pgn"] == 130000)
    details = await (await client.get(f"/api/streams/{stream['id']}")).json()
    assert details["fields"]


async def test_lists_hold_readable_values(client, application):
    entry = application.simulator.catalog.get("127245:rudder")
    application.simulator.update_entry(entry, {"overrides": {"position": 0.1}})
    application.simulator.send_once(entry)
    await asyncio.sleep(0.3)
    for path in ("/api/streams", "/api/history"):
        items = await (await client.get(path)).json()
        rudder = [item for item in items if item["pgn"] == 127245][-1]
        assert ["Position", 0.1, "rad", None] in rudder["values"]
    item = next(item for item in items if item["pgn"] == 60928)
    assert ["Manufacturer Code", 999, None, "Signal K"] in item["values"]


async def test_history_is_complete_and_survives_a_restart(client, application):
    application.simulator.control({"sending": False, "receiving": False})
    application.monitor.clear()
    for number in range(500):
        message = Message(130000, number % 250, b"\0")
        application.monitor.handle(BusEvent(message, [], "client"))
    history = await (await client.get("/api/history")).json()
    assert len(history) == 500
    newest = history[-1]["id"]
    assert await (await client.get(f"/api/history?after={newest}")).json() == []
    # A page of before the restart asks for a number which does not exist yet.
    history = await (await client.get(f"/api/history?after={newest + 9999}")).json()
    assert len(history) == 500


async def test_settings_are_saved_when_stopping_fails(tmp_path, monkeypatch):
    app = Application(tmp_path, ports=Ports(0, 0, 0, 0, 0), host="127.0.0.1")
    ready = asyncio.Event()
    task = asyncio.create_task(app.run(ready.set))
    await asyncio.wait_for(ready.wait(), 5)

    stop = app.web.stop

    async def broken():
        await stop()
        raise OSError("The port is gone")

    monkeypatch.setattr(app.web, "stop", broken)
    app.simulator.control({"scenario": "moored"})
    app.store.schedule()
    task.cancel()
    await asyncio.gather(task, return_exceptions=True)
    assert "moored" in (tmp_path / "state.json").read_text(encoding="utf-8")
    assert not any(server.clients for server in app.gateway.servers)


async def test_gateway_can_be_changed_and_reset(client, application):
    path = "/api/gateway/servers/3"
    body = {"enabled": True, "protocol": "n2k_ascii"}
    answer = await (await client.patch(path, json=body)).json()
    assert answer["servers"][2]["open"]
    _, writer = await asyncio.open_connection("127.0.0.1", answer["servers"][2]["port"])
    body = {"enabled": True, "targets": ["localhost:2000", "localhost:2000"]}
    answer = await (await client.patch("/api/gateway/udp", json=body)).json()
    assert answer["udp"]["targets"] == ["localhost:2000"]
    assert answer["udp"]["open"]
    answer = await (await client.post("/api/gateway/reset")).json()
    assert [server["open"] for server in answer["servers"]] == [True, True, False]
    assert not answer["udp"]["open"]
    writer.close()


async def test_live_status(client):
    async with client.ws_connect("/api/live") as socket:
        status = await socket.receive_json(timeout=5)
    assert status["controls"]["scenario"] == "sailing"
    assert len(status["devices"]) == 12
    # What the 3D view needs.
    assert status["boat"]["activity"] == "sailing"
    assert {"heel", "wave_direction"} <= set(status["boat"])
    json.dumps(status, allow_nan=False)


async def test_overload_switches_the_traffic_off_until_the_user_acts(
    client, application
):
    application.watchdog.tripped = True
    application.watchdog._stop_traffic()
    status = application.web.status()
    assert status["protection"]["tripped"]
    assert not status["controls"]["sending"]
    assert not status["controls"]["receiving"]
    response = await client.post("/api/raw", json={"pgn": 130000, "data": "01"})
    assert response.status == 400
    await client.patch("/api/controls", json={"sending": True})
    status = application.web.status()
    assert not status["protection"]["tripped"]
    assert status["controls"]["sending"]
    assert not status["controls"]["receiving"]


async def test_a_new_installation_is_silent(tmp_path):
    app = Application(tmp_path, ports=Ports(0, 0, 0, 0, 0), host="127.0.0.1")
    assert not app.bus.sending
    assert not app.bus.receiving


async def test_only_home_assistant_gets_in(tmp_path):
    ports = Ports(0, 0, 0, 0, 0)
    app = Application(tmp_path, ports=ports, host="127.0.0.1")
    async with TestClient(TestServer(app.web.app)) as client:
        assert (await client.get("/")).status == 403
        assert (await client.get("/api/info")).status == 403


async def test_a_form_of_another_website_is_refused(client):
    response = await client.post("/api/raw", data={"pgn": "1"})
    assert response.status == 415


async def test_page_works_behind_a_changing_path(client):
    response = await client.get("/")
    page = await response.text()
    assert "default-src 'self'" in response.headers["Content-Security-Policy"]
    # Ingress adds a prefix, so an address may not start with a slash.
    assert not re.search(r'(?:src|href)="/', page)
    for script in (STATIC / "js").glob("*.js"):
        text = script.read_text(encoding="utf-8")
        assert not re.search(r'["`]/(?:api|static)', text), script.name
        assert "innerHTML" not in text
        assert (await client.get(f"/static/js/{script.name}")).status == 200


async def test_boat_can_be_changed_exported_and_restored(client, application):
    answer = await (await client.get("/api/boat")).json()
    assert not answer["changed"]
    boat = answer["boat"]
    boat["instruments"][1]["enabled"] = False
    assert (await client.put("/api/boat", json=boat)).status == 200
    response = await client.get("/api/boat/file")
    assert "attachment" in response.headers["Content-Disposition"]
    assert await response.json() == boat
    assert (await (await client.get("/api/boat")).json())["changed"]
    assert application.simulator.export_state()["boat"] == boat
    await client.delete("/api/boat")
    assert not (await (await client.get("/api/boat")).json())["changed"]


async def test_yacht_can_be_changed_exported_and_restored(client, application):
    answer = await (await client.get("/api/yacht")).json()
    assert not answer["changed"]
    assert answer["yacht"]["design"]["displacement"] == 5870
    assert answer["polar"]["name"] is None
    assert len(answer["polar"]["speeds"]) == len(answer["polar"]["angles"])
    table = "twa/tws;6;10\n0;0;0\n90;5;7\n180;3;5\n"
    changed = {
        **YACHT,
        "design": {"displacement": 7000},
        "errors": {"log": {"enabled": True, "percent": 10}},
        "polar": {"name": "mine", "text": table},
    }
    assert (await client.put("/api/yacht", json=changed)).status == 200
    response = await client.get("/api/yacht/file")
    assert "attachment" in response.headers["Content-Disposition"]
    exported = await response.json()
    assert exported["polar"] == changed["polar"]
    assert exported["design"]["displacement"] == 7000
    assert exported["errors"]["log"]["percent"] == 10
    async with client.ws_connect("/api/live") as socket:
        status = await socket.receive_json(timeout=5)
    assert list(status["measured"]) == ["speed_water"]
    # Settings from the page leave the polar diagram alone; null removes it.
    assert (await client.put("/api/yacht", json=YACHT)).status == 200
    assert application.simulator.world.polar.name == "mine"
    assert (await client.put("/api/yacht", json=exported)).status == 200
    await client.delete("/api/yacht")
    assert not (await (await client.get("/api/yacht")).json())["changed"]
    assert application.simulator.world.polar.name == "mine"
    await client.put("/api/yacht", json={**YACHT, "polar": None})
    assert application.simulator.world.polar is None


async def test_other_websites_can_not_change_or_follow_anything(client):
    other = {"Sec-Fetch-Site": "cross-site"}
    for method, path in (("DELETE", "yacht"), ("POST", "gateway/reset")):
        response = await client.request(method, f"/api/{path}", headers=other)
        assert response.status == 403
        own = {"Sec-Fetch-Site": "same-origin"}
        assert (await client.request(method, f"/api/{path}", headers=own)).ok
    with pytest.raises(WSServerHandshakeError):
        await client.ws_connect("/api/live", headers=other)
    assert (await client.get("/api/info", headers=other)).ok


async def test_json_with_endless_brackets_is_refused(client):
    response = await client.put(
        "/api/yacht",
        data="[" * 200_000,
        headers={"Content-Type": "application/json"},
    )
    assert response.status == 400
    assert "levels" in (await response.json())["error"]


async def test_every_setting_of_the_yacht_has_a_text(client):
    limits = (await (await client.get("/api/yacht")).json())["limits"]
    text = (STATIC / "js" / "i18n.js").read_text(encoding="utf-8")
    known = set(re.findall(r"^    (\w+):", text, re.MULTILINE))
    names = {f"design_{name}" for name in limits["design"]}
    names |= {f"shape_{name}" for name in limits["shape"]}
    names |= {
        f"shape_{name}_hint"
        for name, limit in limits["shape"].items()
        if "columns" in limit
    }
    names |= {
        f"{part}_{name}_{choice}"
        for part in ("design", "shape")
        for name, limit in limits[part].items()
        for choice in limit.get("choices", [])
    }
    for error, settings in limits["errors"].items():
        names |= {f"error_{error}", f"error_{error}_hint"}
        names |= {f"setting_{name}" for name in settings}
    assert names <= known


async def test_map_shows_the_vessels(client):
    ships = await (await client.get("/api/ships")).json()
    assert len(ships) == 4
    assert {"name", "latitude", "longitude", "course", "speed"} <= set(ships[0])


def test_links_lead_to_a_section_of_the_manual():
    manual = (APP / "DOCS.md").read_text(encoding="utf-8")
    sections = {
        re.sub(r"[^\w -]", "", title).strip().lower().replace(" ", "-")
        for title in re.findall(r"^#+ (.*)$", manual, re.MULTILINE)
    }
    scripts = "".join(
        path.read_text(encoding="utf-8") for path in (STATIC / "js").glob("*.js")
    )
    used = set(re.findall(r'cardTitle\(.*?, "([\w-]+)"\)', scripts, re.DOTALL))
    assert len(used) > 8
    assert used <= sections
    for page in re.findall(r"\$\{PAGES\}([\w./]+)`", scripts):
        assert (APP.parent / page).is_file(), page


def test_layers_of_the_map_do_not_get_the_style_of_its_frame():
    """A layer with the class "map" was cut off, so the map was never visible."""
    script = (STATIC / "js" / "map.js").read_text(encoding="utf-8")
    assert 'className: "layer"' in script


def test_every_text_of_the_page_exists():
    scripts = {
        path.name: path.read_text(encoding="utf-8")
        for path in (STATIC / "js").glob("*.js")
    }
    known = set(re.findall(r"^    (\w+):", scripts["i18n.js"], re.MULTILINE))
    used = {
        key for text in scripts.values() for key in re.findall(r'\bt\(\s*"(\w+)"', text)
    }
    assert used <= known


def test_both_languages_have_the_same_texts():
    text = (STATIC / "js" / "i18n.js").read_text(encoding="utf-8")
    english, dutch = text.split("\n  nl: {")
    pattern = re.compile(r"^    (\w+):", re.MULTILINE)
    dutch = dutch.split("\n  },")[0]
    assert pattern.findall(english) == pattern.findall(dutch)


async def test_settings_are_saved_and_restored(tmp_path):
    ports = Ports(0, 0, 0, 0, 0)

    async def session(action):
        app = Application(tmp_path, ports=ports, host="127.0.0.1")
        ready = asyncio.Event()
        task = asyncio.create_task(app.run(ready.set))
        await asyncio.wait_for(ready.wait(), 5)
        result = action(app)
        task.cancel()
        await asyncio.gather(task, return_exceptions=True)
        return result

    def change(app):
        app.simulator.control({"scenario": "moored"})
        app.store.schedule()

    await session(change)
    scenario = await session(lambda app: app.simulator.controls()["scenario"])
    assert scenario == "moored"

    def gateway(app):
        app.store.schedule()
        return app.gateway.export_state()

    def change_gateway(app):
        third = app.gateway.servers[2]
        third.restore({"enabled": True, "protocol": "ebyte", "max_clients": 5})
        app.gateway.udp.restore({"enabled": True, "targets": ["localhost:2000"]})
        return gateway(app)

    changed = await session(change_gateway)
    assert await session(gateway) == changed
    assert changed["servers"][2]["protocol"] == "ebyte"
    (tmp_path / "state.json").write_text("{broken", encoding="utf-8")
    scenario = await session(lambda app: app.simulator.controls()["scenario"])
    assert scenario == "sailing"


def test_options():
    assert Options.from_mapping({}) == Options()
    assert Options.from_mapping({"log_level": "debug"}).log_level == "debug"
    with pytest.raises(ConfigError):
        Options.from_mapping({"log_level": "loud"})


def test_app_configuration_agrees_with_the_code():
    config = yaml.safe_load((APP / "config.yaml").read_text(encoding="utf-8"))
    ports = Ports()
    assert config["version"] == __version__
    assert config["ingress_port"] == ports.web
    assert set(config["ports"]) == {
        f"{ports.server1}/tcp",
        f"{ports.server2}/tcp",
        f"{ports.server3}/tcp",
        f"{ports.udp}/udp",
    }
    changelog = (APP / "CHANGELOG.md").read_text(encoding="utf-8")
    assert f"## {__version__} - " in changelog
    for language in ("en", "nl"):
        path = APP / "translations" / f"{language}.yaml"
        texts = yaml.safe_load(path.read_text(encoding="utf-8"))
        assert set(texts["configuration"]) == set(config["schema"])
        assert set(texts["network"]) == set(config["ports"])


async def test_shape_of_the_yacht_goes_along_with_the_file(client):
    usual = (await (await client.get("/api/yacht")).json())["yacht"]["shape"]
    other = {**YACHT, "name": "Long keel", "shape": {"keel": [[10, 20, 90, 8]]}}
    assert (await client.put("/api/yacht", json=other)).status == 400
    other["shape"]["keel"].append([100, 40, 88, 10])
    assert (await client.put("/api/yacht", json=other)).status == 200
    exported = await (await client.get("/api/yacht/file")).json()
    assert exported["shape"] == {**usual, **other["shape"]}
    assert (await client.put("/api/yacht", json=exported)).status == 200
    answer = await (await client.get("/api/yacht")).json()
    assert answer["yacht"]["shape"] == exported["shape"]
    assert not answer["borrowed_shape"]
    # Another yacht from an older file still has the lines of the default one.
    assert (await client.put("/api/yacht", json={**YACHT, "name": "Old"})).status == 200
    answer = await (await client.get("/api/yacht")).json()
    assert answer["borrowed_shape"]
    assert answer["yacht"]["shape"] == usual
