"""Which devices are on the simulated network, and which PGNs they send."""

from __future__ import annotations

from collections.abc import Mapping
from dataclasses import dataclass, field
from typing import Any

from ..protocol.codec import Values
from .catalog import Category

# 999 is the code of the open source project Signal K; the simulator has no
# code of its own, because NMEA hands those out to certified manufacturers.
_SIGNAL_K = 999
_AIRMAR = 135
_GARMIN = 229
_B_AND_G = 381
_YACHT_DEVICES = 717
_RAYMARINE = 1851


@dataclass(frozen=True, slots=True)
class DeviceSpec:
    """The identity of a virtual device."""

    key: str
    model: str
    address: int
    device_class: int
    device_function: int
    manufacturer: int = _SIGNAL_K
    heartbeat: bool = True


@dataclass(frozen=True, slots=True)
class Profile:
    """A set of devices with the PGNs they send."""

    key: str
    devices: tuple[DeviceSpec, ...]
    # The ids of the definitions which are sent by default.
    enabled: frozenset[str]
    # The device which sends a PGN: by number, else by category, else the fallback.
    by_pgn: Mapping[int, str]
    fallback: str
    by_category: Mapping[Category, str] = field(default_factory=dict)
    # Some PGNs carry several measurements; a real sensor often sends only one.
    only: Mapping[str, tuple[str, frozenset[int]]] = field(default_factory=dict)
    # Fields which the real sensor fills differently; None means not available.
    fixed: Mapping[str, Mapping[str, Any]] = field(default_factory=dict)
    # A second device which sends the same measurement, by the id of the definition.
    also: Mapping[str, str] = field(default_factory=dict)
    # Intervals in milliseconds which differ from the usual ones.
    intervals: Mapping[str, int] = field(default_factory=dict)

    def device_key(self, pgn: int, category: Category) -> str:
        """Return the key of the device which sends a PGN."""
        return self.by_pgn.get(pgn) or self.by_category.get(category, self.fallback)

    def select(self, definition_id: str, partials: list[Values]) -> list[Values]:
        """Return the measurements which the devices of this profile send."""
        if definition_id in self.only:
            name, allowed = self.only[definition_id]
            partials = [values for values in partials if values.get(name) in allowed]
        fixed = self.fixed.get(definition_id, {})
        return [{**values, **fixed} for values in partials]


COMPLETE = Profile(
    key="complete",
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
    only={"environmentalParameters": ("temperatureSource", frozenset({1}))},
)

# A sailing yacht with real models. It sends only what those sensors measure,
# so that a server has to derive the rest (such as true wind) itself.
# The model names start with SIM, so nobody takes them for the real devices.
EXAMPLE_BOAT = Profile(
    key="example_boat",
    devices=(
        DeviceSpec("transducer", "SIM Airmar DST810", 50, 60, 136, _AIRMAR),
        # The wired gWind reaches the bus through a GND 10.
        DeviceSpec("wind", "SIM Garmin GND 10", 51, 85, 130, _GARMIN),
        # The CCU of the autopilot holds the compass and reports the rudder. Its
        # manual lists no heartbeat.
        DeviceSpec(
            "autopilot", "SIM Garmin Reactor 40", 52, 40, 150, _GARMIN, heartbeat=False
        ),
        # Its manual lists no heartbeat, and measurements only from NMEA 0183.
        DeviceSpec("helm", "SIM Garmin GHC 20", 53, 120, 130, _GARMIN, heartbeat=False),
        # The manual of the GMI 20 lists no heartbeat and no measurements to send.
        DeviceSpec(
            "display", "SIM Garmin GMI 20", 55, 120, 130, _GARMIN, heartbeat=False
        ),
        DeviceSpec("plotter", "SIM B&G Vulcan 9", 56, 120, 130, _B_AND_G),
        # An AIS transceiver of class B, with a GPS of its own.
        DeviceSpec("ais", "SIM Raymarine AIS700", 58, 70, 140, _RAYMARINE),
        # The gateway is a device as well. Its manual lists no heartbeat.
        DeviceSpec(
            "gateway", "SIM YDWG-02", 57, 25, 130, _YACHT_DEVICES, heartbeat=False
        ),
    ),
    enabled=frozenset(
        {
            "systemTime",
            "vesselHeading",
            "rateOfTurn",
            "rudder",
            "attitude",
            "speed",
            "waterDepth",
            "distanceLog",
            "positionRapidUpdate",
            "cogSogRapidUpdate",
            "gnssPositionData",
            "gnssDops",
            "gnssSatsInView",
            "windData",
            "aisClassAPositionReport",
            "aisClassBPositionReport",
            "aisClassBExtendedPositionReport",
            "aisClassAStaticAndVoyageRelatedData",
            "aisClassBStaticDataMsg24PartA",
            "aisClassBStaticDataMsg24PartB",
            "environmentalParametersObsolete",
            "environmentalParameters",
            "temperature",
            "temperatureExtendedRange",
        }
    ),
    by_pgn={
        **dict.fromkeys((127257, 128259, 128267, 128275), "transducer"),
        **dict.fromkeys((130310, 130311, 130312, 130316), "transducer"),
        **dict.fromkeys((65285, 65287, 65408, 65409, 65410, 130944), "transducer"),
        **dict.fromkeys((127245, 127250, 127251), "autopilot"),
        130306: "wind",
    },
    by_category={Category.AIS: "ais"},
    # The plotter sends the rest: the position of its internal GPS and, once switched
    # on, the magnetic variation and the route (127258, 129283 to 129285).
    fallback="plotter",
    # Both the DST810 and the autopilot measure heel and trim, and both the plotter
    # and the AIS transceiver have a GPS.
    also={
        "attitude": "autopilot",
        "systemTime": "ais",
        "positionRapidUpdate": "ais",
        "cogSogRapidUpdate": "ais",
        "gnssPositionData": "ais",
    },
    only={
        "windData": ("reference", frozenset({2})),
        "environmentalParameters": ("temperatureSource", frozenset({0})),
        "temperature": ("source", frozenset({0})),
        "temperatureExtendedRange": ("source", frozenset({0})),
    },
    # The DST810 has no compass or GPS, and measures no air.
    fixed={
        "attitude": {"yaw": None},
        "speed": {"speedGroundReferenced": None},
        "environmentalParametersObsolete": {
            "outsideAmbientAirTemperature": None,
            "atmosphericPressure": None,
        },
        "environmentalParameters": {
            "humiditySource": None,
            "humidity": None,
            "atmosphericPressure": None,
        },
    },
    # Data sheet DST810_rI: heel and trim 10, speed 5 and depth 1 per second.
    intervals={"attitude": 100, "speed": 200, "waterDepth": 1000},
)

PROFILES = {profile.key: profile for profile in (COMPLETE, EXAMPLE_BOAT)}
