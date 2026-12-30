"""The conversion to NMEA 0183."""

import asyncio
import math

import pytest

from n2ksim.bus import SIMULATOR, BusEvent
from n2ksim.gateway.nmea0183 import Nmea0183, sentence
from n2ksim.protocol.message import Message
from n2ksim.protocol.transport import Fragmenter

KNOT = 1852 / 3600
# 1 January 2026, 16:29:27.082 UTC.
MOMENT = 1767284967.082
DAY = 20454
SECONDS = 59367.08


class Converter:
    """Feeds values to the converter and returns the text."""

    def __init__(self, database, codec):
        self._database = database
        self._codec = codec
        self._format = Nmea0183(database, codec)

    def __call__(self, key, at=0.0, **values):
        definition = self._database.get(key)
        data = self._codec.encode(definition, values)
        message = Message(definition.pgn, 1, data)
        frames = Fragmenter(self._database.packet_type).split(message)
        event = BusEvent(message, frames, SIMULATOR, timestamp=MOMENT + at)
        text = self._format.encode(event).decode()
        return [line.split("*")[0] for line in text.splitlines()]


@pytest.fixture
def convert(database, codec):
    return Converter(database, codec)


def test_checksum():
    # The example of a waypoint in the manual of the YDWG-02.
    assert sentence("WPL,5441.1350,N,02014.8640,E,005") == (
        b"$YDWPL,5441.1350,N,02014.8640,E,005*7A\r\n"
    )


def test_position_and_time(convert):
    place = {"latitude": 54.5, "longitude": -8.25}
    assert convert("129025:positionRapidUpdate", **place) == []
    convert("129026:cogSogRapidUpdate", cogReference=0, cog=1.0, sog=3 * KNOT)
    fix = convert(
        "129029:gnssPositionData",
        date=DAY,
        time=SECONDS,
        numberOfSvs=9,
        hdop=0.8,
        altitude=2,
        geoidalSeparation=40,
        **place,
    )
    assert fix == [
        "$YDRMC,162927.08,A,5430.0000,N,00815.0000,W,3.0,57.3,010126,,,A",
        "$YDGGA,162927.08,5430.0000,N,00815.0000,W,1,09,0.8,2.0,M,40.0,M,,",
    ]
    assert convert("129025:positionRapidUpdate", **place) == [
        "$YDGLL,5430.0000,N,00815.0000,W,162927.08,A,A"
    ]
    assert convert("126992:systemTime", date=DAY, time=SECONDS) == [
        "$YDZDA,162927.08,01,01,2026,,"
    ]


def test_heading_with_variation_and_deviation(convert):
    lines = convert(
        "127250:vesselHeading",
        heading=math.radians(359),
        deviation=math.radians(-1),
        variation=math.radians(2.5),
        reference=1,
    )
    assert lines == ["$YDHDG,359.0,1.0,W,2.5,E", "$YDHDM,358.0,M", "$YDHDT,0.5,T"]


def test_instruments(convert):
    assert convert("128259:speed", speedWaterReferenced=5 * KNOT) == [
        "$YDVHW,,T,,M,5.0,N,9.3,K"
    ]
    assert convert("128267:waterDepth", depth=4.5, offset=0.3) == [
        "$YDDPT,4.50,0.30",
        "$YDDBT,14.8,f,4.50,M,2.5,F",
    ]
    assert convert("127245:rudder", position=math.radians(-4)) == ["$YDRSA,-4.0,A,,"]
    assert convert("127251:rateOfTurn", rate=math.radians(1)) == ["$YDROT,60.0,A"]
    assert convert("128275:distanceLog", log=18520, tripLog=1852) == [
        "$YDVLW,10.0,N,1.00,N"
    ]
    temperature = {"source": 0, "instance": 0, "temperature": 273.15 + 16.5}
    assert convert("130316:temperatureExtendedRange", **temperature) == [
        "$YDMTW,16.5,C"
    ]


def test_true_wind_is_calculated(convert):
    wind = {"windSpeed": 10 * KNOT, "windAngle": math.pi / 2, "reference": 2}
    assert convert("130306:windData", **wind) == ["$YDMWV,90.0,R,10.0,N,A"]
    convert("128259:speed", speedWaterReferenced=10 * KNOT)
    lines = convert("130306:windData", at=2, **wind)
    assert lines[1] == "$YDMWV,135.0,T,14.1,N,A"


def test_repeats_and_old_values(convert):
    wind = {"windSpeed": 5, "windAngle": 1, "reference": 2}
    convert("128259:speed", speedWaterReferenced=2)
    assert len(convert("130306:windData", **wind)) == 2
    assert convert("130306:windData", at=0.5, **wind) == []
    # The speed is too old after a while; the apparent wind remains.
    assert len(convert("130306:windData", at=30, **wind)) == 1


def test_missing_values_give_no_sentence(convert):
    assert convert("128267:waterDepth") == []
    assert convert("130306:windData", reference=2) == []
    assert convert("129029:gnssPositionData") == []


async def test_app_on_a_phone_gets_valid_sentences(application):
    application.simulator.control({"profile": "example_boat"})
    port = application.gateway.servers[0].port
    reader, writer = await asyncio.open_connection("127.0.0.1", port)
    writer.write(b"$XXAPB,nonsense\r\n")
    wanted = {"RMC", "GGA", "GLL", "VTG", "HDG", "MWV", "VHW", "DPT", "MTW", "ZDA"}
    async with asyncio.timeout(8):
        while wanted:
            line = (await reader.readline()).decode("ascii")
            body = line[3:].split("*")[0]
            assert sentence(body).decode("ascii") == line
            wanted.discard(body[:3])
    assert application.gateway.servers[0].clients[0].received == 0
    writer.close()
