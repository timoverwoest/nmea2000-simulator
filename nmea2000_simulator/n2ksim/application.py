"""Putting the parts of the application together."""

from __future__ import annotations

import asyncio
from collections.abc import Callable
from dataclasses import dataclass
import logging
from pathlib import Path

from .bus import Bus
from .config import Options
from .gateway.formats import ActisenseAscii, Ebyte, YachtDevicesRaw
from .gateway.server import MAX_CLIENTS, YDWG_MAX_CLIENTS, TcpGateway, UdpGateway
from .monitor import Monitor
from .protocol.codec import Codec
from .protocol.database import PgnDatabase
from .protocol.transport import Fragmenter
from .simulation.simulator import Simulator
from .store import Store
from .web.server import INGRESS_ADDRESS, WebServer

_LOGGER = logging.getLogger(__name__)


@dataclass(frozen=True, slots=True)
class Ports:
    """The ports inside the container; config.yaml publishes them."""

    web: int = 8099
    ydwg: int = 1457
    ascii: int = 60002
    ebyte: int = 8881
    udp: int = 1457


class Application:
    """The complete simulator."""

    def __init__(
        self,
        options: Options,
        data_path: Path,
        *,
        ports: Ports | None = None,
        host: str = "0.0.0.0",  # noqa: S104 -- the purpose is to serve the network
        allowed: frozenset[str] = frozenset({INGRESS_ADDRESS}),
    ) -> None:
        """Create all parts; nothing runs yet."""
        self.ports = ports or Ports()
        self._host = host
        self.database = PgnDatabase.load()
        codec = Codec(self.database)
        packet_type = self.database.packet_type
        self.bus = Bus(Fragmenter(packet_type))
        self.monitor = Monitor(self.database, codec)
        self.bus.subscribe(self.monitor.handle)
        self.simulator = Simulator(self.database, codec, self.bus)
        self.gateways = [
            TcpGateway(
                self.bus,
                wire_format,
                port,
                packet_type,
                host,
                on_connect=self._announce,
                max_clients=max_clients,
            )
            for wire_format, port, max_clients in (
                (YachtDevicesRaw(), self.ports.ydwg, YDWG_MAX_CLIENTS),
                (ActisenseAscii(), self.ports.ascii, MAX_CLIENTS),
                (Ebyte(), self.ports.ebyte, MAX_CLIENTS),
            )
        ]
        self.udp = UdpGateway(
            self.bus, self.ports.udp, list(options.udp_targets), packet_type, host
        )
        self.store = Store(data_path / "state.json", self.simulator.export_state)
        self.web = WebServer(
            database=self.database,
            codec=codec,
            bus=self.bus,
            simulator=self.simulator,
            monitor=self.monitor,
            gateways=self.gateways,
            udp=self.udp,
            store=self.store,
            allowed=allowed,
        )

    def _announce(self) -> None:
        """Tell a new client which devices are on the network."""
        if self.simulator.running:
            self.simulator.network.announce()

    async def run(self, on_ready: Callable[[], None] | None = None) -> None:
        """Run until cancelled."""
        self.simulator.import_state(await self.store.load())
        try:
            for gateway in self.gateways:
                await gateway.start()
            await self.udp.start()
            await self.web.start(self._host, self.ports.web)
            _LOGGER.info(
                "Ready: %d PGN definitions, canboat %s",
                len(self.simulator.catalog),
                self.database.version,
            )
            if on_ready is not None:
                on_ready()
            await self.simulator.run()
        finally:
            await self.web.stop()
            await self.udp.stop()
            await asyncio.gather(*(gateway.stop() for gateway in self.gateways))
            await self.store.close()
