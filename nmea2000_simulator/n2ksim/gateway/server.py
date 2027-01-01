"""TCP and UDP servers which behave like a network gateway."""

from __future__ import annotations

from abc import ABC, abstractmethod
import asyncio
from collections.abc import Callable, Mapping
import contextlib
from dataclasses import dataclass, field, replace
import logging
import socket
import time
from typing import Any, override

from ..bus import GATEWAY, Bus, BusEvent
from ..protocol.message import Message
from ..protocol.transport import PacketTypeLookup
from .formats import StreamDecoder, WireFormat
from .settings import Direction, GatewayError, Protocol, ServerSettings, UdpSettings

type FormatFactory = Callable[[Protocol], WireFormat]

_LOGGER = logging.getLogger(__name__)

_QUEUE_SIZE = 2000
_READ_SIZE = 4096
_WRITE_TIMEOUT = 15
# More than a full bus in the longest format; a faster client has to wait.
_READ_BYTES_PER_SECOND = 256 * 1024
# On a bus which stays full for a second, a message is refused.
_WAIT_STEPS = 100
_WAIT_SECONDS = 0.01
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
    refused: int = 0
    ignoring: bool = False

    def __post_init__(self) -> None:
        """Let the decoder know whose data it gets."""
        self.decoder.name = self.id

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
            "refused": self.refused,
            "errors": self.decoder.errors,
        }


class _Gateway[T: (ServerSettings, UdpSettings)](ABC):
    """What the TCP servers and the UDP connection have in common."""

    def __init__(
        self,
        bus: Bus,
        port: int,
        settings: T,
        create_format: FormatFactory,
        packet_type: PacketTypeLookup,
        host: str,
    ) -> None:
        """Initialize without opening the port."""
        self._bus = bus
        self.port = port
        self._create_format = create_format
        self._packet_type = packet_type
        self._host = host
        self._use(settings)
        bus.subscribe(self._forward)
        bus.subscribe_to_losses(self._note_loss)

    def _use(self, settings: T) -> None:
        self.settings = settings
        self._format = self._create_format(settings.protocol)

    def restore(self, settings: Mapping[str, Any]) -> None:
        """Take over saved settings before the start."""
        self._use(self.settings.changed(settings))

    async def apply(self, settings: T) -> None:
        """Change the settings; this ends the connections."""
        if settings == self.settings:
            return
        await self.stop()
        self._use(settings)
        try:
            await self.start()
        except OSError as err:
            raise GatewayError(f"Port {self.port} can not be opened") from err

    @property
    def _sends(self) -> bool:
        return self._bus.sending and self.settings.direction is not Direction.RECEIVE

    @property
    def _listens(self) -> bool:
        return self._bus.receiving and self.settings.direction is not Direction.TRANSMIT

    @abstractmethod
    async def start(self) -> None:
        """Open the port, when the settings say so."""

    @abstractmethod
    async def stop(self) -> None:
        """Close the port and all connections."""

    @abstractmethod
    def _forward(self, event: BusEvent) -> None:
        """Pass a message of the bus on."""

    @abstractmethod
    def _note_loss(self, origin: str, _buffer: str) -> None:
        """Correct the counters for a message which did not get through."""


