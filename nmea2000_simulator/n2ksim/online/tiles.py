"""The pieces of the sea chart, fetched and kept by the app itself.

The browser asks the app, so the map services never see the address of this
Home Assistant. They ask for a clear name and a cache of at least seven days:
https://operations.osmfoundation.org/policies/tiles/
"""

from __future__ import annotations

import asyncio
from collections import OrderedDict
from collections.abc import Callable
import logging

import aiohttp

from .source import SOURCE_ERRORS

_LOGGER = logging.getLogger(__name__)

KEEP_SECONDS = 7 * 24 * 3600
MIN_ZOOM = 3
MAX_ZOOM = 18
_MAX_TILES = 600
# Usual tiles are ten times smaller than the largest one.
_MAX_MEMORY = 20_000_000
_MAX_BYTES = 300_000
_PAUSE_SECONDS = 60
_AT_THE_SAME_TIME = 4
_TIMEOUT = aiohttp.ClientTimeout(total=10)
_PNG = b"\x89PNG\r\n\x1a\n"

type Key = tuple[str, int, int, int]


class TileError(Exception):
    """The map service gives no answer now."""


class Tiles:
    """Gives tiles from memory, else from the map service."""

    def __init__(self, layers: dict[str, str], clock: Callable[[], float]) -> None:
        """Initialize with the address of each layer."""
        self._layers = layers
        self._clock = clock
        # A tile which does not exist is empty; the oldest comes first.
        self._tiles: OrderedDict[Key, tuple[float, bytes]] = OrderedDict()
        self._memory = 0
        self._pause: dict[str, float] = {}
        self._turn = asyncio.Semaphore(_AT_THE_SAME_TIME)
        self.session: aiohttp.ClientSession | None = None

    def exists(self, layer: str, zoom: int, x: int, y: int) -> bool:
        """Return whether there can be such a tile."""
        size = 2**zoom if MIN_ZOOM <= zoom <= MAX_ZOOM else 0
        return layer in self._layers and 0 <= x < size and 0 <= y < size

    async def get(self, layer: str, zoom: int, x: int, y: int) -> bytes:
        """Return an image, or nothing when there is nothing to show."""
        key = (layer, zoom, x, y)
        if (known := self._recall(key)) is not None:
            return known
        async with self._turn:
            # Another page may have asked for the same tile in the meantime.
            if (known := self._recall(key)) is not None:
                return known
            now = self._clock()
            if self.session is None or now < self._pause.get(layer, 0):
                raise TileError("The map service is not available")
            try:
                data = await self._fetch(
                    self.session, self._layers[layer].format(z=zoom, x=x, y=y)
                )
            except SOURCE_ERRORS as err:
                _LOGGER.debug("No tile of %s: %r", layer, err)
                self._pause[layer] = now + _PAUSE_SECONDS
                raise TileError("The map service gives no answer") from err
            self._remember(key, now, data)
            return data

    def _recall(self, key: Key) -> bytes | None:
        """Return a tile from memory, unless it is missing or too old."""
        moment, data = self._tiles.get(key, (0.0, None))
        if data is None or self._clock() - moment > KEEP_SECONDS:
            return None
        self._tiles.move_to_end(key)
        return data

    def _remember(self, key: Key, now: float, data: bytes) -> None:
        """Keep a tile, and forget those which were not used for longest."""
        _, before = self._tiles.pop(key, (0.0, b""))
        self._tiles[key] = now, data
        self._memory += len(data) - len(before)
        while len(self._tiles) > _MAX_TILES or self._memory > _MAX_MEMORY:
            _, (_, oldest) = self._tiles.popitem(last=False)
            self._memory -= len(oldest)

    @staticmethod
    async def _fetch(session: aiohttp.ClientSession, address: str) -> bytes:
        async with session.get(
            address, timeout=_TIMEOUT, allow_redirects=False
        ) as response:
            if response.status == 404:
                return b""
            if response.status != 200:
                raise ValueError(f"Status {response.status}")
            data = await response.content.read(_MAX_BYTES + 1)
            while not response.content.at_eof() and len(data) <= _MAX_BYTES:
                data += await response.content.read(_MAX_BYTES + 1 - len(data))
        if len(data) > _MAX_BYTES or not data.startswith(_PNG):
            raise ValueError("This is not a map tile")
        return data
