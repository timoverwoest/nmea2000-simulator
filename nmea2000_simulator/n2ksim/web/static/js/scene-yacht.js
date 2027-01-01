// Everything above the deck, and the parts which move, from the dimensions and the shape
// of the yacht. On board, x points to starboard, y up from the waterline, and z aft from
// the middle.
import {
  addHull,
  addKeel,
  addPropeller,
  addRudder,
  createLines,
  createRuler,
  WHITE,
} from "./scene-hull.js";
import {
  CIRCLE,
  RADIANS,
  clamp,
  interpolate,
  mirrored,
  mix,
  mix3,
  span,
  steps,
  swing,
  transform,
} from "./scene-math.js";
import { LOOK, createMesh } from "./scene-mesh.js";

const USUAL_LENGTH = 10.68;

const DECK = [0.74, 0.75, 0.73];
const TEAK = [0.5, 0.33, 0.19];
const METAL = [0.6, 0.62, 0.65];
const DARK = [0.05, 0.06, 0.08];
const CANVAS = [0.1, 0.17, 0.32];
const JACKET = [0.75, 0.1, 0.07];
const SKIN = [0.72, 0.5, 0.38];

// Across the deck: where the cabin and the cockpit are, and how high.
const ACROSS_CABIN = [
  [0.44, 1],
  [0.54, 0],
];
const ACROSS_COCKPIT = [
  [0.28, -0.5],
  [0.31, -0.06],
  [0.58, -0.06],
  [0.61, 0.16],
  [0.68, 0.14],
  [0.72, 0],
];
// The deck has an edge exactly where something begins.
const HALF_DECK = [0.15, 0.28, 0.31, 0.44, 0.54, 0.58, 0.61, 0.68, 0.72, 0.86];
const ACROSS_DECK = [
  -1,
  ...HALF_DECK.toReversed().map((value) => -value),
  0,
  ...HALF_DECK,
  1,
];

// Everything which follows from the dimensions and the shape.
export const planYacht = ({ design, shape }) => {
  const { length, beam, draft } = design;
  const scale = length / USUAL_LENGTH;
  const ruler = createRuler(length);
  const lines = createLines({ length, beam, draft, shape });
  const foot = ruler.along(shape.mast);
  const freeboard = lines.sheer(lines.onDeck(shape.mast));
  const boom = Math.max(
    ruler.up(shape.boom_height),
    freeboard + 0.2 * Math.min(scale, 1)
  );
  const tack = lines.sheer(0) + 0.2 * scale;
  const top = Math.max(
    design.sensor_height - 0.4,
    freeboard + 3,
    boom + 2 * scale,
    tack + 2
  );
  const head = top - 0.3;
  const bow = -0.5 * length + 0.03 * scale;
  const hounds = Math.max(mix(freeboard, top, shape.forestay / 100), tack + 1);
  const main = Math.min(
    ruler.up(shape.boom_length),
    (0.5 * length - foot) * 0.92
  );
  // The jib gets the rest of the sail area, as far as that fits.
  const rest = design.sail_area - 0.577 * (head - boom) * main;
  const jib = clamp(
    rest / (0.488 * (hounds - freeboard)),
    0.5 * (foot - bow),
    1.6 * (foot - bow)
  );
  const rake = Math.tan(shape.mast_rake * RADIANS);
  return {
    length,
    beam,
    draft,
    waterline: Math.min(design.waterline, length),
    shape,
    lines,
    scale,
    freeboard,
    hasTiller: design.helm !== "wheel",
    mast: {
      top,
      hounds,
      radius: 0.075 * scale,
      at: (y) => foot + rake * (y - freeboard),
    },
    main: { foot: main, tack: boom, head },
    jib: { foot: jib, tack, bow },
    rudder: [0, 0, ruler.along(shape.rudder_stock)],
  };
};

