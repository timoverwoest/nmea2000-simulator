"""The line and byte formats of common NMEA 2000 gateways.

Sources: the parsers of canboatjs (used by Signal K) and of the Python library
nmea2000 (used by the Home Assistant integration of the same name). See
``docs/bronnen.md``.
"""

from __future__ import annotations

from abc import ABC, abstractmethod
from datetime import UTC, datetime
import logging
import re
from typing import override

from ..bus import BusEvent
from ..protocol.message import CanId, Frame, Message, is_addressed
from ..protocol.transport import FRAME_SIZE, PacketTypeLookup, Reassembler

_LOGGER = logging.getLogger(__name__)

_MAX_BUFFER = 8192
_SAMPLE_SIZE = 200
_MAX_CAN_ID = 0x1FFFFFFF


class StreamDecoder(ABC):
    """Turns received bytes into messages; keeps an unfinished tail."""

    def __init__(self, packet_type: PacketTypeLookup) -> None:
        """Start with an empty buffer."""
        self._reassembler = Reassembler(packet_type)
        self._buffer = bytearray()
        self.errors = 0
        # Who sends the data, for the debug log.
        self.name = ""
        self._sample = b""

    def feed(self, data: bytes) -> list[Message]:
        """Process received bytes."""
        self._buffer += data
        messages = self._take()
        if len(self._buffer) > _MAX_BUFFER:
            self._reject(self._buffer)
            self._buffer.clear()
        if self._sample:
            # One line for all errors in the same data: nonsense can come in fast.
            _LOGGER.debug("%s sent something unknown: %r", self.name, self._sample)
            self._sample = b""
        return messages

    def _reject(self, data: bytes | bytearray) -> None:
        self.errors += 1
        self._sample = self._sample or bytes(data[:_SAMPLE_SIZE])

    @abstractmethod
    def _take(self) -> list[Message]:
        """Remove everything complete from the buffer."""

    def _add_frame(self, can_id: int, data: bytes) -> Message | None:
        return self._reassembler.add(Frame(CanId.from_int(can_id), data))


class TextDecoder(StreamDecoder):
    """Decodes lines; accepts every text format, whatever the port sends."""

    _FRAME = re.compile(
        r"(?:\d\d:\d\d:\d\d\.\d+ +[RT] +)?([0-9A-F]{8})((?: +[0-9A-F]{2}){1,8})",
        re.IGNORECASE,
    )
    _MESSAGE = re.compile(
        r"(?:A\d+\.\d+ +)?([0-9A-F]{2})([0-9A-F]{2})([0-9A-F])"
        r" +([0-9A-F]{5,6}) +((?:[0-9A-F]{2}){1,1785})",
        re.IGNORECASE,
    )

    @override
    def _take(self) -> list[Message]:
        *lines, rest = self._buffer.split(b"\n")
        self._buffer = bytearray(rest)
        messages = []
        for raw in lines:
            line = raw.decode("ascii", errors="replace").strip()
            if not line:
                continue
            try:
                message = self._parse(line)
            except ValueError:
                self._reject(raw)
                continue
            if message is not None:
                messages.append(message)
        return messages

    def _parse(self, line: str) -> Message | None:
        if match := self._FRAME.fullmatch(line):
            can_id = int(match[1], 16)
            if can_id > _MAX_CAN_ID:
                raise ValueError("Not a CAN identifier")
            return self._add_frame(can_id, bytes.fromhex(match[2]))
        if match := self._MESSAGE.fullmatch(line):
            source, destination, priority, pgn = (
                int(match[i], 16) for i in range(1, 5)
            )
            return Message(
                pgn, source, bytes.fromhex(match[5]), destination, priority & 7
            )
        raise ValueError("Unknown line format")


