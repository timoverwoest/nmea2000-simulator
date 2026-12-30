"""AIS messages as NMEA 0183 sentences: the radio message itself, packed in text.

Which PGN becomes which message follows appendix D of the manual of the Yacht
Devices YDWG-02; the bits follow ITU-R M.1371. The radio slots are left empty,
because an app does not use them.
"""

from __future__ import annotations

from collections.abc import Callable, Mapping
from datetime import date, timedelta
import math
from typing import Any

_KNOT = 1852 / 3600
_EPOCH = date(1970, 1, 1)
# A sentence has at most 82 characters.
_MAX_PAYLOAD = 60
# The receiver tells the channel, and whether the message is about the own vessel.
_CHANNELS = {0: "A", 1: "B", 2: "A", 3: "B"}
_FIRST_OWN = 2

type _Values = Mapping[str, Any]


class _Bits:
    """Collects fields into one long number."""

    def __init__(self, message: int, values: _Values) -> None:
        self._value = 0
        self.size = 0
        self.add(6, message)
        self.add(2, values.get("repeatIndicator") or 0)
        self.add(30, values["userId"])

    def add(self, size: int, value: int) -> None:
        """Add a number; a negative one as two's complement."""
        self._value = self._value << size | value & (1 << size) - 1
        self.size += size

    def text(self, length: int, value: str | None) -> None:
        """Add characters of six bits, filled up with @."""
        for letter in (value or "").upper()[:length].ljust(length, "@"):
            code = ord(letter)
            self.add(6, code & 63 if 32 <= code < 96 else ord("?"))

    def payload(self) -> tuple[str, int]:
        """Return the text, and how many bits at its end mean nothing."""
        spare = -self.size % 6
        value = self._value << spare
        codes = (value >> at & 63 for at in range(self.size + spare - 6, -1, -6))
        return "".join(chr(code + (48 if code < 40 else 56)) for code in codes), spare


class AisSentences:
    """Converts the PGNs of an AIS receiver."""

    def __init__(self) -> None:
        """Start numbering the messages which need more than one sentence."""
        self._sequence = 0
        self._builders: dict[int, Callable[[_Values], _Bits]] = {
            129038: _position_a,
            129039: _position_b,
            129040: _extended_b,
            129794: _static_a,
            129809: _static_b_name,
            129810: _static_b_details,
        }

    def handles(self, pgn: int) -> bool:
        """Return whether a PGN is an AIS message."""
        return pgn in self._builders

    def convert(self, pgn: int, values: _Values) -> bytes:
        """Return the sentences of one message."""
        if values.get("userId") is None:
            return b""
        payload, spare = self._builders[pgn](values).payload()
        parts = [
            payload[start : start + _MAX_PAYLOAD]
            for start in range(0, len(payload), _MAX_PAYLOAD)
        ]
        number = ""
        if len(parts) > 1:
            number = str(self._sequence)
            self._sequence = (self._sequence + 1) % 10
        source = values.get("aisTransceiverInformation") or 0
        kind = "VDO" if source >= _FIRST_OWN else "VDM"
        channel = _CHANNELS.get(source, "")
        return b"".join(
            _sentence(
                f"AI{kind},{len(parts)},{index},{number},{channel},{part},"
                f"{spare if index == len(parts) else 0}"
            )
            for index, part in enumerate(parts, 1)
        )


def _sentence(text: str) -> bytes:
    checksum = 0
    for letter in text.encode("ascii"):
        checksum ^= letter
    return f"!{text}*{checksum:02X}\r\n".encode("ascii")


# -- One function for each PGN --------------------------------------------


def _position_a(values: _Values) -> _Bits:
    message = values.get("messageId")
    bits = _Bits(message if message in {1, 2, 3} else 1, values)
    status = values.get("navStatus")
    bits.add(4, 15 if status is None else status)
    bits.add(8, _rate_of_turn(values.get("rateOfTurn")))
    _add_movement(bits, values, values.get("heading"))
    bits.add(2, values.get("specialManeuverIndicator") or 0)
    bits.add(3, 0)
    bits.add(1, values.get("raim") or 0)
    bits.add(19, 0)
    return bits


