"""The wire formats, and the servers with real connections."""

import asyncio
import math
import re

import pytest

from n2ksim import bus as bus_module
from n2ksim.bus import GATEWAY, SIMULATOR, Bus, BusEvent
from n2ksim.gateway.formats import (
    ActisenseAscii,
    Ebyte,
    EbyteDecoder,
    TextDecoder,
    YachtDevicesRaw,
)
from n2ksim.gateway.server import UdpGateway
from n2ksim.gateway.settings import UdpSettings
from n2ksim.protocol.message import Message
from n2ksim.protocol.transport import Fragmenter

FORMATS = [YachtDevicesRaw(), ActisenseAscii(), Ebyte()]
# 1 January 2026, 16:29:27.082 UTC.
MOMENT = 1767284967.082


def _event(database, message: Message) -> BusEvent:
    frames = Fragmenter(database.packet_type).split(message)
    return BusEvent(message, frames, SIMULATOR, timestamp=MOMENT)


def _position() -> Message:
    data = bytes.fromhex("50C3B81347D82BC6")
    return Message(129025, 127, data, priority=2)


def test_yacht_devices_line_equals_the_documented_example(database):
    event = _event(database, _position())
    encoded = YachtDevicesRaw().encode(event)
    assert encoded == b"16:29:27.082 R 09F8017F 50 C3 B8 13 47 D8 2B C6\r\n"
    assert b" T " in YachtDevicesRaw().encode(event, echo=True)


def test_yacht_devices_line_fits_the_python_library(database):
    line = YachtDevicesRaw().encode(_event(database, _position())).decode().strip()
    # The type "text" of ha-nmea2000 recognizes the format with this pattern.
    assert re.fullmatch(
        r"\d{2}:\d{2}:\d{2}\.\d+\s+[RT]\s+[0-9A-Fa-f]{8}(?:\s+[0-9A-Fa-f]{2})+", line
    )


def test_actisense_line_fits_both_parsers(database):
    line = ActisenseAscii().encode(_event(database, _position())).decode().strip()
    assert line == "A162927.082 7FFF2 1F801 50C3B81347D82BC6"
    # canboatjs looks at fixed positions, the Python library uses this pattern.
    assert (line[0], line[7], line[11]) == ("A", ".", " ")
    assert re.fullmatch(
        r"A\d+\.\d+\s+[0-9A-Fa-f]{5}\s+[0-9A-Fa-f]{5,6}\s+[0-9A-Fa-f]+", line
    )


def test_ebyte_frames_always_have_13_bytes(database):
    encoded = Ebyte().encode(_event(database, _position()))
    assert encoded.hex() == "88" + "09f8017f" + "50c3b81347d82bc6"
    request = Message(59904, 254, bytes(3), 255)
    assert Ebyte().encode(_event(database, request)).hex() == (
        "83" + "18eafffe" + "0000000000000000"
    )


@pytest.mark.parametrize("wire_format", FORMATS, ids=lambda item: item.name)
@pytest.mark.parametrize("chunk", [1, 5, 13, 4096])
def test_round_trip_in_pieces_of_any_size(database, wire_format, chunk):
    fragmenter = Fragmenter(database.packet_type)
    messages = [
        _position(),
        Message(129029, 3, bytes(range(43)), priority=3),
        Message(59904, 254, b"\x00\xee\x00\xff\xff\xff\xff\xff", 35),
        Message(127237, 9, bytes(21)),
    ]
    data = b"".join(
        wire_format.encode(BusEvent(item, fragmenter.split(item), SIMULATOR))
        for item in messages
    )
    decoder = wire_format.decoder(database.packet_type)
    result = [
        message
        for start in range(0, len(data), chunk)
        for message in decoder.feed(data[start : start + chunk])
    ]
    assert [(m.pgn, m.source, m.destination, m.data) for m in result] == [
        (m.pgn, m.source, m.destination, m.data) for m in messages
    ]
    assert decoder.errors == 0


def test_text_decoder_accepts_what_servers_send(database):
    decoder = TextDecoder(database.packet_type)
    lines = (
        b"18eafffe 00 ee 00\r\n"
        b"11:54:07.833 R 18eafffe 00 ee 00\r\n"
        b"A000057.097 01FF6 0EA00 00EE00\r\n"
        b"01FF6 0EA00 00EE00\n"
    )
    messages = decoder.feed(lines)
    assert [message.pgn for message in messages] == [59904] * 4
    assert {message.data for message in messages} == {b"\x00\xee\x00"}


