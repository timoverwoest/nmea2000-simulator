"""Where the helmsman points the boat: along the wind, or to a waypoint.

A sailing boat can not sail straight into the wind, and is slow straight before it. So
the way to a waypoint there goes along the best angles of the polar diagram.
"""

from __future__ import annotations

from dataclasses import dataclass
import math

from .geometry import KNOT, angle_between, clamp, wrap

# This close to the waypoint, the boat has arrived.
ARRIVAL = 100
# Like an autopilot, the helmsman follows the average wind and not every gust.
_WIND_SECONDS = 15
# The boat slows down in every turn; the way to steer must not depend on that.
_MIN_SPEED = 3 * KNOT
_MAX_PUSH = 0.7
_MAX_LEEWAY = math.radians(10)


@dataclass(slots=True)
class Pilot:
    """What the helmsman remembers."""

    # The tack on the way to a waypoint: 1 with the wind from starboard, -1 from port,
    # and 0 when the boat can sail straight to it.
    side: int = 0
    _wind: tuple[float, float] | None = None

    @property
    def wind_speed(self) -> float:
        """Return the average speed of the true wind."""
        return math.hypot(*(self._wind or (0, 0)))

    @property
    def wind_direction(self) -> float:
        """Return where the true wind comes from on average."""
        north, east = self._wind or (0, 0)
        return wrap(math.atan2(east, north))

    def feel(self, wind: tuple[float, float], seconds: float) -> None:
        """Take in the speed and the direction of the true wind."""
        speed, direction = wind
        now = speed * math.cos(direction), speed * math.sin(direction)
        if self._wind is None:
            self._wind = now
        part = 1 - math.exp(-seconds / _WIND_SECONDS)
        north, east = self._wind
        self._wind = north + (now[0] - north) * part, east + (now[1] - east) * part

    def direct(
        self, track: float, speed: float, current: tuple[float, float], leeway: float
    ) -> float:
        """Return the heading which makes the boat follow a track over the ground.

        This is the current triangle of a navigator. It does not use the present course:
        without speed that is the direction of the current, and the boat would turn
        after it.
        """
        north, east = current
        across = east * math.cos(track) - north * math.sin(track)
        push = clamp(across / max(speed, _MIN_SPEED), -_MAX_PUSH, _MAX_PUSH)
        return wrap(track - math.asin(push) - clamp(leeway, -_MAX_LEEWAY, _MAX_LEEWAY))

    def sailing(self, direct: float, up: float, down: float, leeway: float) -> float:
        """Return the heading under sail, when this one leads to the waypoint.

        The angles are the best ones to windward and to leeward. The boat changes tack
        as soon as the other one leads to the waypoint.
        """
        off = angle_between(direct, self.wind_direction)
        side = 1 if off > 0 else -1
        # On the other tack, the boat slips to the other side.
        margin = 2 * abs(leeway) if side == -self.side else 0
        if up + margin <= abs(off) <= down:
            self.side = 0
            return direct
        self.side = self.side or side
        angle = up if abs(off) < math.pi / 2 else down
        return wrap(self.wind_direction - self.side * angle)
