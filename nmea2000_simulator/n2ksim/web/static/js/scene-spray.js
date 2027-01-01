// The spray of the 3D view: where the bow cuts the water and where the water leaves the
// stern, and most when they come down into a wave. It is torn mist with fine drops in it,
// which the wind takes along.
import { clamp, mix, smoothstep, steps, transform } from "./scene-math.js";
import { DROP_SIZE, MAX_DROPS } from "./scene-render.js";

const GRAVITY = 9.81;
// The lights take the last places.
const MAX_SPRAY = MAX_DROPS - 8;
// The parts of the hull which throw up water: where they are along it, the speed in m/s from
// which they do so, how much, how far aside and up, and how much of the speed of the boat the
// water gets.
const SOURCES = [
  {
    from: 0,
    to: 0.16,
    start: 1.5,
    amount: 1,
    aside: 1,
    up: 1,
    along: [0.15, 0.45],
  },
  {
    from: 0.8,
    to: 1,
    start: 2,
    amount: 0.6,
    aside: 0.35,
    up: 0.6,
    along: [0.3, 0.8],
  },
];
// How finely to look for the water there.
const STATIONS = 12;
const LEVELS = 14;
// A drop moves so long while the picture is taken, which makes it a short line.
const SHUTTER = 0.022;
// How far below its start a drop has gone into the sea.
const SUNK = 0.4;
// The wave of the boat itself along the hull, the same as in SEA_VERTEX.
const ownWave = (speed, z, half) => {
  const size = speed ** 2 / GRAVITY;
  return (
    0.11 *
    size *
    Math.cos((z + half) / Math.max(size, 0.05)) *
    smoothstep(-1.2, 0.3, z + half) *
    Math.exp(-0.07 * Math.max(z - half, 0))
  );
};
const LAMP = [0, 0, 0, 0];

export const createSpray = ({ lines, waterline }) => {
  let drops = [];
  const waiting = SOURCES.map(() => 0);
  const data = new Float32Array(MAX_DROPS * DROP_SIZE);
  // Those parts of the hull on starboard, from the keel to the deck.
  const hull = SOURCES.map(({ from, to }) =>
    steps(STATIONS).map((part) =>
      steps(LEVELS).map((up) => lines.place(mix(from, to, part), up))
    )
  );

  // Where the water meets this part of the hull; nothing when it is above the water.
  const findWater = ({ model, level, speed }, stations, side) => {
    const station = stations[Math.floor(Math.random() * stations.length)];
    const places = station.map(([x, y, z]) =>
      transform(model, [x * side, y, z])
    );
    const water =
      level(places[0][0], places[0][2]) +
      ownWave(speed, station[0][2], waterline / 2);
    if (places[0][1] > water) return null;
    const above = places.find(([, y]) => y > water) ?? places.at(-1);
    return [above[0], Math.min(above[1], water), above[2]];
  };

  const throwUp = (scene, index, force) => {
    const { aside, ahead, speed } = scene;
    const side = Math.random() < 0.5 ? -1 : 1;
    const place = findWater(scene, hull[index], side);
    if (!place) return;
    const isMist = Math.random() < 0.4;
    const power = mix(0.35, 1, Math.random()) * (isMist ? 0.8 : 1);
    const source = SOURCES[index];
    const out =
      side * power * source.aside * (0.5 + 0.25 * speed + 1.5 * force);
    const along = speed * mix(...source.along, Math.random());
    drops.push({
      place,
      lowest: place[1] - SUNK,
      speed: [
        aside[0] * out + ahead[0] * along,
        power * source.up * (0.8 + 0.35 * speed + 2.6 * force),
        aside[1] * out + ahead[1] * along,
      ],
      isMist,
      size: isMist
        ? mix(0.14, 0.3, Math.random()) * (1 + 0.5 * force)
        : mix(0.004, 0.014, Math.random() ** 2),
      strength: isMist ? mix(0.45, 1, Math.random()) : 0.85,
      seed: Math.random(),
      age: 0,
      life: isMist ? mix(0.4, 1.2, Math.random()) : 1.4,
    });
  };

  // The drops fall, and the wind takes them along: mist at once, and a real drop hardly.
  // Everything drifts past the boat.
  const step = (seconds, scene) => {
    const { speed, dive, wind, passing } = scene;
    for (const drop of drops) {
      const drag = 1 - Math.exp(-seconds * (drop.isMist ? 2.2 : 0.35));
      drop.speed[0] += (wind[0] - drop.speed[0]) * drag;
      drop.speed[1] -= drop.speed[1] * drag + GRAVITY * seconds;
      drop.speed[2] += (wind[1] - drop.speed[2]) * drag;
      drop.place[0] += (drop.speed[0] - passing[0]) * seconds;
      drop.place[1] += drop.speed[1] * seconds;
      drop.place[2] += (drop.speed[2] - passing[1]) * seconds;
      drop.age += seconds;
    }
    drops = drops.filter(
      (drop) => drop.age < drop.life && drop.place[1] > drop.lowest
    );
    // A little all the time, and a burst when that end of the boat comes down.
    SOURCES.forEach(({ start, amount }, index) => {
      const force = clamp(dive[index] - 0.2, 0, 1.8);
      const part = amount * clamp((speed - start) / 2.5, 0, 1);
      waiting[index] += part * (0.12 + force) * 1000 * seconds;
      waiting[index] = Math.min(waiting[index], 60);
      while (waiting[index] >= 1 && drops.length < MAX_SPRAY) {
        waiting[index] -= 1;
        throwUp(scene, index, force);
      }
    });
    for (const drop of drops) {
      drop.motion = [
        (drop.speed[0] - passing[0]) * SHUTTER,
        drop.speed[1] * SHUTTER,
        (drop.speed[2] - passing[1]) * SHUTTER,
      ];
    }
  };

  // Writes the drops and the lights for the renderer; returns how many there are.
  const write = (lights) => {
    let count = 0;
    const add = (place, size, tint, rest) => {
      const at = count * DROP_SIZE;
      data.set(place, at);
      data[at + 3] = size;
      data.set(tint, at + 4);
      data.set(rest, at + 8);
      count += 1;
    };
    for (const drop of drops) {
      const part = drop.age / drop.life;
      const { isMist, seed, strength } = drop;
      // Mist spreads, and becomes thinner until nothing is left.
      const size = drop.size * (isMist ? 1 + 2.4 * part : 1);
      const left = isMist ? Math.min(1, part * 8) * (1 - part) : 1;
      // The third number is how far the mist is torn.
      add(
        drop.place,
        size,
        [1, 1, part, strength * left],
        [...drop.motion, isMist ? 1 + seed : -1]
      );
    }
    for (const { place, tint } of lights) add(place, 0.25, tint, LAMP);
    return count;
  };
  const clear = () => {
    drops = [];
    waiting.fill(0);
  };
  return { step, write, clear, data };
};
