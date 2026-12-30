"""The virtual NMEA 2000 bus which connects all parts of the application.

Every message passes here, so this is also the place which switches sending and
receiving on or off, and which keeps the traffic within what a real bus carries.
"""

from __future__ import annotations

from collections.abc import Callable
from dataclasses import dataclass
import time

from .protocol.message import Frame, Message
from .protocol.transport import Fragmenter

SIMULATOR = "simulator"
BUS_BITS_PER_SECOND = 250_000
DEFAULT_MAX_LOAD = 80
# An extended CAN frame has 67 bits besides its data; about one in ten bits is
# added by bit stuffing. The load is therefore an estimate.
_FRAME_OVERHEAD_BITS = 67
_STUFFING = 1.1
# Periodic data leaves this part of the budget to the network management.
_RESERVE = 0.2


@dataclass(frozen=True, slots=True)
class BusEvent:
    """A message on the bus, with the frames that carry it."""

    message: Message
    frames: list[Frame]
    origin: str

    @property
    def received(self) -> bool:
        """Return whether the message comes from outside the simulator."""
        return self.origin != SIMULATOR

    @property
    def bits(self) -> float:
        """Return an estimate of the time on the bus, in bits."""
        data = sum(len(frame.data) for frame in self.frames)
        return (_FRAME_OVERHEAD_BITS * len(self.frames) + 8 * data) * _STUFFING


class Budget:
    """Limits the traffic in one direction to a number of bits per second."""

    def __init__(self, clock: Callable[[], float]) -> None:
        """Start with the budget of one second, which is also the most."""
        self._clock = clock
        self._last = clock()
        self.exceeded = 0
        self.set_load(DEFAULT_MAX_LOAD)

    def set_load(self, percent: float) -> None:
        """Set the limit as a part of what the bus carries."""
        self._rate = self._bits = BUS_BITS_PER_SECOND * percent / 100

    def has_room(self, reserve: float = 0) -> bool:
        """Return whether a message may pass; count it when it may not."""
        now = self._clock()
        self._bits = min(self._rate, self._bits + (now - self._last) * self._rate)
        self._last = now
        if self._bits > reserve * self._rate:
            return True
        self.exceeded += 1
        return False

    def spend(self, bits: float) -> None:
        """Take the bits of a message; the last one may cause a small debt."""
        self._bits -= bits


type Listener = Callable[[BusEvent], None]


class Bus:
    """Passes every message on to all listeners, as a real bus does."""

    def __init__(
        self, fragmenter: Fragmenter, clock: Callable[[], float] = time.monotonic
    ) -> None:
        """Initialize without listeners."""
        self._fragmenter = fragmenter
        self._listeners: list[Listener] = []
        self._max_load = DEFAULT_MAX_LOAD
        self.sending = True
        self.receiving = True
        # Separate budgets: a server which floods the bus does not silence the boat.
        self.outgoing = Budget(clock)
        self.incoming = Budget(clock)

    @property
    def max_load(self) -> int:
        """Return the limit for each direction, as a percentage of a real bus."""
        return self._max_load

    @max_load.setter
    def max_load(self, percent: int) -> None:
        self._max_load = percent
        self.outgoing.set_load(percent)
        self.incoming.set_load(percent)

    def subscribe(self, listener: Listener) -> None:
        """Add a listener; it must not block."""
        self._listeners.append(listener)

    def has_room_for_data(self) -> bool:
        """Return whether the simulator may build and send periodic data."""
        return self.outgoing.has_room(_RESERVE)

    def publish(self, message: Message, origin: str = SIMULATOR) -> bool:
        """Put a message on the bus; return whether it was allowed."""
        own = origin == SIMULATOR
        budget = self.outgoing if own else self.incoming
        if not (self.sending if own else self.receiving) or not budget.has_room():
            return False
        try:
            frames = self._fragmenter.split(message)
        except ValueError:
            # Longer than the bus can carry; only a text format allows it.
            return False
        event = BusEvent(message, frames, origin)
        budget.spend(event.bits)
        for listener in self._listeners:
            listener(event)
        return True