class TcpGateway(_Gateway[ServerSettings]):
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
        super().__init__(bus, port, settings, create_format, packet_type, host)
        self.number = number
        self._on_connect = on_connect
        self._server: asyncio.Server | None = None
        self._clients: dict[str, Client] = {}
        self._tasks: set[asyncio.Task[None]] = set()
        self._count = 0
        self._full = False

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

    @override
    async def apply(self, settings: ServerSettings) -> None:
        if settings == replace(self.settings, max_clients=settings.max_clients):
            # Another limit does not have to end the connections.
            self.settings = settings
            return
        await super().apply(settings)

    @override
    async def start(self) -> None:
        if not self.settings.enabled:
            return
        self._server = await asyncio.start_server(self._accept, self._host, self.port)
        self.port = self._server.sockets[0].getsockname()[1]
        _LOGGER.info("Listening on TCP port %d (%s)", self.port, self._format.name)

    @override
    async def stop(self) -> None:
        if self._server is not None:
            self._server.close()
            self._server = None
        for task in list(self._tasks):
            task.cancel()
        await asyncio.gather(*self._tasks, return_exceptions=True)

    @override
    def _forward(self, event: BusEvent) -> None:
        if not self._clients or not self._sends:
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

    @override
    def _note_loss(self, origin: str, _buffer: str) -> None:
        if client := self._clients.get(origin):
            client.received -= 1
            client.refused += 1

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
            # A client may keep trying: one line in the log is enough.
            if not self._full:
                _LOGGER.warning("Port %d is full, a client was refused", self.port)
            self._full = True
            writer.close()
            return
        self._count += 1
        client = Client(
            f"server{self.number}-{self._count}",
            str(peer[0]),
            self._format.name,
            self._format.decoder(self._packet_type),
        )
        connection = writer.get_extra_info("socket")
        if connection is not None:
            connection.setsockopt(socket.SOL_SOCKET, socket.SO_KEEPALIVE, 1)
        self._clients[client.id] = client
        _LOGGER.info("Client connected: %s", client.id)
        _LOGGER.debug("%s has address %s", client.id, client.peer)
        if self._on_connect is not None:
            self._on_connect()
        sender = asyncio.create_task(self._send(client, writer))
        try:
            await self._receive(client, reader, sender)
        except OSError as err:
            _LOGGER.debug("Connection of %s ended: %s", client.id, err)
        finally:
            del self._clients[client.id]
            self._full = False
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
            await asyncio.sleep(len(data) / _READ_BYTES_PER_SECOND)
            if client.ignoring is self._listens:
                client.ignoring = not self._listens
                _LOGGER.debug("%s: ignore its data: %s", client.id, client.ignoring)
            if client.ignoring:
                continue
            for message in client.decoder.feed(data):
                await self._wait_for_room()
                if not self._listens:
                    # Switched off in the meantime: the rest is not refused, but gone.
                    break
                if self._bus.publish(message, client.id):
                    client.received += 1
                else:
                    client.refused += 1

    async def _wait_for_room(self) -> None:
        """Slow a busy client down for a while, before its message is refused."""
        for _ in range(_WAIT_STEPS):
            if self._bus.has_room(GATEWAY) or not self._listens:
                return
            await asyncio.sleep(_WAIT_SECONDS)

    @staticmethod
    async def _send(client: Client, writer: asyncio.StreamWriter) -> None:
        with contextlib.suppress(OSError, TimeoutError):
            while True:
                writer.write(await client.queue.get())
                while not client.queue.empty():
                    writer.write(client.queue.get_nowait())
                async with asyncio.timeout(_WRITE_TIMEOUT):
                    await writer.drain()


class UdpGateway(_Gateway[UdpSettings], asyncio.DatagramProtocol):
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
        self._addresses: list[tuple[str, int]] = []
        self._transport: asyncio.DatagramTransport | None = None
        self._resolver: asyncio.Task[None] | None = None
        self.sent = 0
        self.received = 0
        self.refused = 0
        super().__init__(bus, port, settings, create_format, packet_type, host)

    @override
    def _use(self, settings: UdpSettings) -> None:
        super()._use(settings)
        self._decoder = self._format.decoder(self._packet_type)
        self._decoder.name = self.ORIGIN

    @override
    async def start(self) -> None:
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

    @override
    async def stop(self) -> None:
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
        missing: set[str] = set()
        while self.settings.targets:
            addresses = []
            for host, port in self.settings.targets:
                try:
                    found = await loop.getaddrinfo(
                        host, port, family=socket.AF_INET, type=socket.SOCK_DGRAM
                    )
                except (OSError, UnicodeError) as err:
                    # Once in the log is enough: this repeats every minute.
                    if host not in missing:
                        _LOGGER.warning("A UDP target can not be found: %s", err)
                    missing.add(host)
                    continue
                missing.discard(host)
                addresses.append(found[0][4])
            self._addresses = addresses
            await asyncio.sleep(_RESOLVE_SECONDS)

    @override
    def _forward(self, event: BusEvent) -> None:
        if self._transport is None or not self._addresses or not self._sends:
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
    def _note_loss(self, origin: str, _buffer: str) -> None:
        if origin.startswith(f"{self.ORIGIN}-"):
            self.received -= 1
            self.refused += 1

    @override
    def datagram_received(self, data: bytes, addr: tuple[Any, ...]) -> None:
        """Process a datagram; the last line may lack a line end."""
        if not self._listens:
            return
        if not self._bus.has_room(GATEWAY):
            # A sender of UDP can not be slowed down: skip the decoding as well.
            self.refused += 1
            self._bus.refuse()
            return
        messages: list[Message] = self._decoder.feed(data + b"\n")
        for message in messages:
            if self._bus.publish(message, f"{self.ORIGIN}-{addr[0]}"):
                self.received += 1
            else:
                self.refused += 1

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
            "refused": self.refused,
            "errors": self._decoder.errors,
        }
