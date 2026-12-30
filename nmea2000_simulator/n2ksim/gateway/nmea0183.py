"""Conversion of NMEA 2000 to NMEA 0183, for apps on a phone or tablet.

Which PGN leads to which sentence follows appendix D of the manual of the Yacht
Devices YDWG-02; only the common sentences are made. Like that gateway, the
converter calculates true wind and uses the talker "YD".
"""

from __future__ import annotations

from collections.abc import Callable, Mapping
from datetime import UTC, datetime, timedelta
import math
from typing import Any, override

from ..bus import BusEvent
from ..protocol.codec import Codec, CodecError
from ..protocol.database import PgnDatabase
from ..protocol.message import Message
from ..protocol.transport import PacketTypeLookup
from .aivdm import AisSentences
from .formats import StreamDecoder, WireFormat

_TALKER = "YD"
_KNOT = 1852 / 3600
_ZERO_CELSIUS = 273.15
_FOOT = 0.3048
_FATHOM = 1.8288
_EPOCH = datetime(1970, 1, 1, tzinfo=UTC)
# An assumption: the manual does not say how often a sentence is repeated.
_INTERVAL_SECONDS = 1.0
# Older values do not take part in a sentence any more.
_VALID_SECONDS = 10.0
_TRUE, _MAGNETIC = 0, 1
_APPARENT = 2
_SEA = 0


class _NoDecoder(StreamDecoder):
    """Ignores what a client sends: this format only goes to the client."""

    @override
    def _take(self) -> list[Message]:
        self._buffer.clear()
        return []