def test_text_decoder_skips_nonsense(database):
    decoder = TextDecoder(database.packet_type)
    lines = b"hello\r\nFFFFFFFF 00\r\n\xff\xfe\r\n\r\nA1.1 01FF6 3FFFFF 00\r\n"
    assert decoder.feed(lines) == []
    assert decoder.errors == 4
    assert decoder.feed(b"x" * 10_000) == []
    assert decoder.feed(b"\n18eafffe 00 ee 00\r\n")[0].pgn == 59904


def test_ebyte_decoder_accepts_frames_without_padding(database):
    decoder = EbyteDecoder(database.packet_type)
    short = bytes.fromhex("8318eafffe00ee00")
    padded = short.ljust(13, b"\0")
    full = bytes.fromhex("8809f8017f50c3b81347d82bc6")
    messages = decoder.feed(short + short + full + padded + full)
    assert [m.pgn for m in messages] == [59904, 59904, 129025, 59904, 129025]
    assert decoder.errors == 0
    assert decoder.feed(short)[0].data == b"\x00\xee\x00"


def test_ebyte_decoder_recovers_from_nonsense(database):
    decoder = EbyteDecoder(database.packet_type)
    full = bytes.fromhex("8809f8017f50c3b81347d82bc6")
    assert [m.pgn for m in decoder.feed(b"\x00\x01\x02" + full)] == [129025]
    assert decoder.errors == 3


# -- Real connections -----------------------------------------------------


async def _drive(bus) -> None:
    """Let the bus carry its messages, as the simulator does."""
    while True:
        bus.advance()
        await asyncio.sleep(0.001)


async def _silence(application) -> None:
    """Stop the periodic messages and wait until the bus is empty."""
    application.simulator.enable_many(None, enabled=False)
    async with asyncio.timeout(5):
        while application.bus.advance() < math.inf:
            await asyncio.sleep(0.01)


async def _connect(application, protocol: str = "ydwg_raw"):
    server = application.gateway.servers[1]
    if server.settings.protocol != protocol:
        await application.gateway.change_server(2, {"protocol": protocol})
    port = server.port
    return await asyncio.open_connection("127.0.0.1", port)


async def _until(reader, decoder, wanted):
    async with asyncio.timeout(5):
        while True:
            for message in decoder.feed(await reader.read(4096)):
                if wanted(message):
                    return message


@pytest.mark.parametrize("wire_format", FORMATS, ids=lambda item: item.name)
async def test_client_receives_data_and_device_names(
    application, database, wire_format
):
    reader, writer = await _connect(application, wire_format.name)
    decoder = wire_format.decoder(database.packet_type)
    claim = await _until(reader, decoder, lambda m: m.pgn == 60928)
    assert len(claim.data) == 8
    await _until(reader, decoder, lambda m: m.pgn == 129029)
    assert decoder.errors == 0
    writer.close()


@pytest.mark.parametrize("wire_format", FORMATS, ids=lambda item: item.name)
async def test_client_can_ask_for_product_information(
    application, database, wire_format
):
    reader, writer = await _connect(application, wire_format.name)
    request = Message(59904, 200, (126996).to_bytes(3, "little"), 40)
    writer.write(wire_format.encode(_event(database, request)))
    decoder = wire_format.decoder(database.packet_type)
    answer = await _until(reader, decoder, lambda m: m.pgn == 126996)
    assert answer.source == 40
    writer.close()


async def test_message_of_one_server_reaches_the_others(application, database):
    await _silence(application)
    one_reader, one = await _connect(application)
    third = application.gateway.servers[2]
    await application.gateway.change_server(3, {"enabled": True, "protocol": "ebyte"})
    two_reader, two = await asyncio.open_connection("127.0.0.1", third.port)
    async with asyncio.timeout(5):
        while sum(len(item.clients) for item in application.gateway.servers) < 2:
            await asyncio.sleep(0.01)
    one.write(b"09F8017F 50 C3 B8 13 47 D8 2B C6\r\n")
    async with asyncio.timeout(5):
        echo = await one_reader.readline()
        frame = await two_reader.readexactly(13)
    assert echo[12:].startswith(b" T 09F8017F 50 C3")
    assert frame.hex() == "8809f8017f50c3b81347d82bc6"
    stream = next(s for s in application.monitor.streams() if s["received"])
    assert stream["pgn"] == 129025
    one.close()
    two.close()


