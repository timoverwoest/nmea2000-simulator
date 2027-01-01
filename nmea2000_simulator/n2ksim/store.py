"""Saving the settings, so that they survive a restart."""

from __future__ import annotations

import asyncio
from collections.abc import Callable
import contextlib
import json
import logging
import os
from pathlib import Path
from typing import Any

_LOGGER = logging.getLogger(__name__)

_DELAY_SECONDS = 2


class Store:
    """Writes the state to a file, shortly after the last change."""

    def __init__(self, path: Path, export: Callable[[], dict[str, Any]]) -> None:
        """Initialize with the function which returns the state."""
        self._path = path
        self._export = export
        self._task: asyncio.Task[None] | None = None
        self._changed = False
        self._closing = asyncio.Event()

    async def load(self) -> dict[str, Any]:
        """Return the saved state; an unreadable file counts as empty."""
        try:
            state = json.loads(await asyncio.to_thread(self._path.read_text, "utf-8"))
        except FileNotFoundError:
            return {}
        except (OSError, ValueError) as err:
            _LOGGER.warning("The saved settings can not be read: %s", err)
            return {}
        return state if isinstance(state, dict) else {}

    def schedule(self) -> None:
        """Save soon; more changes before that are saved together."""
        self._changed = True
        if self._task is None or self._task.done():
            self._task = asyncio.create_task(self._save_later())

    async def close(self) -> None:
        """Save now, when a save is still pending."""
        self._closing.set()
        if self._task is not None:
            await self._task

    async def _save_later(self) -> None:
        # A change can also come in during the writing.
        while self._changed:
            with contextlib.suppress(TimeoutError):
                async with asyncio.timeout(_DELAY_SECONDS):
                    await self._closing.wait()
            await self._save()

    async def _save(self) -> None:
        self._changed = False
        text = json.dumps(self._export(), indent=2)
        try:
            await asyncio.to_thread(self._write, text)
        except OSError as err:
            _LOGGER.error("The settings can not be saved: %s", err)

    def _write(self, text: str) -> None:
        temporary = self._path.with_suffix(".tmp")
        with temporary.open("w", encoding="utf-8") as file:
            file.write(text)
            # On the disk before the old file goes: the power can fail at any moment.
            file.flush()
            os.fsync(file.fileno())
        temporary.replace(self._path)
