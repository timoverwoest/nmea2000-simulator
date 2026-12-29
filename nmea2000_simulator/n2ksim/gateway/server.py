"""TCP and UDP servers which behave like a network gateway."""

from __future__ import annotations

import asyncio
from collections.abc import Callable, Mapping
import contextlib
from dataclasses import dataclass, field, replace
import logging
import socket
import time
from typing import Any, override

from ..bus import Bus, BusEvent
from ..protocol.message import Message
from ..protocol.transport import PacketTypeLookup
from .formats import StreamDecoder, WireFormat
from .settings import Direction, GatewayError, Protocol, ServerSettings, UdpSettings

type FormatFactory = Callable[[Protocol], WireFormat]

_LOGGER = logging.getLogger(__name__)

_QUEUE_SIZE = 2000
_READ_SIZE = 4096
_WRITE_TIMEOUT = 15
_RESOLVE_SECONDS = 60


@dataclass(slots=True)
class Client:
    """A connected server and its counters."""

    id: str
    peer: str
    format: str
    decoder: StreamDecoder
    queue: asyncio.Queue[bytes] = field(
        default_factory=lambda: asyncio.Queue(_QUEUE_SIZE)
    )
    since: float = field(default_factory=time.time)
    sent: int = 0
    received: int = 0
    dropped: int = 0

    def summary(self) -> dict[str, Any]:
        """Return what the web interface shows about the client."""
        return {
            "id": self.id,
            "peer": self.peer,
            "format": self.format,
            "since": self.since,
            "sent": self.sent,
            "received": self.received,
            "dropped": self.dropped,
            "errors": self.decoder.errors,
        }


class TcpGateway:
    """Serves the bus to several TCP clients in one format."""

    def __init__(
        self,
        bus: Bus,
        number: int,
        port: int,
        settings: ServerSettings,
        create_format: FormatFactory,
        packet_type: PacketTypeLookup,
        host: str,
        on_connect: Callable[[], None] | None = None,
    ) -> None:
        """Initialize without opening the port."""
        self._bus = bus
        self._name = f"server{number}"
        self.number = number
        self.settings = settings
        self._create_format = create_format
        self._format = create_format(settings.protocol)
        self._host = host
        self.port = port
        self._packet_type = packet_type
        self._on_connect = on_connect
        self._server: asyncio.Server | None = None
        self._clients: dict[str, Client] = {}
        self._tasks: set[asyncio.Task[None]] = set()
        self._count = 0
        bus.subscribe(self._forward)

    @property
    def clients(self) -> list[Client]:
        """Return the connected clients."""
        return list(self._clients.values())

    def summary(self) -> dict[str, Any]:
        """Return what the web interface shows about the server."""
        return {
            **self.settings.as_dict(),
            "number": self.number,
            "port": self.port,
            "open": self._server is not None,
            "clients": [client.summary() for client in self._clients.values()],
        }

    def restore(self, settings: Mapping[str, Any]) -> None:
        """Take over saved settings before the start."""
        self._use(self.settings.changed(settings))

    async def apply(self, settings: ServerSettings) -> None:
        """Change the settings; a new format needs new connections."""
        if settings == self.settings:
            return
        only_limit = settings == replace(
            self.settings, max_clients=settings.max_clients
        )
        if only_limit:
            self.settings = settings
            return
        await self.stop()
        self._use(settings)
        try:
            await self.start()
        except OSError as err:
            raise GatewayError(f"Port {self.port} can not be opened") from err

    def _use(self, settings: ServerSettings) -> None:
        self.settings = settings
        self._format = self._create_format(settings.protocol)

    async def start(self) -> None:
        """Open the port, when the server is switched on."""
        if not self.settings.enabled:
            return
        self._server = await asyncio.start_server(self._accept, self._host, self.port)
        self.port = self._server.sockets[0].getsockname()[1]
        _LOGGER.info("Listening on TCP port %d (%s)", self.port, self._format.name)

    async def stop(self) -> None:
        """Close the port and all connections."""
        if self._server is not None:
            self._server.close()
            self._server = None
        for task in list(self._tasks):
            task.cancel()
        await asyncio.gather(*self._tasks, return_exceptions=True)

    def _forward(self, event: BusEvent) -> None:
        if not self._clients or self.settings.direction is Direction.RECEIVE:
            return
        data: bytes | None = None
        for client in self._clients.values():
            if client.id == event.origin:
                if self._format.echoes:
                    self._enqueue(client, self._format.encode(event, echo=True))
                continue
            if data is None:
                data = self._format.encode(event)
            self._enqueue(client, data)

    @staticmethod
    def _enqueue(client: Client, data: bytes) -> None:
        if not data:
            return
        # A slow client must not slow down the bus: it misses messages, as it
        # would behind a real gateway.
        if client.queue.full():
            client.dropped += 1
            return
        client.queue.put_nowait(data)
        client.sent += 1

    async def _accept(
        self, reader: asyncio.StreamReader, writer: asyncio.StreamWriter
    ) -> None:
        task = asyncio.current_task()
        if task is not None:
            self._tasks.add(task)
            task.add_done_callback(self._tasks.discard)
        peer = writer.get_extra_info("peername") or ("unknown", 0)
        if self._server is None:
            # The connection came in while the port was closing.
            writer.close()
            return
        if len(self._clients) >= self.settings.max_clients:
            _LOGGER.warning("Refused a client on port %d: too many", self.port)
            writer.close()
            return
        self._count += 1
        client = Client(
            f"{self._name}-{self._count}",
            str(peer[0]),
            self._format.name,
            self._format.decoder(self._packet_type),
        )
        connection = writer.get_extra_info("socket")
        if connection is not None:
            connection.setsockopt(socket.SOL_SOCKET, socket.SO_KEEPALIVE, 1)
        self._clients[client.id] = client
        _LOGGER.info("Client connected: %s", client.id)
        if self._on_connect is not None:
            self._on_connect()
        sender = asyncio.create_task(self._send(client, writer))
        try:
            await self._receive(client, reader, sender)
        except OSError as err:
            _LOGGER.debug("Connection of %s ended: %s", client.id, err)
        finally:
            del self._clients[client.id]
            sender.cancel()
            await asyncio.gather(sender, return_exceptions=True)
            writer.close()
            _LOGGER.info("Client disconnected: %s", client.id)

    async def _receive(
        self,
        client: Client,
        reader: asyncio.StreamReader,
        sender: asyncio.Task[None],
    ) -> None:
        # A failed write ends the connection as well.
        sender.add_done_callback(lambda _: reader.feed_eof())
        while data := await reader.read(_READ_SIZE):
            if self.settings.direction is Direction.TRANSMIT:
                continue
            for message in client.decoder.feed(data):
                client.received += 1
                self._bus.publish(message, client.id)

    @staticmethod
    async def _send(client: Client, writer: asyncio.StreamWriter) -> None:
        with contextlib.suppress(OSError, TimeoutError):
            while True:
                writer.write(await client.queue.get())
                while not client.queue.empty():
                    writer.write(client.queue.get_nowait())
                async with asyncio.timeout(_WRITE_TIMEOUT):
                    await writer.drain()


