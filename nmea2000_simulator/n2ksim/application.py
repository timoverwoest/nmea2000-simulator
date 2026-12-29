"""Putting the parts of the application together."""

from __future__ import annotations

from collections.abc import Callable
from dataclasses import dataclass
import logging
from pathlib import Path
from typing import Any

from .bus import Bus
from .gateway.manager import GatewayManager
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
    server1: int = 1456
    server2: int = 1457
    server3: int = 1458
    udp: int = 1457


class Application:
    """The complete simulator."""

    def __init__(
        self,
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
        self.bus = Bus(Fragmenter(self.database.packet_type))
        self.monitor = Monitor(self.database, codec)
        self.bus.subscribe(self.monitor.handle)
        self.simulator = Simulator(self.database, codec, self.bus)
        self.gateway = GatewayManager(
            self.database,
            codec,
            self.bus,
            (self.ports.server1, self.ports.server2, self.ports.server3),
            self.ports.udp,
            host,
            on_connect=self._announce,
        )
        self.store = Store(data_path / "state.json", self._export_state)
        self.web = WebServer(
            database=self.database,
            codec=codec,
            bus=self.bus,
            simulator=self.simulator,
            monitor=self.monitor,
            gateway=self.gateway,
            store=self.store,
            allowed=allowed,
        )

    def _announce(self) -> None:
        """Tell a new client which devices are on the network."""
        if self.simulator.running:
            self.simulator.network.announce()

    def _export_state(self) -> dict[str, Any]:
        return {
            **self.simulator.export_state(),
            "gateway": self.gateway.export_state(),
        }

    async def run(self, on_ready: Callable[[], None] | None = None) -> None:
        """Run until cancelled."""
        state = await self.store.load()
        self.simulator.import_state(state)
        self.gateway.import_state(state.get("gateway"))
        try:
            await self.gateway.start()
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
            await self.gateway.stop()
            await self.store.close()