const createDeck = ({ shape, lines, length, scale: size }) => {
  const scale = Math.min(size, 1.8);
  const edge = 1;
  // Outside its table, there is no cabin.
  const { cabin: table } = shape;
  const cabin = table.length
    ? [[table[0][0] - 0.01, 0], ...table, [table.at(-1)[0] + 0.01, 0]]
    : [[0, 0]];
  const [from, to] = [shape.cockpit_start, shape.cockpit_end];
  const cockpit = [
    [from, 0],
    [Math.min(from + edge, (from + to) / 2), 1],
    [Math.max(to - edge, (from + to) / 2 + 0.01), 1],
    [to, 0],
  ];
  const last = 100 - Math.max(shape.transom, 0);
  const high = (along, across) => {
    const [, y] = lines.place(along, 1);
    const wide = Math.abs(across);
    return (
      y +
      0.05 * (1 - across ** 2) * scale +
      (interpolate(cabin, along * last) / 100) *
        length *
        interpolate(ACROSS_CABIN, wide) +
      interpolate(cockpit, along * last) *
        interpolate(ACROSS_COCKPIT, wide) *
        scale
    );
  };
  const at = (along, across) => {
    const [width, , z] = lines.place(along, 1);
    return [width * across, high(along, across), z];
  };
  const edges = [...cabin, ...cockpit].map(([place]) => lines.onDeck(place));
  const rows = [...new Set([...steps(20), 0.02, 0.98, ...edges])].sort(
    (a, b) => a - b
  );
  const well = cockpit.slice(1, 3).map(([place]) => lines.onDeck(place));
  // A place in the cockpit, from its front to its back.
  const inCockpit = (part, across) => at(mix(...well, part), across);
  return { at, rows, well, inCockpit };
};

const addDeck = (mesh, { shape, lines }, { at, rows, well }) => {
  const grid = rows.map((along) =>
    ACROSS_DECK.map((across) => at(along, across))
  );
  const [split, end] = well.map((along) => rows.indexOf(along));
  mesh.surface(grid.slice(0, split + 1), DECK, LOOK.flat);
  const inside = (u) => Math.abs(ACROSS_DECK[u]) < 0.6;
  mesh.surface(
    grid.slice(split, end + 1),
    (_, u) => (inside(u) ? TEAK : DECK),
    LOOK.teak
  );
  mesh.surface(grid.slice(end), DECK, LOOK.flat);
  // The windows in each side of the cabin, just outside it.
  for (const side of [-1, 1]) {
    for (const edges of shape.windows) {
      const [from, to] = edges.map(lines.onDeck);
      mesh.surface(
        steps(4).map((part) =>
          [0.34, 0.74].map((high) => {
            const along = mix(from, to, part);
            const [low, over] = [0.54, 0.44].map((u) => at(along, side * u));
            const place = mix3(low, over, high);
            return [place[0] + side * 0.012, place[1] + 0.006, place[2]];
          })
        ),
        DARK,
        LOOK.glass
      );
    }
  }
};

const addRigging = (mesh, plan, { at }) => {
  const { mast, scale, jib, shape, lines } = plan;
  const step = lines.onDeck(shape.mast);
  const foot = at(step, 0)[1];
  const wire = 0.009 * scale;
  const on = (y) => [0, y, mast.at(y)];
  const onMast = (percent) => mix(plan.freeboard, mast.top, percent / 100);
  const spreaders = shape.spreaders.map(([high, wide]) => [onMast(high), wide]);
  const lowest = spreaders[0]?.[0] ?? onMast(50);
  const highest = Math.max(mast.hounds, spreaders.at(-1)?.[0] ?? 0);
  mesh.bar(on(foot), on(mast.top), mast.radius, METAL, {
    end: mast.radius * 0.6,
    flat: 1.5,
  });
  mesh.bar([0, jib.tack, jib.bow], on(mast.hounds), wire, METAL);
  mesh.bar(on(mast.top), at(0.995, 0), wire, METAL);
  for (const side of [-1, 1]) {
    const plate = at(Math.min(step + 0.03, 1), side * 0.95);
    let below = plate;
    // The spreaders point aft a little.
    for (const [y, wide] of spreaders) {
      const tip = [
        (side * wide * plan.beam) / 100,
        y,
        mast.at(y) + 0.25 * scale,
      ];
      mesh.bar(on(y), tip, 0.028 * scale, METAL);
      mesh.bar(below, tip, wire, METAL);
      below = tip;
    }
    mesh.bar(below, on(highest), wire, METAL);
    mesh.bar(plate, on(lowest), wire, METAL);
  }
};

