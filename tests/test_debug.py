"""The debug log and its download."""

import asyncio
import logging

from aiohttp.test_utils import TestClient, TestServer
import pytest

from n2ksim.debug import DebugLog, render


@pytest.fixture
async def client(application):
    async with TestClient(TestServer(application.web.app)) as test_client:
        yield test_client


async def _download(client) -> str:
    response = await client.get("/api/debug/log")
    assert response.status == 200
    assert "attachment" in response.headers["Content-Disposition"]
    return await response.text()


async def test_details_are_only_recorded_when_switched_on(client, application):
    await asyncio.sleep(0.2)
    text = await _download(client)
    # The normal lines, such as those of the start, are always there.
    assert "Listening on TCP port" in text
    assert " BUS " not in text
    await client.patch("/api/debug", json={"enabled": True})
    await asyncio.sleep(0.3)
    assert application.web.status()["debug"]["enabled"]
    assert " BUS simulator PGN 127250 from 36 to 255" in await _download(client)
    await client.patch("/api/debug", json={"enabled": False})
    lines = application.debug.summary()["lines"]
    await asyncio.sleep(0.2)
    assert application.debug.summary()["lines"] == lines
    # What was recorded can still be downloaded.
    assert " BUS " in await _download(client)


async def test_unknown_data_and_settings_are_recorded(client, application):
    await client.patch("/api/debug", json={"enabled": True})
    port = application.gateway.servers[1].port
    _, writer = await asyncio.open_connection("127.0.0.1", port)
    writer.write(b"$GPGLL,nonsense\r\n" * 100)
    await client.patch("/api/controls", json={"depth": 12})
    await client.patch("/api/controls", json={"depth": -1})
    body = {"enabled": True, "targets": ["localhost:2000"]}
    await client.patch("/api/gateway/udp", json=body)
    await asyncio.sleep(0.2)
    text = await _download(client)
    assert text.count("server2-1 sent something unknown: b'$GPGLL,nonsense") == 1
    assert "Changes: {'depth': 12}" in text
    assert "Refused: depth must be between" in text
    assert "localhost" not in text
    assert "127.0.0.1" not in text
    assert "server2-1 has address <ip-" in text
    writer.close()


async def test_the_switch_needs_a_boolean(client):
    assert (await client.patch("/api/debug", json={"enabled": 1})).status == 400


def test_addresses_keep_the_same_name():
    text = render("Version 10.2.0", [(0, "192.0.2.1 and 192.0.2.2"), (1, "192.0.2.1")])
    assert "Version 10.2.0" in text
    assert "<ip-1> and <ip-2>" in text
    assert text.count("<ip-1>") == 2


def test_the_log_has_a_limit_and_leaves_the_other_loggers_alone():
    debug = DebugLog()
    level = logging.getLogger("n2ksim").level
    debug.attach()
    try:
        for number in range(6000):
            logging.getLogger("n2ksim.test").info("Line %d", number)
        assert debug.summary()["lines"] == 5000
        assert debug.lines()[-1][1].endswith("Line 5999")
    finally:
        debug.detach()
    assert logging.getLogger("n2ksim").level == level


async def test_details_of_the_vessel_stay_out_of_the_log(client, application):
    await client.patch("/api/debug", json={"enabled": True})
    vessel = {"name": "SECRET NAME", "callsign": "SECRET", "mmsi": 299999999}
    boat = application.simulator.boat.data | {"vessel": vessel}
    assert (await client.put("/api/boat", json=boat)).status == 200
    text = await _download(client)
    assert "Changes: {" in text
    assert "SECRET" not in text
