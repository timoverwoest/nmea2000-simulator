"""Statistics and history of the bus traffic, for the web interface."""

from __future__ import annotations

from collections import OrderedDict, deque
from collections.abc import Callable
from dataclasses import dataclass, field
import time
from typing import Any

from .bus import BUS_BITS_PER_SECOND, BusEvent
from .protocol.codec import Codec
from .protocol.database import PgnDatabase, PgnDef
from .protocol.describe import Row, describe
from .protocol.message import Message

_HISTORY = 1000
_MAX_STREAMS = 2000
_WINDOW_SECONDS = 5

type StreamKey = tuple[bool, int, str, int]


@dataclass(slots=True)
class Stream:
    """All messages of one PGN variant from one source."""

    id: int
    definition: PgnDef
    origin: str
    received: bool
    message: Message
    count: int = 0
    times: deque[float] = field(default_factory=lambda: deque(maxlen=20))


@dataclass(slots=True)
class _Second:
    """The traffic within one second."""

    moment: int
    messages: list[int] = field(default_factory=lambda: [0, 0])
    bits: float = 0
    delay: float = 0


class Monitor:
    """Keeps the last message of every stream and a short history."""

    def __init__(
        self,
        database: PgnDatabase,
        codec: Codec,
        clock: Callable[[], float] = time.monotonic,
    ) -> None:
        """Initialize without traffic."""
        self._database = database
        self._codec = codec
        self._clock = clock
        self._streams: OrderedDict[StreamKey, Stream] = OrderedDict()
        self._by_id: dict[int, Stream] = {}
        self._history: deque[tuple[int, BusEvent, PgnDef]] = deque(maxlen=_HISTORY)
        self._seconds: deque[_Second] = deque(maxlen=_WINDOW_SECONDS + 1)
        self._next_id = 1
        self.totals = {"sent": 0, "received": 0}

    def handle(self, event: BusEvent) -> None:
        """Record a message."""
        message = event.message
        definition = self._database.identify(message.pgn, message.data)
        self._history.append((self._new_id(), event, definition))
        self.totals["received" if event.received else "sent"] += 1
        self._count(event)

        key = (event.received, message.pgn, definition.id, message.source)
        stream = self._streams.get(key)
        if stream is None:
            stream = Stream(
                self._new_id(), definition, event.origin, event.received, message
            )
            self._streams[key] = stream
            self._by_id[stream.id] = stream
            if len(self._streams) > _MAX_STREAMS:
                _, oldest = self._streams.popitem(last=False)
                del self._by_id[oldest.id]
        self._streams.move_to_end(key)
        stream.message = message
        stream.origin = event.origin
        stream.count += 1
        stream.times.append(self._clock())

    def _new_id(self) -> int:
        self._next_id += 1
        return self._next_id

    def _count(self, event: BusEvent) -> None:
        moment = int(self._clock())
        if not self._seconds or self._seconds[-1].moment != moment:
            self._seconds.append(_Second(moment))
        second = self._seconds[-1]
        second.messages[event.received] += 1
        second.bits += event.bits
        second.delay = max(second.delay, event.delay)

    def statistics(self) -> dict[str, Any]:
        """Return the traffic, averaged over the last full seconds."""
        now = int(self._clock())
        recent = [
            item for item in self._seconds if now - _WINDOW_SECONDS <= item.moment < now
        ]
        return {
            "sent": self.totals["sent"],
            "received": self.totals["received"],
            "sent_rate": sum(item.messages[0] for item in recent) / _WINDOW_SECONDS,
            "received_rate": sum(item.messages[1] for item in recent) / _WINDOW_SECONDS,
            "bus_load": sum(item.bits for item in recent)
            / _WINDOW_SECONDS
            / BUS_BITS_PER_SECOND
            * 100,
            "longest_delay_ms": max((item.delay for item in recent), default=0) * 1000,
        }

    def streams(self) -> list[dict[str, Any]]:
        """Return a summary of every stream."""
        now = self._clock()
        return [
            {
                "id": stream.id,
                "pgn": stream.message.pgn,
                "definition": stream.definition.id,
                "name": stream.definition.description,
                "known": not stream.definition.fallback,
                "source": stream.message.source,
                "origin": stream.origin,
                "received": stream.received,
                "count": stream.count,
                "interval_ms": _interval(stream.times),
                "age": round(now - stream.times[-1], 1),
                "data": stream.message.data.hex(" "),
                "values": self._values(stream.definition, stream.message),
            }
            for stream in self._streams.values()
        ]

    def stream(self, stream_id: int) -> dict[str, Any] | None:
        """Return the decoded last message of a stream."""
        stream = self._by_id.get(stream_id)
        if stream is None:
            return None
        message = stream.message
        return {
            "id": stream.id,
            "pgn": message.pgn,
            "name": stream.definition.description,
            "source": message.source,
            "destination": message.destination,
            "priority": message.priority,
            "origin": stream.origin,
            "received": stream.received,
            "data": message.data.hex(" "),
            "fields": self._fields(stream.definition, message),
        }

    def history(self, after: int) -> list[dict[str, Any]]:
        """Return the messages which came after an earlier one, the oldest first."""
        if after > self._next_id:
            # The page was open before a restart: the numbers have started again.
            after = 0
        found = []
        for number, event, definition in reversed(self._history):
            if number <= after:
                break
            message = event.message
            found.append(
                {
                    "id": number,
                    "time": event.timestamp,
                    "pgn": message.pgn,
                    "definition": definition.id,
                    "name": definition.description,
                    "source": message.source,
                    "destination": message.destination,
                    "priority": message.priority,
                    "origin": event.origin,
                    "received": event.received,
                    "data": message.data.hex(" "),
                    "values": self._values(definition, message),
                }
            )
        return found[::-1]

    def clear(self) -> None:
        """Forget the streams and the history."""
        self._streams.clear()
        self._by_id.clear()
        self._history.clear()

    def _fields(self, definition: PgnDef, message: Message) -> list[Row]:
        values = self._codec.decode(definition, message.data)
        return describe(self._database, definition, values)

    def _values(self, definition: PgnDef, message: Message) -> list[list[Any]]:
        """Return name, value, unit and text of every field with a value.

        This is short on purpose: a busy log has a thousand messages per second.
        """
        return [
            [_name(row), row["value"], row["unit"], row["text"]]
            for row in self._fields(definition, message)
            if row["value"] is not None
        ]


def _name(row: Row) -> str:
    """Return the name of a field, with a number when it repeats."""
    _, *numbers = row["path"].split(".")
    return f"{row['name']} {int(numbers[0]) + 1}" if numbers else row["name"]


def _interval(times: deque[float]) -> int | None:
    if len(times) < 2:
        return None
    return round((times[-1] - times[0]) / (len(times) - 1) * 1000)
