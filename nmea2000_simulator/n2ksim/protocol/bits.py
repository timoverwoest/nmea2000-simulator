"""Reading and writing little-endian bit fields."""

from __future__ import annotations


class BitWriter:
    """Collects bit fields; the first field ends up in the lowest bits."""

    def __init__(self) -> None:
        """Start with an empty buffer."""
        self._value = 0
        self.position = 0

    def write(self, raw: int, bits: int) -> None:
        """Append the lowest bits of a value."""
        self._value |= (raw & ((1 << bits) - 1)) << self.position
        self.position += bits

    def write_bytes(self, data: bytes) -> None:
        """Append whole bytes."""
        self.write(int.from_bytes(data, "little"), len(data) * 8)

    def to_bytes(self) -> bytes:
        """Return the buffer; unused bits of the last byte are 1."""
        size = (self.position + 7) // 8
        padding = size * 8 - self.position
        value = self._value | ((1 << padding) - 1) << self.position
        return value.to_bytes(size, "little")


class BitReader:
    """Takes bit fields from a buffer, lowest bits first."""

    def __init__(self, data: bytes) -> None:
        """Start at the first bit of the data."""
        self._value = int.from_bytes(data, "little")
        self._size = len(data) * 8
        self.position = 0

    @property
    def remaining(self) -> int:
        """Return the number of bits not read yet."""
        return self._size - self.position

    def read(self, bits: int) -> int | None:
        """Return the next bits, or None when the data ends before that."""
        if bits > self.remaining:
            self.position = self._size
            return None
        raw = (self._value >> self.position) & ((1 << bits) - 1)
        self.position += bits
        return raw

    def read_bytes(self, count: int) -> bytes | None:
        """Return the next whole bytes, or None when the data ends before that."""
        raw = self.read(count * 8)
        return None if raw is None else raw.to_bytes(count, "little")