const addRails = (mesh, plan, { at }) => {
  const high = 0.6 * Math.min(plan.scale, 1.15);
  const over = ([x, y, z], part) => [x, y + high * part, z];
  for (const side of [-1, 1]) {
    const posts = [0.03, 0.14, 0.28, 0.43, 0.58, 0.73, 0.87, 0.985].map(
      (along) => at(along, side * 0.97)
    );
    for (const post of posts) mesh.bar(post, over(post, 1), 0.013, METAL);
    for (const part of [0.5, 1]) {
      for (let index = 1; index < posts.length; index++) {
        const solid = index === 1 || index === posts.length - 1;
        mesh.bar(
          over(posts[index - 1], part),
          over(posts[index], part),
          solid ? 0.013 : 0.006,
          METAL
        );
      }
    }
  }
  const [port, starboard] = [-0.97, 0.97].map((side) => at(0.03, side));
  const front = [0, port[1] + high, port[2] - 0.3 * plan.scale];
  mesh.bar(over(port, 1), front, 0.013, METAL);
  mesh.bar(over(starboard, 1), front, 0.013, METAL);
};

const crewSize = (plan) => clamp(plan.scale, 0.75, 1.15);

const planWheel = (plan, deck) => {
  const size = Math.min(plan.scale, 1.15);
  const [, sole, z] = deck.inCockpit(0.64, 0);
  return { size, sole, z, radius: 0.5 * size, hub: [0, sole + 0.95 * size, z] };
};

const addWheel = (mesh, { size, sole, z, radius, hub }) => {
  const rim = steps(24).map((part) => [
    Math.cos(part * CIRCLE) * radius,
    hub[1] + Math.sin(part * CIRCLE) * radius,
    z,
  ]);
  for (let index = 1; index < rim.length; index++) {
    mesh.bar(rim[index - 1], rim[index], 0.016, METAL);
    if (index % 4 === 0) mesh.bar(hub, rim[index], 0.008, METAL);
  }
  mesh.bar([0, sole, z - 0.12], [0, hub[1], z - 0.12], 0.08 * size, WHITE);
};

// The helmsman at the wheel fits below the boom; on a small boat nobody can stand there.
const addStanding = (mesh, plan, { sole, z, hub, radius, size }) => {
  const tall = Math.min(1, (plan.main.tack - 0.15 - sole) / 1.84);
  if (tall < 0.8) return;
  const body = z + 0.42 * size;
  const at = (x, y) => [x, sole + y * tall, body];
  for (const side of [-1, 1]) {
    mesh.bar(at(side * 0.13, 0), at(side * 0.1, 0.85), 0.075, CANVAS, {
      end: 0.095,
    });
    mesh.bar(
      at(side * 0.2, 1.4),
      [side * radius * 0.75, hub[1] + 0.2 * size, z + 0.03],
      0.055,
      JACKET,
      { end: 0.045 }
    );
  }
  mesh.ball(at(0, 1.17), [0.23, 0.36 * tall, 0.16], JACKET);
  mesh.ball(at(0, 1.66), [0.1, 0.13, 0.11], SKIN);
  mesh.ball(at(0, 1.73), [0.11, 0.08, 0.12], CANVAS);
};

// Where the helmsman with a tiller holds its extension, from the place where he sits on
// the starboard side.
const HAND = [-0.28, 0.22, -0.3];