class Nmea0183(WireFormat):
    """NMEA 0183 sentences, derived from the messages on the bus."""

    name = "nmea0183"

    def __init__(self, database: PgnDatabase, codec: Codec) -> None:
        """Initialize without any values."""
        self._database = database
        self._codec = codec
        self._values: dict[str, tuple[float, Any]] = {}
        self._sent: dict[str, float] = {}
        self._now = 0.0
        self._ais = AisSentences()
        self._handlers: dict[int, Callable[[Mapping[str, Any]], list[str]]] = {
            126992: self._time,
            127245: self._rudder,
            127250: self._heading,
            127251: self._rate_of_turn,
            127258: self._variation,
            128259: self._speed,
            128267: self._depth,
            128275: self._distance,
            129025: self._position,
            129026: self._course,
            129029: self._fix,
            130306: self._wind,
            130310: self._environment,
            130312: self._temperature,
            130316: self._temperature,
        }

    @override
    def encode(self, event: BusEvent, *, echo: bool = False) -> bytes:
        message = event.message
        handler = self._handlers.get(message.pgn)
        is_ais = self._ais.handles(message.pgn)
        if handler is None and not is_ais:
            return b""
        definition = self._database.identify(message.pgn, message.data)
        try:
            values = self._codec.decode(definition, message.data)
        except CodecError:
            return b""
        if handler is None:
            # Every report is about another vessel, so none of them waits.
            return self._ais.convert(message.pgn, values)
        self._now = event.timestamp
        return b"".join(
            sentence(body) for body in handler(values) if self._is_due(body)
        )

    @override
    def decoder(self, packet_type: PacketTypeLookup) -> StreamDecoder:
        return _NoDecoder(packet_type)

    # -- Remembered values ------------------------------------------------

    def _is_due(self, body: str) -> bool:
        # The relative and the true wind are two different sentences.
        fields = body.split(",")
        key = f"{fields[0]}{fields[2]}" if fields[0] == "MWV" else fields[0]
        elapsed = self._now - self._sent.get(key, -math.inf)
        # A clock which was set back must not silence the gateway.
        if 0 <= elapsed < _INTERVAL_SECONDS:
            return False
        self._sent[key] = self._now
        return True

    def _keep(self, **values: Any) -> None:
        for name, value in values.items():
            if value is not None:
                self._values[name] = (self._now, value)

    def _get(self, name: str) -> Any:
        moment, value = self._values.get(name, (-math.inf, None))
        return value if abs(self._now - moment) <= _VALID_SECONDS else None

    def _moment(self) -> datetime | None:
        return self._get("moment")

    def _remember_moment(self, values: Mapping[str, Any]) -> None:
        days, seconds = values.get("date"), values.get("time")
        if days is not None and seconds is not None:
            self._keep(moment=_EPOCH + timedelta(days=days, seconds=seconds))

    # -- One method for each PGN ------------------------------------------

    def _time(self, values: Mapping[str, Any]) -> list[str]:
        self._remember_moment(values)
        moment = self._moment()
        return [] if moment is None else [f"ZDA,{_clock(moment)},{moment:%d,%m,%Y},,"]

    def _rudder(self, values: Mapping[str, Any]) -> list[str]:
        angle = values.get("position")
        if angle is None:
            return []
        return [f"RSA,{math.degrees(angle):.1f},A,,"]

    def _heading(self, values: Mapping[str, Any]) -> list[str]:
        heading = values.get("heading")
        if heading is None:
            return []
        self._keep(variation=values.get("variation"))
        variation = self._get("variation")
        if values.get("reference") == _TRUE:
            self._keep(heading_true=heading)
            return [f"HDT,{_bearing(heading)},T"]
        if values.get("reference") != _MAGNETIC:
            return []
        deviation = values.get("deviation")
        magnetic = heading + (deviation or 0)
        self._keep(heading_magnetic=magnetic)
        result = [
            f"HDG,{_bearing(heading)},{_east_west(deviation)},{_east_west(variation)}",
            f"HDM,{_bearing(magnetic)},M",
        ]
        if variation is not None:
            self._keep(heading_true=magnetic + variation)
            result.append(f"HDT,{_bearing(magnetic + variation)},T")
        return result

    def _rate_of_turn(self, values: Mapping[str, Any]) -> list[str]:
        rate = values.get("rate")
        return [] if rate is None else [f"ROT,{math.degrees(rate) * 60:.1f},A"]

    def _variation(self, values: Mapping[str, Any]) -> list[str]:
        self._keep(variation=values.get("variation"))
        return []

    def _speed(self, values: Mapping[str, Any]) -> list[str]:
        speed = values.get("speedWaterReferenced")
        if speed is None:
            return []
        self._keep(speed_water=speed)
        true, magnetic = self._get("heading_true"), self._get("heading_magnetic")
        return [
            (
                f"VHW,{_bearing(true)},T,{_bearing(magnetic)},M,"
                f"{speed / _KNOT:.1f},N,{speed * 3.6:.1f},K"
            )
        ]

    def _depth(self, values: Mapping[str, Any]) -> list[str]:
        depth, offset = values.get("depth"), values.get("offset")
        if depth is None:
            return []
        return [
            f"DPT,{depth:.2f},{_number(offset, 2)}",
            f"DBT,{depth / _FOOT:.1f},f,{depth:.2f},M,{depth / _FATHOM:.1f},F",
        ]

    def _distance(self, values: Mapping[str, Any]) -> list[str]:
        total, trip = values.get("log"), values.get("tripLog")
        if total is None or trip is None:
            return []
        return [f"VLW,{total / 1852:.1f},N,{trip / 1852:.2f},N"]

    def _position(self, values: Mapping[str, Any]) -> list[str]:
        latitude, longitude = values.get("latitude"), values.get("longitude")
        if latitude is None or longitude is None:
            return []
        self._keep(position=(latitude, longitude))
        moment = self._moment()
        if moment is None:
            return []
        place = _place(latitude, longitude)
        return [f"GLL,{place},{_clock(moment)},A,A"]

    def _course(self, values: Mapping[str, Any]) -> list[str]:
        course, speed = values.get("cog"), values.get("sog")
        if course is None or speed is None:
            return []
        variation = self._get("variation")
        magnetic: float | None
        if values.get("cogReference") == _MAGNETIC:
            magnetic = course
            true = None if variation is None else course + variation
        else:
            true = course
            magnetic = None if variation is None else course - variation
        self._keep(course=true, speed_ground=speed)
        return [
            (
                f"VTG,{_bearing(true)},T,{_bearing(magnetic)},M,"
                f"{speed / _KNOT:.1f},N,{speed * 3.6:.1f},K,A"
            )
        ]

    def _fix(self, values: Mapping[str, Any]) -> list[str]:
        self._remember_moment(values)
        moment = self._moment()
        latitude, longitude = values.get("latitude"), values.get("longitude")
        if moment is None or latitude is None or longitude is None:
            return []
        self._keep(position=(latitude, longitude))
        place, clock = _place(latitude, longitude), _clock(moment)
        satellites = values.get("numberOfSvs")
        count = "" if satellites is None else f"{satellites:02d}"
        variation = self._get("variation")
        course, speed = self._get("course"), self._get("speed_ground")
        knots = None if speed is None else speed / _KNOT
        return [
            (
                f"RMC,{clock},A,{place},{_number(knots, 1)},{_bearing(course)},"
                f"{moment:%d%m%y},{_east_west(variation)},A"
            ),
            (
                f"GGA,{clock},{place},1,{count},{_number(values.get('hdop'), 1)},"
                f"{_number(values.get('altitude'), 1)},M,"
                f"{_number(values.get('geoidalSeparation'), 1)},M,,"
            ),
        ]

    def _wind(self, values: Mapping[str, Any]) -> list[str]:
        speed, angle = values.get("windSpeed"), values.get("windAngle")
        if speed is None or angle is None or values.get("reference") != _APPARENT:
            return []
        result = [f"MWV,{_bearing(angle)},R,{speed / _KNOT:.1f},N,A"]
        boat = self._get("speed_water")
        if boat is None:
            boat = self._get("speed_ground")
        if boat is None:
            return result
        ahead = speed * math.cos(angle) - boat
        aside = speed * math.sin(angle)
        true_speed, true_angle = math.hypot(ahead, aside), math.atan2(aside, ahead)
        result.append(f"MWV,{_bearing(true_angle)},T,{true_speed / _KNOT:.1f},N,A")
        true, magnetic = self._get("heading_true"), self._get("heading_magnetic")
        if true is not None or magnetic is not None:
            north = None if true is None else true + true_angle
            compass = None if magnetic is None else magnetic + true_angle
            result.append(
                f"MWD,{_bearing(north)},T,{_bearing(compass)},M,"
                f"{true_speed / _KNOT:.1f},N,{true_speed:.1f},M"
            )
        return result

    def _environment(self, values: Mapping[str, Any]) -> list[str]:
        return _water_temperature(values.get("waterTemperature"))

    def _temperature(self, values: Mapping[str, Any]) -> list[str]:
        # Like the gateway: only messages with data instance 0.
        if values.get("source") != _SEA or values.get("instance") != 0:
            return []
        value = values.get("temperature", values.get("actualTemperature"))
        return _water_temperature(value)


