"""The virtual NMEA 2000 bus which connects all parts of the application."""

from __future__ import annotations

from collections.abc import Callable
from dataclasses import dataclass

from .protocol.message import Frame, Message
from .protocol.transport import Fragmenter

SIMULATOR = "simulator"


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


type Listener = Callable[[BusEvent], None]


class Bus:
    """Passes every message on to all listeners, as a real bus does."""

    def __init__(self, fragmenter: Fragmenter) -> None:
        """Initialize without listeners."""
        self._fragmenter = fragmenter
        self._listeners: list[Listener] = []

    def subscribe(self, listener: Listener) -> None:
        """Add a listener; it must not block."""
        self._listeners.append(listener)

    def publish(self, message: Message, origin: str = SIMULATOR) -> None:
        """Put a message on the bus."""
        event = BusEvent(message, self._fragmenter.split(message), origin)
        for listener in self._listeners:
            listener(event)
