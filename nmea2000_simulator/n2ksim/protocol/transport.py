"""Splitting messages into CAN frames and putting them back together.

NMEA 2000 has three ways to carry a message:

* a single frame of up to 8 bytes;
* fast packet: up to 223 bytes in up to 32 frames;
* ISO 11783 transport protocol: a broadcast announcement (PGN 60416) followed
  by numbered data frames (PGN 60160).
"""

from __future__ import annotations

from collections.abc import Callable
from dataclasses import dataclass, field
from enum import StrEnum
import time

from .message import BROADCAST, CanId, Frame, Message

FRAME_SIZE = 8
FAST_PACKET_MAX = 223
PGN_TP_DATA = 60160
PGN_TP_CONTROL = 60416
_TP_BROADCAST_ANNOUNCE = 32
_TP_MAX = 1785
_FIRST_CHUNK = 6
_NEXT_CHUNK = 7
_SESSION_TIMEOUT = 2.0
_MAX_SESSIONS = 512


class PacketType(StrEnum):
    """How a PGN is carried on the CAN bus."""

    SINGLE = "Single"
    FAST = "Fast"
    ISO = "ISO"


type PacketTypeLookup = Callable[[int], PacketType]


class Fragmenter:
    """Splits messages into CAN frames."""

    def __init__(self, packet_type: PacketTypeLookup) -> None:
        """Initialize with a lookup which tells how a PGN is carried."""
        self._packet_type = packet_type
        self._sequences: dict[tuple[int, int], int] = {}

    def split(self, message: Message) -> list[Frame]:
        """Return the CAN frames for one message."""
        packet_type = self._packet_type(message.pgn)
        if packet_type is PacketType.FAST:
            return self._split_fast(message)
        if packet_type is PacketType.ISO or len(message.data) > FRAME_SIZE:
            return self._split_iso(message)
        return [Frame(message.can_id, message.data)]

    def _split_fast(self, message: Message) -> list[Frame]:
        data = message.data
        if len(data) > FAST_PACKET_MAX:
            raise ValueError(f"{len(data)} bytes do not fit in a fast packet")
        key = (message.pgn, message.source)
        sequence = self._sequences.get(key, 0)
        self._sequences[key] = (sequence + 1) % 8
        header = sequence << 5
        chunks = [bytes([header, len(data)]) + data[:_FIRST_CHUNK]]
        chunks.extend(
            bytes([header | number]) + data[start : start + _NEXT_CHUNK]
            for number, start in enumerate(
                range(_FIRST_CHUNK, len(data), _NEXT_CHUNK), start=1
            )
        )
        can_id = message.can_id
        return [Frame(can_id, chunk.ljust(FRAME_SIZE, b"\xff")) for chunk in chunks]

    def _split_iso(self, message: Message) -> list[Frame]:
        data = message.data
        if len(data) > _TP_MAX:
            raise ValueError(f"{len(data)} bytes do not fit in an ISO transfer")
        chunks = [
            data[start : start + _NEXT_CHUNK]
            for start in range(0, len(data), _NEXT_CHUNK)
        ]
        announce = (
            bytes([_TP_BROADCAST_ANNOUNCE])
            + len(data).to_bytes(2, "little")
            + bytes([len(chunks), 0xFF])
            + message.pgn.to_bytes(3, "little")
        )
        control = CanId(7, PGN_TP_CONTROL, message.source, BROADCAST)
        transfer = CanId(7, PGN_TP_DATA, message.source, BROADCAST)
        return [
            Frame(control, announce),
            *(
                Frame(transfer, bytes([number]) + chunk.ljust(_NEXT_CHUNK, b"\xff"))
                for number, chunk in enumerate(chunks, start=1)
            ),
        ]