def sentence(body: str) -> bytes:
    """Add the talker, the checksum and the line end."""
    text = _TALKER + body
    checksum = 0
    for letter in text.encode("ascii"):
        checksum ^= letter
    return f"${text}*{checksum:02X}\r\n".encode("ascii")


def _water_temperature(kelvin: float | None) -> list[str]:
    return [] if kelvin is None else [f"MTW,{kelvin - _ZERO_CELSIUS:.1f},C"]


def _number(value: float | None, digits: int) -> str:
    return "" if value is None else f"{value:.{digits}f}"


def _bearing(radians: float | None) -> str:
    if radians is None:
        return ""
    # Round first: 359.96 has to become 0.0 and not 360.0.
    return f"{round(math.degrees(radians) % 360, 1) % 360:.1f}"


def _east_west(radians: float | None) -> str:
    if radians is None:
        return ","
    return f"{abs(math.degrees(radians)):.1f},{'W' if radians < 0 else 'E'}"


def _clock(moment: datetime) -> str:
    return f"{moment:%H%M%S}.{moment.microsecond // 10_000:02d}"


def _place(latitude: float, longitude: float) -> str:
    return (
        f"{_minutes(latitude, 2)},{'S' if latitude < 0 else 'N'},"
        f"{_minutes(longitude, 3)},{'W' if longitude < 0 else 'E'}"
    )


def _minutes(degrees: float, width: int) -> str:
    # Whole units of 0.0001 minute, so that 59.99999 does not become 60.
    whole, rest = divmod(round(abs(degrees) * 600_000), 600_000)
    return f"{whole:0{width}d}{rest / 10_000:07.4f}"
