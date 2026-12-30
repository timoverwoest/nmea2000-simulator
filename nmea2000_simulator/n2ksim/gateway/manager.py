"""The gateway as a whole: three TCP servers and one UDP connection."""

from __future__ import annotations

import asyncio
from collections.abc import Callable, Mapping
import logging
from typing import Any

from ..bus import Bus
from ..protocol.codec import Codec
from ..protocol.database import PgnDatabase
from .formats import ActisenseAscii, Ebyte, WireFormat, YachtDevicesRaw
from .nmea0183 import Nmea0183
from .server import Client, TcpGateway, UdpGateway
from .settings import ON_BOARD, GatewayError, Protocol, UdpSettings

_LOGGER = logging.getLogger(__name__)


class GatewayManager:
    """Changes the servers while the simulator runs."""

    def __init__(
        self,
        database: PgnDatabase,
        codec: Codec,
        bus: Bus,
        ports: tuple[int, int, int],
        udp_port: int,
        host: str,
        on_connect: Callable[[], None] | None = None,
    ) -> None:
        """Initialize with the settings as on board; no port is open yet."""

        def create(protocol: Protocol) -> WireFormat:
            match protocol:
                case Protocol.YDWG_RAW:
                    return YachtDevicesRaw()
                case Protocol.NMEA0183:
                    return Nmea0183(database, codec)
                case Protocol.N2K_ASCII:
                    return ActisenseAscii()
                case Protocol.EBYTE:
                    return Ebyte()

        packet_type = database.packet_type
        self.servers = [
            TcpGateway(
                bus, number, port, settings, create, packet_type, host, on_connect
            )
            for number, (port, settings) in enumerate(
                zip(ports, ON_BOARD, strict=True), 1
            )
        ]
        self.udp = UdpGateway(bus, udp_port, UdpSettings(), create, packet_type, host)
        # Two changes at the same time would open a port twice.
        self._lock = asyncio.Lock()

    @property
    def clients(self) -> list[Client]:
        """Return the clients of all servers."""
        return [client for server in self.servers for client in server.clients]

    async def start(self) -> None:
        """Open the ports of everything that is switched on."""
        for server in (*self.servers, self.udp):
            await server.start()

    async def stop(self) -> None:
        """Close all ports and connections."""
        await asyncio.gather(*(item.stop() for item in (*self.servers, self.udp)))

    async def change_server(self, number: int, changes: Mapping[str, Any]) -> None:
        """Change one server; its clients have to connect again."""
        async with self._lock:
            server = self.servers[number - 1]
            await server.apply(server.settings.changed(changes))

    async def change_udp(self, changes: Mapping[str, Any]) -> None:
        """Change the UDP connection."""
        async with self._lock:
            await self.udp.apply(self.udp.settings.changed(changes))

    async def reset(self) -> None:
        """Return to the settings as on board."""
        async with self._lock:
            for server, settings in zip(self.servers, ON_BOARD, strict=True):
                await server.apply(settings)
            await self.udp.apply(UdpSettings())

    def summary(self) -> dict[str, Any]:
        """Return what the web interface shows."""
        return {
            "servers": [server.summary() for server in self.servers],
            "udp": self.udp.summary(),
        }

    def export_state(self) -> dict[str, Any]:
        """Return everything that must survive a restart."""
        return {
            "servers": [server.settings.as_dict() for server in self.servers],
            "udp": self.udp.settings.as_dict(),
        }

    def import_state(self, state: Any) -> None:
        """Restore saved settings before the start; skip what is invalid."""
        if not isinstance(state, dict):
            return
        saved = state.get("servers")
        pairs: list[tuple[TcpGateway | UdpGateway, Any]] = [
            *zip(self.servers, saved if isinstance(saved, list) else [], strict=False),
            (self.udp, state.get("udp")),
        ]
        for server, settings in pairs:
            if not isinstance(settings, dict):
                continue
            try:
                server.restore(settings)
            except GatewayError as err:
                _LOGGER.warning("Saved gateway settings are skipped: %s", err)