class UdpGateway(asyncio.DatagramProtocol):
    """Sends the bus to fixed UDP targets and listens on one port."""

    ORIGIN = "udp"

    def __init__(
        self,
        bus: Bus,
        port: int,
        settings: UdpSettings,
        create_format: FormatFactory,
        packet_type: PacketTypeLookup,
        host: str,
    ) -> None:
        """Initialize without opening the port."""
        self._bus = bus
        self._host = host
        self.port = port
        self.settings = settings
        self._create_format = create_format
        self._packet_type = packet_type
        self._format = create_format(settings.protocol)
        self._decoder = self._format.decoder(packet_type)
        self._addresses: list[tuple[str, int]] = []
        self._transport: asyncio.DatagramTransport | None = None
        self._resolver: asyncio.Task[None] | None = None
        self.sent = 0
        self.received = 0
        bus.subscribe(self._forward)

    def restore(self, settings: Mapping[str, Any]) -> None:
        """Take over saved settings before the start."""
        self._use(self.settings.changed(settings))

    async def apply(self, settings: UdpSettings) -> None:
        """Change the settings."""
        if settings == self.settings:
            return
        await self.stop()
        self._use(settings)
        try:
            await self.start()
        except OSError as err:
            raise GatewayError(f"Port {self.port} can not be opened") from err

    def _use(self, settings: UdpSettings) -> None:
        self.settings = settings
        self._format = self._create_format(settings.protocol)
        self._decoder = self._format.decoder(self._packet_type)

    async def start(self) -> None:
        """Open the port and look up the targets, when UDP is switched on."""
        if not self.settings.enabled:
            return
        loop = asyncio.get_running_loop()
        transport, _ = await loop.create_datagram_endpoint(
            lambda: self, local_addr=(self._host, self.port)
        )
        self._transport = transport
        self.port = transport.get_extra_info("sockname")[1]
        self._resolver = asyncio.create_task(self._resolve())
        _LOGGER.info(
            "Listening on UDP port %d, %d target(s)",
            self.port,
            len(self.settings.targets),
        )

    async def stop(self) -> None:
        """Close the port."""
        if self._resolver is not None:
            self._resolver.cancel()
            await asyncio.gather(self._resolver, return_exceptions=True)
            self._resolver = None
        self._addresses = []
        if self._transport is not None:
            self._transport.close()
            self._transport = None
            # The port is only free after the event loop has closed the socket.
            await asyncio.sleep(0)

    async def _resolve(self) -> None:
        """Keep the addresses of the targets up to date."""
        loop = asyncio.get_running_loop()
        while self.settings.targets:
            addresses = []
            for host, port in self.settings.targets:
                try:
                    found = await loop.getaddrinfo(
                        host, port, family=socket.AF_INET, type=socket.SOCK_DGRAM
                    )
                except OSError as err:
                    _LOGGER.warning("A UDP target can not be found: %s", err)
                    continue
                addresses.append(found[0][4])
            self._addresses = addresses
            await asyncio.sleep(_RESOLVE_SECONDS)

    def _forward(self, event: BusEvent) -> None:
        if self._transport is None or not self._addresses:
            return
        if self.settings.direction is Direction.RECEIVE:
            return
        sender = event.origin.removeprefix(f"{self.ORIGIN}-")
        # All frames of one message go into one datagram, like canboatjs does.
        data = self._format.encode(event)
        if not data:
            return
        for address in self._addresses:
            if address[0] != sender:
                self._transport.sendto(data, address)
                self.sent += 1

    @override
    def datagram_received(self, data: bytes, addr: tuple[Any, ...]) -> None:
        """Process a datagram; the last line may lack a line end."""
        if self.settings.direction is Direction.TRANSMIT:
            return
        messages: list[Message] = self._decoder.feed(data + b"\n")
        for message in messages:
            self.received += 1
            self._bus.publish(message, f"{self.ORIGIN}-{addr[0]}")

    @override
    def error_received(self, exc: Exception) -> None:
        """Ignore unreachable targets: UDP has no connection to lose."""
        _LOGGER.debug("UDP error: %s", exc)

    def summary(self) -> dict[str, Any]:
        """Return what the web interface shows about UDP."""
        return {
            **self.settings.as_dict(),
            "port": self.port,
            "open": self._transport is not None,
            "sent": self.sent,
            "received": self.received,
            "errors": self._decoder.errors,
        }
