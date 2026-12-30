"""Which devices are on the simulated network, and which PGNs they send."""

from __future__ import annotations

from collections.abc import Mapping
from dataclasses import dataclass, field
from typing import Any

from ..protocol.codec import Values
from .catalog import Category, Entry

# 999 is the code of the open source project Signal K; the simulator has no
# code of its own, because NMEA hands those out to certified manufacturers.
SIGNAL_K = 999

COMPLETE_KEY = "complete"
# The boat which the user can change; see boat.py.
EXAMPLE_BOAT_KEY = "example_boat"
PROFILE_KEYS = (COMPLETE_KEY, EXAMPLE_BOAT_KEY)


@dataclass(frozen=True, slots=True)
class DeviceSpec:
    """The identity of a virtual device."""

    key: str
    model: str
    address: int
    device_class: int
    device_function: int
    manufacturer: int = SIGNAL_K
    heartbeat: bool = True


@dataclass(frozen=True, slots=True)
class Measurement:
    """What a device sends of a PGN, when that is not everything."""

    # Some PGNs carry several measurements; a real sensor often sends only one.
    only: tuple[str, frozenset[int]] | None = None
    # Fields which the real sensor fills differently; None means not available.
    fixed: Mapping[str, Any] = field(default_factory=dict)

    def select(self, partials: list[Values]) -> list[Values]:
        """Return the measurements which the device sends."""
        if self.only is not None:
            name, allowed = self.only
            partials = [
                values
                for values in partials
                # A PGN outside the model of the boat has nothing to choose from.
                if name not in values or values[name] in allowed
            ]
        return [{**values, **self.fixed} for values in partials]


EVERYTHING = Measurement()


@dataclass(frozen=True, slots=True)
class Profile:
    """A set of devices with the PGNs they send."""

    key: str
    devices: tuple[DeviceSpec, ...]
    # The ids of the definitions which are sent by default.
    enabled: frozenset[str]
    # The device which sends whatever no other device is known to send.
    fallback: str | None
    # The devices which send a definition: by its id, else by number, else by category.
    senders: Mapping[str, tuple[str, ...]] = field(default_factory=dict)
    by_pgn: Mapping[int, str] = field(default_factory=dict)
    by_category: Mapping[Category, str] = field(default_factory=dict)
    # By the key of the device and the id of the definition.
    measurements: Mapping[tuple[str, str], Measurement] = field(default_factory=dict)
    # Intervals in milliseconds which differ from the usual ones.
    intervals: Mapping[str, int] = field(default_factory=dict)

    def senders_of(self, entry: Entry) -> tuple[str, ...]:
        """Return the keys of the devices which send a PGN."""
        definition = entry.definition
        if definition.id in self.senders:
            return self.senders[definition.id]
        key = self.by_pgn.get(definition.pgn) or self.by_category.get(
            entry.category, self.fallback
        )
        return () if key is None else (key,)

    def measurement(self, device: str, definition_id: str) -> Measurement:
        """Return what a device sends of a PGN."""
        return self.measurements.get((device, definition_id), EVERYTHING)


COMPLETE = Profile(
    key=COMPLETE_KEY,
    devices=(
        DeviceSpec("gnss", "SIM GNSS", 35, 60, 145),
        DeviceSpec("compass", "SIM Compass", 36, 40, 160),
        DeviceSpec("wind", "SIM Weather Station", 37, 85, 130),
        DeviceSpec("transducer", "SIM Depth Speed Temp", 38, 60, 136),
        DeviceSpec("engine", "SIM Engine Gateway", 39, 50, 160),
        DeviceSpec("battery", "SIM Battery Monitor", 40, 35, 170),
        DeviceSpec("tanks", "SIM Tank Sensor", 41, 75, 150),
        DeviceSpec("switches", "SIM Switch Bank", 42, 30, 140),
        DeviceSpec("ais", "SIM AIS Transceiver", 43, 70, 140),
        DeviceSpec("autopilot", "SIM Autopilot", 44, 40, 150),
        DeviceSpec("plotter", "SIM Navigator", 45, 60, 170),
        DeviceSpec("general", "SIM General", 46, 25, 137),
    ),
    enabled=frozenset(
        {
            "systemTime",
            "headingTrackControl",
            "rudder",
            "vesselHeading",
            "rateOfTurn",
            "attitude",
            "magneticVariation",
            "engineParametersRapidUpdate",
            "engineParametersDynamic",
            "transmissionParametersDynamic",
            "binarySwitchBankStatus",
            "fluidLevel",
            "dcDetailedStatus",
            "chargerStatus",
            "batteryStatus",
            "speed",
            "waterDepth",
            "distanceLog",
            "positionRapidUpdate",
            "cogSogRapidUpdate",
            "gnssPositionData",
            "gnssDops",
            "gnssSatsInView",
            "aisClassAPositionReport",
            "aisClassBPositionReport",
            "aisClassAStaticAndVoyageRelatedData",
            "aisClassBStaticDataMsg24PartA",
            "aisClassBStaticDataMsg24PartB",
            "crossTrackError",
            "navigationData",
            "setDriftRapidUpdate",
            "windData",
            "environmentalParameters",
            "temperature",
            "humidity",
            "actualPressure",
            "temperatureExtendedRange",
        }
    ),
    by_pgn={
        **dict.fromkeys((127250, 127251, 127252, 127257, 127258), "compass"),
        **dict.fromkeys((127501, 127502), "switches"),
        **dict.fromkeys((128259, 128267, 128275), "transducer"),
        **dict.fromkeys((129283, 129284, 129285, 129301, 129302), "plotter"),
    },
    by_category={
        Category.STEERING: "autopilot",
        Category.ENVIRONMENT: "wind",
        Category.PROPULSION: "engine",
        Category.ELECTRICAL: "battery",
        Category.TANKS: "tanks",
        Category.AIS: "ais",
        Category.NAVIGATION: "gnss",
    },
    fallback="general",
    # The weather station measures the air.
    measurements={
        ("wind", "environmentalParameters"): Measurement(
            only=("temperatureSource", frozenset({1}))
        )
    },
)
