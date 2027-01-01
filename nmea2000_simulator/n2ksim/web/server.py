"""The HTTP server behind Home Assistant ingress."""

from __future__ import annotations

import asyncio
from collections.abc import Awaitable, Callable, Mapping
import contextlib
from datetime import datetime
import heapq
import json
import logging
import math
from pathlib import Path
import platform
from typing import Any

from aiohttp import WSCloseCode, web

from .. import __version__
from ..bus import Bus
from ..debug import DebugLog, render
from ..gateway.manager import GatewayManager
from ..monitor import Monitor
from ..online.service import Online
from ..online.tiles import KEEP_SECONDS, TileError
from ..protocol.codec import Codec
from ..protocol.database import FieldDef, PgnDatabase, PgnDef
from ..protocol.describe import describe
from ..protocol.message import BROADCAST, Message
from ..protocol.transport import FAST_PACKET_MAX, FRAME_SIZE, PacketType
from ..simulation import sensors
from ..simulation.boat import generic_instruments
from ..simulation.catalog import Category, Entry
from ..simulation.geometry import KNOT, NAUTICAL_MILE, distance
from ..simulation.performance import polar_table, upwind
from ..simulation.polar import Polar
from ..simulation.profiles import PROFILE_KEYS
from ..simulation.simulator import Simulator
from ..simulation.world import ZERO_CELSIUS, Scenario, Steering, Tacking, TideUse
from ..simulation.yacht import Yacht, limits
from ..store import Store
from ..watchdog import MAX_CPU_PERCENT, Watchdog

_LOGGER = logging.getLogger(__name__)

# Home Assistant forwards every ingress request from this address.
INGRESS_ADDRESS = "172.30.32.2"
STATIC = Path(__file__).parent / "static"
_LIVE_SECONDS = 0.5
_MAX_BODY = 256 * 1024
_MAX_OPTIONS = 300
_MAX_SOCKETS = 20
_MAX_EXAMPLES = 5
# More vessels would only make the map slow.
_MAX_SHIPS = 300
# Too long for the log, or not meant for a file to share.
_PRIVATE = {"name", "targets", "text", "instruments", "vessel", "polar"}
# Home Assistant ends the app when stopping takes longer than ten seconds.
_CLOSE_SECONDS = 2
_EMPTY_TILE = b'<svg xmlns="http://www.w3.org/2000/svg" width="1" height="1"/>'
_HEADERS = {
    "Content-Security-Policy": (
        "default-src 'self'; style-src 'self'; img-src 'self' data:; "
        "object-src 'none'; base-uri 'none'; form-action 'none'; "
        "frame-ancestors 'self'"
    ),
    "X-Content-Type-Options": "nosniff",
    "Referrer-Policy": "no-referrer",
    "Cache-Control": "no-cache",
}


class InputError(ValueError):
    """A request has invalid content."""


type Handler = Callable[[web.Request], Awaitable[web.StreamResponse]]


