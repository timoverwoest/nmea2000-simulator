"""How the boat model fills the well-known PGNs.

Each provider returns one or more partial sets of values; a tank PGN for
example is sent once per tank. Fields which a provider leaves out get a value
from ``synthesis``. The numbers of the lookups are those of the database.
"""

from __future__ import annotations

from collections.abc import Callable, Mapping
import math
from typing import Any

from ..protocol.codec import Values
from .synthesis import utc_date_time
from .world import (
    FULL_CIRCLE,
    KNOT,
    ZERO_CELSIUS,
    Scenario,
    Target,
    World,
    angle_between,
    bearing,
    distance,
    wrap,
)

type Provider = Callable[[World], list[Values]]

TRUE, MAGNETIC = 0, 1
_WIND_APPARENT, _WIND_TRUE_NORTH, _WIND_TRUE_BOAT = 2, 0, 3
_WAYPOINT = (54.06, 8.08)
_START = (54.0, 8.0)
_SATELLITES = 9
_NAV_STATUS = {
    Scenario.MOTORING: 0,
    Scenario.ANCHORED: 1,
    Scenario.MOORED: 5,
    Scenario.SAILING: 8,
}


def _sid(world: World) -> int:
    """Return the number which ties measurements of one moment together."""
    return int(world.time * 10) % 253


def _system_time(world: World) -> list[Values]:
    date, time = utc_date_time()
    return [{"sid": _sid(world), "source": 0, "date": date, "time": time}]


def _time_date(_world: World) -> list[Values]:
    date, time = utc_date_time()
    return [{"date": date, "time": time, "localOffset": 3600}]


def _heading(world: World) -> list[Values]:
    return [
        {
            "sid": _sid(world),
            "heading": wrap(world.magnetic_heading + world.noise(0.003)),
            "deviation": world.deviation,
            "variation": world.variation,
            "reference": MAGNETIC,
        }
    ]


def _attitude(world: World) -> list[Values]:
    return [
        {
            "sid": _sid(world),
            "yaw": angle_between(0, world.heading),
            "pitch": world.pitch,
            "roll": world.roll,
        }
    ]


def _wind(world: World) -> list[Values]:
    speed, angle = world.apparent_wind
    return [
        {
            "sid": _sid(world),
            "windSpeed": speed,
            "windAngle": angle,
            "reference": _WIND_APPARENT,
        },
        {
            "sid": _sid(world),
            "windSpeed": world.wind_speed,
            "windAngle": world.true_wind_angle,
            "reference": _WIND_TRUE_BOAT,
        },
        {
            "sid": _sid(world),
            "windSpeed": world.wind_speed,
            "windAngle": world.wind_direction,
            "reference": _WIND_TRUE_NORTH,
        },
    ]


def _gnss(world: World) -> list[Values]:
    date, time = utc_date_time()
    return [
        {
            "sid": _sid(world),
            "date": date,
            "time": time,
            "latitude": world.latitude,
            "longitude": world.longitude,
            "altitude": 2.1 + world.heave,
            "gnssType": 3,
            "method": 1,
            "integrity": 1,
            "numberOfSvs": _SATELLITES,
            "hdop": 0.9,
            "pdop": 1.5,
            "geoidalSeparation": 43.2,
            "list1": [
                {
                    "referenceStationType": 3,
                    "referenceStationId": 120,
                    "ageOfDgnssCorrections": 4,
                }
            ],
        }
    ]


def _satellites(world: World) -> list[Values]:
    drift = world.time / 7200
    return [
        {
            "sid": _sid(world),
            "rangeResidualMode": 1,
            "list1": [
                {
                    "prn": 2 + 3 * number,
                    "elevation": math.radians(15 + 7 * number),
                    "azimuth": wrap(number * FULL_CIRCLE / _SATELLITES + drift),
                    "snr": 34 + number + world.noise(1),
                    "rangeResiduals": world.noise(2),
                    "status": 2,
                    "gnssSystem": 0,
                }
                for number in range(_SATELLITES)
            ],
        }
    ]


