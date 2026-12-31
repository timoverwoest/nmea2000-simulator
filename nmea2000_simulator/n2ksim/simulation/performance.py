"""How the yacht should sail, for the diagrams of the page."""

from __future__ import annotations

from functools import lru_cache
import math
from typing import Any

from .polar import Polar, targets
from .world import KNOT, World, promised_speed

# Without a polar diagram, the page shows these winds and angles.
_WINDS = (6, 8, 10, 12, 14, 16, 20, 25)
_ANGLES = (0, *range(30, 181, 10))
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
        "targets": [_targets(polar, hull_speed, wind) for wind in winds],
    }


def upwind(world: World) -> list[dict[str, float]]:
    """Return the heel and the leeway on the best angle to windward, in degrees."""
    design = world.yacht.design
    result = []
    for wind in _UPWIND_WINDS:
        best = _targets(world.polar, design.hull_speed, wind)["up"]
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


# The search takes long enough to delay the bus; an error of a sensor changes nothing.
@lru_cache(maxsize=128)
def _targets(
    polar: Polar | None, hull_speed: float, wind: float
) -> dict[str, dict[str, float]]:
    return targets(lambda angle: _speed(polar, hull_speed, wind, angle))


def _speed(polar: Polar | None, hull_speed: float, wind: float, angle: float) -> float:
    return promised_speed(polar, hull_speed, wind * KNOT, math.radians(angle)) / KNOT