const addSitting = (mesh, size) => {
  const at = (...place) => place.map((value) => value * size);
  for (const aft of [-0.1, 0.1]) {
    const knee = at(-0.42, 0.03, aft - 0.1);
    mesh.bar(at(0, 0.06, aft), knee, 0.095 * size, CANVAS, {
      end: 0.07 * size,
    });
    mesh.bar(knee, at(-0.47, -0.4, aft - 0.08), 0.07 * size, CANVAS, {
      end: 0.05 * size,
    });
  }
  mesh.ball(at(0.03, 0.36, 0), at(0.17, 0.35, 0.22), JACKET);
  mesh.bar(at(0, 0.56, -0.18), at(...HAND), 0.055 * size, JACKET, {
    end: 0.045 * size,
  });
  mesh.bar(at(0.06, 0.56, 0.2), at(-0.1, 0.16, 0.36), 0.055 * size, JACKET, {
    end: 0.045 * size,
  });
  mesh.ball(at(0, 0.84, -0.02), at(0.11, 0.13, 0.1), SKIN);
  mesh.ball(at(0, 0.91, -0.02), at(0.12, 0.08, 0.11), CANVAS);
};

// Everything between the crew and the rudder, which depends on how the boat is steered.
const planHelm = (plan, deck) => {
  const { scale, rudder, main, mast } = plan;
  const aft = plan.lines.onDeck(plan.shape.rudder_stock);
  const head = deck.at(aft, 0);
  const tip = [0, head[1] + 0.3 * scale, rudder[2] - 1.15 * scale];
  // The mainsheet goes down just ahead of the tiller, or behind the wheel.
  const sheet = deck.inCockpit(plan.hasTiller ? 0.25 : 0.95, 0);
  const size = crewSize(plan);
  const seat = (side) => {
    const [x, y, z] = deck.inCockpit(0.61, 0.66 * side);
    return [x, y + 0.1 * size, z];
  };
  // The parts which hang between two others, and where the crew is.
  const follow = ({ side, rudder: angle, main: open, activity }) => {
    const moving = [];
    const gooseneck = [0, 0, mast.at(main.tack)];
    const end = Math.min(sheet[2], gooseneck[2] + main.foot);
    const block = transform(swing(gooseneck, side * open), [
      0,
      main.tack - 0.13 * scale,
      end,
    ]);
    moving.push(["rope", span(sheet, block)]);
    if (activity !== "sailing" && activity !== "motoring") return moving;
    if (!plan.hasTiller) return [...moving, ["crew", null]];
    // The helmsman sits on the high side: the sails are on the other one.
    const where = -side;
    const mirror = where < 0 ? -1 : 1;
    const at = mirrored(seat(where), mirror);
    const hand = transform(
      at,
      HAND.map((value) => value * size)
    );
    const held = transform(swing(rudder, angle), tip);
    return [...moving, ["crew", at], ["extension", span(held, hand)]];
  };
  return { head, tip, size, follow };
};

