"""What the sensors for sailing measure, including the errors which the user chose.

The boat always sails in the real wind; only what its sensors tell changes. The errors
follow from how a sensor moves and where it is, and not from the formulas of a server
which corrects them. Otherwise a mistake in such a formula would never show.
"""

from __future__ import annotations

import math
from typing import TYPE_CHECKING

if TYPE_CHECKING:
    from .world import World

_FULL_CIRCLE = 2 * math.pi
_REFERENCE_HEIGHT = 10
# From this heel on, the difference between the tacks counts completely.
_ON_ITS_SIDE = math.radians(5)


def wind(world: World) -> tuple[float, float]:
    """Return the speed and the angle of the apparent wind, as the mast top feels it."""
    errors = world.yacht.errors
    speed, angle = world.apparent_wind
    height = world.yacht.design.sensor_height
    ahead, aside = speed * math.cos(angle), speed * math.sin(angle)
    # From the air to the instrument: in the reverse order a server can correct it.
    if errors.wind_gradient.enabled:
        # A mast which heels is less high.
        real_height = height * math.cos(world.roll) * math.cos(world.pitch)
        more = (real_height / _REFERENCE_HEIGHT) ** errors.wind_gradient.exponent - 1
        ahead += more * world.water_wind[0] * math.cos(world.true_wind_angle)
        aside += more * world.water_wind[0] * math.sin(world.true_wind_angle)
    if errors.upwash.enabled:
        turn = _upwash(
            math.atan2(aside, ahead), errors.upwash.slope, errors.upwash.offset
        )
        ahead, aside = _rotate(ahead, aside, turn)
    if errors.mast_movement.enabled:
        # The mast top goes aft when the bow comes up, and to the side which goes down.
        ahead -= world.pitch_rate * height
        aside += world.roll_rate * height
    if errors.mast_heel.enabled:
        # The cups only feel the wind in their own plane.
        ahead *= math.cos(world.pitch)
        aside *= math.cos(world.roll)
    speed, angle = math.hypot(ahead, aside), math.atan2(aside, ahead)
    if errors.wind_angle.enabled:
        angle += math.radians(errors.wind_angle.offset)
    if errors.wind_speed.enabled:
        speed *= 1 + errors.wind_speed.percent / 100
    if errors.wind_noise.enabled:
        speed *= 1 + world.chance(errors.wind_noise.percent / 100)
        angle += world.chance(math.radians(errors.wind_noise.angle))
    return max(0.0, speed), angle % _FULL_CIRCLE


def _upwash(angle: float, slope: float, offset: float) -> float:
    """Return how far the sails turn the wind, away from the bow on both tacks.

    The rule uses the angle which the sensor finds, so that angle is searched here.
    """
    size = found = abs(angle)
    for _ in range(12):
        bend = slope * found + math.radians(offset)
        found = size + bend * max(0.0, math.cos(found))
    return math.copysign(found - size, angle)


def _rotate(ahead: float, aside: float, angle: float) -> tuple[float, float]:
    cos, sin = math.cos(angle), math.sin(angle)
    return ahead * cos - aside * sin, ahead * sin + aside * cos


def log_speed(world: World) -> float:
    """Return the speed through the water, as the paddle wheel counts it."""
    errors = world.yacht.errors
    if errors.log_stuck.enabled:
        return 0.0
    if not errors.log.enabled:
        return world.speed_water
    percent = (
        errors.log.percent
        + errors.log.heel * abs(math.degrees(world.roll)) / 10
        + errors.log.side * max(-1.0, min(1.0, world.roll / _ON_ITS_SIDE))
    )
    return max(0.0, world.speed_water * (1 + percent / 100))


def compass(world: World) -> float:
    """Return the magnetic heading, as the compass shows it."""
    error = world.yacht.errors.compass
    heading = world.magnetic_heading
    if not error.enabled:
        return heading
    wrong = error.offset + error.deviation * math.sin(heading)
    return (heading + math.radians(wrong)) % _FULL_CIRCLE


def attitude(world: World) -> tuple[float, float]:
    """Return the heel and the trim, as the sensor measures them."""
    error = world.yacht.errors.attitude
    if not error.enabled:
        return world.roll, world.pitch
    return (
        world.roll + math.radians(error.roll),
        world.pitch + math.radians(error.pitch),
    )


def readings(world: World) -> dict[str, dict[str, float]]:
    """Return per tile of the page what a sensor with an error tells."""
    errors = world.yacht.errors
    result = {}
    if any(
        error.enabled
        for error in (
            errors.wind_angle,
            errors.wind_speed,
            errors.wind_noise,
            errors.mast_heel,
            errors.mast_movement,
            errors.upwash,
            errors.wind_gradient,
        )
    ):
        speed, angle = wind(world)
        result["wind_apparent"] = {
            "wind_speed_apparent": speed * 3600 / 1852,
            "wind_angle_apparent": math.degrees(angle),
        }
    if errors.log.enabled or errors.log_stuck.enabled:
        result["speed_water"] = {"speed_water": log_speed(world) * 3600 / 1852}
    if errors.compass.enabled:
        heading = compass(world) + world.variation + world.deviation
        result["heading"] = {"heading": math.degrees(heading) % 360}
    if errors.attitude.enabled:
        result["roll"] = {"roll": math.degrees(attitude(world)[0])}
    return result
