"""Shared fixtures."""

import asyncio
from collections.abc import AsyncIterator
from pathlib import Path

import pytest

from n2ksim.application import Application, Ports
from n2ksim.config import Options
from n2ksim.protocol.codec import Codec
from n2ksim.protocol.database import PgnDatabase


@pytest.fixture(scope="session")
def database() -> PgnDatabase:
    return PgnDatabase.load()


@pytest.fixture(scope="session")
def codec(database: PgnDatabase) -> Codec:
    return Codec(database)


@pytest.fixture
async def application(tmp_path: Path) -> AsyncIterator[Application]:
    """Run the complete application on free ports of this computer."""
    app = Application(
        Options(),
        tmp_path,
        ports=Ports(web=0, ydwg=0, ascii=0, ebyte=0, udp=0),
        host="127.0.0.1",
        allowed=frozenset({"127.0.0.1"}),
    )
    ready = asyncio.Event()
    task = asyncio.create_task(app.run(ready.set))
    waiting = asyncio.create_task(ready.wait())
    await asyncio.wait({task, waiting}, return_when=asyncio.FIRST_COMPLETED)
    if task.done():
        task.result()
    yield app
    task.cancel()
    await asyncio.gather(task, return_exceptions=True)