// The parts of the yacht; those which move are apart.
export const buildYacht = (plan) => {
  const { lines } = plan;
  const deck = createDeck(plan);
  const helm = planHelm(plan, deck);
  const { main, jib, mast, scale, rudder } = plan;
  const neck = mast.at(main.tack);
  const top = mast.at(mast.top);
  const part = (draw) => {
    const mesh = createMesh();
    draw(mesh);
    return mesh.build();
  };
  const wheel = planWheel(plan, deck);
  return {
    follow: helm.follow,
    fixed: part((mesh) => {
      addHull(mesh, plan, lines);
      addDeck(mesh, plan, deck);
      addKeel(mesh, plan, lines);
      addPropeller(mesh, plan, lines);
      addRigging(mesh, plan, deck);
      addRails(mesh, plan, deck);
      if (!plan.hasTiller) addWheel(mesh, wheel);
    }),
    // The tiller is fixed to the stock, so it turns with the rudder.
    rudder: part((mesh) => {
      addRudder(mesh, plan, lines);
      if (!plan.hasTiller) return;
      const stock = [0, helm.head[1] + 0.16 * scale, rudder[2]];
      mesh.bar(
        [0, helm.head[1] - 0.1 * scale, rudder[2]],
        stock,
        0.05 * scale,
        METAL
      );
      mesh.bar(stock, helm.tip, 0.032 * scale, TEAK, { end: 0.02 * scale });
    }),
    crew: part((mesh) => {
      if (plan.hasTiller) addSitting(mesh, helm.size);
      else addStanding(mesh, plan, wheel);
    }),
    rope: part((mesh) => mesh.bar([0, 0, 0], [0, 0, 1], 0.016 * scale, DECK)),
    extension: part((mesh) => mesh.bar([0, 0, 0], [0, 0, 1], 0.012, DARK)),
    boom: part((mesh) => {
      mesh.bar(
        [0, main.tack - 0.06, neck + mast.radius],
        [0, main.tack - 0.06, neck + main.foot + 0.1],
        0.065 * scale,
        METAL,
        { flat: 1.4 }
      );
      // The vang.
      mesh.bar(
        [0, mix(plan.freeboard, main.tack, 0.3), neck + mast.radius],
        [0, main.tack - 0.1, neck + 0.3 * main.foot],
        0.025 * scale,
        METAL
      );
    }),
    // The sails when nobody uses them: one on the boom, one around the stay.
    cover: part((mesh) =>
      mesh.ball(
        [0, main.tack + 0.12 * scale, neck + main.foot * 0.5],
        [0.14 * scale, 0.2 * scale, main.foot * 0.5],
        CANVAS
      )
    ),
    roll: part((mesh) =>
      mesh.bar(
        [0, jib.tack + 0.1, jib.bow + 0.02],
        [0, mast.hounds - 0.6, mast.at(mast.hounds) - 0.12],
        0.085 * scale,
        CANVAS,
        { end: 0.04 * scale }
      )
    ),
    chain: part((mesh) =>
      mesh.bar(
        [0, lines.sheer(0), jib.bow - 0.2],
        [0, -6 * scale, jib.bow - 9 * scale],
        0.02 * scale,
        METAL
      )
    ),
    vane: part((mesh) =>
      mesh.surface(
        [
          [
            [0, mast.top + 0.22, top - 0.25 * scale],
            [0, mast.top + 0.22, top + 0.35 * scale],
          ],
          [
            [0, mast.top + 0.18, top - 0.25 * scale],
            [0, mast.top + 0.08, top + 0.35 * scale],
          ],
        ],
        JACKET,
        LOOK.flat
      )
    ),
    // Where the lights are: port, starboard, the stern and the mast.
    lights: [
      [-0.12, lines.sheer(0) + 0.45, jib.bow],
      [0.12, lines.sheer(0) + 0.45, jib.bow],
      [0, lines.sheer(1) + 0.5, 0.49 * plan.length],
      [
        0,
        mix(plan.freeboard, mast.top, 0.62),
        mast.at(mix(plan.freeboard, mast.top, 0.62)) - 0.15,
      ],
      [0, mast.top + 0.1, top],
    ],
  };
};

// Which lights the boat shows at night, as the rules for vessels say. The bearing is that
// of the viewer, from the bow. Under sail, a yacht shorter than 20 meters has its three
// colors in one light at the top of the mast; that one is off when the engine runs.
const SIDE = 112.5 * RADIANS;
const LONG = 20;
export const lightsOn = (activity, bearing, length) => {
  const [red, green, white] = [
    [1, 0.1, 0.06, 1],
    [0.1, 1, 0.35, 1],
    [1, 0.95, 0.8, 1],
  ];
  const none = null;
  if (activity === "anchored") return [none, none, none, none, white];
  if (activity === "moored") return [none, none, none, none, none];
  const isAhead = Math.abs(bearing) < SIDE;
  if (activity === "sailing" && length < LONG) {
    const side = bearing < 0 ? red : green;
    return [none, none, none, none, isAhead ? side : white];
  }
  return [
    isAhead && bearing <= 0 ? red : none,
    isAhead && bearing >= 0 ? green : none,
    isAhead ? none : white,
    activity === "motoring" && isAhead ? white : none,
    none,
  ];
};