def _engine_rapid(world: World) -> list[Values]:
    return [
        {
            "instance": 0,
            "speed": world.engine_rpm + (world.noise(8) if world.engine_running else 0),
            "boostPressure": 100_000 + 20 * world.engine_rpm,
            "tiltTrim": 0,
        }
    ]


def _engine_dynamic(world: World) -> list[Values]:
    running = world.engine_running
    return [
        {
            "instance": 0,
            "oilPressure": 150_000 + 100 * world.engine_rpm if running else 0,
            "oilTemperature": world.engine_temperature + (6 if running else 0),
            "temperature": world.engine_temperature,
            "alternatorPotential": 14.2 if running else world.battery_voltage,
            "fuelRate": world.fuel_rate,
            "totalEngineHours": world.engine_hours,
            "coolantPressure": 95_000 if running else 0,
            "fuelPressure": 300_000 if running else 0,
            "discreteStatus1": 0,
            "discreteStatus2": 0,
            "engineLoad": 55 if running else 0,
            "engineTorque": 52 if running else 0,
        }
    ]


def _transmission(world: World) -> list[Values]:
    running = world.engine_running
    return [
        {
            "instance": 0,
            "transmissionGear": 0 if running else 1,
            "oilPressure": 1_200_000 if running else 0,
            "oilTemperature": world.engine_temperature - (8 if running else 0),
            "discreteStatus1": 0,
        }
    ]


def _tanks(world: World) -> list[Values]:
    return [
        {"instance": 0, "type": 0, "level": world.fuel_level, "capacity": 200},
        {"instance": 0, "type": 1, "level": world.water_level, "capacity": 350},
        {"instance": 0, "type": 5, "level": world.waste_level, "capacity": 80},
    ]


def _batteries(world: World) -> list[Values]:
    return [
        {
            "instance": 0,
            "voltage": world.battery_voltage + world.noise(0.01),
            "current": world.battery_current + world.noise(0.1),
            "temperature": ZERO_CELSIUS + 23,
            "sid": _sid(world),
        },
        {
            "instance": 1,
            "voltage": 14.1 if world.engine_running else 12.7,
            "current": 1.2 if world.engine_running else 0,
            "temperature": ZERO_CELSIUS + 25,
            "sid": _sid(world),
        },
    ]


def _battery_details(world: World) -> list[Values]:
    remaining = 400 * world.battery_charge / 100
    load = -world.battery_current
    return [
        {
            "sid": _sid(world),
            "instance": 0,
            "dcType": 0,
            "stateOfCharge": world.battery_charge,
            "stateOfHealth": 97,
            "timeRemaining": min(remaining / load, 1000) * 3600 if load > 0 else None,
            "rippleVoltage": 0.02,
            "remainingCapacity": remaining,
        }
    ]


def _charger(world: World) -> list[Values]:
    shore = world.scenario is Scenario.MOORED
    state = (5 if world.battery_charge > 97 else 1) if shore else 0
    return [
        {
            "instance": 0,
            "batteryInstance": 0,
            "operatingState": state,
            "chargeMode": 0,
            "enabled": int(shore),
            "equalizationPending": 0,
            "equalizationTimeRemaining": 0,
        }
    ]


def _ac_input(world: World) -> list[Values]:
    shore = world.scenario is Scenario.MOORED
    current = 3.4 if shore else 0
    return [
        {
            "instance": 0,
            "list1": [
                {
                    "line": 0,
                    "acceptability": 3 if shore else 0,
                    "voltage": 230 + world.noise(1) if shore else 0,
                    "current": current,
                    "frequency": 50 if shore else 0,
                    "breakerSize": 16,
                    "realPower": round(230 * current),
                    "reactivePower": 40 if shore else 0,
                    "powerFactor": 0.97 if shore else 1,
                }
            ],
        }
    ]


