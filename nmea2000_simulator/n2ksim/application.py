"""Putting the parts of the application together."""

from __future__ import annotations

import asyncio
from collections.abc import Callable
from contextlib import AsyncExitStack
from dataclasses import dataclass
import logging
from pathlib import Path
from typing import Any

from .bus import Bus
from .debug import DebugLog
from .gateway.manager import GatewayManager
from .monitor import Monitor
from .online.service import Online
from .online.source import Addresses
from .protocol.codec import Codec
from .protocol.database import PgnDatabase
from .protocol.transport import Fragmenter
from .simulation.simulator import Simulator
from .store import Store
from .watchdog import Watchdog
from .web.server import INGRESS_ADDRESS, WebServer

_LOGGER = logging.getLogger(__name__)

_ANNOUNCE_SECONDS = 1
_REPORT_SECONDS = 10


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
        addresses: Addresses | None = None,
        contact: str = "",
        ais_token: str = "",
    ) -> None:
        """Create all parts; nothing runs yet. Without addresses it stays offline."""
        self.ports = ports or Ports()
        self._host = host
        self.database = PgnDatabase.load()
        codec = Codec(self.database)
        self.bus = Bus(Fragmenter(self.database.packet_type))
        # A new installation is silent, until the user switches the traffic on.
        self.bus.sending = self.bus.receiving = False
        self.watchdog = Watchdog(self._stop_traffic)
        self._announcement: asyncio.TimerHandle | None = None
        self.monitor = Monitor(self.database, codec)
        self.bus.subscribe(self.monitor.handle)
        self.debug = DebugLog()
        self.bus.subscribe(self.debug.handle_bus)
        self.simulator = Simulator(self.database, codec, self.bus)
        self.online = Online(
            self.simulator.world,
            lambda: self.bus.sending,
            addresses=addresses,
            contact=contact,
            token=ais_token,
        )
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
            watchdog=self.watchdog,
            debug=self.debug,
            online=self.online,
            allowed=allowed,
        )

    def _announce(self) -> None:
        """Tell new clients soon which devices are on the network.

        A client which keeps connecting must not cause a flood of messages.
        """
        if self._announcement is None:
            self._announcement = asyncio.get_running_loop().call_later(
                _ANNOUNCE_SECONDS, self._announce_now
            )

    def _announce_now(self) -> None:
        self._announcement = None
        self.simulator.network.announce()

    def _cancel_announcement(self) -> None:
        if self._announcement is not None:
            self._announcement.cancel()

    def _stop_traffic(self) -> None:
        self.simulator.control({"sending": False, "receiving": False})
        self.store.schedule()

    def _export_state(self) -> dict[str, Any]:
        return {
            **self.simulator.export_state(),
            "gateway": self.gateway.export_state(),
            "debug": self.debug.enabled,
        }

    async def _report(self) -> None:
        """Write the state of the app to the debug log, until cancelled."""
        while True:
            await asyncio.sleep(_REPORT_SECONDS)
            if not self.debug.enabled:
                continue
            traffic = self.monitor.statistics()
            _LOGGER.debug(
                "Traffic: sent %.0f/s, received %.0f/s, load %.0f%%, delay %.0f ms, "
                "processor %.0f%%, skipped %d, refused %d, now skipping: %s",
                traffic["sent_rate"],
                traffic["received_rate"],
                traffic["bus_load"],
                traffic["longest_delay_ms"],
                self.watchdog.cpu,
                self.bus.skipped,
                self.bus.refused,
                [entry.definition.key for entry in self.simulator.skipping()],
            )
            for client in self.gateway.clients:
                _LOGGER.debug(
                    "%s: sent %d, waiting %d, received %d, dropped %d, refused %d, "
                    "errors %d",
                    client.id,
                    client.sent,
                    client.queue.qsize(),
                    client.received,
                    client.dropped,
                    client.refused,
                    client.decoder.errors,
                )

    async def run(self, on_ready: Callable[[], None] | None = None) -> None:
        """Run until cancelled."""
        async with AsyncExitStack() as cleanup:
            # In reverse order, and each step also when another one fails.
            self.debug.attach()
            cleanup.callback(self.debug.detach)
            state = await self.store.load()
            self.debug.switch(enabled=state.get("debug") is True)
            self.simulator.import_state(state)
            self.gateway.import_state(state.get("gateway"))
            cleanup.push_async_callback(self.store.close)
            cleanup.callback(self._cancel_announcement)
            cleanup.push_async_callback(self.gateway.stop)
            cleanup.push_async_callback(self.web.stop)
            await self.gateway.start()
            await self.web.start(self._host, self.ports.web)
            _LOGGER.info(
                "Ready: %d PGN definitions, canboat %s",
                len(self.simulator.catalog),
                self.database.version,
            )
            if on_ready is not None:
                on_ready()
            async with asyncio.TaskGroup() as tasks:
                tasks.create_task(self.watchdog.run())
                tasks.create_task(self.simulator.run())
                tasks.create_task(self._report())
                tasks.create_task(self.online.run())
