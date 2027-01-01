"""The simulator itself: time, transmission schedule and settings."""

from __future__ import annotations

import asyncio
from collections.abc import Callable, Mapping, Sequence
import contextlib
from dataclasses import replace
import heapq
import logging
import math
from typing import Any
import zlib

from ..bus import SIMULATOR, Bus, BusEvent
from ..protocol.codec import Codec
from ..protocol.database import PgnDatabase
from ..protocol.message import BROADCAST, Message
from .boat import Boat, BoatError
from .builder import MessageBuilder
from .catalog import MAX_INTERVAL_MS, MIN_INTERVAL_MS, Catalog, Entry
from .devices import (
    HEARTBEAT_SECONDS,
    PGN_HEARTBEAT,
    PGN_ISO_REQUEST,
    DeviceRegistry,
    NetworkManager,
)
from .geometry import KNOT, NAUTICAL_MILE, clamp
from .polar import Polar, PolarError
from .profiles import COMPLETE, COMPLETE_KEY, EXAMPLE_BOAT_KEY, PROFILE_KEYS, Profile
from .providers import AIS_PROVIDERS, OWN_SHIP_IDS
from .received import Received
from .sources import Sources
from .synthesis import Mode
from .world import SWITCH_COUNT, Scenario, Steering, Tacking, Target, TideUse, World
from .yacht import Yacht, YachtError

_LOGGER = logging.getLogger(__name__)

