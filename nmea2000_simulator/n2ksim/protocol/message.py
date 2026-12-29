"""CAN frames and complete NMEA 2000 messages."""

from __future__ import annotations

from dataclasses import dataclass, field
import time

BROADCAST = 255
NULL_ADDRESS = 254
MAX_ADDRESS = 253
_PDU2_START = 240


@dataclass(frozen=True, slots=True)
class CanId:
    """The four parts of a 29-bit NMEA 2000 CAN identifier."""

    priority: int
    pgn: int
    source: int
    destination: int = BROADCAST

    @classmethod
    def from_int(cls, value: int) -> CanId:
        """Split a 29-bit identifier into its parts."""
        source = value & 0xFF
        pdu_specific = (value >> 8) & 0xFF
        pdu_format = (value >> 16) & 0xFF
        page = (value >> 24) & 0x03
        priority = (value >> 26) & 0x07
        pgn = (page << 16) | (pdu_format << 8)
        if pdu_format < _PDU2_START:
            return cls(priority, pgn, source, pdu_specific)
        return cls(priority, pgn | pdu_specific, source)

    def to_int(self) -> int:
        """Combine the parts into a 29-bit identifier."""
        value = (self.priority & 0x07) << 26 | self.pgn << 8 | self.source
        if is_addressed(self.pgn):
            value |= self.destination << 8
        return value


def is_addressed(pgn: int) -> bool:
    """Return whether a PGN carries a destination address (PDU1 format)."""
    return (pgn >> 8) & 0xFF < _PDU2_START


def is_proprietary(pgn: int) -> bool:
    """Return whether a PGN lies in a manufacturer proprietary range."""
    return (
        pgn in (0xEF00, 0x1EF00) or 0xFF00 <= pgn <= 0xFFFF or 0x1FF00 <= pgn <= 0x1FFFF
    )


@dataclass(frozen=True, slots=True)
class Frame:
    """One CAN frame with a 29-bit identifier."""

    can_id: CanId
    data: bytes


@dataclass(frozen=True, slots=True)
class Message:
    """One complete NMEA 2000 message, independent of how it is transported."""

    pgn: int
    source: int
    data: bytes
    destination: int = BROADCAST
    priority: int = 6
    timestamp: float = field(default_factory=time.time)

    def __post_init__(self) -> None:
        """Reject values which do not fit in a CAN identifier."""
        if not 0 <= self.pgn <= 0x3FFFF:
            raise ValueError(f"PGN {self.pgn} is out of range")
        if is_addressed(self.pgn) and self.pgn & 0xFF:
            raise ValueError(f"PGN {self.pgn} is not a valid addressed PGN")
        if not 0 <= self.source <= 0xFF or not 0 <= self.destination <= 0xFF:
            raise ValueError("Address is out of range")
        if not 0 <= self.priority <= 7:
            raise ValueError(f"Priority {self.priority} is out of range")

    @property
    def can_id(self) -> CanId:
        """Return the CAN identifier of this message."""
        return CanId(self.priority, self.pgn, self.source, self.destination)
