"""How the yacht should sail, for the diagrams of the page."""

from __future__ import annotations

import math
from typing import Any

from .geometry import KNOT
from .polar import Polar
from .world import Scenario, World, best_angles, promised_speed

# Without a polar diagram, the page shows these winds and angles.
_WINDS = (6, 8, 10, 12, 14, 16, 20, 25)
_ANGLES = (0, *range(30, 181, 10))
# For the router: a velocity for every five degrees.
_STEP = 5
_MIN_SPEED = 0.2 * KNOT
_MAX_CURRENT = 0.8
_UPWIND_WINDS = range(4, 31, 2)


def polar_table(world: World) -> dict[str, Any]:
    """Return the speeds in knots, a row per angle, and the best angles per wind."""
    polar, hull_speed = world.polar, world.yacht.design.hull_speed
    winds = list(_WINDS) if polar is None else polar.winds
    if polar is None:
        speeds = [
            [_speed(None, hull_speed, wind, angle) for wind in winds]
            for angle in _ANGLES
        ]
    else:
        speeds = polar.speeds
    return {
        "name": None if polar is None else polar.name,
        "winds": winds,
        "angles": list(_ANGLES) if polar is None else polar.angles,
        "speeds": speeds,
        "targets": [best_angles(polar, hull_speed, wind) for wind in winds],
    }


def velocities(world: World) -> tuple[list[tuple[float, float]], tuple[float, float]]:
    """Return how the yacht can move through the water, and the current.

    All are in meters per second to the north and to the east.
    """
    hull_speed = world.yacht.design.hull_speed
    wind, direction = world.pilot.wind_speed, world.pilot.wind_direction
    result = []
    for degrees in range(0, 360, _STEP):
        angle = math.radians(degrees)
        speed = world.cruising_speed
        if world.scenario is Scenario.SAILING:
            speed = world.performance * promised_speed(
                world.polar, hull_speed, wind, angle - direction
            )
        speed = max(speed, _MIN_SPEED)
        result.append((speed * math.cos(angle), speed * math.sin(angle)))
    fastest = max(math.hypot(*item) for item in result)
    north, east = world.current
    # A stronger current turns sooner or later; the boat must not give up.
    part = min(1.0, _MAX_CURRENT * fastest / max(world.current_drift, 1e-6))
    return result, (north * part, east * part)


def upwind(world: World) -> list[dict[str, float]]:
    """Return the heel and the leeway on the best angle to windward, in degrees."""
    design = world.yacht.design
    result = []
    for wind in _UPWIND_WINDS:
        best = best_angles(world.polar, design.hull_speed, wind)["up"]
        speed, angle = best["speed"], math.radians(best["angle"])
        ahead = wind * math.cos(angle) + speed
        aside = wind * math.sin(angle)
        heel = design.heel(math.hypot(ahead, aside) * KNOT, math.atan2(aside, ahead))
        leeway = design.leeway(heel, speed * KNOT)
        result.append(
            {
                "wind": wind,
                "heel": abs(math.degrees(heel)),
                "leeway": abs(math.degrees(leeway)),
            }
        )
    return result


def _speed(polar: Polar | None, hull_speed: float, wind: float, angle: float) -> float:
    return promised_speed(polar, hull_speed, wind * KNOT, math.radians(angle)) / KNOT
