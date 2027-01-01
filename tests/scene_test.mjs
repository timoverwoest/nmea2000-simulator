// Tests of the calculations behind the 3D view. They need no browser and no packages, so
// Node and the JavaScript engine of macOS can both run them; see test_scene.py.
import { createCamera } from "../nmea2000_simulator/n2ksim/web/static/js/scene-camera.js";
import { RADIANS, attitude, transform, turn } from "../nmea2000_simulator/n2ksim/web/static/js/scene-math.js";
import { createMotion } from "../nmea2000_simulator/n2ksim/web/static/js/scene-motion.js";
import { createSails, trim } from "../nmea2000_simulator/n2ksim/web/static/js/scene-sails.js";
import { createSea, describeLight, describeSea, sunDirection } from "../nmea2000_simulator/n2ksim/web/static/js/scene-sea.js";
import { createSpray } from "../nmea2000_simulator/n2ksim/web/static/js/scene-spray.js";
import { MAX_DROPS } from "../nmea2000_simulator/n2ksim/web/static/js/scene-render.js";
import { VERTEX_SIZE, buildYacht, lightsOn, planYacht } from "../nmea2000_simulator/n2ksim/web/static/js/scene-yacht.js";

const check = (condition, text) => {
  if (!condition) throw new Error(text);
};
const near = (value, wanted, margin, text) =>
  check(Math.abs(value - wanted) <= margin, `${text}: ${value}, not ${wanted}`);

const FIRST = {
  length: 10.68, waterline: 9.23, beam: 3.45, draft: 2.2, displacement: 5870,
  sail_area: 77.4, sensor_height: 16.5,
};
// Also the smallest and the largest values which the page accepts, and odd combinations.
const DESIGNS = [
  FIRST,
  { length: 4, waterline: 3, beam: 1, draft: 0.3, displacement: 200, sail_area: 5, sensor_height: 2 },
  { length: 40, waterline: 40, beam: 15, draft: 8, displacement: 100000, sail_area: 1000, sensor_height: 60 },
  { length: 4, waterline: 40, beam: 15, draft: 0.3, displacement: 100000, sail_area: 1000, sensor_height: 2 },
  { length: 40, waterline: 36, beam: 8, draft: 5, displacement: 95000, sail_area: 900, sensor_height: 2 },
  { length: 40, waterline: 3, beam: 1, draft: 8, displacement: 200, sail_area: 5, sensor_height: 60 },
];
const BOAT = {
  activity: "sailing", heading: 90, heel: 20, rudder: 0, leeway: 3, speed_water: 6,
  wind_speed_apparent: 15, wind_angle_apparent: 315, wind_speed_true: 12,
  wind_angle_true: 300, wave_height: 1.5, wave_period: 6, wave_direction: 270,
};
const status = (changes = {}, controls = { scenario: "sailing" }) => ({
  boat: { ...BOAT, ...changes }, controls,
});

const range = (parts, axis) => {
  let [low, high] = [Infinity, -Infinity];
  for (const { vertices } of parts) {
    for (let at = axis; at < vertices.length; at += VERTEX_SIZE) {
      low = Math.min(low, vertices[at]);
      high = Math.max(high, vertices[at]);
    }
  }
  return [low, high];
};

