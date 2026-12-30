"""The virtual NMEA 2000 cable which connects all parts of the application.

It behaves like the CAN bus on board. All devices share 250 kbit/s, one frame is
on the cable at a time, and the frame with the lowest identifier goes first. A
message arrives when its last frame has passed.
"""

from __future__ import annotations

from collections import Counter
from collections.abc import Callable
from dataclasses import dataclass, field
import heapq
import math
import time

from .protocol.message import Frame, Message
from .protocol.transport import Fragmenter

SIMULATOR = "simulator"
GATEWAY = "gateway"
BUS_BITS_PER_SECOND = 250_000
# An extended CAN frame has 67 bits besides its data; about one in ten bits is
# added by bit stuffing. The time on the cable is therefore an estimate.
_FRAME_OVERHEAD_BITS = 67
_STUFFING = 1.1
# The size of the buffer of one sender: over half a second of a full bus.
_MAX_WAITING_FRAMES = 1000
# So long after a loss, the bus still counts as overloaded.
_LOSS_SECONDS = 5
# Assumptions: from half full, small messages start to wait noticeably, and above
# 90 % the messages with a low priority hardly get through.
_BUSY_PERCENT = 50
_OVERLOADED_PERCENT = 90


@dataclass(frozen=True, slots=True)
class BusEvent:
    """A message on the bus, with the frames that carry it."""

    message: Message
    frames: list[Frame]
    origin: str
    # How long it took from the offer until the last frame had passed.
    delay: float = 0
    # The time of day at which the last frame had passed.
    timestamp: float = field(default_factory=time.time)

    @property
    def received(self) -> bool:
        """Return whether the message comes from outside the simulator."""
        return self.origin != SIMULATOR

    @property
    def bits(self) -> float:
        """Return an estimate of the time on the cable, in bits."""
        return sum(map(_frame_bits, self.frames))


@dataclass(slots=True)
class _Transfer:
    """A message of which not all frames have passed."""

    message: Message
    frames: list[Frame]
    origin: str
    buffer: str
    offered: float
    passed: int = 0


type Listener = Callable[[BusEvent], None]


class Bus:
    """Carries every message to all listeners, at the speed of a real bus."""

    def __init__(
        self, fragmenter: Fragmenter, clock: Callable[[], float] = time.monotonic
    ) -> None:
        """Initialize without listeners."""
        self._fragmenter = fragmenter
        self._clock = clock
        self._listeners: list[Listener] = []
        # Sorted by CAN identifier, and then by order of arrival.
        self._queue: list[tuple[int, int, _Transfer]] = []
        # The number of waiting frames in each buffer.
        self._waiting: Counter[str] = Counter()
        self._count = 0
        self._free = 0.0
        self.sending = True
        self.receiving = True
        self.skipped = 0
        self.refused = 0
        self._last_loss = -math.inf
        # Called when there is something to carry.
        self.wake: Callable[[], None] = lambda: None

    def subscribe(self, listener: Listener) -> None:
        """Add a listener; it must not block."""
        self._listeners.append(listener)

    def _is_on(self, *, received: bool) -> bool:
        return self.receiving if received else self.sending

    def has_room(self, buffer: str = SIMULATOR) -> bool:
        """Return whether a buffer has room for another message."""
        return self._waiting[buffer] < _MAX_WAITING_FRAMES

    def is_waiting(self, buffer: str) -> bool:
        """Return whether a buffer holds a message which has not passed yet."""
        return self._waiting[buffer] > 0

    def skip(self) -> None:
        """Note that a device had no chance to send a value."""
        self.skipped += 1
        self._last_loss = self._clock()

    def refuse(self) -> None:
        """Note that the full buffer of the gateway cost a message."""
        self.refused += 1
        self._last_loss = self._clock()

    def state(self, load: float) -> str:
        """Return how the bus copes, given its load as a percentage."""
        if (
            load >= _OVERLOADED_PERCENT
            or self._clock() - self._last_loss < _LOSS_SECONDS
        ):
            return "overloaded"
        return "busy" if load >= _BUSY_PERCENT else "calm"

    def publish(
        self, message: Message, origin: str = SIMULATOR, buffer: str | None = None
    ) -> bool:
        """Offer a message to the bus; return whether it was accepted.

        Every sender has its own buffer, so that one can not block another. The
        gateway is one device on the bus, with one buffer for all its clients.
        """
        received = origin != SIMULATOR
        buffer = buffer or (GATEWAY if received else SIMULATOR)
        if not self._is_on(received=received):
            return False
        try:
            frames = self._fragmenter.split(message)
        except ValueError:
            # Longer than the bus can carry; only a text format allows it.
            self.refused += received
            return False
        if not self.has_room(buffer):
            if received:
                self.refuse()
            return False
        now = self._clock()
        if not self._queue:
            self._free = max(self._free, now)
        self._count += 1
        self._waiting[buffer] += len(frames)
        transfer = _Transfer(message, frames, origin, buffer, now)
        heapq.heappush(self._queue, (frames[0].can_id.to_int(), self._count, transfer))
        self.wake()
        return True

    def advance(self) -> float:
        """Carry what had time to pass; return the time until the next frame."""
        now = self._clock()
        while self._queue:
            transfer = self._queue[0][2]
            bits = _frame_bits(transfer.frames[transfer.passed])
            end = self._free + bits / BUS_BITS_PER_SECOND
            if end > now:
                return end - now
            self._free = end
            transfer.passed += 1
            if transfer.passed == len(transfer.frames):
                heapq.heappop(self._queue)
                self._deliver(transfer)
        return math.inf

    def _deliver(self, transfer: _Transfer) -> None:
        self._waiting[transfer.buffer] -= len(transfer.frames)
        if not self._waiting[transfer.buffer]:
            del self._waiting[transfer.buffer]
        event = BusEvent(
            transfer.message,
            transfer.frames,
            transfer.origin,
            self._free - transfer.offered,
        )
        # Switching off also stops what was still waiting.
        if self._is_on(received=event.received):
            for listener in self._listeners:
                listener(event)


def _frame_bits(frame: Frame) -> float:
    return (_FRAME_OVERHEAD_BITS + 8 * len(frame.data)) * _STUFFING
