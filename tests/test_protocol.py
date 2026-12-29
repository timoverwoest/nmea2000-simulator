"""Identifiers, transport and the codec."""

import math

import pytest

from n2ksim.protocol.codec import Codec, CodecError
from n2ksim.protocol.database import Group, PgnDatabase
from n2ksim.protocol.describe import describe
from n2ksim.protocol.message import CanId, Frame, Message
from n2ksim.protocol.transport import Fragmenter, PacketType, Reassembler


def test_can_id_of_a_broadcast_pgn():
    # From the canboatjs documentation: PGN 129025 from address 127.
    can_id = CanId.from_int(0x09F8017F)
    assert can_id == CanId(priority=2, pgn=129025, source=127)
    assert can_id.to_int() == 0x09F8017F


def test_can_id_of_an_addressed_pgn():
    # An ISO request from the null address to everyone.
    can_id = CanId.from_int(0x18EAFFFE)
    assert can_id == CanId(priority=6, pgn=59904, source=254, destination=255)
    assert can_id.to_int() == 0x18EAFFFE


@pytest.mark.parametrize(
    "arguments",
    [(0x40000, 1), (59905, 1), (127250, 256), (127250, -1)],
)
def test_message_with_an_impossible_header_is_refused(arguments):
    with pytest.raises(ValueError, match=r"range|valid"):
        Message(*arguments, b"\0")


def test_position_from_the_canboatjs_documentation(database, codec):
    # 16:29:27.082 R 09F8017F 50 C3 B8 13 47 D8 2B C6
    data = bytes.fromhex("50C3B81347D82BC6")
    definition = database.identify(129025, data)
    values = codec.decode(definition, data)
    assert values["latitude"] == pytest.approx(33.0875728)
    assert values["longitude"] == pytest.approx(-97.0205113)
    assert codec.encode(definition, values) == data


def test_rudder_from_the_canboatjs_documentation(database, codec):
    # 2017-03-13T01:00:00.146Z,2,127245,204,255,8,fc,f8,ff,7f,ff,7f,ff,ff
    data = bytes.fromhex("fcf8ff7fff7fffff")
    values = codec.decode(database.identify(127245, data), data)
    assert values == {
        "instance": 252,
        "directionOrder": 0,
        "angleOrder": None,
        "position": None,
    }


def test_known_bytes_of_a_heading(database, codec):
    # Worked out by hand: SID 0, 1.0 rad = 10000 = 0x2710, no deviation,
    # variation 0.05 rad = 500 = 0x01F4, magnetic, reserved bits 1.
    definition = database.get("127250:vesselHeading")
    data = codec.encode(
        definition,
        {"sid": 0, "heading": 1.0, "variation": 0.05, "reference": "Magnetic"},
    )
    assert data.hex() == "001027ff7ff401fd"


def test_every_definition_survives_a_round_trip_without_values(database, codec):
    for definition in database:
        data = codec.encode(definition, {})
        assert codec.encode(definition, codec.decode(definition, data)) == data


def test_every_payload_has_the_length_of_the_database(database, codec):
    for definition in database:
        fixed = [item.bits for item in definition.fields]
        if None in fixed or any(isinstance(i, Group) for i in definition.layout):
            continue
        if any(item.proprietary_only for item in definition.fields):
            continue
        size = math.ceil(sum(fixed) / 8)
        if definition.packet_type is PacketType.SINGLE:
            size = 8
        assert len(codec.encode(definition, {})) == size, definition.key


def test_value_outside_its_field_is_refused(database, codec):
    definition = database.get("127250:vesselHeading")
    with pytest.raises(CodecError, match="heading"):
        codec.encode(definition, {"heading": 100})
    with pytest.raises(CodecError, match="reference"):
        codec.encode(definition, {"reference": "Sideways"})
    with pytest.raises(CodecError):
        codec.encode(definition, {"heading": []})
    with pytest.raises(CodecError, match="heading"):
        codec.encode(definition, {"heading": math.inf})


def test_counter_follows_the_repeated_fields(database, codec):
    definition = database.get("129540:gnssSatsInView")
    satellites = [{"prn": number} for number in (3, 7, 9)]
    data = codec.encode(definition, {"satsInView": 99, "list1": satellites})
    values = codec.decode(definition, data)
    assert values["satsInView"] == 3
    assert [item["prn"] for item in values["list1"]] == [3, 7, 9]


