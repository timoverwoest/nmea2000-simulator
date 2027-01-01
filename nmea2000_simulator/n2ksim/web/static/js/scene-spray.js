// The spray of the 3D view: drops which fly from the bow, and off the crests in hard wind.
import { clamp } from "./scene-math.js";
import { DROP_SIZE, MAX_DROPS } from "./scene-render.js";

const GRAVITY = 9.81;
// The lights take the last places.
const MAX_SPRAY = MAX_DROPS - 8;

export const createSpray = () => {
  let drops = [];
  let waiting = 0;
  const data = new Float32Array(MAX_DROPS * DROP_SIZE);

  // The drops lose their speed in the wind, and fall. Everything drifts past the boat.
  const step = (seconds, { bow, aside, ahead, speed, dive, wind, passing }) => {
    for (const drop of drops) {
      const drag = 1 - Math.exp(-seconds * 0.9);
      drop.speed[0] += (wind[0] - drop.speed[0]) * drag;
      drop.speed[1] -= GRAVITY * seconds;
      drop.speed[2] += (wind[1] - drop.speed[2]) * drag;
      drop.place[0] += (drop.speed[0] - passing[0]) * seconds;
      drop.place[1] += drop.speed[1] * seconds;
      drop.place[2] += (drop.speed[2] - passing[1]) * seconds;
      drop.age += seconds;
    }
    drops = drops.filter(
      (drop) => drop.age < drop.life && drop.place[1] > -0.6
    );
    // More spray when the bow comes down into a wave.
    const force =
      clamp((speed - 1.2) / 2.5, 0, 1) * (0.25 + clamp(dive, 0, 2.5));
    waiting = Math.min(waiting + force * 1200 * seconds, 60);
    while (waiting >= 1 && drops.length < MAX_SPRAY) {
      waiting -= 1;
      const side = Math.random() < 0.5 ? -1 : 1;
      const power = (0.5 + Math.random()) * (1.1 + 1.5 * force);
      const back = Math.random() * 1.6;
      // Some of it is mist: large, and hardly visible.
      const isMist = Math.random() < 0.15;
      drops.push({
        place: [
          bow[0] + aside[0] * side * (0.15 + 0.42 * back) - ahead[0] * back,
          0.15 + bow[1] + Math.random() * 0.2,
          bow[2] + aside[1] * side * (0.15 + 0.42 * back) - ahead[1] * back,
        ],
        speed: [
          aside[0] * side * power * 1.3 + ahead[0] * speed * 0.75,
          power * 2.4,
          aside[1] * side * power * 1.3 + ahead[1] * speed * 0.75,
        ],
        size: isMist ? 0.7 : 0.04 + Math.random() ** 3 * 0.14,
        strength: isMist ? 0.22 : 0.8,
        age: 0,
        life: 0.5 + Math.random() * 1.1,
      });
    }
  };

  // Writes the drops and the lights for the renderer; returns how many there are.
  const write = (color, lights) => {
    let count = 0;
    const shade = [...color, 0];
    const add = (place, size, tint) => {
      const at = count * DROP_SIZE;
      data.set(place, at);
      data[at + 3] = size;
      data.set(tint, at + 4);
      count += 1;
    };
    for (const { place, size, strength, age, life } of drops) {
      const part = age / life;
      shade[3] = strength * (1 - part);
      add(place, size * (1 + part), shade);
    }
    for (const { place, tint } of lights) add(place, 0.5, tint);
    return count;
  };
  const clear = () => {
    drops = [];
  };
  return { step, write, clear, data };
};