const tests = {
  "directions: a boat which heels to starboard leans over its starboard side": () => {
    const north = transform(attitude(0, 0, 0, 20 * RADIANS), [0, 10, 0]);
    check(north[0] > 3 && north[1] > 9, "the mast leans to the east");
    const east = transform(attitude(0, 90 * RADIANS, 0, 0), [0, 0, -5]);
    near(east[0], 5, 1e-4, "the bow points to the east");
    check(transform(attitude(0, 0, 0.2, 0), [0, 0, -5])[1] > 0.9, "the bow goes up");
    near(turn(350 * RADIANS, 10 * RADIANS), 20 * RADIANS, 1e-9, "past north");
  },
  "the yacht has the dimensions of the user": () => {
    const parts = buildYacht(planYacht(FIRST));
    const all = [parts.fixed, parts.rudder];
    const [stern, height] = [range(all, 2), range(all, 1)];
    near(stern[1] - stern[0], FIRST.length, 0.4, "length");
    near(height[0], -FIRST.draft, 0.02, "draft");
    near(height[1], FIRST.sensor_height - 0.4, 0.05, "mast");
    const beam = range([parts.fixed], 0);
    check(beam[1] - beam[0] >= FIRST.beam * 0.97, "beam");
    check(beam[1] - beam[0] <= FIRST.beam * 1.05, "beam");
  },
  "every yacht can be drawn": () => {
    for (const design of DESIGNS) {
      const plan = planYacht(design);
      check(plan.main.head > plan.main.tack + 0.5, "the sail is above the boom");
      check(plan.mast.hounds > plan.jib.tack, "the foresail is above the deck");
      const sails = createSails(plan);
      sails.update({ side: 1, mainAngle: 1, jibAngle: 0.5, flap: 1, reef: 1, hoist: 1, time: 3 });
      const { lights, ...parts } = buildYacht(plan);
      for (const part of [...Object.values(parts), sails]) {
        check(part.vertices.every(Number.isFinite), `number in ${design.length}`);
        const count = part.vertices.length / VERTEX_SIZE;
        check(part.indices.every((index) => index < count), "index");
      }
      check(lights.flat().every(Number.isFinite), "lights");
    }
  },
  "the sails are on the other side than the wind": () => {
    for (const [angle, side] of [[40, -1], [-40, 1], [170, -1], [-170, 1]]) {
      near(trim(angle * RADIANS, 12).side, side, 0, `wind from ${angle}`);
    }
    check(trim(0.6, 12).main < trim(2.5, 12).main, "eased before the wind");
    check(trim(0.05, 12).flap === 1 && trim(0.8, 12).flap === 0, "flapping");
    check(trim(0.8, 35).reef < trim(0.8, 10).reef, "reefed");
    const sails = createSails(planYacht(FIRST));
    const where = (side) => {
      const data = sails.update({ side, mainAngle: 1, jibAngle: 0.5, flap: 0, reef: 1, hoist: 1, time: 0 });
      return range([{ vertices: data }], 0);
    };
    check(where(1)[1] > 2 && where(1)[0] > -0.3, "to starboard");
    check(where(-1)[0] < -2 && where(-1)[1] < 0.3, "to port");
  },
  "both tacks are each other's mirror image": () => {
    for (const degrees of [30, 45, 90, 170]) {
      const [a, b] = [degrees, 360 - degrees].map((angle) => trim(angle * RADIANS, 15));
      for (const key of ["main", "jib", "flap", "reef"]) near(a[key], b[key], 1e-9, `${key} at ${degrees}`);
      check(a.side === -b.side, "side");
    }
    const sails = createSails(planYacht(FIRST));
    for (const angle of [0.2, 0.8, 1.35]) {
      const [port, starboard] = [-1, 1].map((side) =>
        sails.update({ side, mainAngle: angle, jibAngle: angle, flap: 0, reef: 1, hoist: 1, time: 0 }).slice()
      );
      for (let at = 0; at < port.length; at += VERTEX_SIZE) {
        near(port[at], -starboard[at], 1e-5, "across");
        near(port[at + 2], starboard[at + 2], 1e-5, "along");
      }
    }
  },
  "the boom follows the wind of the server on every tack": () => {
    const [plan, sea, motion] = [planYacht(FIRST), createSea(), createMotion()];
    sea.set(describeSea(status()), 0);
    sea.step(0, 0, 0);
    const settle = (angle) => {
      motion.update(status({ wind_angle_apparent: angle }));
      for (let frame = 0; frame < 900; frame++) motion.step(1 / 60, sea, plan);
      return motion.now.main / RADIANS;
    };
    near(settle(315), 16.5, 0.2, "close to the wind, from port");
    near(settle(45), 16.5, 0.2, "close to the wind, from starboard");
    near(settle(190), 78, 0.2, "before the wind");
    near(settle(170), 78, 0.2, "after the gybe");
    near(settle(45), 16.5, 0.2, "close to the wind again");
    settle(350);
    check(motion.now.flap > 0.95, "flapping with the wind from port");
  },
  "the camera moves without jumps and stays out of the surface": () => {
    const listeners = {};
    const camera = createCamera(
      { addEventListener: (name, listener) => { listeners[name] = listener; } },
      FIRST.length
    );
    const [plan, sea] = [planYacht(FIRST), createSea()];
    sea.set(describeSea(status({ wave_height: 0.01, wind_speed_true: 0 })), 0);
    sea.step(0, 0, 0);
    let last = camera.look(0, 0, plan, sea);
    const press = (key) => listeners.keydown({ key, preventDefault: () => {} });
    press("ArrowDown");
    check(camera.isMoving, "moving");
    for (let frame = 0; frame < 400; frame++) {
      // A key which is held down.
      if (frame % 6 === 0 && frame < 70) press("ArrowDown");
      const next = camera.look(1 / 60, 0, plan, sea);
      check(Math.abs(next.target[1] - last.target[1]) < 0.8, "target");
      check(Math.abs(next.eye[1]) > 0.25, "out of the surface");
      last = next;
    }
    check(last.eye[1] < -1 && !camera.isMoving, "below the water, and still");
    // High waves do not pull it out of the water and back, also just below the surface.
    press("Home");
    for (let count = 0; count < 4; count++) press("ArrowDown");
    for (let frame = 0; frame < 240; frame++) camera.look(1 / 60, 0, plan, sea);
    sea.set(describeSea(status({ wave_height: 3 })), 1000);
    for (let wave = 0; camera.look(1 / 30, 0, plan, sea).eye[1] > 0; wave++) {
      check(wave < 1800, "a wave passes over it");
      sea.step(1 / 30, 0, 0);
    }
    for (let frame = 0; frame < 1800; frame++) {
      sea.step(1 / 30, 0, 0);
      check(camera.look(1 / 30, 0, plan, sea).eye[1] < 0, "stays below");
    }
    press("Home");
    for (let frame = 0; frame < 240; frame++) last = camera.look(1 / 60, 0, plan, sea);
    check(last.eye[1] > 5, "back");
  },
  "the sails have about the area of the user": () => {
    const sails = createSails(planYacht(FIRST));
    const data = sails.update({ side: 1, mainAngle: 0.3, jibAngle: 0.3, flap: 0, reef: 1, hoist: 1, time: 0 });
    const place = (index) => data.subarray(index * VERTEX_SIZE, index * VERTEX_SIZE + 3);
    let area = 0;
    for (let at = 0; at < sails.indices.length; at += 3) {
      const [a, b, c] = [0, 1, 2].map((next) => place(sails.indices[at + next]));
      const [p, q] = [b, c].map((to) => [to[0] - a[0], to[1] - a[1], to[2] - a[2]]);
      area += Math.hypot(p[1] * q[2] - p[2] * q[1], p[2] * q[0] - p[0] * q[2], p[0] * q[1] - p[1] * q[0]) / 2;
    }
    near(area, FIRST.sail_area, FIRST.sail_area * 0.12, "area");
  },
  "the waves pass while the boat sails": () => {
    const sea = createSea();
    sea.set(describeSea(status()), 0);
    sea.step(0, 0, 0);
    const before = sea.height(7, -3);
    sea.step(0, 7, -3);
    near(sea.height(0, 0), before, 1e-3, "the same wave after sailing to it");
    for (let day = 0; day < 20000; day++) sea.step(4, 12, 9);
    check(Number.isFinite(sea.height(0, 0)), "finite after a day");
    check(sea.offset.every((value) => Math.abs(value) < 512), "offset");
  },
  "the waves have the height of the simulation, and go with their direction": () => {
    const sea = createSea();
    sea.set(describeSea(status({ wave_height: 2, wind_speed_true: 0 })), 0);
    let [sum, count] = [0, 0];
    for (let moment = 0; moment < 4000; moment++) {
      sea.step(0.37, 0, 0);
      sum += sea.height(0, 0) ** 2;
      count += 1;
    }
    near(4 * Math.sqrt(sum / count), 2, 0.3, "significant height");
    // From the west, so to the east.
    check(sea.shape[0] > 0 && Math.abs(sea.shape[1]) < 1e-6, "direction");
  },
  "without real waves, they follow from the wind": () => {
    const unknown = { wave_height: null, wave_period: null, wave_direction: null };
    const calm = describeSea(status({ ...unknown, wind_speed_true: 4 }));
    const storm = describeSea(status({ ...unknown, wind_speed_true: 60 }));
    check(calm.height < 0.2 && storm.height === 5, "height");
    near(turn(calm.from, 30 * RADIANS), 0, 1e-9, "from the wind");
    const real = describeSea(status({ wave_direction: null }));
    check(real.height === 1.5 && Number.isFinite(real.from), "only the direction is unknown");
    const harbor = describeSea(status({ activity: "moored" }, { scenario: "moored" }));
    check(harbor.height < 0.3, "sheltered");
  },
  "the sun is where it should be": () => {
    const noon = Date.UTC(2026, 2, 20, 12, 7);
    near(sunDirection(0, 0, noon)[1], 1, 0.01, "above the equator");
    const summer = sunDirection(54, 8, Date.UTC(2026, 5, 21, 11, 30));
    near(Math.asin(summer[1]) / RADIANS, 59.4, 0.5, "in summer");
    check(summer[2] > 0, "in the south");
    check(sunDirection(54, 8, Date.UTC(2026, 5, 21, 5))[0] > 0, "in the east");
    check(sunDirection(54, 8, Date.UTC(2026, 11, 21, 23))[1] < -0.5, "at night");
    const night = describeLight(sunDirection(54, 8, Date.UTC(2026, 11, 21, 23)));
    check(night.day === 0 && night.direction[1] > 0, "moon");
  },
  "the movement between two messages is smooth": () => {
    const plan = planYacht(FIRST);
    const sea = createSea();
    const motion = createMotion();
    motion.update(status({ heading: 350 }));
    sea.set(describeSea(status()), 0);
    sea.step(0, 0, 0);
    motion.update(status({ heading: 10, wind_angle_apparent: 45, heel: -20 }));
    let last = { ...motion.now };
    for (let frame = 0; frame < 600; frame++) {
      sea.step(1 / 60, 0.05, 0);
      motion.step(1 / 60, sea, plan);
      const { now } = motion;
      check(Math.abs(turn(last.heading, now.heading)) < 1 * RADIANS, "heading");
      check(Math.abs(now.heave - last.heave) < 0.1, "heave");
      check(Math.abs(now.side - last.side) < 0.06, "sails");
      last = { ...now };
    }
    near(turn(last.heading, 10 * RADIANS), 0, 0.01, "past north");
    near(last.side, -1, 0.01, "on the other tack");
    motion.update(status({ activity: "anchored" }));
    for (let frame = 0; frame < 600; frame++) motion.step(1 / 60, sea, plan);
    check(motion.now.hoist === 0, "the sails are lowered");
  },
  "the spray stays within its memory": () => {
    const spray = createSpray();
    const force = {
      bow: [0, 0, -5], aside: [1, 0], ahead: [0, -1], speed: 12, dive: 9,
      wind: [20, 0], passing: [0, -12],
    };
    const lights = Array.from({ length: 5 }, () => ({ place: [0, 0, 0], tint: [1, 1, 1, 1] }));
    let most = 0;
    for (let frame = 0; frame < 900; frame++) {
      spray.step(1 / 60, force);
      most = Math.max(most, spray.write([1, 1, 1], lights));
    }
    check(most > 50 && most <= MAX_DROPS, `drops: ${most}`);
    check(spray.data.every(Number.isFinite), "numbers");
    spray.clear();
    check(spray.write([1, 1, 1], []) === 0, "cleared");
  },
  "the lights follow the rules": () => {
    const shown = (activity, degrees) =>
      lightsOn(activity, degrees * RADIANS).map((light) => (light ? 1 : 0)).join("");
    check(shown("sailing", -45) === "10000", "port");
    check(shown("sailing", 45) === "01000", "starboard");
    check(shown("sailing", 0) === "11000", "ahead");
    check(shown("motoring", 170) === "00100", "stern");
    check(shown("motoring", 45) === "01010", "masthead");
    check(shown("anchored", 170) === "00001", "anchor");
    check(shown("moored", 0) === "00000", "harbor");
  },
};

const say = globalThis.print ?? globalThis.console.log;
for (const [name, run] of Object.entries(tests)) {
  try {
    run();
  } catch (error) {
    throw new Error(`${name}: ${error.message}`);
  }
  say(`ok ${name}`);
}
say(`${Object.keys(tests).length} passed`);