_STEP_SECONDS = 0.1
_MAX_STEP_SECONDS = 1.0
_SPREAD_SECONDS = 3.0
_SKIP_SECONDS = 5
_BUS_STEP_SECONDS = 0.005
# A busy receiver hears about this many vessels per second.
_AIS_SECONDS = 1 / 20
_MAX_LATITUDE = 80
_PGN_SWITCH_CONTROL = 127502
# The buffer of the heartbeats.
_HEARTBEAT = "heartbeat"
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
        self.example_boat = self.boat = Boat.default(self.catalog)
        self._ais_entries = [
            entry for entry in self.catalog if entry.definition.id in AIS_PROVIDERS
        ]
        self.devices = DeviceRegistry(COMPLETE)
        self.network = NetworkManager(database, codec, self.devices, self._answer)
        self.builder = MessageBuilder(database, codec, self.world, self.devices)
        self.sources = Sources(self.catalog, self.devices, self.world)
        # When, version, key, and whether the entry repeats.
        self._queue: list[tuple[float, int, str, bool]] = []
        # Changing an entry invalidates its place in the queue.
        self._versions: dict[str, int] = {}
        self._last_step: float | None = None
        self._next_heartbeat = 0.0
        self._next_ais = 0.0
        # When a PGN last missed its turn, because the bus was too busy.
        self._skips: dict[str, float] = {}
        self._wake = asyncio.Event()
        self.network.set_transmitted(self.catalog)
        self.received = Received(database, codec, self.world, self._clock)
        bus.subscribe(self._handle)
        bus.subscribe(self.received.handle)
        bus.wake = self._wake.set
        bus.subscribe_to_losses(self._note_loss)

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
        delay = _STEP_SECONDS
        while self._queue:
            due, version, key, repeats = self._queue[0]
            if due > now:
                delay = due - now
                break
            entry = self.catalog.get(key)
            valid = entry is not None and self._versions.get(key) == version
            if entry is None or not (valid and self._bus.sending and entry.enabled):
                heapq.heappop(self._queue)
                continue
            if self._follows_traffic(entry):
                # Real vessels come when they are heard, not at a fixed rate.
                own = self.world.own_ship
                if (
                    own
                    and entry.definition.id in OWN_SHIP_IDS
                    and not self._bus.is_waiting(key)
                ):
                    self._transmit(entry, [own])
            elif self._bus.is_waiting(key):
                # The bus is too busy: no newer value while the last one waits.
                self._bus.skip()
                self._skips[key] = now
            else:
                self._transmit(entry)
            if not repeats:
                heapq.heappop(self._queue)
                continue
            # After a long delay the schedule continues, without catching up.
            interval = entry.interval_ms / 1000
            missed = int((now - due) / interval)
            following = due + (missed + 1) * interval
            heapq.heapreplace(self._queue, (following, version, key, True))
        delay = min(delay, self._pass_on(now))
        # Following every single frame would only cost processor time.
        delay = min(delay, max(self._bus.advance(), _BUS_STEP_SECONDS))
        return clamp(delay, 0.001, _STEP_SECONDS)

    def _follows_traffic(self, entry: Entry) -> bool:
        return (
            self.world.traffic is not None
            and entry.mode is Mode.REALISTIC
            and entry.definition.id in AIS_PROVIDERS
        )

    def _pass_on(self, now: float) -> float:
        """Send what the AIS receiver heard; return the time until the next vessel."""
        traffic = self.world.traffic
        if traffic is None or not traffic.waiting or not self._bus.sending:
            return _STEP_SECONDS
        # After a delay the rest follows at the same pace.
        self._next_ais = max(self._next_ais, now - _STEP_SECONDS)
        while self._next_ais <= now and (heard := traffic.next_report()) is not None:
            ship, report = heard
            entries = [
                entry
                for entry in self._ais_entries
                if entry.definition.id in report.value
                and entry.enabled
                and self._follows_traffic(entry)
            ]
            if any(self._bus.is_waiting(entry.definition.key) for entry in entries):
                # The bus is too busy: the vessel stays in the receiver.
                return _STEP_SECONDS
            traffic.done(ship, report)
            for entry in entries:
                self._transmit(entry, [ship])
            self._next_ais += _AIS_SECONDS
        return max(0.0, self._next_ais - now)

    def _plan(self, entry: Entry) -> None:
        key = entry.definition.key
        self._versions[key] = version = self._versions.get(key, 0) + 1
        if not (self._bus.sending and entry.enabled and entry.periodic):
            return
        # Devices do not run in step: every PGN has its own place in the interval.
        now = self._clock()
        interval = entry.interval_ms / 1000
        phase = zlib.crc32(key.encode()) % 1000 / 1000
        heapq.heappush(self._queue, (now + phase * interval, version, key, True))
        if interval > _SPREAD_SECONDS:
            # Do not let the user wait for the first message.
            first = now + phase * _SPREAD_SECONDS
            heapq.heappush(self._queue, (first, version, key, False))
        self._wake.set()

    def skipping(self) -> list[Entry]:
        """Return the PGNs which recently missed their turn."""
        since = self._clock() - _SKIP_SECONDS
        self._skips = {key: at for key, at in self._skips.items() if at > since}
        return [entry for entry in self.catalog if entry.definition.key in self._skips]

    def _note_loss(self, _origin: str, buffer: str) -> None:
        """Remember that the last message of a PGN did not get through."""
        entry = self.catalog.get(buffer)
        if entry is not None:
            entry.sent -= 1
            self._skips[buffer] = self._clock()

    def _transmit(self, entry: Entry, ships: Sequence[Target] | None = None) -> None:
        try:
            messages = self.builder.build(entry, ships=ships)
        except (ValueError, TypeError, ArithmeticError) as err:
            # One bad value must not stop everything else.
            if entry.error is None:
                _LOGGER.warning("%s can not be sent: %s", entry.definition.key, err)
            entry.error = str(err)
            return
        entry.error = None
        for message in messages:
            entry.sent += self._bus.publish(message, buffer=entry.definition.key)

    def _answer(self, message: Message) -> None:
        """Send what the devices say about themselves."""
        # A heartbeat repeats, so an old one may expire; an address may not.
        is_heartbeat = message.pgn == PGN_HEARTBEAT
        self._bus.publish(message, buffer=_HEARTBEAT if is_heartbeat else SIMULATOR)

    def _handle(self, event: BusEvent) -> None:
        """React to messages from the connected servers."""
        if event.origin == SIMULATOR:
            return
        message = event.message
        # One request can lead to an answer of every device: not when that is useless.
        if message.pgn != PGN_ISO_REQUEST or (
            self._bus.sending and self._bus.has_room()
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
            raise SettingsError("The bus is full or the message is too long")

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
                case "profile":
                    if value not in PROFILE_KEYS:
                        raise SettingsError(f"Unknown profile: {value}")
                    profile = COMPLETE if value == COMPLETE_KEY else self.boat.profile
                    actions.append(lambda chosen=profile: self._set_profile(chosen))
                case "scenario":
                    try:
                        assign("scenario", Scenario(value))
                    except ValueError as err:
                        raise SettingsError(f"Unknown scenario: {value}") from err
                case "target_heading":
                    degrees = _number(value, key, 0, 360)
                    assign("target_heading", math.radians(degrees % 360))
                case "steer_wind_angle":
                    assign(key, math.radians(_number(value, key, -180, 180)))
                case "tacking":
                    try:
                        assign(key, Tacking(value))
                    except ValueError as err:
                        raise SettingsError(f"Unknown tacking: {value}") from err
                case "tide_use":
                    try:
                        assign(key, TideUse(value))
                    except ValueError as err:
                        raise SettingsError(
                            f"Unknown use of the tide: {value}"
                        ) from err
                case "tack_length":
                    assign(key, _number(value, key, 0.1, 20) * NAUTICAL_MILE)
                case "keel_clearance":
                    assign(key, _number(value, key, 0, 20))
                case "waypoint":
                    actions.append(self._waypoint_action(value))
                case "steering":
                    try:
                        steering = Steering(value)
                    except ValueError as err:
                        raise SettingsError(f"Unknown steering: {value}") from err
                    actions.append(lambda chosen=steering: world.steer(chosen))
                case "heading_variation":
                    assign(key, math.radians(_number(value, key, 0, 45)))
                case "rudder_angle":
                    assign(key, math.radians(_number(value, key, -35, 35)))
                case "wind_speed":
                    assign("true_wind_speed", _number(value, key, 0, 60) * KNOT)
                case "wind_direction":
                    degrees = _number(value, key, 0, 360)
                    assign("true_wind_direction", math.radians(degrees % 360))
                case "depth":
                    assign("base_depth", _number(value, key, 1, 100))
                case "performance":
                    assign("performance", _number(value, key, 10, 150) / 100)
                case "performance_variation":
                    assign("performance_variation", _number(value, key, 0, 50) / 100)
                case "position":
                    actions.append(self._place_action(value))
                case "real_surroundings" | "real_ais" | "sea_map" | "avoid_shallows":
                    assign(key, _boolean(value, key))
                case "switches":
                    actions.append(self._switch_action(value))
                case _:
                    raise SettingsError(f"Unknown setting: {key}")
        for action in actions:
            action()

    def set_polar(self, polar: Polar | None) -> None:
        """Sail with another polar diagram, or with the built-in formula."""
        self.world.polar = polar

    def set_yacht(self, yacht: Yacht) -> None:
        """Sail with other dimensions, or with other errors of the sensors."""
        self.world.yacht = yacht
        self._measure_own_ship()

    def _measure_own_ship(self) -> None:
        """Let the transponder tell the dimensions of the yacht."""
        ship, design = self.boat.own_ship, self.world.yacht.design
        self.world.own_ship = ship and replace(
            ship, length=design.length, beam=design.beam
        )

    def set_boat(self, data: Any) -> None:
        """Change the instruments of the example boat; None restores them."""
        boat = self.example_boat if data is None else Boat(data, self.catalog)
        for entry, measurement in boat.measurements():
            try:
                self.builder.check(entry, measurement)
            except (ValueError, TypeError, ArithmeticError) as err:
                raise BoatError(f"{entry.definition.key}: {err}") from err
        self.boat = boat
        self._measure_own_ship()
        if self.devices.profile.key == EXAMPLE_BOAT_KEY:
            self._set_profile(boat.profile, keep_choices=True)

    def _place_action(self, value: Any) -> Callable[[], None]:
        place = _position(value, "position")
        return lambda: self.world.place(*place)

    def _waypoint_action(self, value: Any) -> Callable[[], None]:
        place = _position(value, "waypoint")
        return lambda: self.world.head_for(*place)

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

    def _set_profile(self, profile: Profile, *, keep_choices: bool = False) -> None:
        if profile is self.devices.profile:
            return
        self.devices.load(profile)
        self.catalog.set_defaults(
            profile.enabled, profile.intervals, keep_choices=keep_choices
        )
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
            "scenario": world.scenario.value,
            "target_heading": round(math.degrees(world.target_heading), 1),
            "steer_wind_angle": round(math.degrees(world.steer_wind_angle), 1),
            "steering": world.steering.value,
            "tacking": world.tacking.value,
            "tack_length": round(world.tack_length / NAUTICAL_MILE, 2),
            "avoid_shallows": world.avoid_shallows,
            "keel_clearance": world.keel_clearance,
            "tide_use": world.tide_use.value,
            "heading_variation": round(math.degrees(world.heading_variation), 1),
            "rudder_angle": round(math.degrees(world.rudder_angle), 1),
            "wind_speed": round(world.true_wind_speed / KNOT, 1),
            "wind_direction": round(math.degrees(world.true_wind_direction), 1),
            "depth": world.base_depth,
            "performance": round(world.performance * 100, 1),
            "performance_variation": round(world.performance_variation * 100, 1),
            "position": list(world.start),
            # After the position, because a new position forgets the waypoint.
            "waypoint": list(world.waypoint),
            "real_surroundings": world.real_surroundings,
            "real_ais": world.real_ais,
            "sea_map": world.sea_map,
            "switches": list(world.switches),
        }

    def export_state(self) -> dict[str, Any]:
        """Return everything that must survive a restart."""
        entries = {
            entry.definition.key: settings
            for entry in self.catalog
            if (settings := entry.settings())
        }
        polar, yacht = self.world.polar, self.world.yacht.data
        return {
            "version": 1,
            "controls": self.controls(),
            "polar": None
            if polar is None
            else {"name": polar.name, "text": polar.text},
            # Without changes, a new version of the app can improve the examples.
            "yacht": None if yacht == Yacht().data else yacht,
            "boat": None if self.boat is self.example_boat else self.boat.data,
            "entries": entries,
        }

    def import_state(self, state: Mapping[str, Any]) -> None:
        """Restore saved settings; skip what no longer fits the database."""
        if state.get("boat") is not None:
            try:
                self.set_boat(state["boat"])
            except BoatError as err:
                _LOGGER.warning("The saved boat is skipped: %s", err)
        if state.get("yacht") is not None:
            try:
                self.set_yacht(Yacht.restore(state["yacht"]))
            except YachtError as err:
                _LOGGER.warning("The saved yacht is skipped: %s", err)
        controls = state.get("controls")
        for key, value in (controls if isinstance(controls, dict) else {}).items():
            try:
                self.control({key: value})
            except SettingsError as err:
                _LOGGER.warning("Saved setting is skipped: %s", err)
        polar = state.get("polar")
        if isinstance(polar, dict):
            try:
                self.set_polar(Polar(str(polar.get("name")), str(polar.get("text"))))
            except PolarError as err:
                _LOGGER.warning("The saved polar is skipped: %s", err)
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


def _position(value: Any, name: str) -> tuple[float, float]:
    if not isinstance(value, list) or len(value) != 2:
        raise SettingsError(f"{name} must be a list of latitude and longitude")
    return (
        _number(value[0], "latitude", -_MAX_LATITUDE, _MAX_LATITUDE),
        _number(value[1], "longitude", -180, 180),
    )


def _number(value: Any, name: str, low: float, high: float) -> float:
    if isinstance(value, bool) or not isinstance(value, int | float):
        raise SettingsError(f"{name} must be a number")
    if not low <= value <= high:
        raise SettingsError(f"{name} must be between {low} and {high}")
    return value
