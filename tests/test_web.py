"""The API, the storage and the options."""

import asyncio
import json
from pathlib import Path
import re

from aiohttp.test_utils import TestClient, TestServer
import pytest
import yaml

from n2ksim import __version__
from n2ksim.application import Application, Ports
from n2ksim.config import ConfigError, Options
from n2ksim.web.server import STATIC

APP = Path(__file__).parent.parent / "nmea2000_simulator"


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
    history = await (await client.get("/api/history")).json()
    assert any(item["pgn"] == 130000 for item in history)
    streams = await (await client.get("/api/streams")).json()
    stream = next(item for item in streams if item["pgn"] == 130000)
    details = await (await client.get(f"/api/streams/{stream['id']}")).json()
    assert details["fields"]


async def test_live_status(client):
    async with client.ws_connect("/api/live") as socket:
        status = await socket.receive_json(timeout=5)
    assert status["controls"]["scenario"] == "sailing"
    assert len(status["devices"]) == 12
    json.dumps(status, allow_nan=False)


async def test_only_home_assistant_gets_in(tmp_path):
    ports = Ports(0, 0, 0, 0, 0)
    app = Application(Options(), tmp_path, ports=ports, host="127.0.0.1")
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


def test_both_languages_have_the_same_texts():
    text = (STATIC / "js" / "i18n.js").read_text(encoding="utf-8")
    english, dutch = text.split("\n  nl: {")
    pattern = re.compile(r"^    (\w+):", re.MULTILINE)
    dutch = dutch.split("\n  },")[0]
    assert pattern.findall(english) == pattern.findall(dutch)


async def test_settings_are_saved_and_restored(tmp_path):
    ports = Ports(0, 0, 0, 0, 0)

    async def session(action):
        app = Application(Options(), tmp_path, ports=ports, host="127.0.0.1")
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
    (tmp_path / "state.json").write_text("{broken", encoding="utf-8")
    scenario = await session(lambda app: app.simulator.controls()["scenario"])
    assert scenario == "sailing"


def test_options():
    assert Options.from_mapping({}) == Options()
    options = Options.from_mapping({"udp_targets": ["boat.local:2000"]})
    assert options.udp_targets == (("boat.local", 2000),)
    for wrong in ("boat", "boat:", ":2000", "boat:0", "boat:99999"):
        with pytest.raises(ConfigError):
            Options.from_mapping({"udp_targets": [wrong]})
    with pytest.raises(ConfigError):
        Options.from_mapping({"log_level": "loud"})


def test_app_configuration_agrees_with_the_code():
    config = yaml.safe_load((APP / "config.yaml").read_text(encoding="utf-8"))
    ports = Ports()
    assert config["version"] == __version__
    assert config["ingress_port"] == ports.web
    assert set(config["ports"]) == {
        f"{ports.ydwg}/tcp",
        f"{ports.ascii}/tcp",
        f"{ports.ebyte}/tcp",
        f"{ports.udp}/udp",
    }
    changelog = (APP / "CHANGELOG.md").read_text(encoding="utf-8")
    assert f"## {__version__} - " in changelog
    for language in ("en", "nl"):
        path = APP / "translations" / f"{language}.yaml"
        texts = yaml.safe_load(path.read_text(encoding="utf-8"))
        assert set(texts["configuration"]) == set(config["schema"])
        assert set(texts["network"]) == set(config["ports"])