def _switches(world: World) -> list[Values]:
    values: Values = {"instance": 0}
    for number, state in enumerate(world.switches, start=1):
        values[f"indicator{number}"] = int(state)
    return [values]


def _speed(world: World) -> list[Values]:
    return [
        {
            "sid": _sid(world),
            "speedWaterReferenced": max(0, world.speed_water + world.noise(0.03)),
            "speedGroundReferenced": world.speed_ground,
            "speedWaterReferencedType": 0,
            "speedDirection": 0,
        }
    ]


def _depth(world: World) -> list[Values]:
    return [
        {
            "sid": _sid(world),
            "depth": world.depth + world.noise(0.03),
            "offset": -0.4,
            "range": 100,
        }
    ]


def _distance_log(world: World) -> list[Values]:
    date, time = utc_date_time()
    return [
        {
            "date": date,
            "time": time,
            "log": world.total_distance,
            "tripLog": world.trip_distance,
        }
    ]


def _cog_sog(world: World) -> list[Values]:
    return [
        {
            "sid": _sid(world),
            "cogReference": TRUE,
            "cog": world.course,
            "sog": max(0, world.speed_ground + world.noise(0.02)),
        }
    ]


def _navigation(world: World) -> list[Values]:
    date, time = utc_date_time()
    here = (world.latitude, world.longitude)
    remaining = distance(*here, *_WAYPOINT)
    direction = bearing(*here, *_WAYPOINT)
    closing = world.speed_ground * math.cos(angle_between(world.course, direction))
    eta = time + (remaining / closing if closing > 0.2 * KNOT else 0)
    return [
        {
            "sid": _sid(world),
            "distanceToWaypoint": remaining,
            "courseBearingReference": TRUE,
            "perpendicularCrossed": 0,
            "arrivalCircleEntered": int(remaining < 100),
            "calculationType": 0,
            "etaTime": eta % 86400,
            "etaDate": date + int(eta // 86400),
            "bearingOriginToDestinationWaypoint": bearing(*_START, *_WAYPOINT),
            "bearingPositionToDestinationWaypoint": direction,
            "originWaypointNumber": 1,
            "destinationWaypointNumber": 2,
            "destinationLatitude": _WAYPOINT[0],
            "destinationLongitude": _WAYPOINT[1],
            "waypointClosingVelocity": closing,
        }
    ]


def cross_track_error(world: World) -> float:
    """Return the distance from the line between the waypoints."""
    here = (world.latitude, world.longitude)
    turn = angle_between(bearing(*_START, *_WAYPOINT), bearing(*_START, *here))
    return distance(*_START, *here) * math.sin(turn)


def _route(_world: World) -> list[Values]:
    return [
        {
            "startRps": 0,
            "databaseId": 1,
            "routeId": 1,
            "navigationDirectionInRoute": 0,
            "routeName": "SIM ROUTE",
            "list1": [
                {
                    "wpId": 1,
                    "wpName": "START",
                    "wpLatitude": _START[0],
                    "wpLongitude": _START[1],
                },
                {
                    "wpId": 2,
                    "wpName": "FINISH",
                    "wpLatitude": _WAYPOINT[0],
                    "wpLongitude": _WAYPOINT[1],
                },
            ],
        }
    ]


def _steering(world: World) -> list[Values]:
    magnetic = wrap(world.target_heading - world.variation)
    return [
        {
            "rudderLimitExceeded": 0,
            "offHeadingLimitExceeded": 0,
            "offTrackLimitExceeded": 0,
            "override": 0,
            "steeringMode": 4 if world.under_way else 0,
            "turnMode": 0,
            "headingReference": MAGNETIC,
            "commandedRudderDirection": 0,
            "commandedRudderAngle": world.rudder,
            "headingToSteerCourse": magnetic,
            "track": magnetic,
            "rudderLimit": math.radians(30),
            "offHeadingLimit": math.radians(15),
            "vesselHeading": wrap(world.heading - world.variation),
        }
    ]


def _temperatures(world: World) -> list[tuple[int, float]]:
    return [
        (0, world.water_temperature),
        (1, world.air_temperature),
        (2, world.cabin_temperature),
        (3, world.engine_temperature - 25 if world.engine_running else 295.0),
        (7, ZERO_CELSIUS + 5.5),
    ]


def _temperature(field: str) -> Provider:
    def provide(world: World) -> list[Values]:
        return [
            {
                "sid": _sid(world),
                "instance": 0,
                "source": source,
                field: value,
                "setTemperature": ZERO_CELSIUS + 5 if source == 7 else None,
            }
            for source, value in _temperatures(world)
        ]

    return provide


def _environment(world: World) -> list[Values]:
    shared = {
        "sid": _sid(world),
        "humiditySource": 1,
        "humidity": world.humidity,
        "atmosphericPressure": world.pressure,
    }
    return [
        {**shared, "temperatureSource": 0, "temperature": world.water_temperature},
        {**shared, "temperatureSource": 1, "temperature": world.air_temperature},
    ]


def _humidity(world: World) -> list[Values]:
    return [
        {
            "sid": _sid(world),
            "instance": 0,
            "source": source,
            "actualHumidity": value,
            "setHumidity": None,
        }
        for source, value in ((0, world.humidity - 12), (1, world.humidity))
    ]


def _pressure(world: World) -> list[Values]:
    return [
        {"sid": _sid(world), "instance": 0, "source": 0, "pressure": world.pressure}
    ]


def _position_report(target: Target, message: int) -> Values:
    return {
        "messageId": message,
        "repeatIndicator": 0,
        "userId": target.mmsi,
        "longitude": target.longitude,
        "latitude": target.latitude,
        "positionAccuracy": 1,
        "raim": 0,
        "timeStamp": int(utc_date_time()[1] % 60),
        "cog": target.course,
        "sog": target.speed,
        "aisTransceiverInformation": 0,
        "heading": target.course,
        "trueHeading": target.course,
        "rateOfTurn": 0,
        "navStatus": 0,
    }


def _ais_positions(message: int, *, class_b: bool) -> Provider:
    def provide(world: World) -> list[Values]:
        return [
            _position_report(target, message)
            for target in world.targets
            if target.class_b is class_b
        ]

    return provide


def _static(target: Target, message: int) -> Values:
    return {
        "messageId": message,
        "repeatIndicator": 0,
        "userId": target.mmsi,
        "callsign": target.callsign,
        "name": target.name,
        "typeOfShip": target.ship_type,
        "length": target.length,
        "beam": target.beam,
        "positionReferenceFromStarboard": target.beam / 2,
        "positionReferenceFromBow": target.length / 3,
        "aisTransceiverInformation": 0,
    }


def _ais_static_a(world: World) -> list[Values]:
    date, _ = utc_date_time()
    return [
        _static(target, 5)
        | {
            "imoNumber": 0,
            "etaDate": date + 1,
            "etaTime": 43200,
            "draft": 3.2,
            "destination": "SIM HARBOR",
            "gnssType": 1,
        }
        for target in world.targets
        if not target.class_b
    ]


def _ais_static_b(world: World) -> list[Values]:
    return [
        _static(target, 24) | {"vendorId": "SIM", "mothershipUserId": None}
        for target in world.targets
        if target.class_b
    ]


def _ais_extended_b(world: World) -> list[Values]:
    return [
        _static(target, 19) | _position_report(target, 19)
        for target in world.targets
        if target.class_b
    ]


def _one(values: Callable[[World], Mapping[str, Any]]) -> Provider:
    """Make a provider from a function which returns a single set of values."""
    return lambda world: [{"sid": _sid(world), **values(world)}]


PROVIDERS: Mapping[str, Provider] = {
    "systemTime": _system_time,
    "timeDate": _time_date,
    "vesselHeading": _heading,
    "attitude": _attitude,
    "windData": _wind,
    "gnssPositionData": _gnss,
    "gnssSatsInView": _satellites,
    "engineParametersRapidUpdate": _engine_rapid,
    "engineParametersDynamic": _engine_dynamic,
    "transmissionParametersDynamic": _transmission,
    "fluidLevel": _tanks,
    "batteryStatus": _batteries,
    "dcDetailedStatus": _battery_details,
    "chargerStatus": _charger,
    "acInputStatus": _ac_input,
    "binarySwitchBankStatus": _switches,
    "speed": _speed,
    "waterDepth": _depth,
    "distanceLog": _distance_log,
    "cogSogRapidUpdate": _cog_sog,
    "navigationData": _navigation,
    "navigationRouteWpInformation": _route,
    "headingTrackControl": _steering,
    "temperature": _temperature("actualTemperature"),
    "temperatureExtendedRange": _temperature("temperature"),
    "humidity": _humidity,
    "actualPressure": _pressure,
    "aisClassAPositionReport": _ais_positions(1, class_b=False),
    "aisClassBPositionReport": _ais_positions(18, class_b=True),
    "aisClassBExtendedPositionReport": _ais_extended_b,
    "aisClassAStaticAndVoyageRelatedData": _ais_static_a,
    "aisClassBStaticDataMsg24PartA": _ais_static_b,
    "aisClassBStaticDataMsg24PartB": _ais_static_b,
    "rudder": _one(
        lambda w: {
            "instance": 0,
            "directionOrder": 0,
            "angleOrder": w.rudder,
            "position": w.rudder,
        }
    ),
    "rateOfTurn": _one(lambda w: {"rate": w.rate_of_turn}),
    "heave": _one(lambda w: {"heave": w.heave}),
    "magneticVariation": _one(lambda w: {"source": 9, "variation": w.variation}),
    "leewayAngle": _one(lambda w: {"leewayAngle": -w.roll / 5}),
    "positionRapidUpdate": _one(
        lambda w: {"latitude": w.latitude, "longitude": w.longitude}
    ),
    "gnssDops": _one(
        lambda _: {
            "desiredMode": 3,
            "actualMode": 2,
            "hdop": 0.9,
            "vdop": 1.2,
            "tdop": 0.8,
        }
    ),
    "crossTrackError": _one(
        lambda w: {
            "xteMode": 0,
            "navigationTerminated": 0,
            "xte": cross_track_error(w),
        }
    ),
    "setDriftRapidUpdate": _one(
        lambda w: {
            "setReference": TRUE,
            "set": w.current_set,
            "drift": w.current_drift,
        }
    ),
    "environmentalParametersObsolete": _one(
        lambda w: {
            "waterTemperature": w.water_temperature,
            "outsideAmbientAirTemperature": w.air_temperature,
            "atmosphericPressure": w.pressure,
        }
    ),
    "environmentalParameters": _environment,
    "directionData": _one(
        lambda w: {
            "dataMode": 0,
            "cogReference": TRUE,
            "cog": w.course,
            "sog": w.speed_ground,
            "heading": w.heading,
            "speedThroughWater": w.speed_water,
            "set": w.current_set,
            "drift": w.current_drift,
        }
    ),
    "vesselSpeedComponents": _one(
        lambda w: {
            "longitudinalSpeedWaterReferenced": w.speed_water,
            "longitudinalSpeedGroundReferenced": w.speed_ground
            * math.cos(w.course - w.heading),
            "transverseSpeedGroundReferenced": w.speed_ground
            * math.sin(w.course - w.heading),
        }
    ),
    "tripParametersVessel": _one(
        lambda w: {
            "estimatedFuelRemaining": 200 * w.fuel_level / 100,
            "tripRunTime": w.time,
        }
    ),
}
