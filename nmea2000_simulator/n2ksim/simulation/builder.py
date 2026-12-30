"""Building complete messages from the boat, the settings and the database."""

from __future__ import annotations

from collections.abc import Mapping
from typing import Any

from ..protocol.codec import Codec, CodecError, Values
from ..protocol.database import FieldDef, Group, Layout, PgnDatabase, PgnDef
from ..protocol.message import BROADCAST, Message
from ..protocol.transport import FAST_PACKET_MAX, PacketType
from .catalog import Entry
from .devices import DeviceRegistry
from .providers import PROVIDERS
from .synthesis import Mode, Synthesizer, fit
from .world import World


class MessageBuilder:
    """Creates the messages of a catalog entry."""

    def __init__(
        self,
        database: PgnDatabase,
        codec: Codec,
        world: World,
        devices: DeviceRegistry,
    ) -> None:
        """Initialize with everything a message is made of."""
        self._codec = codec
        self._world = world
        self._devices = devices
        self._synthesizer = Synthesizer(database, world)

    def values(self, entry: Entry) -> list[Values]:
        """Return the values of each message which the entry sends now."""
        return self._values(entry, 2)

    def _values(self, entry: Entry, repeat: int) -> list[Values]:
        definition = entry.definition
        partials: list[Values] = [{}]
        if entry.mode is Mode.REALISTIC and definition.id in PROVIDERS:
            partials = self._devices.profile.select(
                definition.id, PROVIDERS[definition.id](self._world)
            )
        result = []
        for partial in partials:
            values = self._synthesizer.create(definition, entry.mode, repeat, partial)
            _merge(values, partial, definition.layout)
            for path, value in entry.overrides.items():
                set_path(values, path, value)
            result.append(values)
        return result

    def build(self, entry: Entry, destination: int = BROADCAST) -> list[Message]:
        """Return the messages which the entry sends now."""
        definition = entry.definition
        payloads = [
            self._codec.encode(definition, values) for values in self._values(entry, 2)
        ]
        fast = definition.packet_type is PacketType.FAST
        if fast and any(len(data) > FAST_PACKET_MAX for data in payloads):
            payloads = [
                self._codec.encode(definition, values)[:FAST_PACKET_MAX]
                for values in self._values(entry, 1)
            ]
        return [
            self.message(definition, data, device.address, destination)
            for device in self._devices.senders_of(entry)
            if device.online
            for data in payloads
        ]

    @staticmethod
    def message(
        definition: PgnDef, data: bytes, source: int, destination: int = BROADCAST
    ) -> Message:
        """Wrap a payload into a message."""
        return Message(
            definition.pgn, source, data, destination, definition.priority & 7
        )


def _merge(values: Values, partial: Mapping[str, Any], layout: Layout) -> None:
    """Put the values of the boat over the generated ones, within their range."""
    for item in layout:
        if isinstance(item, Group):
            if item.key not in partial:
                continue
            template = values[item.key][0] if values[item.key] else {}
            entries = []
            for part in partial[item.key]:
                entry = dict(template)
                _merge(entry, part, item.items)
                entries.append(entry)
            values[item.key] = entries
        elif item.id in partial and item.match is None:
            values[item.id] = _limit(item, partial[item.id])


def _limit(item: FieldDef, value: Any) -> Any:
    if item.type in {"NUMBER", "DURATION", "TIME"} and isinstance(value, int | float):
        return fit(item, value)
    return value


def set_path(values: Values, path: str, value: Any) -> None:
    """Set a value by its path, such as ``list1.0.voltage``."""
    target: Any = values
    *parents, last = path.split(".")
    try:
        for part in parents:
            target = target[int(part)] if isinstance(target, list) else target[part]
        if last not in target:
            raise CodecError(f"{path}: unknown field")
        target[last] = value
    except (KeyError, IndexError, ValueError, TypeError) as err:
        if isinstance(err, CodecError):
            raise
        raise CodecError(f"{path}: unknown field") from err
