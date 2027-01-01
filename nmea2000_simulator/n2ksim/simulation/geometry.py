"""Directions, places and speeds. Angles are in radians, positions in degrees."""

from __future__ import annotations

import math

NAUTICAL_MILE = 1852
KNOT = NAUTICAL_MILE / 3600
METERS_PER_DEGREE = 60 * NAUTICAL_MILE
FULL_CIRCLE = 2 * math.pi


def clamp(value: float, low: float, high: float) -> float:
    """Limit a value to a range."""
    return max(low, min(high, value))


def wrap(angle: float) -> float:
    """Return an angle between zero and a full circle."""
    return angle % FULL_CIRCLE


def angle_between(start: float, end: float) -> float:
    """Return the shortest turn from one direction to another."""
    return (end - start + math.pi) % FULL_CIRCLE - math.pi


def move(
    latitude: float, longitude: float, north: float, east: float
) -> tuple[float, float]:
    """Return the position after a displacement in meters."""
    new_latitude = clamp(latitude + north / METERS_PER_DEGREE, -85, 85)
    scale = METERS_PER_DEGREE * math.cos(math.radians(new_latitude))
    return new_latitude, (longitude + east / scale + 180) % 360 - 180


def bearing(lat1: float, lon1: float, lat2: float, lon2: float) -> float:
    """Return the direction from one position to another nearby position."""
    east = _eastward(lon1, lon2) * math.cos(math.radians((lat1 + lat2) / 2))
    return wrap(math.atan2(east, lat2 - lat1))


def distance(lat1: float, lon1: float, lat2: float, lon2: float) -> float:
    """Return the distance in meters between two nearby positions."""
    east = _eastward(lon1, lon2) * math.cos(math.radians((lat1 + lat2) / 2))
    return math.hypot(lat2 - lat1, east) * METERS_PER_DEGREE


def _eastward(start: float, end: float) -> float:
    """Return the degrees to the east, the short way around the world."""
    return (end - start + 180) % 360 - 180
