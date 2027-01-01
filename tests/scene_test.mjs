// Tests of the calculations behind the 3D view. They need no browser and no packages, so
// Node and the JavaScript engine of macOS can both run them; see test_scene.py.
import { createCamera } from "../nmea2000_simulator/n2ksim/web/static/js/scene-camera.js";
import { RADIANS, attitude, curve, transform, turn } from "../nmea2000_simulator/n2ksim/web/static/js/scene-math.js";
import { createMotion } from "../nmea2000_simulator/n2ksim/web/static/js/scene-motion.js";
import { createSails, trim } from "../nmea2000_simulator/n2ksim/web/static/js/scene-sails.js";
import { createSea, describeLight, describeSea, sunDirection } from "../nmea2000_simulator/n2ksim/web/static/js/scene-sea.js";
import { createSpray } from "../nmea2000_simulator/n2ksim/web/static/js/scene-spray.js";
import { DROP_SIZE, MAX_DROPS } from "../nmea2000_simulator/n2ksim/web/static/js/scene-render.js";
import SHAPE from "../nmea2000_simulator/n2ksim/data/example_shape.json" with { type: "json" };
import { findProblem, outlines, parse } from "../nmea2000_simulator/n2ksim/web/static/js/shape-lines.js";
import { foilRows } from "../nmea2000_simulator/n2ksim/web/static/js/scene-hull.js";
import { VERTEX_SIZE } from "../nmea2000_simulator/n2ksim/web/static/js/scene-mesh.js";
import { buildYacht, lightsOn, planYacht } from "../nmea2000_simulator/n2ksim/web/static/js/scene-yacht.js";

const check = (condition, text) => {
  if (!condition) throw new Error(text);
};
const near = (value, wanted, margin, text) =>
  check(Math.abs(value - wanted) <= margin, `${text}: ${value}, not ${wanted}`);

