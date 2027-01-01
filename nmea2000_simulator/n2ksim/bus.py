"""The virtual NMEA 2000 cable which connects all parts of the application.

It behaves like the CAN bus on board. All devices share 250 kbit/s, one frame is
on the cable at a time, and the frame with the lowest identifier goes first. A
message arrives when its last frame has passed. What waits too long expires.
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
# Assumptions: a value which has waited longer is too old to be of use. The full buffer
# of the gateway needs more time, also on a busy bus. What the simulator says only once,
# such as the address of a device, does not get old.
_MAX_WAIT_SECONDS = 1
_MAX_WAITS = {GATEWAY: 5, SIMULATOR: math.inf}
# Looking for messages which are too old takes time; this is often enough.
_EXPIRY_STEP_SECONDS = 0.1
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
# Gets the origin and the buffer of a message which waited too long.
type LossListener = Callable[[str, str], None]


class Bus:
    """Carries every message to all listeners, at the speed of a real bus."""

    def __init__(
        self, fragmenter: Fragmenter, clock: Callable[[], float] = time.monotonic
    ) -> None:
        """Initialize without listeners."""
        self._fragmenter = fragmenter
        self._clock = clock
        self._listeners: list[Listener] = []
        self._loss_listeners: list[LossListener] = []
        # Sorted by CAN identifier, and then by order of arrival.
        self._queue: list[tuple[int, int, _Transfer]] = []
        # The number of waiting frames in each buffer.
        self._waiting: Counter[str] = Counter()
        self._count = 0
        self._free = 0.0
        self._next_expiry = 0.0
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

    def subscribe_to_losses(self, listener: LossListener) -> None:
        """Add a listener for what expires; it must not block."""
        self._loss_listeners.append(listener)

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
        """Note that a message of a server was lost at the gateway."""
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
        delay = self._carry(now)
        if self._queue and now >= self._next_expiry:
            self._next_expiry = now + _EXPIRY_STEP_SECONDS
            self._expire(now)
        return delay

    def _carry(self, now: float) -> float:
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

    def _expire(self, now: float) -> None:
        """Drop what has waited too long, also when it is half sent."""
        late: list[_Transfer] = []
        kept = []
        for item in self._queue:
            transfer = item[2]
            longest = _MAX_WAITS.get(transfer.buffer, _MAX_WAIT_SECONDS)
            if now - transfer.offered > longest:
                late.append(transfer)
            else:
                kept.append(item)
        if not late:
            return
        heapq.heapify(kept)
        self._queue = kept
        for transfer in late:
            self._release(transfer)
            received = transfer.origin != SIMULATOR
            # What was waiting when the user switched it off is not a loss.
            if not self._is_on(received=received):
                continue
            if received:
                self.refuse()
            else:
                self.skip()
            for listener in self._loss_listeners:
                listener(transfer.origin, transfer.buffer)

    def _release(self, transfer: _Transfer) -> None:
        self._waiting[transfer.buffer] -= len(transfer.frames)
        if not self._waiting[transfer.buffer]:
            del self._waiting[transfer.buffer]

    def _deliver(self, transfer: _Transfer) -> None:
        self._release(transfer)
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
