"""The depths of an area, from the grid of EMODnet Bathymetry.

The answer is a TIFF image with a height for every cell. The app reads only the plain
form in which the service sends it, so that it needs no library for images.
"""

from __future__ import annotations

from array import array
import asyncio
from dataclasses import replace
import math
import struct
import sys

import aiohttp

from ..simulation.chart import Area, Place
from ..simulation.geometry import METERS_PER_DEGREE

# The cells of the source, and the area it knows.
CELLS_PER_DEGREE = 960
_LIMITS = (11.0, -70.5, 90.0, 43.0)
# A larger area comes with larger cells.
MAX_CELLS = 150_000
# The service reads at most 25.6 million cells of the source for one answer (measured).
MAX_SOURCE_CELLS = 20_000_000
# The service fills an image up to whole tiles.
_MAX_BYTES = 4_000_000
_TIMEOUT = aiohttp.ClientTimeout(total=30)
# For all parts of an area together.
_TOTAL_SECONDS = 60
_TYPES = {1: "B", 3: "H", 4: "I"}
_FLOAT = 3


def area_around(south: float, west: float, north: float, east: float) -> Area | None:
    """Return the area with whole cells, or None when the source does not know it."""
    low = [math.floor(value * CELLS_PER_DEGREE) for value in (south, west)]
    high = [math.ceil(value * CELLS_PER_DEGREE) for value in (north, east)]
    edges = [value / CELLS_PER_DEGREE for value in (*low, *high)]
    if (
        edges[0] < _LIMITS[0]
        or edges[1] < _LIMITS[1]
        or edges[2] > _LIMITS[2]
        or edges[3] > _LIMITS[3]
    ):
        return None
    rows, columns = high[0] - low[0], high[1] - low[1]
    scale = min(1.0, math.sqrt(MAX_CELLS / (rows * columns)))
    return Area(*edges, max(1, int(rows * scale)), max(1, int(columns * scale)))


def area_near(place: Place, meters: float) -> Area | None:
    """Return the area up to a distance around a place."""
    height = meters / METERS_PER_DEGREE
    width = height / math.cos(math.radians(place[0]))
    return area_around(
        place[0] - height, place[1] - width, place[0] + height, place[1] + width
    )


async def fetch(
    session: aiohttp.ClientSession, address: str, area: Area
) -> array[float]:
    """Return the height of the bottom in every cell, in meters."""
    heights = array("f")
    async with asyncio.timeout(_TOTAL_SECONDS):
        for part in parts(area):
            heights.extend(await _fetch_part(session, address, part))
    return heights


def parts(area: Area) -> list[Area]:
    """Divide an area from north to south into parts which the service accepts."""
    height, width = area.north - area.south, area.east - area.west
    source = height * width * CELLS_PER_DEGREE**2
    # The rows which fit in one part.
    most = max(1, int(MAX_SOURCE_CELLS * area.rows / source))
    count = math.ceil(area.rows / most)
    rows = [area.rows * index // count for index in range(count + 1)]
    edges = [area.north - height * row / area.rows for row in rows]
    return [
        replace(
            area,
            north=edges[index],
            south=edges[index + 1],
            rows=rows[index + 1] - rows[index],
        )
        for index in range(count)
    ]


async def _fetch_part(
    session: aiohttp.ClientSession, address: str, area: Area
) -> array[float]:
    # A bit inside the edges: a rounding error must not add a row.
    inside = 0.25 / CELLS_PER_DEGREE
    query = [
        ("service", "WCS"),
        ("version", "2.0.1"),
        ("request", "GetCoverage"),
        ("coverageId", "emodnet__mean"),
        ("format", "image/tiff"),
        ("subset", f"Lat({area.south + inside:.6f},{area.north - inside:.6f})"),
        ("subset", f"Long({area.west + inside:.6f},{area.east - inside:.6f})"),
        ("scaleSize", f"i({area.columns}),j({area.rows})"),
    ]
    async with session.get(
        address, params=query, timeout=_TIMEOUT, allow_redirects=False
    ) as answer:
        answer.raise_for_status()
        data = bytearray()
        async for part in answer.content.iter_any():
            data += part
            if len(data) > _MAX_BYTES:
                raise ValueError("the chart is too large")
    return read_tiff(bytes(data), area.rows, area.columns)


def read_tiff(data: bytes, rows: int, columns: int) -> array[float]:
    """Return the numbers of an image with one 32-bit number per cell."""
    order = {b"II": "<", b"MM": ">"}.get(data[:2])
    if order is None:
        raise ValueError("this is not a chart")
    try:
        tags = _tags(data, order)
        if (tags[256][0], tags[257][0]) != (columns, rows):
            raise ValueError("the chart has another size")
        kind = [tags.get(tag, (1,))[0] for tag in (258, 259, 277, 339)]
        if kind != [32, 1, 1, _FLOAT]:
            raise ValueError("the chart has another form")
        # An image consists of tiles, or of strips, which are as wide as the image.
        tiled = 324 in tags
        offsets = tags[324 if tiled else 273]
        width = tags[322][0] if tiled else columns
        height = tags[323][0] if tiled else tags.get(278, (rows,))[0]
        across = math.ceil(columns / width)
        if len(offsets) != across * math.ceil(rows / height):
            raise ValueError("the chart is not complete")
        result = array("f", bytes(4 * rows * columns))
        for index, offset in enumerate(offsets):
            top, left = index // across * height, index % across * width
            for row in range(top, min(top + height, rows)):
                start = offset + (row - top) * width * 4
                count = min(width, columns - left)
                part = data[start : start + 4 * count]
                if len(part) != 4 * count:
                    raise ValueError("the chart is not complete")
                first = row * columns + left
                result[first : first + count] = array("f", part)
    except (KeyError, IndexError, struct.error, ZeroDivisionError) as err:
        raise ValueError("the chart can not be read") from err
    if (order == ">") is (sys.byteorder == "little"):
        result.byteswap()
    return result


def _tags(data: bytes, order: str) -> dict[int, tuple[int, ...]]:
    (start,) = struct.unpack_from(f"{order}I", data, 4)
    (count,) = struct.unpack_from(f"{order}H", data, start)
    tags = {}
    for index in range(count):
        at = start + 2 + 12 * index
        tag, kind, size = struct.unpack_from(f"{order}HHI", data, at)
        if kind not in _TYPES or size > MAX_CELLS:
            continue
        form = f"{order}{size}{_TYPES[kind]}"
        if struct.calcsize(form) > 4:
            (at,) = struct.unpack_from(f"{order}I", data, at + 8)
        else:
            at += 8
        tags[tag] = struct.unpack_from(form, data, at)
    return tags
