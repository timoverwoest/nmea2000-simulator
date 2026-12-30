"""The simulator itself: time, transmission schedule and settings."""

from __future__ import annotations

import asyncio
from collections.abc import Callable, Mapping
import contextlib
import heapq
import logging
import math
from typing import Any
import zlib

from ..bus import SIMULATOR, Bus, BusEvent
from ..protocol.codec import Codec
from ..protocol.database import PgnDatabase
from ..protocol.message import BROADCAST, Message
from .builder import MessageBuilder
from .catalog import MAX_INTERVAL_MS, MIN_INTERVAL_MS, Catalog, Entry
from .devices import HEARTBEAT_SECONDS, PGN_ISO_REQUEST, DeviceRegistry, NetworkManager
from .profiles import COMPLETE, PROFILES, Profile
from .synthesis import Mode
from .world import KNOT, SWITCH_COUNT, Scenario, World, clamp

_LOGGER = logging.getLogger(__name__)

_STEP_SECONDS = 0.1
_MAX_STEP_SECONDS = 1.0
_SPREAD_SECONDS = 1.0
_PGN_SWITCH_CONTROL = 127502
MIN_LOAD = 10
_SWITCH_STATUS = "127501:binarySwitchBankStatus"


class SettingsError(ValueError):
    """A setting has an invalid value."""


