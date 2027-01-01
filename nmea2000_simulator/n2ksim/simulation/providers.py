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
from . import sensors
from .pilot import ARRIVAL
from .synthesis import utc_date_time
from .world import (
    FULL_CIRCLE,
    KNOT,
    ZERO_CELSIUS,
    Scenario,
    Steering,
    Target,
    World,
    angle_between,
    bearing,
    distance,
    wrap,
)

type Provider = Callable[[World], list[Values]]

TRUE, MAGNETIC = 0, 1
_HEADING_CONTROL, _TRACK_CONTROL = 4, 5
WIND_APPARENT, WIND_TRUE_NORTH, WIND_TRUE_BOAT = 2, 0, 3
_SATELLITES = 9
# How far the transducer is below the surface.
_TRANSDUCER = 0.4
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
            "heading": wrap(sensors.compass(world) + world.noise(0.003)),
            "deviation": world.deviation,
            "variation": world.variation,
            "reference": MAGNETIC,
        }
    ]


def _attitude(world: World) -> list[Values]:
    roll, pitch = sensors.attitude(world)
    return [
        {
            "sid": _sid(world),
            "yaw": angle_between(0, world.heading),
            "pitch": pitch,
            "roll": roll,
        }
    ]


def _wind(world: World) -> list[Values]:
    # The true wind stays the real one, to compare a calculation with.
    speed, angle = sensors.wind(world)
    return [
        {
            "sid": _sid(world),
            "windSpeed": speed,
            "windAngle": angle,
            "reference": WIND_APPARENT,
        },
        {
            "sid": _sid(world),
            "windSpeed": world.water_wind[0],
            "windAngle": world.true_wind_angle,
            "reference": WIND_TRUE_BOAT,
        },
        {
            "sid": _sid(world),
            "windSpeed": world.wind_speed,
            "windAngle": world.wind_direction,
            "reference": WIND_TRUE_NORTH,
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


def _log(world: World) -> float:
    speed = sensors.log_speed(world)
    # A wheel which is stuck does not even tremble.
    stuck = world.yacht.errors.log_stuck.enabled
    return 0 if stuck else max(0, speed + world.noise(0.03))


def _speed(world: World) -> list[Values]:
    return [
        {
            "sid": _sid(world),
            "speedWaterReferenced": _log(world),
            "speedGroundReferenced": world.speed_ground,
            "speedWaterReferencedType": 0,
            "speedDirection": 0,
        }
    ]


def _depth(world: World) -> list[Values]:
    return [
        {
            "sid": _sid(world),
            # Below the transducer; the offset makes it the depth from the surface.
            "depth": max(0, world.depth - _TRANSDUCER + world.noise(0.03)),
            "offset": _TRANSDUCER,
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
    remaining = world.waypoint_distance
    direction = world.waypoint_bearing
    closing = world.speed_ground * math.cos(angle_between(world.course, direction))
    eta = time + (remaining / closing if closing > 0.2 * KNOT else 0)
    return [
        {
            "sid": _sid(world),
            "distanceToWaypoint": remaining,
            "courseBearingReference": TRUE,
            "perpendicularCrossed": 0,
            "arrivalCircleEntered": int(remaining < ARRIVAL),
            "calculationType": 0,
            "etaTime": eta % 86400,
            "etaDate": date + int(eta // 86400),
            "bearingOriginToDestinationWaypoint": bearing(
                *world.origin, *world.waypoint
            ),
            "bearingPositionToDestinationWaypoint": direction,
            "originWaypointNumber": 1,
            "destinationWaypointNumber": 2,
            "destinationLatitude": world.waypoint[0],
            "destinationLongitude": world.waypoint[1],
            "waypointClosingVelocity": closing,
        }
    ]


def cross_track_error(world: World) -> float:
    """Return the distance from the line between the waypoints."""
    here = (world.latitude, world.longitude)
    turn = angle_between(
        bearing(*world.origin, *world.waypoint), bearing(*world.origin, *here)
    )
    return distance(*world.origin, *here) * math.sin(turn)


def _route(world: World) -> list[Values]:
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
                    "wpLatitude": world.origin[0],
                    "wpLongitude": world.origin[1],
                },
                {
                    "wpId": 2,
                    "wpName": "FINISH",
                    "wpLatitude": world.waypoint[0],
                    "wpLongitude": world.waypoint[1],
                },
            ],
        }
    ]


def _steering(world: World) -> list[Values]:
    magnetic = wrap(world.ordered_heading - world.variation)
    mode, track = _HEADING_CONTROL, magnetic
    if world.steering is Steering.WAYPOINT:
        leg = bearing(*world.origin, *world.waypoint)
        mode, track = _TRACK_CONTROL, wrap(leg - world.variation)
    return [
        {
            "rudderLimitExceeded": 0,
            "offHeadingLimitExceeded": 0,
            "offTrackLimitExceeded": 0,
            "override": 0,
            "steeringMode": mode if world.under_way else 0,
            "turnMode": 0,
            "headingReference": MAGNETIC,
            "commandedRudderDirection": 0,
            "commandedRudderAngle": world.rudder,
            "headingToSteerCourse": magnetic,
            "track": track,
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
        "positionAccuracy": int(target.accurate),
        "raim": 0,
        "timeStamp": int(utc_date_time()[1] % 60)
        if target.second is None
        else target.second,
        "cog": target.course,
        "sog": target.speed,
        "aisTransceiverInformation": 0,
        "heading": target.heading if target.real else target.course,
        "trueHeading": target.heading if target.real else target.course,
        "rateOfTurn": target.rate_of_turn,
        "navStatus": target.nav_status,
        # Not available: only ships on inland waters use it.
        "specialManeuverIndicator": 0,
    }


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
        # Real vessels: undefined, because the source is not asked for it.
        "gnssType": 0 if target.real else 1,
        "positionReferenceFromStarboard": target.starboard
        if target.real or target.beam is None
        else target.beam / 2,
        "positionReferenceFromBow": target.bow
        if target.real or target.length is None
        else target.length / 3,
        # Own information, which is not broadcast; or received on channel A.
        "aisTransceiverInformation": 4 if target.own else 0,
    }


def _voyage(target: Target) -> Values:
    if target.real:
        date, time = target.arrival or (None, None)
    else:
        date, time = utc_date_time()[0] + 1, 43200
    return _static(target, 5) | {
        "imoNumber": target.imo,
        "etaDate": date,
        "etaTime": time,
        "draft": target.draft,
        "destination": target.destination,
    }


def _static_b(target: Target) -> Values:
    # The vendor of a real transponder is not passed on.
    vendor = "" if target.real else "SIM"
    return _static(target, 24) | {"vendorId": vendor, "mothershipUserId": None}


def _extended_b(target: Target) -> Values:
    return _static(target, 19) | _position_report(target, 19)


# What a transponder tells about the boat itself.
OWN_SHIP_IDS = frozenset(
    {"aisClassBStaticDataMsg24PartA", "aisClassBStaticDataMsg24PartB"}
)

# What an AIS receiver sends about a single vessel, and whether that is class B.
AIS_PROVIDERS: Mapping[str, tuple[bool, Callable[[Target], Values]]] = {
    "aisClassAPositionReport": (False, lambda ship: _position_report(ship, 1)),
    "aisClassBPositionReport": (True, lambda ship: _position_report(ship, 18)),
    "aisClassBExtendedPositionReport": (True, _extended_b),
    "aisClassAStaticAndVoyageRelatedData": (False, _voyage),
    "aisClassBStaticDataMsg24PartA": (True, _static_b),
    "aisClassBStaticDataMsg24PartB": (True, _static_b),
}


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
    "leewayAngle": _one(lambda w: {"leewayAngle": w.leeway}),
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
            "heading": wrap(sensors.compass(w) + w.variation + w.deviation),
            "speedThroughWater": sensors.log_speed(w),
            "set": w.current_set,
            "drift": w.current_drift,
        }
    ),
    "vesselSpeedComponents": _one(
        lambda w: {
            "longitudinalSpeedWaterReferenced": sensors.log_speed(w),
            "transverseSpeedWaterReferenced": w.speed_water * math.tan(w.leeway),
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
