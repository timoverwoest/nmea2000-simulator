"""Saving the settings."""

import asyncio
import json

from n2ksim import store as module
from n2ksim.store import Store


async def test_a_change_during_the_writing_is_saved_as_well(tmp_path, monkeypatch):
    monkeypatch.setattr(module, "_DELAY_SECONDS", 0.01)
    state = {"value": 1}
    store = Store(tmp_path / "state.json", lambda: dict(state))
    write = store._write

    def write_and_change(text: str) -> None:
        if state["value"] == 1:
            state["value"] = 2
            loop.call_soon_threadsafe(store.schedule)
        write(text)

    loop = asyncio.get_running_loop()
    monkeypatch.setattr(store, "_write", write_and_change)
    store.schedule()
    async with asyncio.timeout(2):
        while await store.load() != {"value": 2}:
            await asyncio.sleep(0.01)


async def test_closing_saves_at_once(tmp_path):
    store = Store(tmp_path / "state.json", lambda: {"value": 3})
    store.schedule()
    async with asyncio.timeout(1):
        await store.close()
    assert json.loads((tmp_path / "state.json").read_text()) == {"value": 3}


async def test_closing_without_changes_writes_nothing(tmp_path):
    await Store(tmp_path / "state.json", dict).close()
    assert not list(tmp_path.iterdir())
