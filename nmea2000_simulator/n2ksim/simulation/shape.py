"""The shape of the yacht, which only the 3D view uses.

Everything can be measured in a side view and a plan. Places are in percents of the length
of the hull from the bow, and heights in the same percents above the waterline. So the
shape fits a yacht of any size. The default is a Beneteau First 36.7.
"""

from __future__ import annotations

from dataclasses import asdict, dataclass
import json
from pathlib import Path
from typing import Any

from .description import YachtError, choice, number, table

_USUAL: dict[str, Any] = json.loads(
    (Path(__file__).parent.parent / "data" / "example_shape.json").read_text("utf-8")
)
_ALONG = (0, 100)
# The depth in percents of the draft, the front, the back, and the thickness in percents
# of the distance between those two.
_FOIL = [_ALONG, _ALONG, _ALONG, (1, 60)]


@dataclass(frozen=True, slots=True)
class Shape:
    """The lines of the hull, what is below it, the deck, and the rig."""

    # Place and height of the edge of the deck.
    sheer: tuple[tuple[float, ...], ...] = table(_USUAL["sheer"], [_ALONG, (2, 40)])
    # Place, and the width of the deck in percents of the beam.
    deck: tuple[tuple[float, ...], ...] = table(_USUAL["deck"], [_ALONG, (0, 100)])
    # Place and height of the lowest line of the hull, without the keel.
    bottom: tuple[tuple[float, ...], ...] = table(_USUAL["bottom"], [_ALONG, (-30, 30)])
    # Height, and how far the bow is from its foremost point there.
    stem: tuple[tuple[float, ...], ...] = table(_USUAL["stem"], [(0, 40), (0, 40)])
    # How far the top of the transom is ahead of its lower edge.
    transom: float = number(_USUAL["transom"], -20, 20, "%")
    keel: tuple[tuple[float, ...], ...] = table(_USUAL["keel"], _FOIL, span=1)
    rudder: tuple[tuple[float, ...], ...] = table(_USUAL["rudder"], _FOIL, span=1)
    rudder_stock: float = number(_USUAL["rudder_stock"], 50, 100, "%")
    drive: str = choice(_USUAL["drive"], "shaft", "none")
    propeller: float = number(_USUAL["propeller"], 40, 100, "%")
    # Place, and the height above the deck.
    cabin: tuple[tuple[float, ...], ...] = table(_USUAL["cabin"], [_ALONG, (0, 20)], 0)
    # Where a window begins and ends.
    windows: tuple[tuple[float, ...], ...] = table(
        _USUAL["windows"], [_ALONG, _ALONG], 0, 0
    )
    hull_windows: tuple[tuple[float, ...], ...] = table(
        _USUAL["hull_windows"], [_ALONG, _ALONG], 0, 0
    )
    cockpit_start: float = number(_USUAL["cockpit_start"], 20, 97, "%")
    cockpit_end: float = number(_USUAL["cockpit_end"], 25, 99, "%")
    mast: float = number(_USUAL["mast"], 10, 70, "%")
    mast_rake: float = number(_USUAL["mast_rake"], -5, 10, "°")
    boom_height: float = number(_USUAL["boom_height"], 5, 60, "%")
    boom_length: float = number(_USUAL["boom_length"], 10, 70, "%")
    # As a percentage of the mast, from the deck.
    forestay: float = number(_USUAL["forestay"], 50, 100, "%")
    # Height on the mast, in the same way, and the length as a percentage of the beam.
    spreaders: tuple[tuple[float, ...], ...] = table(
        _USUAL["spreaders"], [(5, 95), (1, 60)], 0
    )

    @property
    def data(self) -> dict[str, Any]:
        """Return the shape as in a file, with lists."""
        return {
            name: list(map(list, value)) if isinstance(value, tuple) else value
            for name, value in asdict(self).items()
        }

    def check(self) -> None:
        """Check what depends on more than one number."""
        if self.cockpit_end - self.cockpit_start < 2:
            raise YachtError("shape: the cockpit ends before it begins")
