"""Where the values on the page come from: an instrument, or the internet.

The model of the boat always knows everything. A value counts as sent only when an
instrument of the boat really puts it on the network.
"""

from __future__ import annotations

from collections.abc import Callable, Mapping
from typing import Any, NamedTuple

from .catalog import Catalog
from .devices import DeviceRegistry
from .profiles import Measurement
from .providers import AIS_PROVIDERS, WIND_APPARENT, WIND_TRUE_BOAT, WIND_TRUE_NORTH
from .world import World


class _Carrier(NamedTuple):
    """A field which holds the value, in messages which say what they measure."""

    definition: str
    field: str
    selector: str | None = None
    values: frozenset[int] = frozenset()

    def is_sent(self, measurement: Measurement) -> bool:
        """Return whether a device with this measurement sends the value."""
        if self.field in measurement.fixed:
            return False
        if self.selector is None or measurement.only is None:
            return True
        name, allowed = measurement.only
        return name != self.selector or bool(allowed & self.values)


def _temperature(source: int, obsolete: str) -> tuple[_Carrier, ...]:
    chosen = frozenset({source})
    return (
        _Carrier("environmentalParametersObsolete", obsolete),
        _Carrier("environmentalParameters", "temperature", "temperatureSource", chosen),
        _Carrier("temperature", "actualTemperature", "source", chosen),
        _Carrier("temperatureExtendedRange", "temperature", "source", chosen),
    )


def _wind(*references: int) -> tuple[_Carrier, ...]:
    return (_Carrier("windData", "windSpeed", "reference", frozenset(references)),)


_CARRIERS: Mapping[str, tuple[_Carrier, ...]] = {
    "position": (
        _Carrier("positionRapidUpdate", "latitude"),
        _Carrier("gnssPositionData", "latitude"),
    ),
    "heading": (
        _Carrier("vesselHeading", "heading"),
        _Carrier("directionData", "heading"),
        _Carrier("headingTrackControl", "vesselHeading"),
    ),
    "course": (
        _Carrier("cogSogRapidUpdate", "cog"),
        _Carrier("directionData", "cog"),
    ),
    "speed_water": (
        _Carrier("speed", "speedWaterReferenced"),
        _Carrier("directionData", "speedThroughWater"),
        _Carrier("vesselSpeedComponents", "longitudinalSpeedWaterReferenced"),
    ),
    "speed_ground": (
        _Carrier("cogSogRapidUpdate", "sog"),
        _Carrier("directionData", "sog"),
        _Carrier("speed", "speedGroundReferenced"),
        _Carrier("vesselSpeedComponents", "longitudinalSpeedGroundReferenced"),
    ),
    "rudder": (_Carrier("rudder", "position"),),
    "water_depth": (_Carrier("waterDepth", "depth"),),
    "wind_apparent": _wind(WIND_APPARENT),
    "wind_true": _wind(WIND_TRUE_BOAT, WIND_TRUE_NORTH),
    "current": (
        _Carrier("setDriftRapidUpdate", "drift"),
        _Carrier("directionData", "drift"),
    ),
    "polar_speed": (),
    "performance_now": (),
    "chart_depth": (),
    "tide": (),
    "waves": (),
    "roll": (_Carrier("attitude", "roll"),),
    "engine": (_Carrier("engineParametersRapidUpdate", "speed"),),
    "engine_temperature": (_Carrier("engineParametersDynamic", "temperature"),),
    "battery": (
        _Carrier("batteryStatus", "voltage"),
        _Carrier("dcDetailedStatus", "stateOfCharge"),
    ),
    "fuel": (_Carrier("fluidLevel", "level", "type", frozenset({0})),),
    "water": (_Carrier("fluidLevel", "level", "type", frozenset({1})),),
    "water_temperature": _temperature(0, "waterTemperature"),
    "air_temperature": _temperature(1, "outsideAmbientAirTemperature"),
    "pressure": (
        _Carrier("actualPressure", "pressure"),
        _Carrier("environmentalParameters", "atmosphericPressure"),
        _Carrier("environmentalParametersObsolete", "atmosphericPressure"),
    ),
    "switches": (_Carrier("binarySwitchBankStatus", "indicator1"),),
    "vessels": tuple(_Carrier(name, "userId") for name in AIS_PROVIDERS),
}

# When a value follows from live data. The apparent wind follows from the true wind.
_INTERNET: Mapping[str, Callable[[World], bool]] = {
    "wind_apparent": lambda world: world.conditions.wind_speed is not None,
    "wind_true": lambda world: world.conditions.wind_speed is not None,
    "water_depth": lambda world: world.real_depth is not None,
    "chart_depth": lambda world: world.real_depth is not None,
    "tide": lambda world: world.tides is not None,
    "current": lambda world: world.tides is not None,
    "waves": lambda world: world.conditions.wave_height is not None,
    "water_temperature": lambda world: world.conditions.water_temperature is not None,
    "air_temperature": lambda world: world.conditions.air_temperature is not None,
    "pressure": lambda world: world.conditions.pressure is not None,
    "vessels": lambda world: world.traffic is not None,
}


class Sources:
    """Tells for each value and each message where it comes from."""

    def __init__(self, catalog: Catalog, devices: DeviceRegistry, world: World) -> None:
        """Initialize with the parts of the simulator which decide it."""
        self._devices = devices
        self._world = world
        self._entries = {
            carrier.definition: [
                entry for entry in catalog if entry.definition.id == carrier.definition
            ]
            for carriers in _CARRIERS.values()
            for carrier in carriers
        }

    def values(self) -> dict[str, dict[str, Any]]:
        """Return who sends each value, and whether it comes from the internet."""
        return {
            name: {"sent": self._senders(carriers), "internet": self._is_live(name)}
            for name, carriers in _CARRIERS.items()
        }

    def message(self, definition_id: str, address: int) -> dict[str, Any]:
        """Return who sends a message, and whether it holds data of the internet."""
        device = self._devices.by_address(address)
        if device is None:
            return {"sent": [], "internet": False}
        measurement = self._devices.profile.measurement(device.key, definition_id)
        return {
            "sent": [device.model],
            "internet": any(
                self._is_live(name)
                and any(
                    carrier.definition == definition_id and carrier.is_sent(measurement)
                    for carrier in carriers
                )
                for name, carriers in _CARRIERS.items()
            ),
        }

    def _is_live(self, name: str) -> bool:
        return name in _INTERNET and _INTERNET[name](self._world)

    def _senders(self, carriers: tuple[_Carrier, ...]) -> list[str]:
        models: dict[str, None] = {}
        for carrier in carriers:
            for entry in self._entries[carrier.definition]:
                if not entry.enabled:
                    continue
                for device in self._devices.senders_of(entry):
                    measurement = self._devices.profile.measurement(
                        device.key, carrier.definition
                    )
                    if device.online and carrier.is_sent(measurement):
                        models[device.model] = None
        return list(models)
