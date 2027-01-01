"""The live data as a whole."""

from __future__ import annotations

import asyncio
from collections.abc import Callable
from typing import Any

import aiohttp

from .. import __version__
from ..simulation.world import World
from .ais import AisReceiver
from .routes import RoutePlanner
from .source import Addresses
from .surroundings import Surroundings
from .tiles import Tiles

_NAME = f"nmea2000-simulator/{__version__}"


class Online:
    """Follows the boat with live data, as long as it sends."""

    def __init__(
        self,
        world: World,
        is_sending: Callable[[], bool],
        *,
        addresses: Addresses | None,
        contact: str = "",
        token: str = "",
        clock: Callable[[], float] | None = None,
    ) -> None:
        """Initialize; without addresses there is no live data."""
        time = clock or (lambda: asyncio.get_running_loop().time())
        self._enabled = addresses is not None
        places = addresses or Addresses()
        self.tiles = Tiles({"map": places.map, "seamark": places.seamark}, time)
        self._surroundings = Surroundings(
            world, lambda: is_sending() and world.real_surroundings, places, time
        )
        self.routes = RoutePlanner(
            world, lambda: is_sending() and world.real_surroundings, places, time
        )
        self._ais = AisReceiver(
            world,
            lambda: is_sending() and world.real_ais,
            places,
            time,
            user_agent=f"{_NAME} ({contact})" if contact else None,
            token=token,
        )

    async def run(self) -> None:
        """Run until cancelled."""
        if not self._enabled:
            return
        async with (
            aiohttp.ClientSession(headers={"User-Agent": _NAME}) as session,
            asyncio.TaskGroup() as tasks,
        ):
            self.tiles.session = session
            tasks.create_task(self._surroundings.run(session))
            tasks.create_task(self.routes.run(session))
            tasks.create_task(self._ais.run(session))

    def summary(self) -> dict[str, Any]:
        """Return the state of every source."""
        return {
            "weather": self._surroundings.weather.status.summary(),
            "sea": self._surroundings.sea.status.summary(),
            "tide": self._surroundings.tide.status.summary(),
            "depth": self._surroundings.depth.status.summary(),
            "ais": self._ais.summary(),
        }