def test_group_function_uses_the_type_of_the_referenced_field(database, codec):
    definition = database.get("126208:nmeaCommandGroupFunction")
    parameters = [{"parameter": 2, "value": 1.5}, {"parameter": 5, "value": 1}]
    data = codec.encode(definition, {"pgn": 127250, "list1": parameters})
    # Function 1, PGN 0x01F112, priority 15 and reserved, 2 parameters.
    assert data[:6] == bytes([1, 0x12, 0xF1, 0x01, 0xFF, 2])
    assert data[6:].hex() == "02983a" + "0501"
    values = codec.decode(definition, data)
    assert values["list1"] == parameters


def test_texts(database, codec):
    definition = database.get("126998:configurationInformation")
    values = {
        "installationDescription1": "Kajuit",
        "installationDescription2": "Één ⚓",
        "manufacturerInformation": "",
    }
    assert codec.decode(definition, codec.encode(definition, values)) == values


def test_truncated_data_gives_missing_values(database, codec):
    definition = database.get("129029:gnssPositionData")
    values = codec.decode(definition, bytes(9))
    assert values["time"] == 0
    assert values["latitude"] is None
    assert values["list1"] == []


@pytest.mark.parametrize("size", [0, 1, 7, 8, 40, 223])
def test_any_bytes_can_be_decoded(database: PgnDatabase, codec: Codec, size):
    for filler in (b"\x00", b"\x5a", b"\xff"):
        data = filler * size
        for definition in database.definitions:
            describe(database, definition, codec.decode(definition, data))


def _transport(database):
    return Fragmenter(database.packet_type), Reassembler(database.packet_type)


def test_fast_packet_layout(database):
    fragmenter, _ = _transport(database)
    message = Message(129029, 1, bytes(range(1, 21)))
    first, second, third = (frame.data for frame in fragmenter.split(message))
    assert first == bytes([0x00, 20, 1, 2, 3, 4, 5, 6])
    assert second == bytes([0x01, 7, 8, 9, 10, 11, 12, 13])
    assert third == bytes([0x02, 14, 15, 16, 17, 18, 19, 20])
    # The next message has the next sequence number.
    assert fragmenter.split(message)[0].data[0] == 0x20


@pytest.mark.parametrize("size", [1, 6, 7, 13, 14, 223])
def test_fast_packet_round_trip(database, size):
    fragmenter, reassembler = _transport(database)
    message = Message(129029, 1, bytes(size))
    results = [reassembler.add(frame) for frame in fragmenter.split(message)]
    assert results[:-1] == [None] * (len(results) - 1)
    assert results[-1].data == message.data


def test_fast_packets_of_two_sources_can_mix(database):
    fragmenter, reassembler = _transport(database)
    one = fragmenter.split(Message(129029, 1, b"a" * 43))
    two = fragmenter.split(Message(129029, 2, b"b" * 43))
    pairs = zip(one, two, strict=True)
    done = [reassembler.add(frame) for pair in pairs for frame in pair]
    assert [item.data[:1] for item in done if item] == [b"a", b"b"]


def test_fast_packet_with_a_missing_frame_is_dropped(database):
    fragmenter, reassembler = _transport(database)
    frames = fragmenter.split(Message(129029, 1, bytes(43)))
    del frames[2]
    assert [reassembler.add(frame) for frame in frames] == [None] * len(frames)


def test_long_fast_packet_is_refused(database):
    fragmenter, _ = _transport(database)
    with pytest.raises(ValueError, match="do not fit"):
        fragmenter.split(Message(129029, 1, bytes(224)))


def test_iso_transfer_is_one_message(database, codec):
    definition = database.get("65240:isoCommandedAddress")
    data = codec.encode(definition, {"newSourceAddress": 77})
    fragmenter, reassembler = _transport(database)
    frames = fragmenter.split(Message(65240, 5, data))
    assert [frame.can_id.pgn for frame in frames] == [60416, 60160, 60160]
    assert frames[0].data == bytes([32, 9, 0, 2, 255, 0xD8, 0xFE, 0])
    first, second, third = (reassembler.add(frame) for frame in frames)
    assert first is None
    assert second is None
    assert third.pgn == 65240
    assert third.data == data


def test_unfinished_messages_do_not_pile_up(database):
    _, reassembler = _transport(database)
    for source in range(250):
        for sequence in range(8):
            can_id = CanId(3, 129029, source)
            reassembler.add(Frame(can_id, bytes([sequence << 5, 43, *bytes(6)])))
    assert len(reassembler._sessions) <= 512