async def test_two_servers_share_the_wifi_gateway(application):
    await _silence(application)
    one_reader, one = await _connect(application)
    two_reader, two = await _connect(application)
    async with asyncio.timeout(5):
        while len(application.gateway.servers[1].clients) < 2:
            await asyncio.sleep(0.01)
        for writer, sender, other in (
            (one, one_reader, two_reader),
            (two, two_reader, one_reader),
        ):
            writer.write(b"09F8017F 50 C3 B8 13 47 D8 2B C6\r\n")
            assert (await sender.readline())[12:].startswith(b" T 09F8017F 50 C3")
            assert (await other.readline())[12:].startswith(b" R 09F8017F 50 C3")
    one.close()
    two.close()


async def test_wifi_gateway_refuses_a_fourth_connection(application):
    await _silence(application)
    writers = [(await _connect(application))[1] for _ in range(3)]
    async with asyncio.timeout(5):
        while len(application.gateway.servers[1].clients) < 3:
            await asyncio.sleep(0.01)
        reader, fourth = await _connect(application)
        assert await reader.read() == b""
    assert len(application.gateway.servers[1].clients) == 3
    for writer in (*writers, fourth):
        writer.close()


async def test_direction_limits_the_traffic(application):
    await _silence(application)
    server = application.gateway.servers[1]
    line = b"09F8017F 50 C3 B8 13 47 D8 2B C6\r\n"
    for direction, received, sent in (("transmit", 0, 1), ("receive", 1, 0)):
        await application.gateway.change_server(2, {"direction": direction})
        _, writer = await _connect(application)
        async with asyncio.timeout(5):
            while not server.clients:
                await asyncio.sleep(0.01)
        writer.write(line)
        await writer.drain()
        await asyncio.sleep(0.2)
        application.bus.publish(_position())
        await asyncio.sleep(0.1)
        client = server.clients[0]
        assert (client.received, client.sent) == (received, sent)
        writer.close()


async def test_change_of_a_server_ends_its_connections(application):
    reader, writer = await _connect(application)
    await application.gateway.change_server(2, {"max_clients": 4})
    assert not reader.at_eof()
    await application.gateway.change_server(2, {"enabled": False})
    async with asyncio.timeout(5):
        while await reader.read(4096):
            pass
    port = application.gateway.servers[1].port
    with pytest.raises(OSError, match="Connect"):
        await asyncio.open_connection("127.0.0.1", port)
    writer.close()


async def test_slow_client_does_not_hold_up_the_bus(application, database):
    _, writer = await _connect(application)
    gateway = application.gateway.servers[1]
    async with asyncio.timeout(5):
        while not gateway.clients:
            await asyncio.sleep(0.01)
    event = _event(database, _position())
    for _ in range(5000):
        gateway._forward(event)
    client = gateway.clients[0]
    assert client.dropped >= 2500
    assert client.queue.qsize() <= 2000
    writer.close()


async def test_udp_in_both_directions(database):
    loop = asyncio.get_running_loop()
    received: asyncio.Queue[bytes] = asyncio.Queue()

    class Server(asyncio.DatagramProtocol):
        def datagram_received(self, data, addr):
            received.put_nowait(data)

    transport, _ = await loop.create_datagram_endpoint(
        Server, local_addr=("127.0.0.1", 0)
    )
    target = transport.get_extra_info("sockname")
    bus = Bus(Fragmenter(database.packet_type))
    events = []
    bus.subscribe(events.append)
    settings = UdpSettings(enabled=True, targets=(target,))
    gateway = UdpGateway(
        bus,
        0,
        settings,
        lambda _: YachtDevicesRaw(),
        database.packet_type,
        "127.0.0.1",
    )
    await gateway.start()
    driver = asyncio.create_task(_drive(bus))
    async with asyncio.timeout(5):
        while not gateway._addresses:
            await asyncio.sleep(0.01)
        bus.publish(Message(129029, 3, bytes(43)))
        datagram = await received.get()
        assert datagram.count(b"\r\n") == 7
        transport.sendto(b"18eafffe 00 ee 00", ("127.0.0.1", gateway.port))
        while len(events) < 2:
            await asyncio.sleep(0.01)
    assert events[1].message.pgn == 59904
    assert events[1].received
    driver.cancel()
    await gateway.stop()
    transport.close()