class Simulator:
    """Moves the boat and sends every enabled PGN at its own rate."""

    def __init__(
        self,
        database: PgnDatabase,
        codec: Codec,
        bus: Bus,
        clock: Callable[[], float] | None = None,
    ) -> None:
        """Initialize a stopped simulator with default settings."""
        self._codec = codec
        self._database = database
        self._bus = bus
        self._clock = clock or (lambda: asyncio.get_running_loop().time())
        self.world = World()
        self.catalog = Catalog(database)
        self.catalog.set_defaults(COMPLETE.enabled, COMPLETE.intervals)
        self.devices = DeviceRegistry(COMPLETE)
        self.network = NetworkManager(database, codec, self.devices, bus.publish)
        self.builder = MessageBuilder(database, codec, self.world, self.devices)
        self._queue: list[tuple[float, int, str]] = []
        # Changing an entry invalidates its place in the queue.
        self._versions: dict[str, int] = {}
        self._last_step: float | None = None
        self._next_heartbeat = 0.0
        self._wake = asyncio.Event()
        self.network.set_transmitted(self.catalog)
        bus.subscribe(self._handle)

    # -- Running ----------------------------------------------------------

    async def run(self) -> None:
        """Run until cancelled."""
        self.start()
        while True:
            delay = self.advance()
            self._wake.clear()
            with contextlib.suppress(TimeoutError):
                async with asyncio.timeout(delay):
                    await self._wake.wait()

    def start(self) -> None:
        """Announce the devices and plan all transmissions."""
        now = self._clock()
        self._last_step = now
        self._next_heartbeat = now + 1
        self.network.announce()
        for entry in self.catalog:
            self._plan(entry)

    def advance(self) -> float:
        """Do everything that is due; return the time until the next work."""
        now = self._clock()
        elapsed = now - (self._last_step if self._last_step is not None else now)
        if elapsed >= _STEP_SECONDS:
            if self._bus.sending:
                self.world.step(min(elapsed, _MAX_STEP_SECONDS))
            self._last_step = now
        if self._bus.sending and now >= self._next_heartbeat:
            self.network.beat()
            self._next_heartbeat = now + HEARTBEAT_SECONDS
        while self._queue and self._queue[0][0] <= now:
            due, version, key = heapq.heappop(self._queue)
            entry = self.catalog.get(key)
            if entry is None or self._versions.get(key) != version:
                continue
            if not (self._bus.sending and entry.enabled):
                continue
            # Above the limit nothing is built, which saves the processor as well.
            if self._bus.has_room_for_data():
                self._transmit(entry)
            # After a delay the schedule continues, without a burst to catch up.
            following = max(due + entry.interval_ms / 1000, now)
            heapq.heappush(self._queue, (following, version, key))
        upcoming = self._queue[0][0] - now if self._queue else _STEP_SECONDS
        return clamp(upcoming, 0.001, _STEP_SECONDS)

    def _plan(self, entry: Entry) -> None:
        key = entry.definition.key
        self._versions[key] = version = self._versions.get(key, 0) + 1
        if not (self._bus.sending and entry.enabled and entry.periodic):
            return
        # Spread the start, so that not everything is sent at the same moment.
        spread = min(entry.interval_ms / 1000, _SPREAD_SECONDS)
        offset = zlib.crc32(key.encode()) % 1000 / 1000 * spread
        heapq.heappush(self._queue, (self._clock() + offset, version, key))
        self._wake.set()

    def _transmit(self, entry: Entry) -> None:
        try:
            messages = self.builder.build(entry)
        except ValueError as err:
            if entry.error is None:
                _LOGGER.warning("%s can not be sent: %s", entry.definition.key, err)
            entry.error = str(err)
            return
        entry.error = None
        for message in messages:
            entry.sent += self._bus.publish(message)

    def _handle(self, event: BusEvent) -> None:
        """React to messages from the connected servers."""
        if event.origin == SIMULATOR:
            return
        message = event.message
        # One request can lead to an answer of every device.
        if message.pgn != PGN_ISO_REQUEST or (
            self._bus.sending and self._bus.outgoing.has_room()
        ):
            self.network.handle(message)
        if message.pgn == _PGN_SWITCH_CONTROL:
            self._control_switches(message)

    def _control_switches(self, message: Message) -> None:
        definition = self._database.identify(message.pgn, message.data)
        values = self._codec.decode(definition, message.data)
        if values.get("instance") != 0:
            return
        for number in range(SWITCH_COUNT):
            state = values.get(f"switch{number + 1}")
            if state in {0, 1}:
                self.world.switches[number] = bool(state)
        self._report_switches()

    def _report_switches(self) -> None:
        entry = self.catalog.get(_SWITCH_STATUS)
        if entry is not None and entry.enabled and self._bus.sending:
            self._transmit(entry)

    # -- Control ----------------------------------------------------------

    def send_once(self, entry: Entry, destination: int = BROADCAST) -> int:
        """Send an entry now; return the number of messages."""
        messages = self.builder.build(entry, destination)
        for message in messages:
            self.send(message)
            entry.sent += 1
        return len(messages)

    def send(self, message: Message) -> None:
        """Send a message for the user, or raise when that is not possible."""
        if not self._bus.sending:
            raise SettingsError("Sending is off")
        if not self._bus.publish(message):
            raise SettingsError("The limit of the bus load has been reached")

    def update_entry(self, entry: Entry, changes: Mapping[str, Any]) -> None:
        """Change the settings of one PGN, all or nothing."""
        before = (entry.enabled, entry.interval_ms, entry.mode, entry.overrides)
        try:
            self._apply(entry, changes)
            # Building proves that the overrides fit in their fields.
            self.builder.build(entry)
        except ValueError as err:
            entry.enabled, entry.interval_ms, entry.mode, entry.overrides = before
            raise SettingsError(str(err)) from err
        entry.error = None
        self._plan(entry)
        self.network.set_transmitted(self.catalog)

    def _apply(self, entry: Entry, changes: Mapping[str, Any]) -> None:
        unknown = set(changes) - {"enabled", "interval_ms", "mode", "overrides"}
        if unknown:
            raise SettingsError(f"Unknown setting: {', '.join(sorted(unknown))}")
        if "enabled" in changes:
            enabled = _boolean(changes["enabled"], "enabled")
            if enabled and not entry.periodic:
                raise SettingsError("This PGN can only be sent once at a time")
            entry.enabled = enabled
        if "interval_ms" in changes:
            entry.interval_ms = round(
                _number(
                    changes["interval_ms"],
                    "interval_ms",
                    MIN_INTERVAL_MS,
                    MAX_INTERVAL_MS,
                )
            )
        if "mode" in changes:
            entry.mode = Mode(changes["mode"])
        if "overrides" in changes:
            overrides = changes["overrides"]
            if not isinstance(overrides, dict):
                raise SettingsError("overrides must be an object")
            entry.overrides = {str(path): value for path, value in overrides.items()}

    def enable_many(self, category: str | None, *, enabled: bool) -> int:
        """Switch all PGNs of a category, or all PGNs, on or off."""
        return self._change_many(
            category, lambda entry: setattr(entry, "enabled", enabled)
        )

    def reset_many(self, category: str | None) -> int:
        """Restore the default settings of a category, or of all PGNs."""
        return self._change_many(category, Entry.reset)

    def _change_many(
        self, category: str | None, change: Callable[[Entry], None]
    ) -> int:
        entries = [
            entry
            for entry in self.catalog
            if entry.periodic and category in {None, entry.category.value}
        ]
        for entry in entries:
            change(entry)
            self._plan(entry)
        self.network.set_transmitted(self.catalog)
        return len(entries)

    def control(self, changes: Mapping[str, Any]) -> None:
        """Change the scenario or the circumstances, all or nothing."""
        world = self.world
        actions: list[Callable[[], None]] = []

        def assign(name: str, value: Any) -> None:
            actions.append(lambda: setattr(world, name, value))

        for key, value in changes.items():
            match key:
                case "sending":
                    sending = _boolean(value, key)
                    actions.append(lambda state=sending: self._set_sending(state))
                case "receiving":
                    receiving = _boolean(value, key)
                    actions.append(
                        lambda state=receiving: setattr(self._bus, "receiving", state)
                    )
                case "max_load":
                    load = round(_number(value, key, MIN_LOAD, 100))
                    actions.append(
                        lambda percent=load: setattr(self._bus, "max_load", percent)
                    )
                case "profile":
                    if value not in list(PROFILES):
                        raise SettingsError(f"Unknown profile: {value}")
                    profile = PROFILES[value]
                    actions.append(lambda chosen=profile: self._set_profile(chosen))
                case "scenario":
                    try:
                        assign("scenario", Scenario(value))
                    except ValueError as err:
                        raise SettingsError(f"Unknown scenario: {value}") from err
                case "target_heading":
                    degrees = _number(value, key, 0, 360)
                    assign("target_heading", math.radians(degrees % 360))
                case "wind_speed":
                    assign("true_wind_speed", _number(value, key, 0, 60) * KNOT)
                case "wind_direction":
                    degrees = _number(value, key, 0, 360)
                    assign("true_wind_direction", math.radians(degrees % 360))
                case "depth":
                    assign("base_depth", _number(value, key, 1, 100))
                case "switches":
                    actions.append(self._switch_action(value))
                case _:
                    raise SettingsError(f"Unknown setting: {key}")
        for action in actions:
            action()

    def _switch_action(self, value: Any) -> Callable[[], None]:
        if (
            not isinstance(value, list)
            or len(value) != SWITCH_COUNT
            or not all(isinstance(state, bool) for state in value)
        ):
            raise SettingsError(f"switches must be a list of {SWITCH_COUNT} booleans")

        def action() -> None:
            self.world.switches[:] = value
            self._report_switches()

        return action

    def _set_profile(self, profile: Profile) -> None:
        if profile is self.devices.profile:
            return
        self.devices.load(profile)
        self.catalog.set_defaults(profile.enabled, profile.intervals)
        self.network.assign_names()
        self.network.set_transmitted(self.catalog)
        self.network.announce()
        for entry in self.catalog:
            self._plan(entry)

    def _set_sending(self, sending: bool) -> None:
        if sending == self._bus.sending:
            return
        self._bus.sending = sending
        self._last_step = self._clock()
        self.network.announce()
        for entry in self.catalog:
            self._plan(entry)

    # -- State ------------------------------------------------------------

    def controls(self) -> dict[str, Any]:
        """Return the settings which ``control`` accepts."""
        world = self.world
        return {
            "profile": self.devices.profile.key,
            "sending": self._bus.sending,
            "receiving": self._bus.receiving,
            "max_load": self._bus.max_load,
            "scenario": world.scenario.value,
            "target_heading": round(math.degrees(world.target_heading), 1),
            "wind_speed": round(world.true_wind_speed / KNOT, 1),
            "wind_direction": round(math.degrees(world.true_wind_direction), 1),
            "depth": world.base_depth,
            "switches": list(world.switches),
        }

    def export_state(self) -> dict[str, Any]:
        """Return everything that must survive a restart."""
        entries = {
            entry.definition.key: settings
            for entry in self.catalog
            if (settings := entry.settings())
        }
        return {"version": 1, "controls": self.controls(), "entries": entries}

    def import_state(self, state: Mapping[str, Any]) -> None:
        """Restore saved settings; skip what no longer fits the database."""
        controls = state.get("controls")
        for key, value in (controls if isinstance(controls, dict) else {}).items():
            try:
                self.control({key: value})
            except SettingsError as err:
                _LOGGER.warning("Saved setting is skipped: %s", err)
        entries = state.get("entries")
        for key, settings in (entries if isinstance(entries, dict) else {}).items():
            entry = self.catalog.get(key)
            if entry is None or not isinstance(settings, dict):
                _LOGGER.warning("Saved PGN is skipped: %s", key)
                continue
            try:
                self.update_entry(entry, settings)
            except SettingsError as err:
                _LOGGER.warning("Saved settings of %s are skipped: %s", key, err)


def _boolean(value: Any, name: str) -> bool:
    if not isinstance(value, bool):
        raise SettingsError(f"{name} must be true or false")
    return value


def _number(value: Any, name: str, low: float, high: float) -> float:
    if isinstance(value, bool) or not isinstance(value, int | float):
        raise SettingsError(f"{name} must be a number")
    if not low <= value <= high:
        raise SettingsError(f"{name} must be between {low} and {high}")
    return value
