"""The virtual devices on the network and the rules they follow.

A receiver only trusts data from a device which has claimed its address, and
asks it who it is. The devices therefore take part in the network management
of NMEA 2000 (ISO 11783-5): address claim, ISO request, product information,
configuration information, PGN lists and heartbeat.
"""

from __future__ import annotations

from collections.abc import Callable, Iterable, Iterator
from dataclasses import dataclass, field
import logging

from .. import __version__
from ..protocol.codec import Codec, Values
from ..protocol.database import PgnDatabase, PgnDef
from ..protocol.message import (
    BROADCAST,
    MAX_ADDRESS,
    NULL_ADDRESS,
    Message,
    is_addressed,
)
from .catalog import Entry
from .profiles import DeviceSpec, Profile

_LOGGER = logging.getLogger(__name__)

PGN_ISO_ACKNOWLEDGEMENT = 59392
PGN_ISO_REQUEST = 59904
PGN_ADDRESS_CLAIM = 60928
PGN_PGN_LIST = 126464
PGN_HEARTBEAT = 126993
PGN_PRODUCT_INFORMATION = 126996
PGN_CONFIGURATION_INFORMATION = 126998
HEARTBEAT_SECONDS = 60

_MARINE = 4
_NAK = 1
_RECEIVED_PGNS = (PGN_ISO_REQUEST, PGN_ADDRESS_CLAIM, 127502)


@dataclass(slots=True)
class Device:
    """A virtual device with its own address."""

    spec: DeviceSpec
    address: int
    unique_number: int
    online: bool = True
    name: int = 0
    heartbeat: int = 0
    transmits: set[int] = field(default_factory=set)

    @property
    def key(self) -> str:
        """Return the key within the profile."""
        return self.spec.key

    @property
    def model(self) -> str:
        """Return the name which the device reports."""
        return self.spec.model


class DeviceRegistry:
    """Knows the virtual devices and which one sends what."""

    def __init__(self, profile: Profile) -> None:
        """Create the devices of a profile."""
        self.load(profile)

    def load(self, profile: Profile) -> None:
        """Replace the devices by those of a profile; what is equal stays."""
        before = getattr(self, "_devices", {})
        self.profile = profile
        self._devices: dict[str, Device] = {}
        addresses = {spec.address for spec in profile.devices}
        for spec in profile.devices:
            device = before.get(spec.key)
            if (
                device is None
                or device.spec != spec
                # It gave way to another device, to an address which is now taken.
                or (device.address != spec.address and device.address in addresses)
            ):
                # The address makes the number unique within the profile.
                device = Device(spec, spec.address, 1000 + spec.address)
            self._devices[spec.key] = device

    def __iter__(self) -> Iterator[Device]:
        """Iterate over the devices."""
        return iter(self._devices.values())

    def senders_of(self, entry: Entry) -> list[Device]:
        """Return the devices which send a PGN, the main one first."""
        return [self._devices[key] for key in self.profile.senders_of(entry)]

    def by_address(self, address: int) -> Device | None:
        """Return the online device at an address."""
        return next(
            (item for item in self if item.address == address and item.online), None
        )


