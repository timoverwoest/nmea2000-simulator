// The sea and the light of the 3D view. The waves are the same in the picture and below
// the boat. The boat stays in the middle of the scene, and the waves move past it: that
// stays exact, however far it sails.
import {
  CIRCLE,
  RADIANS,
  clamp,
  normalize,
  smoothstep,
  turn,
} from "./scene-math.js";

const GRAVITY = 9.81;
export const WAVES = 10;
// The first waves are the swell, the others are short.
export const LONG_WAVES = 6;
// The pattern of the foam repeats after so many meters.
const REPEAT = 512;
// The swell: its frequency, direction and share of the energy; real waves are never equal.
const SWELL = [
  [1, 0, 0.4],
  [0.86, 14, 0.17],
  [1.17, -19, 0.17],
  [1.36, 28, 0.12],
  [0.74, -9, 0.07],
  [1.62, -37, 0.07],
];
// The short waves which the wind makes: their length in meters, direction and height.
const CHOP = [
  [6.1, 32, 0.009],
  [3.7, -43, 0.006],
  [2.3, 64, 0.004],
  [1.5, -11, 0.003],
];

// Without real waves, those of a sea which the wind has blown over for some hours.
const guess = (wind) => {
  const height = clamp(0.012 * wind ** 2, 0.05, 5);
  return [height, 2 + 3.4 * Math.sqrt(height)];
};

export const describeSea = ({ boat, controls }) => {
  const wind = boat.wind_speed_true * (1852 / 3600);
  const from = (boat.heading + boat.wind_angle_true) * RADIANS;
  const isReal = boat.wave_height !== null && boat.wave_period;
  const [height, period] = isReal
    ? [boat.wave_height, clamp(boat.wave_period, 1.5, 20)]
    : guess(wind);
  return {
    wind,
    windFrom: from,
    // A harbor is sheltered.
    height: height * (controls.scenario === "moored" ? 0.15 : 1),
    period,
    from:
      (isReal && boat.wave_direction !== null
        ? boat.wave_direction
        : from / RADIANS) * RADIANS,
  };
};

export const createSea = () => {
  // For each wave: its number to the east and to the south, its height, and its phase.
  const waves = [...SWELL, ...CHOP].map((_, index) => ({
    east: 0,
    south: 0,
    size: 0,
    steepness: 0,
    frequency: 1,
    phase: (index * 2.399) % CIRCLE,
  }));
  const shape = new Float32Array(WAVES * 4);
  const phases = new Float32Array(WAVES);
  const offset = [0, 0];
  let now = null;

  const setWave = (wave, frequency, direction, size) => {
    const number = frequency ** 2 / GRAVITY;
    wave.frequency = frequency;
    // The waves go to the other side than where they come from.
    wave.east = -Math.sin(direction) * number;
    wave.south = Math.cos(direction) * number;
    // A wave breaks when it is higher than a seventh of its length.
    wave.size = Math.min(size, 0.4 / number);
    wave.steepness = Math.min(0.75, 0.45 / (number * wave.size * 4 + 0.01));
  };

  // The change is slow: another period would otherwise move every wave at once.
  const set = (wanted, seconds) => {
    if (now === null) now = { ...wanted };
    const blend = 1 - Math.exp(-seconds / 8);
    for (const key of ["wind", "height", "period"]) {
      now[key] += (wanted[key] - now[key]) * blend;
    }
    for (const key of ["windFrom", "from"]) {
      now[key] += turn(now[key], wanted[key]) * blend;
    }
    const main = CIRCLE / now.period;
    SWELL.forEach(([frequency, aside, energy], index) => {
      // The height is that of the highest third: four times the standard deviation.
      const size = (now.height / 4) * Math.sqrt(2 * energy);
      const direction = now.from + aside * RADIANS;
      setWave(waves[index], main * frequency, direction, size);
    });
    CHOP.forEach(([length, aside, size], index) => {
      setWave(
        waves[SWELL.length + index],
        Math.sqrt((GRAVITY * CIRCLE) / length),
        now.windFrom + aside * RADIANS,
        size * clamp(now.wind, 0, 15)
      );
    });
  };

  // The boat has moved so many meters to the east and to the south.
  const step = (seconds, east, south) => {
    for (const wave of waves) {
      const past = wave.east * east + wave.south * south;
      wave.phase = (wave.phase + past - wave.frequency * seconds) % CIRCLE;
    }
    offset[0] = (offset[0] + east) % REPEAT;
    offset[1] = (offset[1] + south) % REPEAT;
    waves.forEach((wave, index) => {
      shape.set([wave.east, wave.south, wave.size, wave.steepness], index * 4);
      phases[index] = wave.phase;
    });
  };

  // The height of the water. The water also moves sideways, so look for what is there now.
  const height = (x, z) => {
    let [fromX, fromZ, result] = [x, z, 0];
    for (let round = 0; round < 3; round++) {
      let [aside, along] = [0, 0];
      result = 0;
      for (const wave of waves) {
        const angle = wave.east * fromX + wave.south * fromZ + wave.phase;
        const number = Math.hypot(wave.east, wave.south);
        const move = (wave.steepness * wave.size * Math.cos(angle)) / number;
        result += wave.size * Math.sin(angle);
        aside += wave.east * move;
        along += wave.south * move;
      }
      [fromX, fromZ] = [x - aside, z - along];
    }
    return result;
  };

  return {
    set,
    step,
    height,
    shape,
    phases,
    offset,
    get wind() {
      return now?.wind ?? 0;
    },
    get windFrom() {
      return now?.windFrom ?? 0;
    },
  };
};