def _position_b(values: _Values) -> _Bits:
    bits = _Bits(18, values)
    bits.add(8, 0)
    _add_movement(bits, values, values.get("heading"))
    bits.add(2, 0)
    for name in (
        "unitType",
        "integratedDisplay",
        "dsc",
        "band",
        "canHandleMsg22",
        "aisMode",
        "raim",
    ):
        bits.add(1, values.get(name) or 0)
    bits.add(20, 0)
    return bits


def _extended_b(values: _Values) -> _Bits:
    bits = _Bits(19, values)
    bits.add(8, 0)
    _add_movement(bits, values, values.get("trueHeading"))
    bits.add(4, 0)
    bits.text(20, values.get("name"))
    bits.add(8, values.get("typeOfShip") or 0)
    _add_size(bits, values)
    bits.add(4, values.get("gnssType") or 0)
    for name in ("raim", "dte", "aisMode"):
        bits.add(1, values.get(name) or 0)
    bits.add(4, 0)
    return bits


def _static_a(values: _Values) -> _Bits:
    bits = _Bits(5, values)
    bits.add(2, values.get("aisVersionIndicator") or 0)
    bits.add(30, values.get("imoNumber") or 0)
    bits.text(7, values.get("callsign"))
    bits.text(20, values.get("name"))
    bits.add(8, values.get("typeOfShip") or 0)
    _add_size(bits, values)
    bits.add(4, values.get("gnssType") or 0)
    days, seconds = values.get("etaDate"), values.get("etaTime")
    day = None if days is None else _EPOCH + timedelta(days=days)
    bits.add(4, 0 if day is None else day.month)
    bits.add(5, 0 if day is None else day.day)
    minutes = None if seconds is None else int(seconds / 60) % 1440
    hour, minute = (24, 60) if minutes is None else divmod(minutes, 60)
    bits.add(5, hour)
    bits.add(6, minute)
    bits.add(8, min(round((values.get("draft") or 0) * 10), 255))
    bits.text(20, values.get("destination"))
    bits.add(1, values.get("dte") or 0)
    bits.add(1, 0)
    return bits


def _static_b_name(values: _Values) -> _Bits:
    bits = _Bits(24, values)
    bits.add(2, 0)
    bits.text(20, values.get("name"))
    bits.add(8, 0)
    return bits


def _static_b_details(values: _Values) -> _Bits:
    bits = _Bits(24, values)
    bits.add(2, 1)
    bits.add(8, values.get("typeOfShip") or 0)
    bits.text(7, values.get("vendorId"))
    bits.text(7, values.get("callsign"))
    _add_size(bits, values)
    bits.add(4, values.get("gnssType") or 0)
    bits.add(2, 0)
    return bits


# -- Shared fields --------------------------------------------------------


def _add_movement(bits: _Bits, values: _Values, heading: float | None) -> None:
    """Add speed, position, course and heading, each with its own "unknown"."""
    speed, course = values.get("sog"), values.get("cog")
    bits.add(10, 1023 if speed is None else min(round(speed / _KNOT * 10), 1022))
    bits.add(1, values.get("positionAccuracy") or 0)
    for name, size, unknown in (("longitude", 28, 181), ("latitude", 27, 91)):
        degrees = values.get(name)
        bits.add(size, round((unknown if degrees is None else degrees) * 600_000))
    bits.add(12, 3600 if course is None else round(math.degrees(course) * 10) % 3600)
    bits.add(9, 511 if heading is None else round(math.degrees(heading)) % 360)
    second = values.get("timeStamp")
    bits.add(6, 60 if second is None else second)


def _rate_of_turn(rate: float | None) -> int:
    """Return 4.733 times the root of the degrees per minute."""
    if rate is None:
        return -128
    size = 4.733 * math.sqrt(abs(math.degrees(rate) * 60))
    return round(math.copysign(min(size, 126), rate))


def _add_size(bits: _Bits, values: _Values) -> None:
    """Add the distances from the antenna to bow, stern, port and starboard."""
    length, beam = values.get("length") or 0, values.get("beam") or 0
    bow = min(values.get("positionReferenceFromBow") or 0, length)
    starboard = min(values.get("positionReferenceFromStarboard") or 0, beam)
    for size, meters in (
        (9, bow),
        (9, length - bow),
        (6, beam - starboard),
        (6, starboard),
    ):
        bits.add(size, min(round(meters), (1 << size) - 1))