class WebServer:
    """Serves the web interface and its API."""

    def __init__(
        self,
        *,
        database: PgnDatabase,
        codec: Codec,
        bus: Bus,
        simulator: Simulator,
        monitor: Monitor,
        gateway: GatewayManager,
        store: Store,
        watchdog: Watchdog,
        debug: DebugLog,
        online: Online,
        allowed: frozenset[str] = frozenset({INGRESS_ADDRESS}),
    ) -> None:
        """Initialize the routes."""
        self._database = database
        self._codec = codec
        self._bus = bus
        self._simulator = simulator
        self._monitor = monitor
        self._gateway = gateway
        self._store = store
        self._watchdog = watchdog
        self._debug = debug
        self._online = online
        self._allowed = allowed
        self._sockets: set[web.WebSocketResponse] = set()
        self._runner: web.AppRunner | None = None
        self.app = web.Application(
            middlewares=[self._guard, _errors], client_max_size=_MAX_BODY
        )
        self.app.add_routes(
            [
                web.get("/", self._index),
                web.get("/api/info", self._info),
                web.get("/api/live", self._live),
                web.get("/api/catalog", self._catalog),
                web.post("/api/catalog", self._change_catalog),
                web.get("/api/catalog/{key}", self._entry),
                web.patch("/api/catalog/{key}", self._change_entry),
                web.post("/api/catalog/{key}/send", self._send_entry),
                web.patch("/api/controls", self._change_controls),
                web.put("/api/polar", self._change_polar),
                web.delete("/api/polar", self._remove_polar),
                web.get("/api/boat", self._boat),
                web.put("/api/boat", self._change_boat),
                web.delete("/api/boat", self._restore_boat),
                web.get("/api/boat/file", self._download_boat),
                web.get("/api/yacht", self._yacht),
                web.put("/api/yacht", self._change_yacht),
                web.delete("/api/yacht", self._restore_yacht),
                web.get("/api/yacht/file", self._download_yacht),
                web.get("/api/ships", self._ships),
                web.get(
                    r"/api/tiles/{layer}/{z:\d{1,2}}/{x:\d{1,6}}/{y:\d{1,6}}",
                    self._tile,
                ),
                web.patch("/api/gateway/servers/{number}", self._change_server),
                web.patch("/api/gateway/udp", self._change_udp),
                web.post("/api/gateway/reset", self._reset_gateway),
                web.post("/api/raw", self._send_raw),
                web.get("/api/streams", self._streams),
                web.delete("/api/streams", self._clear_streams),
                web.get("/api/streams/{id}", self._stream),
                web.get("/api/history", self._history),
                web.patch("/api/debug", self._change_debug),
                web.get("/api/debug/log", self._download_log),
                web.static("/static", STATIC),
            ]
        )

    async def start(self, host: str, port: int) -> None:
        """Open the port."""
        self._runner = web.AppRunner(
            self.app, access_log=None, shutdown_timeout=_CLOSE_SECONDS
        )
        await self._runner.setup()
        await web.TCPSite(self._runner, host, port).start()

    async def stop(self) -> None:
        """Close all connections and the port."""
        await asyncio.gather(
            *(socket.close(code=WSCloseCode.GOING_AWAY) for socket in self._sockets)
        )
        if self._runner is not None:
            await self._runner.cleanup()

    # -- Middleware -------------------------------------------------------

    @web.middleware
    async def _guard(
        self, request: web.Request, handler: Handler
    ) -> web.StreamResponse:
        """Only let Home Assistant in; it has checked who the user is."""
        if request.remote not in self._allowed:
            raise web.HTTPForbidden(text="Open this page in Home Assistant")
        # Browsers tell which site asks. Another one may not change or follow anything.
        site = request.headers.get("Sec-Fetch-Site", "same-origin")
        is_reading = request.method in {"GET", "HEAD"} and "Upgrade" not in (
            request.headers
        )
        if not is_reading and site not in {"same-origin", "none"}:
            raise web.HTTPForbidden(text="Another website may not do this")
        # A JSON body can not be sent by a form on another website.
        if request.can_read_body and request.content_type != "application/json":
            raise web.HTTPUnsupportedMediaType(text="Send JSON")
        response = await handler(request)
        if not response.prepared:
            for name, value in _HEADERS.items():
                response.headers.setdefault(name, value)
        return response

    # -- Pages and status -------------------------------------------------

    async def _index(self, _request: web.Request) -> web.StreamResponse:
        return web.FileResponse(STATIC / "index.html")

    async def _info(self, _request: web.Request) -> web.Response:
        return web.json_response(
            {
                "version": __version__,
                "database_version": self._database.version,
                "definitions": len(self._simulator.catalog),
                "pgns": len({item.pgn for item in self._database}),
                "categories": [item.value for item in Category],
                "profiles": list(PROFILE_KEYS),
                "scenarios": [item.value for item in Scenario],
                "steerings": [item.value for item in Steering],
                "tackings": [item.value for item in Tacking],
                "tide_uses": [item.value for item in TideUse],
                "max_cpu": MAX_CPU_PERCENT,
            }
        )

    async def _live(self, request: web.Request) -> web.WebSocketResponse:
        """Send the status twice per second until the client leaves."""
        if len(self._sockets) >= _MAX_SOCKETS:
            raise web.HTTPServiceUnavailable(text="Too many open pages")
        socket = web.WebSocketResponse(heartbeat=30, timeout=_CLOSE_SECONDS)
        await socket.prepare(request)
        self._sockets.add(socket)
        sender = asyncio.create_task(self._send_status(socket))
        try:
            async for _ in socket:
                pass
        finally:
            sender.cancel()
            await asyncio.gather(sender, return_exceptions=True)
            self._sockets.discard(socket)
        return socket

    async def _send_status(self, socket: web.WebSocketResponse) -> None:
        with contextlib.suppress(ConnectionError):
            while not socket.closed:
                await socket.send_json(self.status())
                await asyncio.sleep(_LIVE_SECONDS)

    def status(self) -> dict[str, Any]:
        """Return everything the overview shows."""
        world = self._simulator.world
        apparent_speed, apparent_angle = world.apparent_wind
        traffic = self._monitor.statistics()
        skipping = self._simulator.skipping()
        real, polar = world.conditions, world.polar
        return {
            "controls": self._simulator.controls(),
            "boat": {
                "activity": world.activity,
                # Another number means that the boat was placed somewhere.
                "voyage": world.voyage,
                "latitude": world.latitude,
                "longitude": world.longitude,
                "heading": math.degrees(world.heading),
                "course": math.degrees(world.course),
                "speed_water": world.speed_water / KNOT,
                "speed_ground": world.speed_ground / KNOT,
                "depth": world.depth,
                "chart_depth": None if world.real_depth is None else world.sounding,
                "tide": world.tide,
                "wind_speed_apparent": apparent_speed / KNOT,
                "wind_angle_apparent": math.degrees(apparent_angle),
                "wind_speed_true": world.water_wind[0] / KNOT,
                "wind_angle_true": math.degrees(world.true_wind_angle),
                "roll": math.degrees(world.roll),
                "heel": math.degrees(world.heel),
                "rudder": math.degrees(world.rudder),
                "leeway": math.degrees(world.leeway),
                "engine_rpm": world.engine_rpm,
                "engine_temperature": world.engine_temperature - ZERO_CELSIUS,
                "battery_voltage": world.battery_voltage,
                "battery_charge": world.battery_charge,
                "fuel": world.fuel_level,
                "water": world.water_level,
                "water_temperature": world.water_temperature - ZERO_CELSIUS,
                "air_temperature": world.air_temperature - ZERO_CELSIUS,
                "pressure": world.pressure / 100,
                "wave_height": real.wave_height,
                "wave_period": real.wave_period,
                "wave_direction": None
                if real.wave_direction is None
                else math.degrees(real.wave_direction),
                "current_set": math.degrees(world.current_set),
                "current_drift": world.current_drift / KNOT,
                "performance": world.performance_now * 100,
                "polar_speed": world.polar_speed / KNOT,
                "vessels": len(world.ships),
                "waypoint_distance": world.waypoint_distance / NAUTICAL_MILE,
                "waypoint_bearing": math.degrees(world.waypoint_bearing),
            },
            "sources": self._simulator.sources.values(),
            "received": self._simulator.received.values(),
            # Only what a sensor measures wrongly, because the user wants that.
            "measured": sensors.readings(world),
            "polar": None
            if polar is None
            else {
                "name": polar.name,
                "winds": len(polar.winds),
                "angles": len(polar.angles),
                "fastest": polar.fastest,
            },
            "online": self._online.summary(),
            "route": self._online.routes.summary(),
            # Why the boat waits at anchor, and until when.
            "halt": None
            if world.lookout.halt is None
            else {"reason": world.lookout.halt.value, "until": world.lookout.until},
            "live": {
                "wind": real.wind_speed is not None,
                "depth": world.real_depth is not None,
            },
            "traffic": traffic,
            "bus": {
                "state": self._bus.state(traffic["bus_load"]),
                "skipping": len(skipping),
                "examples": [
                    f"{entry.definition.pgn} {entry.definition.description}"
                    for entry in skipping[:_MAX_EXAMPLES]
                ],
            },
            "protection": {
                "cpu": self._watchdog.cpu,
                "tripped": self._watchdog.tripped,
                "skipped": self._bus.skipped,
                "refused": self._bus.refused,
            },
            "enabled": sum(entry.enabled for entry in self._simulator.catalog),
            "gateway": self._gateway.summary(),
            "debug": self._debug.summary(),
            "devices": [
                {
                    "model": device.model,
                    "address": device.address,
                    "online": device.online,
                }
                for device in self._simulator.devices
            ],
        }

    # -- Catalog ----------------------------------------------------------

    async def _catalog(self, _request: web.Request) -> web.Response:
        return web.json_response(
            [self._summary(entry) for entry in self._simulator.catalog]
        )

    async def _change_catalog(self, request: web.Request) -> web.Response:
        body = await _body(request)
        category = body.get("category")
        if category is not None and category not in list(Category):
            raise InputError("Unknown category")
        match body.get("action"):
            case "enable":
                count = self._simulator.enable_many(category, enabled=True)
            case "disable":
                count = self._simulator.enable_many(category, enabled=False)
            case "reset":
                count = self._simulator.reset_many(category)
            case _:
                raise InputError("Unknown action")
        self._store.schedule()
        return web.json_response({"changed": count})

    async def _entry(self, request: web.Request) -> web.Response:
        return web.json_response(self._details(self._find(request)))

    async def _change_entry(self, request: web.Request) -> web.Response:
        entry = self._find(request)
        self._simulator.update_entry(entry, await _body(request))
        self._store.schedule()
        return web.json_response(self._details(entry))

    async def _send_entry(self, request: web.Request) -> web.Response:
        entry = self._find(request)
        body = await _body(request) if request.can_read_body else {}
        destination = _integer(body, "destination", 0, BROADCAST, BROADCAST)
        count = self._simulator.send_once(entry, destination)
        return web.json_response({"messages": count})

    def _find(self, request: web.Request) -> Entry:
        entry = self._simulator.catalog.get(request.match_info["key"])
        if entry is None:
            raise web.HTTPNotFound(text="Unknown PGN")
        return entry

    def _summary(self, entry: Entry) -> dict[str, Any]:
        definition = entry.definition
        senders = self._simulator.devices.senders_of(entry)
        return {
            "key": definition.key,
            "pgn": definition.pgn,
            "id": definition.id,
            "name": definition.description,
            "category": entry.category.value,
            "packet": definition.packet_type.value,
            "complete": definition.complete,
            "periodic": entry.periodic,
            "enabled": entry.enabled,
            "interval_ms": entry.interval_ms,
            "documented_interval": entry.documented_interval,
            "mode": entry.mode.value,
            "overrides": entry.overrides,
            "error": entry.error,
            "device": ", ".join(device.model for device in senders),
        }

    def _details(self, entry: Entry) -> dict[str, Any]:
        definition = entry.definition
        groups = self._simulator.builder.values(entry)
        values = next((values[0] for _, values in groups if values), None)
        rows = describe(self._database, definition, values) if values else []
        for row in rows:
            row.update(self._field_details(definition, row["path"]))
        senders = self._simulator.devices.senders_of(entry)
        return {
            **self._summary(entry),
            "explanation": definition.explanation,
            "priority": definition.priority,
            "messages": sum(len(devices) * len(values) for devices, values in groups),
            "source": ", ".join(str(device.address) for device in senders),
            "fields": rows,
        }

    def _field_details(self, definition: PgnDef, path: str) -> dict[str, Any]:
        name = path.rsplit(".", 1)[-1]
        item = next(field for field in definition.fields if field.id == name)
        return {
            "type": item.type,
            "fixed": item.match is not None,
            "minimum": item.minimum,
            "maximum": item.maximum,
            "options": self._options(item),
        }

    def _options(self, item: FieldDef) -> list[dict[str, Any]] | None:
        if item.type != "LOOKUP":
            return None
        table: Mapping[int, str] = self._database.lookups.get(item.lookup or "", {})
        if not table or len(table) > _MAX_OPTIONS:
            return None
        return [{"value": value, "name": name} for value, name in table.items()]

    # -- Controls ---------------------------------------------------------

    async def _change_controls(self, request: web.Request) -> web.Response:
        changes = await _body(request)
        self._simulator.control(changes)
        if changes.get("sending") or changes.get("receiving"):
            self._watchdog.tripped = False
        self._store.schedule()
        return web.json_response(self._simulator.controls())

    async def _change_polar(self, request: web.Request) -> web.Response:
        self._simulator.set_polar(_polar(await _body(request)))
        self._store.schedule()
        return web.json_response({})

    async def _remove_polar(self, _request: web.Request) -> web.Response:
        self._simulator.set_polar(None)
        self._store.schedule()
        return web.json_response({})

    # -- The boat and the map ---------------------------------------------

    async def _boat(self, _request: web.Request) -> web.Response:
        simulator = self._simulator
        lookups = self._database.lookups
        return web.json_response(
            {
                "boat": simulator.boat.data,
                "changed": simulator.boat is not simulator.example_boat,
                "instruments": [
                    *simulator.example_boat.data["instruments"],
                    *generic_instruments(simulator.catalog),
                ],
                "manufacturers": list(lookups["MANUFACTURER_CODE"].items()),
                "device_classes": list(lookups["DEVICE_CLASS"].items()),
            }
        )

    async def _change_boat(self, request: web.Request) -> web.Response:
        self._simulator.set_boat(await _body(request))
        self._store.schedule()
        return web.json_response(self._simulator.boat.data)

    async def _restore_boat(self, _request: web.Request) -> web.Response:
        self._simulator.set_boat(None)
        self._store.schedule()
        return web.json_response(self._simulator.boat.data)

    async def _download_boat(self, _request: web.Request) -> web.Response:
        return _file(self._simulator.boat.data, "nmea2000-boat.json")

    async def _yacht(self, _request: web.Request) -> web.Response:
        """Return the yacht, what can be changed, and how it should sail."""
        world = self._simulator.world
        return web.json_response(
            {
                "yacht": world.yacht.data,
                "changed": world.yacht.data != Yacht().data,
                "borrowed_shape": world.yacht.has_borrowed_shape,
                "limits": limits(),
                "polar": polar_table(world),
                "upwind": upwind(world),
            }
        )

    async def _change_yacht(self, request: web.Request) -> web.Response:
        body = await _body(request)
        world = self._simulator.world
        # Without this key, the polar diagram stays; null removes it.
        polar = world.polar
        if "polar" in body:
            content = body.pop("polar")
            polar = None if content is None else _polar(content)
        yacht = Yacht(body)
        self._simulator.set_yacht(yacht)
        self._simulator.set_polar(polar)
        self._store.schedule()
        return web.json_response(yacht.data)

    async def _restore_yacht(self, _request: web.Request) -> web.Response:
        """Return to the default yacht with perfect sensors, and keep the polar."""
        self._simulator.set_yacht(Yacht())
        self._store.schedule()
        return web.json_response(self._simulator.world.yacht.data)

    async def _download_yacht(self, _request: web.Request) -> web.Response:
        world = self._simulator.world
        polar = world.polar
        content = None if polar is None else {"name": polar.name, "text": polar.text}
        return _file({**world.yacht.data, "polar": content}, "nmea2000-yacht.json")

    async def _ships(self, _request: web.Request) -> web.Response:
        """Return the nearest vessels."""
        world = self._simulator.world
        ships = heapq.nsmallest(
            _MAX_SHIPS,
            world.ships,
            key=lambda ship: distance(
                world.latitude, world.longitude, ship.latitude, ship.longitude
            ),
        )
        return web.json_response(
            [
                {
                    "mmsi": ship.mmsi,
                    "name": ship.name,
                    "latitude": ship.latitude,
                    "longitude": ship.longitude,
                    "course": None
                    if ship.course is None
                    else math.degrees(ship.course),
                    "speed": None if ship.speed is None else ship.speed / KNOT,
                }
                for ship in ships
            ]
        )

    async def _tile(self, request: web.Request) -> web.Response:
        """Return a piece of the map."""
        info = request.match_info
        place = info["layer"], int(info["z"]), int(info["x"]), int(info["y"])
        if not self._online.tiles.exists(*place):
            raise web.HTTPNotFound(text="Unknown tile")
        if not self._simulator.world.sea_map:
            raise web.HTTPServiceUnavailable(text="The sea chart is switched off")
        try:
            data = await self._online.tiles.get(*place)
        except TileError as err:
            raise web.HTTPServiceUnavailable(text=str(err)) from err
        return web.Response(
            body=data or _EMPTY_TILE,
            content_type="image/png" if data else "image/svg+xml",
            headers={"Cache-Control": f"private, max-age={KEEP_SECONDS}"},
        )

    async def _change_server(self, request: web.Request) -> web.Response:
        number = request.match_info["number"]
        if number not in {str(server.number) for server in self._gateway.servers}:
            raise web.HTTPNotFound(text="Unknown server")
        await self._gateway.change_server(int(number), await _body(request))
        return self._gateway_changed()

    async def _change_udp(self, request: web.Request) -> web.Response:
        await self._gateway.change_udp(await _body(request))
        return self._gateway_changed()

    async def _reset_gateway(self, _request: web.Request) -> web.Response:
        await self._gateway.reset()
        return self._gateway_changed()

    def _gateway_changed(self) -> web.Response:
        self._store.schedule()
        return web.json_response(self._gateway.summary())

    async def _send_raw(self, request: web.Request) -> web.Response:
        """Send a message of which the user supplies the bytes."""
        body = await _body(request)
        try:
            data = bytes.fromhex(str(body.get("data", "")))
        except ValueError as err:
            raise InputError("data must be hexadecimal") from err
        pgn = _integer(body, "pgn", 1, 0x3FFFF, None)
        packet_type = self._database.packet_type(pgn)
        limit = FRAME_SIZE if packet_type is PacketType.SINGLE else FAST_PACKET_MAX
        if not 0 < len(data) <= limit:
            raise InputError(f"PGN {pgn} needs 1 to {limit} bytes")
        self._simulator.send(
            Message(
                pgn,
                _integer(body, "source", 0, 253, 46),
                data,
                _integer(body, "destination", 0, BROADCAST, BROADCAST),
                _integer(body, "priority", 0, 7, 6),
            )
        )
        return web.json_response({"messages": 1})

    # -- Traffic ----------------------------------------------------------

    async def _streams(self, _request: web.Request) -> web.Response:
        return web.json_response(self._with_source(self._monitor.streams()))

    async def _clear_streams(self, _request: web.Request) -> web.Response:
        self._monitor.clear()
        return web.json_response({})

    async def _stream(self, request: web.Request) -> web.Response:
        number = request.match_info["id"]
        stream = self._monitor.stream(int(number)) if number.isdecimal() else None
        if stream is None:
            raise web.HTTPNotFound(text="Unknown stream")
        return web.json_response(stream)

    async def _history(self, request: web.Request) -> web.Response:
        after = request.query.get("after", "0")
        if not after.isdecimal():
            raise InputError("after must be a number")
        return web.json_response(self._with_source(self._monitor.history(int(after))))

    def _with_source(self, messages: list[dict[str, Any]]) -> list[dict[str, Any]]:
        """Add which instrument sent each message, and whether it holds live data."""
        known: dict[tuple[str, int], dict[str, Any]] = {}
        for message in messages:
            if not message["received"]:
                key = message["definition"], message["source"]
                if key not in known:
                    known[key] = self._simulator.sources.message(*key)
                message.update(known[key])
        return messages

    # -- Debug log --------------------------------------------------------

    async def _change_debug(self, request: web.Request) -> web.Response:
        enabled = (await _body(request)).get("enabled")
        if not isinstance(enabled, bool):
            raise InputError("enabled must be true or false")
        self._debug.switch(enabled=enabled)
        self._store.schedule()
        return web.json_response(self._debug.summary())

    async def _download_log(self, _request: web.Request) -> web.Response:
        """Return the debug log as a file, with the settings at the top."""
        status = self.status()
        # The names of computers at home do not belong in a file to share.
        targets = status["gateway"]["udp"]["targets"]
        status["gateway"]["udp"]["targets"] = len(targets)
        header = "\n".join(
            [
                f"NMEA 2000 Simulator {__version__}, canboat {self._database.version}",
                f"Python {platform.python_version()} on {platform.machine()}",
                f"Status: {json.dumps(status)}",
                f"Changed PGNs: {json.dumps(self._simulator.export_state()['entries'])}",
            ]
        )
        # Thousands of lines: the bus must not wait for them.
        text = await asyncio.to_thread(render, header, self._debug.lines())
        name = f"n2ksim-debug-{datetime.now():%Y%m%d-%H%M%S}.txt"
        return web.Response(
            text=text,
            headers={"Content-Disposition": f'attachment; filename="{name}"'},
        )