// Where the sun is, from the usual short formula; good to a fraction of a degree.
export const sunDirection = (latitude, longitude, milliseconds) => {
  const days = milliseconds / 86400000 - 10957.5;
  const anomaly = (357.528 + 0.9856003 * days) * RADIANS;
  const along =
    (280.46 +
      0.9856474 * days +
      1.915 * Math.sin(anomaly) +
      0.02 * Math.sin(2 * anomaly)) *
    RADIANS;
  const tilt = 23.439 * RADIANS;
  const ascension = Math.atan2(
    Math.cos(tilt) * Math.sin(along),
    Math.cos(along)
  );
  const declination = Math.asin(Math.sin(tilt) * Math.sin(along));
  const hours = 18.697374558 + 24.06570982441908 * days;
  const angle = (hours * 15 + longitude) * RADIANS - ascension;
  const place = latitude * RADIANS;
  const up =
    Math.sin(place) * Math.sin(declination) +
    Math.cos(place) * Math.cos(declination) * Math.cos(angle);
  const east = -Math.cos(declination) * Math.sin(angle);
  const north =
    Math.cos(place) * Math.sin(declination) -
    Math.sin(place) * Math.cos(declination) * Math.cos(angle);
  return [east, up, -north];
};

// The colors of the light. At night there is a moon, so that there is something to see.
export const describeLight = (sun) => {
  const day = smoothstep(-0.12, 0.2, sun[1]);
  const dusk = Math.exp(-(((sun[1] - 0.02) / 0.09) ** 2));
  const blend = (night, bright) =>
    night.map((value, index) => value + (bright[index] - value) * day);
  const isNight = sun[1] < -0.06;
  const warm = smoothstep(0, 0.35, sun[1]);
  return {
    direction: isNight ? normalize([0.5, 0.55, -0.45]) : normalize(sun),
    color: isNight
      ? [0.16, 0.2, 0.3]
      : [1.5, 0.75 + 0.65 * warm, 0.35 + 0.9 * warm].map(
          (value) => value * smoothstep(-0.06, 0.12, sun[1])
        ),
    zenith: blend([0.012, 0.02, 0.05], [0.08, 0.28, 0.58]),
    horizon: blend([0.035, 0.05, 0.085], [0.5, 0.69, 0.84]).map(
      (value, index) =>
        value * (1 - 0.35 * dusk) + [0.16, 0.06, 0][index] * dusk
    ),
    day,
    // The lights are on from sunset to sunrise.
    isDark: sun[1] < -0.015,
  };
};