@dataclass(slots=True)
class _Session:
    """A message of which not all frames have arrived."""

    can_id: CanId
    length: int
    started: float
    chunks: dict[int, bytes] = field(default_factory=dict)

    def data(self) -> bytes | None:
        """Return the payload when every frame is present."""
        payload = b"".join(self.chunks[number] for number in sorted(self.chunks))
        return payload[: self.length] if len(payload) >= self.length else None


class Reassembler:
    """Puts CAN frames back together into messages."""

    def __init__(
        self,
        packet_type: PacketTypeLookup,
        clock: Callable[[], float] = time.monotonic,
    ) -> None:
        """Initialize with a lookup which tells how a PGN is carried."""
        self._packet_type = packet_type
        self._clock = clock
        self._sessions: dict[tuple[int, int, int, int], _Session] = {}

    def add(self, frame: Frame) -> Message | None:
        """Process one frame and return a message once it is complete.

        The frames of a broadcast transfer are part of the message they carry.
        Other transport protocol frames are returned as they are.
        """
        can_id = frame.can_id
        if can_id.pgn == PGN_TP_DATA:
            key = (PGN_TP_DATA, can_id.source, 0, 0)
            if (session := self._sessions.get(key)) is not None:
                return self._add_iso_data(key, session, frame)
        elif can_id.pgn == PGN_TP_CONTROL and self._open_iso(frame):
            return None
        if self._packet_type(can_id.pgn) is PacketType.FAST:
            return self._add_fast(frame)
        return self._message(can_id, frame.data)

    def _add_fast(self, frame: Frame) -> Message | None:
        if len(frame.data) < 2:
            return None
        can_id = frame.can_id
        number = frame.data[0] & 0x1F
        sequence = frame.data[0] >> 5
        key = (can_id.pgn, can_id.source, can_id.destination, sequence)
        if number == 0:
            session = self._open(key, can_id, frame.data[1])
            session.chunks[0] = frame.data[2:]
        else:
            found = self._sessions.get(key)
            # A missing frame makes the message unusable: drop it as a whole.
            if found is None or len(found.chunks) != number:
                self._sessions.pop(key, None)
                return None
            session = found
            session.chunks[number] = frame.data[1:]
        return self._complete(key, session)

    def _open_iso(self, frame: Frame) -> bool:
        if len(frame.data) < FRAME_SIZE or frame.data[0] != _TP_BROADCAST_ANNOUNCE:
            return False
        length = int.from_bytes(frame.data[1:3], "little")
        pgn = int.from_bytes(frame.data[5:8], "little")
        source = frame.can_id.source
        if not 0 < length <= _TP_MAX or pgn > 0x3FFFF:
            return False
        self._open((PGN_TP_DATA, source, 0, 0), CanId(7, pgn, source), length)
        return True

    def _add_iso_data(
        self, key: tuple[int, int, int, int], session: _Session, frame: Frame
    ) -> Message | None:
        if not frame.data or frame.data[0] != len(session.chunks) + 1:
            del self._sessions[key]
            return None
        session.chunks[frame.data[0]] = frame.data[1:]
        return self._complete(key, session)

    def _open(
        self, key: tuple[int, int, int, int], can_id: CanId, length: int
    ) -> _Session:
        now = self._clock()
        if len(self._sessions) >= _MAX_SESSIONS:
            self._sessions = {
                other: session
                for other, session in self._sessions.items()
                if now - session.started < _SESSION_TIMEOUT
            }
        if len(self._sessions) >= _MAX_SESSIONS:
            self._sessions.clear()
        session = _Session(can_id, length, now)
        self._sessions[key] = session
        return session

    def _complete(
        self, key: tuple[int, int, int, int], session: _Session
    ) -> Message | None:
        data = session.data()
        if data is None:
            return None
        del self._sessions[key]
        return self._message(session.can_id, data)

    @staticmethod
    def _message(can_id: CanId, data: bytes) -> Message | None:
        try:
            return Message(
                can_id.pgn, can_id.source, data, can_id.destination, can_id.priority
            )
        except ValueError:
            return None