class NetworkManager:
    """Lets the virtual devices follow the network management rules."""

    def __init__(
        self,
        database: PgnDatabase,
        codec: Codec,
        registry: DeviceRegistry,
        send: Callable[[Message], None],
    ) -> None:
        """Initialize with a function which puts a message on the bus."""
        self._codec = codec
        self._registry = registry
        self._send = send
        self._claimed_by_others: set[int] = set()
        self._definitions: dict[str, PgnDef] = {
            definition.id: definition
            for definition in database
            if definition.pgn
            in {
                PGN_ISO_ACKNOWLEDGEMENT,
                PGN_ADDRESS_CLAIM,
                PGN_PGN_LIST,
                PGN_HEARTBEAT,
                PGN_PRODUCT_INFORMATION,
                PGN_CONFIGURATION_INFORMATION,
            }
        }
        self.assign_names()

    def assign_names(self) -> None:
        """Give every device its NAME; needed after a change of profile."""
        for device in self._registry:
            device.name = int.from_bytes(self._claim_data(device), "little")

    def set_transmitted(self, entries: Iterable[Entry]) -> None:
        """Remember which PGNs each device sends, for the PGN list."""
        for device in self._registry:
            device.transmits.clear()
        for entry in entries:
            if entry.enabled:
                for device in self._registry.senders_of(entry):
                    device.transmits.add(entry.definition.pgn)

    def announce(self) -> None:
        """Claim the addresses of all devices."""
        if not all(device.online for device in self._registry):
            # Forget who had an address before, and try again.
            self._claimed_by_others.clear()
        for device in self._registry:
            if device.online:
                self._send_claim(device)
            else:
                self._move(device)

    def beat(self) -> None:
        """Send the heartbeat of every device."""
        for device in self._registry:
            if device.online and device.spec.heartbeat:
                device.heartbeat = (device.heartbeat + 1) % 253
                self._send_values(
                    device,
                    "heartbeat",
                    {
                        "dataTransmitOffset": HEARTBEAT_SECONDS,
                        "sequenceCounter": device.heartbeat,
                        "controller1State": 0,
                        "equipmentStatus": 0,
                    },
                )

    def handle(self, message: Message) -> None:
        """React to a message from outside the simulator."""
        if message.pgn == PGN_ISO_REQUEST and len(message.data) >= 3:
            self._handle_request(message)
        elif message.pgn == PGN_ADDRESS_CLAIM and len(message.data) >= 8:
            self._handle_claim(message)

    def _handle_request(self, message: Message) -> None:
        requested = int.from_bytes(message.data[:3], "little")
        for device in list(self._registry):
            if device.online and message.destination in {device.address, BROADCAST}:
                self._answer(device, requested, message)

    def _answer(self, device: Device, requested: int, request: Message) -> None:
        if requested == PGN_ADDRESS_CLAIM:
            self._send_claim(device)
        elif requested == PGN_PRODUCT_INFORMATION:
            self._send_values(
                device,
                "productInformation",
                {
                    "nmea2000Version": 2.1,
                    "productCode": 1000 + device.spec.address,
                    "modelId": device.model,
                    "softwareVersionCode": __version__,
                    "modelVersion": "NMEA 2000 Simulator",
                    "modelSerialCode": f"SIM{device.unique_number}",
                    "certificationLevel": 0,
                    "loadEquivalency": 1,
                },
            )
        elif requested == PGN_CONFIGURATION_INFORMATION:
            self._send_values(
                device,
                "configurationInformation",
                {
                    "installationDescription1": "Simulated device",
                    "installationDescription2": "Not for navigation",
                    "manufacturerInformation": "NMEA 2000 Simulator",
                },
            )
        elif requested == PGN_PGN_LIST:
            for function, pgns in (
                (0, sorted(device.transmits)),
                (1, _RECEIVED_PGNS),
            ):
                # A fast packet has room for 74 PGNs.
                self._send_values(
                    device,
                    "pgnListTransmitAndReceive",
                    {
                        "functionCode": function,
                        "list1": [{"pgn": pgn} for pgn in pgns[:74]],
                    },
                    request.source,
                )
        elif request.destination != BROADCAST:
            # Only a request to one device deserves a refusal.
            self._send_values(
                device,
                "isoAcknowledgement",
                {"control": _NAK, "groupFunction": 255, "pgn": requested},
            )

    def _handle_claim(self, message: Message) -> None:
        if message.source > MAX_ADDRESS:
            return
        self._claimed_by_others.add(message.source)
        device = self._registry.by_address(message.source)
        if device is None:
            return
        other = int.from_bytes(message.data[:8], "little")
        if device.name < other:
            # The lowest NAME wins: defend the address.
            self._send_claim(device)
            return
        self._move(device)

    def _move(self, device: Device) -> None:
        taken = self._claimed_by_others | {
            other.address for other in self._registry if other.online
        }
        free = next(
            (address for address in range(MAX_ADDRESS + 1) if address not in taken),
            None,
        )
        if free is None:
            _LOGGER.warning("No free address is left for %s", device.model)
            device.online = False
            device.address = NULL_ADDRESS
        else:
            _LOGGER.info("%s moves to address %d", device.model, free)
            device.address = free
            device.online = True
        self._send_claim(device)

    def _claim_data(self, device: Device) -> bytes:
        return self._codec.encode(
            self._definitions["isoAddressClaim"],
            {
                "uniqueNumber": device.unique_number,
                "manufacturerCode": device.spec.manufacturer,
                "deviceInstanceLower": 0,
                "deviceInstanceUpper": 0,
                "deviceFunction": device.spec.device_function,
                "deviceClass": device.spec.device_class,
                "systemInstance": 0,
                "industryGroup": _MARINE,
                "arbitraryAddressCapable": 1,
            },
        )

    def _send_claim(self, device: Device) -> None:
        self._send(
            Message(
                PGN_ADDRESS_CLAIM, device.address, self._claim_data(device), priority=6
            )
        )

    def _send_values(
        self,
        device: Device,
        definition_id: str,
        values: Values,
        destination: int = BROADCAST,
    ) -> None:
        definition = self._definitions[definition_id]
        data = self._codec.encode(definition, values)
        target = destination if is_addressed(definition.pgn) else BROADCAST
        self._send(
            Message(definition.pgn, device.address, data, target, definition.priority)
        )