@web.middleware
async def _errors(request: web.Request, handler: Handler) -> web.StreamResponse:
    """Turn invalid input into a readable answer."""
    if request.method != "GET":
        _LOGGER.debug("%s %s", request.method, request.path)
    try:
        return await handler(request)
    except web.HTTPException as err:
        if err.status < 400:
            raise
        _LOGGER.debug("Refused with %d: %s", err.status, err.text)
        return web.json_response({"error": err.text}, status=err.status)
    except ValueError as err:
        _LOGGER.debug("Refused: %s", err)
        return web.json_response({"error": str(err)}, status=400)


def _polar(content: Any) -> Polar:
    if not isinstance(content, dict):
        raise InputError("polar must be an object")
    name, text = content.get("name"), content.get("text")
    if not isinstance(name, str) or not isinstance(text, str):
        raise InputError("name and text must be texts")
    return Polar(name, text)


def _file(data: dict[str, Any], name: str) -> web.Response:
    """Return data as a file which is easy to read and to change."""
    return web.json_response(
        data,
        dumps=lambda content: json.dumps(content, indent=2, ensure_ascii=False) + "\n",
        headers={"Content-Disposition": f'attachment; filename="{name}"'},
    )


async def _body(request: web.Request) -> dict[str, Any]:
    try:
        body = await request.json()
    except RecursionError as err:
        raise InputError("The JSON has too many levels") from err
    if not isinstance(body, dict):
        raise InputError("Send a JSON object")
    shown = {key: value for key, value in body.items() if key not in _PRIVATE}
    _LOGGER.debug("Changes: %s", shown)
    return body


def _integer(
    body: Mapping[str, Any], name: str, low: int, high: int, default: int | None
) -> int:
    value = body.get(name, default)
    if isinstance(value, bool) or not isinstance(value, int):
        raise InputError(f"{name} must be a whole number")
    if not low <= value <= high:
        raise InputError(f"{name} must be between {low} and {high}")
    return value
