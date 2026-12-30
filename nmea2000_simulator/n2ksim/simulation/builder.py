"""Building complete messages from the boat, the settings and the database."""

from __future__ import annotations

from collections.abc import Mapping, Sequence
from typing import Any

from ..protocol.codec import Codec, CodecError, Values
from ..protocol.database import FieldDef, Group, Layout, PgnDatabase, PgnDef
from ..protocol.message import BROADCAST, Message
from ..protocol.transport import FAST_PACKET_MAX, PacketType
from .catalog import Entry
from .devices import Device, DeviceRegistry
from .profiles import EVERYTHING, Measurement
from .providers import AIS_PROVIDERS, OWN_SHIP_IDS, PROVIDERS
from .synthesis import Mode, Synthesizer, fit
from .world import Target, World

# The page of a PGN shows no more than the vessels which were heard last.
_SHOWN_SHIPS = 5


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

    def values(self, entry: Entry) -> list[tuple[list[Device], list[Values]]]:
        """Return who sends the entry now, with the values of each message."""
        return [
            (devices, self._values(entry, measurement, 2, None))
            for measurement, devices in self._groups(entry)
        ]

    def check(self, entry: Entry, measurement: Measurement) -> None:
        """Raise when a device can not send this measurement."""
        # The simulated vessels, because the receiver may hear nothing now.
        self._payloads(entry, measurement, self._world.targets)

    def _groups(self, entry: Entry) -> list[tuple[Measurement, list[Device]]]:
        """Return the devices which send the entry, together when they send the same."""
        groups: list[tuple[Measurement, list[Device]]] = []
        for device in self._devices.senders_of(entry):
            measurement = self._devices.profile.measurement(
                device.key, entry.definition.id
            )
            for known, devices in groups:
                if known == measurement:
                    devices.append(device)
                    break
            else:
                groups.append((measurement, [device]))
        # Also without a sender the page can show the values.
        return groups or [(EVERYTHING, [])]

    def _values(
        self,
        entry: Entry,
        measurement: Measurement,
        repeat: int,
        ships: Sequence[Target] | None,
    ) -> list[Values]:
        definition = entry.definition
        partials: list[Values] = [{}]
        if entry.mode is Mode.REALISTIC:
            if definition.id in PROVIDERS:
                partials = PROVIDERS[definition.id](self._world)
            elif definition.id in AIS_PROVIDERS:
                partials = self._ships(definition.id, ships)
            partials = measurement.select(partials)
        result = []
        for partial in partials:
            values = self._synthesizer.create(definition, entry.mode, repeat, partial)
            _merge(values, partial, definition.layout)
            for path, value in entry.overrides.items():
                set_path(values, path, value)
            result.append(values)
        return result

    def _ships(
        self, definition_id: str, ships: Sequence[Target] | None
    ) -> list[Values]:
        class_b, provide = AIS_PROVIDERS[definition_id]
        if ships is None:
            traffic = self._world.traffic
            ships = (
                [ship for ship in self._world.targets if ship.class_b is class_b]
                if traffic is None
                else traffic.latest(_SHOWN_SHIPS, class_b=class_b)
            )
            own = self._world.own_ship
            if own and definition_id in OWN_SHIP_IDS:
                ships = [*ships, own]
        return [provide(ship) for ship in ships]

    def build(
        self,
        entry: Entry,
        destination: int = BROADCAST,
        ships: Sequence[Target] | None = None,
    ) -> list[Message]:
        """Return the messages which the entry sends now.

        An AIS receiver can limit them to certain vessels.
        """
        return [
            self.message(entry.definition, data, device.address, destination)
            for measurement, devices in self._groups(entry)
            for data in self._payloads(entry, measurement, ships)
            for device in devices
            if device.online
        ]

    def _payloads(
        self, entry: Entry, measurement: Measurement, ships: Sequence[Target] | None
    ) -> list[bytes]:
        definition = entry.definition
        payloads = [
            self._codec.encode(definition, values)
            for values in self._values(entry, measurement, 2, ships)
        ]
        fast = definition.packet_type is PacketType.FAST
        if fast and any(len(data) > FAST_PACKET_MAX for data in payloads):
            payloads = [
                self._codec.encode(definition, values)[:FAST_PACKET_MAX]
                for values in self._values(entry, measurement, 1, ships)
            ]
        return payloads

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