class EbyteDecoder(StreamDecoder):
    """Decodes the binary frames of an EBYTE CAN server.

    A frame is a type byte (extended flag and length), the identifier and the
    data. The gateway always sends 13 bytes; the Python library leaves out the
    padding of short frames, so both have to be recognized.
    """

    _HEADER = 5
    _SIZE = 13

    @override
    def _take(self) -> list[Message]:
        messages = []
        while len(self._buffer) >= self._HEADER:
            if not self._is_header(0):
                self._reject(self._buffer)
                del self._buffer[0]
                continue
            length = self._buffer[0] & 0x0F
            if len(self._buffer) < self._HEADER + length:
                break
            can_id = int.from_bytes(self._buffer[1:5], "big")
            data = bytes(self._buffer[self._HEADER : self._HEADER + length])
            del self._buffer[: self._frame_size(length)]
            if message := self._add_frame(can_id, data):
                messages.append(message)
        return messages

    def _is_header(self, position: int) -> bool:
        kind, first = self._buffer[position], self._buffer[position + 1]
        return bool(kind & 0x80) and 1 <= kind & 0x0F <= FRAME_SIZE and first < 0x20

    def _frame_size(self, length: int) -> int:
        short = self._HEADER + length
        available = len(self._buffer)
        if available >= self._SIZE and (
            available < self._SIZE + self._HEADER or self._is_header(self._SIZE)
        ):
            # Only treat it as short when a new frame starts right behind it.
            follows = available >= short + self._HEADER and self._is_header(short)
            return short if follows and length < FRAME_SIZE else self._SIZE
        return short


class WireFormat(ABC):
    """How a gateway presents the bus to its clients."""

    name: str
    echoes = False

    @abstractmethod
    def encode(self, event: BusEvent, *, echo: bool = False) -> bytes:
        """Return a message as the gateway sends it."""

    @abstractmethod
    def decoder(self, packet_type: PacketTypeLookup) -> StreamDecoder:
        """Return a decoder for one client."""


def _clock(event: BusEvent) -> str:
    """Return the time of day, such as 16:29:27.082."""
    moment = datetime.fromtimestamp(event.timestamp, UTC)
    return moment.time().isoformat("milliseconds")


class YachtDevicesRaw(WireFormat):
    """RAW mode of the Yacht Devices YDWG-02 and YDEN-02: a line per frame."""

    name = "ydwg_raw"
    # This gateway reports the messages of a client back to it, marked "T".
    echoes = True

    @override
    def encode(self, event: BusEvent, *, echo: bool = False) -> bytes:
        # All frames of a message have the same identifier.
        can_id = event.frames[0].can_id.to_int()
        start = f"{_clock(event)} {'T' if echo else 'R'} {can_id:08X} "
        return "".join(
            f"{start}{frame.data.hex(' ').upper()}\r\n" for frame in event.frames
        ).encode("ascii")

    @override
    def decoder(self, packet_type: PacketTypeLookup) -> StreamDecoder:
        return TextDecoder(packet_type)


class ActisenseAscii(WireFormat):
    """N2K ASCII of the Actisense W2K-1: a line per complete message."""

    name = "n2k_ascii"

    @override
    def encode(self, event: BusEvent, *, echo: bool = False) -> bytes:
        message = event.message
        time = _clock(event).replace(":", "")
        target = message.destination if is_addressed(message.pgn) else 0xFF
        return (
            f"A{time} {message.source:02X}{target:02X}{message.priority:X} "
            f"{message.pgn:05X} {message.data.hex().upper()}\r\n"
        ).encode("ascii")

    @override
    def decoder(self, packet_type: PacketTypeLookup) -> StreamDecoder:
        return TextDecoder(packet_type)


class Ebyte(WireFormat):
    """Binary frames of the EBYTE ECAN-W01S and ECAN-E01."""

    name = "ebyte"

    @override
    def encode(self, event: BusEvent, *, echo: bool = False) -> bytes:
        return b"".join(
            bytes([0x80 | len(frame.data)])
            + frame.can_id.to_int().to_bytes(4, "big")
            + frame.data.ljust(FRAME_SIZE, b"\0")
            for frame in event.frames
        )

    @override
    def decoder(self, packet_type: PacketTypeLookup) -> StreamDecoder:
        return EbyteDecoder(packet_type)
