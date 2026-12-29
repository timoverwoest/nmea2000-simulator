"""The settings of the gateway, as the web interface changes them.

The gateway has three servers, like the Yacht Devices YDWG-02. The ports inside
the container are fixed, because Home Assistant publishes them; the user picks
another port on the network in the configuration of the app.
"""

from __future__ import annotations

from collections.abc import Mapping
from dataclasses import dataclass, replace
from enum import StrEnum
from typing import Any

MAX_CLIENTS = 10
# The manual of the YDWG-02: three TCP connections for each server.
YDWG_CLIENTS = 3
_MAX_TARGETS = 10


class GatewayError(ValueError):
    """A setting of the gateway has an invalid value."""


class Protocol(StrEnum):
    """The formats which a server can speak."""

    YDWG_RAW = "ydwg_raw"
    NMEA0183 = "nmea0183"
    N2K_ASCII = "n2k_ascii"
    EBYTE = "ebyte"


class Direction(StrEnum):
    """Which way messages go, seen from the gateway."""

    BOTH = "both"
    TRANSMIT = "transmit"
    RECEIVE = "receive"


@dataclass(frozen=True, slots=True)
class ServerSettings:
    """The settings of one TCP server."""

    enabled: bool
    protocol: Protocol
    direction: Direction
    max_clients: int = YDWG_CLIENTS

    def changed(self, changes: Mapping[str, Any]) -> ServerSettings:
        """Return a copy with changes, or raise when one is invalid."""
        values: dict[str, Any] = {}
        for name, value in changes.items():
            match name:
                case "enabled":
                    values[name] = _boolean(name, value)
                case "protocol":
                    values[name] = _choice(Protocol, name, value)
                case "direction":
                    values[name] = _choice(Direction, name, value)
                case "max_clients":
                    values[name] = _integer(name, value, 1, MAX_CLIENTS)
                case _:
                    raise GatewayError(f"Unknown setting: {name}")
        result = replace(self, **values)
        _check(result.protocol, result.direction)
        return result

    def as_dict(self) -> dict[str, Any]:
        """Return the settings as JSON types."""
        return {
            "enabled": self.enabled,
            "protocol": self.protocol.value,
            "direction": self.direction.value,
            "max_clients": self.max_clients,
        }


@dataclass(frozen=True, slots=True)
class UdpSettings:
    """The settings of the UDP connection."""

    enabled: bool = False
    protocol: Protocol = Protocol.YDWG_RAW
    direction: Direction = Direction.BOTH
    targets: tuple[tuple[str, int], ...] = ()

    def changed(self, changes: Mapping[str, Any]) -> UdpSettings:
        """Return a copy with changes, or raise when one is invalid."""
        values: dict[str, Any] = {}
        for name, value in changes.items():
            match name:
                case "enabled":
                    values[name] = _boolean(name, value)
                case "protocol":
                    protocol = _choice(Protocol, name, value)
                    if protocol not in {Protocol.YDWG_RAW, Protocol.NMEA0183}:
                        raise GatewayError(f"UDP can not use {protocol.value}")
                    values[name] = protocol
                case "direction":
                    values[name] = _choice(Direction, name, value)
                case "targets":
                    if not isinstance(value, list) or len(value) > _MAX_TARGETS:
                        raise GatewayError(
                            f"targets must be a list of at most {_MAX_TARGETS}"
                        )
                    values[name] = tuple(dict.fromkeys(map(_target, value)))
                case _:
                    raise GatewayError(f"Unknown setting: {name}")
        result = replace(self, **values)
        _check(result.protocol, result.direction)
        return result

    def as_dict(self) -> dict[str, Any]:
        """Return the settings as JSON types."""
        return {
            "enabled": self.enabled,
            "protocol": self.protocol.value,
            "direction": self.direction.value,
            "targets": [f"{host}:{port}" for host, port in self.targets],
        }


# On board: apps on a phone or tablet use NMEA 0183 on the first server, which is
# the factory setting; Signal K and Home Assistant use RAW on the second one.
ON_BOARD = (
    ServerSettings(True, Protocol.NMEA0183, Direction.TRANSMIT),
    ServerSettings(True, Protocol.YDWG_RAW, Direction.BOTH),
    ServerSettings(False, Protocol.YDWG_RAW, Direction.BOTH),
)


def _check(protocol: Protocol, direction: Direction) -> None:
    if protocol is Protocol.NMEA0183 and direction is not Direction.TRANSMIT:
        raise GatewayError("NMEA 0183 can only be transmitted")


def _boolean(name: str, value: Any) -> bool:
    if not isinstance(value, bool):
        raise GatewayError(f"{name} must be true or false")
    return value


def _integer(name: str, value: Any, low: int, high: int) -> int:
    if isinstance(value, bool) or not isinstance(value, int):
        raise GatewayError(f"{name} must be a whole number")
    if not low <= value <= high:
        raise GatewayError(f"{name} must be between {low} and {high}")
    return value


def _choice[T: StrEnum](kind: type[T], name: str, value: Any) -> T:
    try:
        return kind(value)
    except ValueError as err:
        raise GatewayError(f"Unknown {name}: {value}") from err


def _target(text: Any) -> tuple[str, int]:
    host, _, port = str(text).strip().rpartition(":")
    valid = host and not any(letter.isspace() or letter == ":" for letter in host)
    if not valid or not port.isdecimal() or not 0 < int(port) < 65536:
        raise GatewayError(f"UDP target {text!r} must look like host:port")
    return host, int(port)