const FIRST = {
  length: 10.68, waterline: 9.23, beam: 3.45, draft: 2.2, displacement: 5870,
  sail_area: 78.5, sensor_height: 17.2, helm: "tiller",
};
// Also the smallest and the largest values which the page accepts, and odd combinations.
const DESIGNS = [
  FIRST,
  { ...FIRST, helm: "wheel" },
  { length: 4, waterline: 3, beam: 1, draft: 0.3, displacement: 200, sail_area: 5, sensor_height: 2 },
  { length: 40, waterline: 40, beam: 15, draft: 8, displacement: 100000, sail_area: 1000, sensor_height: 60 },
  { length: 4, waterline: 40, beam: 15, draft: 0.3, displacement: 100000, sail_area: 1000, sensor_height: 2 },
  { length: 40, waterline: 36, beam: 8, draft: 5, displacement: 95000, sail_area: 900, sensor_height: 2 },
  { length: 40, waterline: 3, beam: 1, draft: 8, displacement: 200, sail_area: 5, sensor_height: 60 },
];
// The usual shape, an old yacht without a cabin, and what the server just accepts.
const SHAPES = [
  {},
  {
    stem: [[0, 20], [12, 0]], transom: -15, drive: "shaft", propeller: 88,
    bottom: [[20, 0], [45, -10], [80, 0], [100, 9]], rudder_stock: 84, mast_rake: -5,
    keel: [[20, 25, 86, 8], [100, 45, 84, 12]], rudder: [[10, 84, 91, 9], [90, 84, 90, 9]],
    cabin: [], windows: [], hull_windows: [], spreaders: [],
  },
  {
    sheer: [[0, 2], [100, 2]], bottom: [[0, 30], [100, 30]], stem: [[39, 40], [40, 40]],
    deck: [[0, 0], [1, 0]], transom: 20, mast: 70, boom_length: 70, boom_height: 5,
    keel: [[0, 0, 1, 1], [100, 99, 100, 60]], drive: "none", forestay: 50,
    cockpit_start: 97, cockpit_end: 99, cabin: [[99, 20]], windows: [[0, 100]],
  },
  {
    sheer: [[0, 40], [100, 40]], bottom: [[0, -30], [100, -30]], transom: -20, mast: 10,
    stem: [[0, 0], [40, 0]], forestay: 50, cockpit_start: 23, cockpit_end: 25, boom_height: 60, rudder_stock: 50, propeller: 40,
  },
];
const draw = (design, shape = {}) => planYacht({ design, shape: { ...SHAPE, ...shape } });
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
    const parts = buildYacht(draw(FIRST));
    const all = [parts.fixed, parts.rudder];
    const [stern, height] = [range(all, 2), range(all, 1)];
    near(stern[1] - stern[0], FIRST.length, 0.4, "length");
    near(height[0], -FIRST.draft, 0.02, "draft");
    near(height[1], FIRST.sensor_height - 0.4, 0.05, "mast");
    const beam = range([parts.fixed], 0);
    check(beam[1] - beam[0] >= FIRST.beam * 0.97, "beam");
    check(beam[1] - beam[0] <= FIRST.beam * 1.05, "beam");
  },
  "the hull and the keel are those of the builder": () => {
    const plan = draw(FIRST);
    near(plan.lines.bottom(0), -0.44, 0.02, "depth of the body");
    near(plan.main.head - plan.main.tack, 13.85, 0.15, "luff of the mainsail");
    near(plan.main.foot, 4.75, 0.15, "foot of the mainsail");
    near(plan.mast.at(plan.freeboard) - plan.jib.bow, 3.97, 0.15, "foretriangle");
    const { lines } = plan;
    const COUNT = 120;
    let volume = 0;
    for (let a = 0; a < COUNT; a++) {
      const places = Array.from({ length: COUNT + 1 }, (_, b) => lines.place((a + 0.5) / COUNT, b / COUNT));
      let area = 0;
      for (let b = 1; b <= COUNT; b++) {
        const [low, high] = [places[b - 1], places[b]];
        area += (low[0] + high[0]) * Math.max(0, Math.min(high[1], 0) - Math.min(low[1], 0));
      }
      const [from, to] = [a, a + 1].map((edge) => lines.place(edge / COUNT, 0.3)[2]);
      volume += area * (to - from);
    }
    // The keel and the rudder carry the rest of the weight.
    near(volume, FIRST.displacement / 1025 - 0.18, 0.35, "volume of the hull");
    const rows = foilRows(plan, SHAPE.keel, lines);
    const section = ({ front, back, half }) => 2 * half * (back - front) * 0.693;
    const lead = rows.slice(1).reduce((sum, row, index) =>
      sum + ((section(row) + section(rows[index])) / 2) * (rows[index].y - row.y), 0) * 11340;
    near(lead, 1745, 90, "lead in the keel");
  },
  "the helmsman sits to windward and holds the tiller": () => {
    const plan = draw(FIRST);
    const parts = buildYacht(plan);
    const where = (side, rudder = 0, activity = "sailing") =>
      Object.fromEntries(parts.follow({ side, rudder, main: 0.3, activity }));
    check(where(1).crew[12] < -0.5 && where(-1).crew[12] > 0.5, "the high side");
    // The extension begins at the tip of the tiller, wherever that is.
    const tip = transform(where(1, 0.4).extension, [0, 0, 0]);
    const straight = transform(where(1, 0).extension, [0, 0, 0]);
    near(straight[0], 0, 1e-6, "amidships");
    check(Math.abs(tip[0]) > 0.3, "moves with the rudder");
    const bar = range([parts.rudder], 2);
    near(bar[0], straight[2], 0.05, "the tiller is part of the rudder");
    check(!where(1, 0, "anchored").crew, "nobody steers at anchor");
    const wheel = buildYacht(draw({ ...FIRST, helm: "wheel" }));
    check(range([wheel.rudder], 1)[1] < 0.5, "no tiller with a wheel");
    check(wheel.follow({ side: 1, rudder: 0, main: 0, activity: "sailing" }).every(([name]) => name !== "extension"), "no extension");
  },
  "a smooth line stays between the numbers of its table": () => {
    const table = [[0, 0], [40, 100], [80, 100], [96, 80]];
    for (let place = 0; place <= 100; place += 0.5) {
      const value = curve(table, place);
      check(value >= -1e-9 && value <= 100 + 1e-9, `${value} at ${place}`);
    }
    near(curve(table, 60), 100, 1e-9, "flat between two equal numbers");
    for (const [place, value] of table) near(curve(table, place), value, 1e-9, "through it");
  },
  "a stern which leans aft keeps its lines, also in the sketch": () => {
    for (const transom of [-15, -5, 0, 5, 15]) {
      const shape = {
        ...SHAPE, transom, stem: [[0, 10], [12, 0]],
        bottom: [[10, 0], [45, -6], [75, -1], [100, 5]],
      };
      const plan = draw(FIRST, shape);
      const { lines } = plan;
      for (const part of [0.3, 0.6, 0.85, 1]) {
        const [, y, z] = lines.place(part, 0);
        near(y, lines.bottom(z), 0.02, `lowest line, transom ${transom}`);
      }
      const end = Math.max(...Array.from({ length: 11 }, (_, up) => lines.place(1, up / 10)[2]));
      near(end, FIRST.length / 2, 0.01, "length");
      const { hull } = outlines({ design: FIRST, shape });
      near(Math.max(...hull.map(([along]) => along)), 100, 1e-9, "length of the sketch");
      const [, y, z] = lines.place(1, 0);
      const corner = hull.find(([along]) => Math.abs((along / 100 - 0.5) * FIRST.length - z) < 0.01);
      near((-corner[1] / 100) * FIRST.length, y, 0.02, "corner of the sketch");
      const [root] = foilRows(plan, shape.rudder, lines);
      check(root.y > lines.bottom((root.front + root.back) / 2), "the rudder begins in the hull");
    }
  },
  "there is no cabin outside its table": () => {
    const at = (cabin, place) => {
      const { vertices } = buildYacht(draw(FIRST, { cabin, windows: [] })).fixed;
      let high = -Infinity;
      for (let index = 0; index < vertices.length; index += VERTEX_SIZE) {
        const [x, y, z] = vertices.slice(index, index + 3);
        const isNear = Math.abs(z - (place / 100 - 0.5) * FIRST.length) < 0.3;
        if (Math.abs(x) < 0.01 && isNear && y < 1.75) high = Math.max(high, y);
      }
      return high;
    };
    near(at([[30, 3], [65, 5]], 10), at([], 10), 0.01, "ahead of the cabin");
    near(at([[30, 3], [65, 5]], 80), at([], 80), 0.01, "behind the cabin");
    check(at([[30, 3], [65, 5]], 50) > at([], 50) + 0.2, "the cabin itself");
  },
  "the tables are read as people write them, and checked as on the server": () => {
    const limit = { columns: [[0, 100], [0, 50], [0, 50]], least: 2, most: 3, span: 1 };
    const problem = (text) => findProblem(parse(text), limit)?.[0] ?? null;
    check(JSON.stringify(parse("0  1,5 2\n\n 10;3 ; 4;\n")) === "[[0,1.5,2],[10,3,4]]", "numbers");
    check(problem("0 1 2\n10 3 4") === null, "good");
    check(problem("0 1 2") === "shape_rows", "too few rows");
    check(problem("0 1 2\n10 3;") === "shape_rows", "a missing number");
    check(problem("0 1 2\n10;;4") === "shape_rows", "an empty number");
    check(problem("0 1 2\n10 x 4") === "shape_rows", "no number");
    check(problem("0 1 2\n101 3 4") === "shape_outside", "too large");
    check(problem("5 1 2\n5 3 4") === "shape_order", "order");
    check(problem("0 1 2\n10 4 4") === "shape_ends", "ends before it starts");
  },
  "every yacht can be drawn": () => {
    const all = DESIGNS.flatMap((design) => SHAPES.map((shape) => [design, shape]));
    for (const [design, shape] of all) {
      const plan = draw(design, shape);
      check(plan.main.head > plan.main.tack + 0.5, "the sail is above the boom");
      check(plan.mast.hounds > plan.jib.tack, "the foresail is above the deck");
      const lines = outlines({ design, shape: plan.shape });
      check(Object.values(lines).flat(2).every(Number.isFinite), "sketch");
      const sails = createSails(plan);
      sails.update({ side: 1, mainAngle: 1, jibAngle: 0.5, flap: 1, reef: 1, hoist: 1, time: 3 });
      const { lights, follow, ...parts } = buildYacht(plan);
      for (const part of [...Object.values(parts), sails]) {
        check(part.vertices.every(Number.isFinite), `number in ${design.length}`);
        const count = part.vertices.length / VERTEX_SIZE;
        check(part.indices.every((index) => index < count), "index");
      }
      check(lights.flat().every(Number.isFinite), "lights");
      for (const side of [-1, -0.2, 0, 1]) {
        for (const [name, move] of follow({ side, rudder: 0.3, main: 1, activity: "sailing" })) {
          check(parts[name], name);
          check(move === null || move.every(Number.isFinite), `${name} in ${design.length}`);
        }
      }
    }
  },
  "the sails are on the other side than the wind": () => {
    for (const [angle, side] of [[40, -1], [-40, 1], [170, -1], [-170, 1]]) {
      near(trim(angle * RADIANS, 12).side, side, 0, `wind from ${angle}`);
    }
    check(trim(0.6, 12).main < trim(2.5, 12).main, "eased before the wind");
    check(trim(0.05, 12).flap === 1 && trim(0.8, 12).flap === 0, "flapping");
    check(trim(0.8, 35).reef < trim(0.8, 10).reef, "reefed");
    const sails = createSails(draw(FIRST));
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
    const sails = createSails(draw(FIRST));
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
    const [plan, sea, motion] = [draw(FIRST), createSea(), createMotion()];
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
    const [plan, sea] = [draw(FIRST), createSea()];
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
    // The button goes below the water, also when the view is almost level.
    for (let count = 0; count < 3; count++) press("ArrowDown");
    for (const [isUnder, text] of [[true, "under"], [false, "and back"]]) {
      camera.dive();
      for (let frame = 0; frame < 240; frame++) last = camera.look(1 / 60, 0, plan, sea);
      check(last.eye[1] < 0 === isUnder, text);
    }
  },
  "the sails have about the area of the user": () => {
    const sails = createSails(draw(FIRST));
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
    const plan = draw(FIRST);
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
    const spray = createSpray(planYacht({ design: FIRST, shape: SHAPE }));
    const force = {
      model: attitude(0, 0, 0, 0), level: () => 0, aside: [1, 0], ahead: [0, -1],
      speed: 12, dive: [9, 9], wind: [20, 0], passing: [0, -12],
    };
    const lights = Array.from({ length: 5 }, () => ({ place: [0, 0, 0], tint: [1, 1, 1, 1] }));
    let most = 0;
    for (let frame = 0; frame < 900; frame++) {
      spray.step(1 / 60, force);
      most = Math.max(most, spray.write(lights));
    }
    check(most > 50 && most <= MAX_DROPS, `drops: ${most}`);
    check(spray.data.every(Number.isFinite), "numbers");
    spray.clear();
    check(spray.write([]) === 0, "cleared");
  },
  "the spray comes from where the water meets the hull": () => {
    const spraying = (change, frames = 1) => {
      const spray = createSpray(planYacht({ design: FIRST, shape: SHAPE }));
      for (let frame = 0; frame < frames; frame++) {
        spray.step(1 / 60, {
          model: attitude(0, 0, 0, 0), level: () => 0, aside: [1, 0], ahead: [0, -1],
          speed: 3.5, dive: [1.5, 0], wind: [0, 0], passing: [0, -3.5], ...change,
        });
      }
      const count = spray.write([]);
      return Array.from({ length: count }, (_, index) =>
        spray.data.slice(index * DROP_SIZE, index * DROP_SIZE + 3)
      );
    };
    for (const heel of [0, 20 * RADIANS, -20 * RADIANS]) {
      const places = spraying({ model: attitude(0, 0, 0, heel) });
      check(places.length > 5, "a burst at the bow");
      for (const [x, y, z] of places) {
        check(Math.abs(x) < FIRST.beam / 2 && z < -2, `at the bow: ${x} ${z}`);
        check(Math.abs(y) < 0.3, `at the water: ${y}`);
      }
    }
    const aft = spraying({ dive: [0, 1.5] }, 10).filter(([, , z]) => z > 2);
    check(aft.length > 5, "a burst at the stern");
    // Also with the stern in a trough, where the water is lower than at the bow.
    const counts = [0, -1].map((low) => {
      const places = spraying({ dive: [0, 1.5], level: (x, z) => (z > 0 ? low : 0),
        model: attitude(low / 2, 0, -low / FIRST.waterline, 0) }, 60);
      return places.filter(([, , z]) => z > 2).length;
    });
    check(counts[1] > 0.5 * counts[0], `in a trough: ${counts}`);
    check(spraying({ speed: 1 }, 60).length === 0, "nothing when the boat is slow");
    check(spraying({ level: () => -5 }, 60).length === 0, "nothing above the water");
  },
  "the lights are drawn as round lights, also with a lot of spray": () => {
    const spray = createSpray(planYacht({ design: FIRST, shape: SHAPE }));
    const scene = {
      model: attitude(0, 0, 0, 0), level: () => 0, aside: [1, 0], ahead: [0, -1],
      speed: 12, dive: [9, 9], wind: [0, 0], passing: [0, -12],
    };
    for (let frame = 0; frame < 120; frame++) spray.step(1 / 60, scene);
    const count = spray.write([{ place: [1, 2, 3], tint: [1, 0, 0, 1] }]);
    const light = [...spray.data.slice((count - 1) * DROP_SIZE, count * DROP_SIZE)];
    check(light.join() === "1,2,3,0.25,1,0,0,1,0,0,0,0", `light: ${light}`);
  },
  "the bow and the stern each come down in their own time": () => {
    // The water sinks at one end only.
    for (const [end, falls, rests] of [[-1, "sinking", "settling"], [1, "settling", "sinking"]]) {
      const motion = createMotion();
      motion.update(status({ heading: 0 }));
      const plan = planYacht({ design: FIRST, shape: SHAPE });
      let low = 0;
      const sea = { height: (x, z) => (Math.sign(z) === end ? low : 0) };
      for (let frame = 0; frame < 30; frame++) {
        low -= 0.02;
        motion.step(1 / 60, sea, plan);
      }
      check(motion.now[falls] > 0.2, `${falls}: ${motion.now[falls]}`);
      check(motion.now[falls] > 2 * motion.now[rests], `${rests}: ${motion.now[rests]}`);
    }
  },
  "the lights follow the rules": () => {
    const shown = (activity, degrees, length = 25) =>
      lightsOn(activity, degrees * RADIANS, length).map((light) => (light ? 1 : 0)).join("");
    check(shown("sailing", -45) === "10000", "port");
    check(shown("sailing", 45) === "01000", "starboard");
    check(shown("sailing", 0) === "11000", "ahead");
    // A smaller yacht under sail has one light at the top of the mast.
    const top = (degrees) => {
      check(shown("sailing", degrees, 10.68) === "00001", `top at ${degrees}`);
      return lightsOn("sailing", degrees * RADIANS, 10.68)[4];
    };
    check(top(-45)[0] > top(-45)[1], "red to port");
    check(top(45)[1] > top(45)[0], "green to starboard");
    check(Math.min(...top(170)) > 0.7, "white astern");
    check(shown("motoring", 45, 10.68) === "01010", "under engine, the top light is off");
    const sky = (hour) => describeLight(sunDirection(54, 8, Date.UTC(2026, 0, 1, hour)));
    check(!sky(8).isDark && !sky(14).isDark && sky(17).isDark, "only from sunset");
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