async def test_sending_and_receiving_have_their_own_switch(application):
    await _silence(application)
    server = application.gateway.servers[1]
    _, writer = await _connect(application)
    async with asyncio.timeout(5):
        while not server.clients:
            await asyncio.sleep(0.01)
    client = server.clients[0]
    for sending, receiving in ((True, False), (False, True), (False, False)):
        application.simulator.control({"sending": sending, "receiving": receiving})
        before = (client.sent, client.received)
        assert application.bus.publish(_position()) is sending
        writer.write(b"09F8017F 50 C3 B8 13 47 D8 2B C6\r\n")
        await writer.drain()
        await asyncio.sleep(0.1)
        after = (client.sent, client.received)
        # Without sending, the gateway does not pass on what it receives either.
        assert after == (before[0] + sending, before[1] + receiving)
    writer.close()


async def test_a_flood_of_one_server_is_slowed_down(application):
    await _silence(application)
    server = application.gateway.servers[1]
    _, writer = await _connect(application)
    writer.write(b"09F8017F 50 C3 B8 13 47 D8 2B C6\r\n" * 3000)
    await asyncio.sleep(0.5)
    client = server.clients[0]
    # The echo shows what has passed; a real bus carries 1735 of these in a second.
    assert 500 < client.sent < 1100
    assert client.received < client.sent + 1100
    assert client.refused == 0
    # The boat itself can still send.
    assert application.bus.has_room()
    writer.close()


async def test_a_full_bus_refuses_after_a_while(application, monkeypatch):
    monkeypatch.setattr("n2ksim.gateway.server._WAIT_STEPS", 5)
    monkeypatch.setattr(application.bus, "has_room", lambda *_: False)
    server = application.gateway.servers[1]
    _, writer = await _connect(application)
    writer.write(b"09F8017F 50 C3 B8 13 47 D8 2B C6\r\n")
    async with asyncio.timeout(5):
        while not server.clients or not server.clients[0].refused:
            await asyncio.sleep(0.01)
    assert application.bus.refused == 1
    writer.close()


async def test_switching_off_does_not_refuse_what_was_waiting(application, monkeypatch):
    monkeypatch.setattr(application.bus, "has_room", lambda *_: False)
    server = application.gateway.servers[1]
    _, writer = await _connect(application)
    writer.write(b"09F8017F 50 C3 B8 13 47 D8 2B C6\r\n" * 50)
    await asyncio.sleep(0.2)
    application.simulator.control({"receiving": False})
    await asyncio.sleep(0.2)
    assert server.clients[0].refused == 0
    # The connection is free again for new data.
    monkeypatch.undo()
    application.simulator.control({"receiving": True})
    writer.write(b"09F8017F 50 C3 B8 13 47 D8 2B C6\r\n")
    await asyncio.sleep(0.2)
    assert server.clients[0].received == 1
    writer.close()


async def test_many_new_clients_cause_one_announcement(application):
    await _silence(application)
    await asyncio.sleep(0)
    claims = []
    application.bus.subscribe(
        lambda event: claims.append(event) if event.message.pgn == 60928 else None
    )
    writers = [(await _connect(application))[1] for _ in range(3)]
    await asyncio.sleep(1.3)
    assert len(claims) == len(list(application.simulator.devices))
    for writer in writers:
        writer.close()


async def test_a_lost_message_counts_as_refused(application, monkeypatch):
    await _silence(application)
    monkeypatch.setitem(bus_module._MAX_WAITS, GATEWAY, -1)
    monkeypatch.setattr(application.bus, "_carry", lambda _: 0.01)
    server = application.gateway.servers[1]
    _, writer = await _connect(application)
    writer.write(b"09F8017F 50 C3 B8 13 47 D8 2B C6\r\n")
    async with asyncio.timeout(5):
        while not server.clients or not server.clients[0].refused:
            await asyncio.sleep(0.01)
    assert server.clients[0].received == 0
    writer.close()
    udp = application.gateway.udp
    udp.received = 1
    for origin in ("server2-1", "udp-sender"):
        udp._note_loss(origin, GATEWAY)
    assert (udp.received, udp.refused) == (0, 1)
