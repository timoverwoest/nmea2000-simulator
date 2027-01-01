// The shape of the yacht, drawn from its dimensions: an ordinary modern cruiser-racer, and
// not the exact lines of one design. On board, x points to starboard, y up from the
// waterline, and z aft from the middle.
import {
  CIRCLE,
  RADIANS,
  clamp,
  cross,
  interpolate,
  mix,
  mix3,
  normalize,
  smoothstep,
  subtract,
} from "./scene-math.js";

const USUAL_LENGTH = 10.68;
const WATER_DENSITY = 1025;
// Place, normal, color, and how the surface looks.
export const VERTEX_SIZE = 10;
export const LOOK = { smooth: 0, hull: 1, sail: 2, glass: 3, teak: 4, flat: 5 };

const WHITE = [0.86, 0.87, 0.86];
const DECK = [0.74, 0.75, 0.73];
const TEAK = [0.5, 0.33, 0.19];
const METAL = [0.6, 0.62, 0.65];
const DARK = [0.05, 0.06, 0.08];
const BELOW = [0.05, 0.08, 0.17];
const CANVAS = [0.1, 0.17, 0.32];
const JACKET = [0.75, 0.1, 0.07];

// Half of the width of the deck, from the bow to the stern.
const WIDTH = [
  [0, 0],
  [0.03, 0.1],
  [0.1, 0.32],
  [0.2, 0.58],
  [0.3, 0.78],
  [0.42, 0.93],
  [0.55, 1],
  [0.68, 0.99],
  [0.82, 0.92],
  [1, 0.78],
];
// Along and across: where the cabin and the cockpit are, and how high.
const CABIN = [
  [0.3, 0],
  [0.37, 0.55],
  [0.46, 0.88],
  [0.6, 1],
  [0.612, 0],
];
const COCKPIT = [
  [0.65, 0],
  [0.66, 1],
  [0.93, 1],
  [0.94, 0],
];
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
const ALONG_DECK = [
  ...[0, 0.02, 0.05, 0.1, 0.15, 0.2, 0.25, 0.3, 0.335, 0.37, 0.415, 0.46],
  ...[0.53, 0.6, 0.612, 0.65, 0.66, 0.72, 0.79, 0.86, 0.93, 0.94, 0.97, 1],
];
const HALF_DECK = [0.15, 0.28, 0.31, 0.44, 0.54, 0.58, 0.61, 0.68, 0.72, 0.86];
const ACROSS_DECK = [
  -1,
  ...HALF_DECK.toReversed().map((value) => -value),
  0,
  ...HALF_DECK,
  1,
];

const steps = (count) =>
  Array.from({ length: count + 1 }, (_, index) => index / count);

// A smooth line through the table, without the corners of straight pieces.
const smooth = (table, place) => {
  const width = 0.05;
  const near = [-1, -0.5, 0, 0.5, 1].map((side) =>
    interpolate(table, clamp(place + side * width, 0, 1))
  );
  const even = near.reduce((sum, value) => sum + value, 0) / near.length;
  return mix(interpolate(table, place), even, smoothstep(0, 0.1, place));
};

// Collects triangles.
export const createMesh = () => {
  const vertices = [];
  const indices = [];
  const count = () => vertices.length / VERTEX_SIZE;

  // A surface through a grid of places; the color can differ by place.
  const surface = (rows, color, look) => {
    const first = count();
    const [height, width] = [rows.length, rows[0].length];
    rows.forEach((row, v) =>
      row.forEach((place, u) => {
        const along = subtract(
          row[Math.min(u + 1, width - 1)],
          row[Math.max(u - 1, 0)]
        );
        const up = subtract(
          rows[Math.min(v + 1, height - 1)][u],
          rows[Math.max(v - 1, 0)][u]
        );
        const shade = typeof color === "function" ? color(v, u) : color;
        vertices.push(...place, ...normalize(cross(along, up)), ...shade, look);
      })
    );
    for (let v = 0; v < height - 1; v++) {
      for (let u = 0; u < width - 1; u++) {
        const a = first + v * width + u;
        const b = a + width;
        indices.push(a, a + 1, b, a + 1, b + 1, b);
      }
    }
  };

  // A round bar, which can become thinner.
  const bar = (from, to, radius, color, { end = radius, flat = 1 } = {}) => {
    const axis = normalize(subtract(to, from));
    const aside = normalize(
      cross(axis, Math.abs(axis[1]) > 0.9 ? [1, 0, 0] : [0, 1, 0])
    );
    const over = cross(axis, aside);
    const ring = (place, size) =>
      steps(8).map((part) => {
        const [x, y] = [
          Math.cos(part * CIRCLE) * size,
          Math.sin(part * CIRCLE) * size * flat,
        ];
        return place.map((value, i) => value + aside[i] * x + over[i] * y);
      });
    surface([ring(from, radius), ring(to, end)], color, LOOK.smooth);
  };

  const ball = (center, [wide, high, deep], color, look = LOOK.smooth) =>
    surface(
      steps(8).map((v) =>
        steps(12).map((u) => {
          const [side, up] = [u * CIRCLE, (v - 0.5) * Math.PI];
          return [
            center[0] + Math.cos(up) * Math.cos(side) * wide,
            center[1] + Math.sin(up) * high,
            center[2] + Math.cos(up) * Math.sin(side) * deep,
          ];
        })
      ),
      color,
      look
    );

  return {
    surface,
    bar,
    ball,
    build: () => ({
      vertices: new Float32Array(vertices),
      indices: new Uint32Array(indices),
    }),
  };
};

// Everything which follows from the dimensions.
export const planYacht = (design) => {
  const { length, waterline, beam, draft, displacement } = design;
  const scale = length / USUAL_LENGTH;
  const floating = Math.min(waterline, length);
  const freeboard = 1.02 * Math.min(scale, 1.9) ** 0.8;
  // The body has to push away as much water as the yacht weighs.
  const body = clamp(
    (displacement * 0.9) / (WATER_DENSITY * 0.4 * floating * beam * 0.8),
    0.12,
    0.55 * draft
  );
  const mast = -0.5 * length + 0.4 * length;
  const boom = freeboard + 0.42 * scale + 1.05 * Math.min(scale, 1.5);
  const top = Math.max(
    design.sensor_height - 0.4,
    freeboard + 3,
    boom + 2 * scale
  );
  const head = top - 0.25;
  const bow = -0.5 * length + 0.15 * scale;
  const hounds = mix(freeboard, top, 0.9);
  // The wanted area decides how long the feet of the sails are.
  const space = 0.5 * length - mast;
  const usual = [0.46 * length, 1.3 * (mast - bow)];
  const area =
    0.58 * (head - boom) * usual[0] + 0.5 * (hounds - freeboard) * usual[1];
  const factor = clamp(design.sail_area / area, 0.5, 1.5);
  return {
    length,
    beam,
    draft,
    scale,
    waterline: floating,
    freeboard,
    body,
    mast: { z: mast, top, hounds, radius: 0.075 * scale },
    main: {
      foot: Math.min(usual[0] * factor, space * 0.97),
      tack: boom,
      head,
    },
    jib: { foot: usual[1] * factor, tack: freeboard + 0.25 * scale, bow },
    rudder: [0, 0, 0.41 * floating],
  };
};

// The lines of the hull: a place on the side, from the bow to the stern and from the keel
// to the deck.
const createLines = (plan) => {
  const { length, waterline, beam, freeboard, body } = plan;
  const over = length - waterline;
  const sheer = (along) =>
    freeboard * (1.2 - 0.38 * along + 0.16 * (along - 0.6) ** 2);
  const bottom = (along) =>
    -body * Math.max(0, 1 - Math.abs(1.9 * along - 0.97) ** 2.3) +
    0.22 * freeboard * smoothstep(0.9, 1, along);
  const place = (along, up) => {
    const turned = (up * Math.PI) / 2;
    const width = (beam / 2) * smooth(WIDTH, along);
    const y = mix(
      bottom(along),
      sheer(along),
      (1 - Math.cos(turned)) ** (1.05 + 0.5 * (1 - along) ** 2)
    );
    // The bow leans forward a little, and so does the stern.
    const rise = clamp(y / freeboard, -1, 1.2);
    const first = -0.5 * length + 0.42 * over * (1 - rise);
    const last = 0.5 * length - 0.3 * over * (1 - rise);
    return [
      width * Math.sin(turned) ** mix(1.25, 0.8, smoothstep(0, 0.45, along)),
      y,
      mix(first, last, along),
    ];
  };
  return { place, sheer };
};

const mirror = ([x, y, z]) => [-x, y, z];

const addHull = (mesh, lines) => {
  const along = steps(44);
  const up = steps(18);
  const side = along.map((a) => up.map((b) => lines.place(a, b)));
  mesh.surface(side, WHITE, LOOK.hull);
  mesh.surface(
    side.map((row) => row.map(mirror)),
    WHITE,
    LOOK.hull
  );
  mesh.surface(
    side.at(-1).map((place) => [mirror(place), place]),
    WHITE,
    LOOK.hull
  );
};

const createDeck = (plan, lines) => (along, across) => {
  const [width, y, z] = lines.place(along, 1);
  const size = Math.abs(across);
  const scale = Math.min(plan.scale, 1.8);
  const cabin =
    0.44 * interpolate(CABIN, along) * interpolate(ACROSS_CABIN, size);
  const cockpit =
    interpolate(COCKPIT, along) * interpolate(ACROSS_COCKPIT, size);
  const round = 0.05 * (1 - across ** 2);
  return [width * across, y + (round + cabin + cockpit) * scale, z];
};

const addDeck = (mesh, deck) => {
  const grid = ALONG_DECK.map((along) =>
    ACROSS_DECK.map((across) => deck(along, across))
  );
  const split = ALONG_DECK.indexOf(0.66);
  const end = ALONG_DECK.indexOf(0.93);
  mesh.surface(grid.slice(0, split + 1), DECK, LOOK.flat);
  const inside = (u) => Math.abs(ACROSS_DECK[u]) < 0.6;
  mesh.surface(
    grid.slice(split, end + 1),
    (_, u) => (inside(u) ? TEAK : DECK),
    LOOK.teak
  );
  mesh.surface(grid.slice(end), DECK, LOOK.flat);
  // The windows, just outside the sides of the cabin.
  for (const side of [-1, 1]) {
    mesh.surface(
      [0.43, 0.46, 0.5, 0.54, 0.575].map((along) =>
        [0.3, 0.74].map((high) => {
          const [low, over] = [0.54, 0.44].map((u) => deck(along, side * u));
          const place = mix3(low, over, high);
          return [place[0] + side * 0.012, place[1] + 0.006, place[2]];
        })
      ),
      DARK,
      LOOK.glass
    );
  }
};

// A fin with the section of a wing.
const addFin = (mesh, root, tip, thickness, color) => {
  const section = ([y, front, back], part) =>
    steps(20).map((around) => {
      const along = (1 - Math.cos(around * CIRCLE)) / 2;
      const side = around < 0.5 ? 1 : -1;
      const wide =
        side * thickness * part * 2.6 * Math.sqrt(along) * (1 - along);
      return [wide, y, mix(front, back, along)];
    });
  mesh.surface(
    steps(8).map((down) => section(mix3(root, tip, down), 1 - 0.3 * down)),
    color,
    LOOK.smooth
  );
  mesh.surface([section(tip, 0.7), section(tip, 0)], color, LOOK.smooth);
};

const addKeel = (mesh, plan) => {
  const { waterline, draft, body, scale } = plan;
  const middle = -0.02 * waterline;
  const root = [
    -0.7 * body,
    middle - 0.1 * waterline,
    middle + 0.1 * waterline,
  ];
  const tip = [-draft, middle - 0.035 * waterline, middle + 0.11 * waterline];
  addFin(mesh, root, tip, 0.13 * scale, BELOW);
  // Most of the weight is low.
  mesh.ball(
    [0, -draft + 0.14 * scale, middle + 0.045 * waterline],
    [0.19 * scale, 0.14 * scale, 0.105 * waterline],
    BELOW
  );
};

const addRigging = (mesh, plan, deck) => {
  const { mast, freeboard, scale, length, jib } = plan;
  const foot = deck(0.4, 0)[1];
  const wire = 0.009 * scale;
  mesh.bar([0, foot, mast.z], [0, plan.mast.top, mast.z], mast.radius, METAL, {
    end: mast.radius * 0.6,
    flat: 1.5,
  });
  mesh.bar([0, jib.tack, jib.bow], [0, mast.hounds, mast.z], wire, METAL);
  mesh.bar(
    [0, mast.top, mast.z],
    [0, freeboard * 0.95, 0.49 * length],
    wire,
    METAL
  );
  for (const side of [-1, 1]) {
    const plate = deck(0.43, side * 0.95);
    let below = plate;
    for (const [part, wide] of [
      [0.36, 0.3],
      [0.68, 0.22],
    ]) {
      const y = mix(foot, mast.hounds, part);
      const tip = [side * wide * plan.beam, y, mast.z + 0.25 * scale];
      mesh.bar([0, y, mast.z], tip, 0.028 * scale, METAL);
      mesh.bar(below, tip, wire, METAL);
      below = tip;
    }
    mesh.bar(below, [0, mast.hounds, mast.z], wire, METAL);
    mesh.bar(plate, [0, mix(foot, mast.hounds, 0.36), mast.z], wire, METAL);
  }
};

const addRails = (mesh, plan, deck) => {
  const high = 0.6 * Math.min(plan.scale, 1.15);
  const over = ([x, y, z], part) => [x, y + high * part, z];
  for (const side of [-1, 1]) {
    const posts = [0.03, 0.14, 0.28, 0.43, 0.58, 0.73, 0.87, 0.985].map(
      (along) => deck(along, side * 0.97)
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
  const [port, starboard] = [-0.97, 0.97].map((side) => deck(0.03, side));
  const front = [0, port[1] + high, port[2] - 0.3 * plan.scale];
  mesh.bar(over(port, 1), front, 0.013, METAL);
  mesh.bar(over(starboard, 1), front, 0.013, METAL);
};

const addCrew = (mesh, plan, deck) => {
  const size = Math.min(plan.scale, 1.15);
  const [, sole, z] = deck(0.83, 0);
  const radius = 0.5 * size;
  const hub = [0, sole + 0.95 * size, z];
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
  // The helmsman fits below the boom; on a small boat nobody can stand there.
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
  mesh.ball(at(0, 1.66), [0.1, 0.13, 0.11], [0.72, 0.5, 0.38]);
  mesh.ball(at(0, 1.73), [0.11, 0.08, 0.12], CANVAS);
};

// The parts of the yacht; those which move are apart.
export const buildYacht = (plan) => {
  const lines = createLines(plan);
  const deck = createDeck(plan, lines);
  const { main, jib, mast, scale, rudder, draft, waterline } = plan;
  const part = (draw) => {
    const mesh = createMesh();
    draw(mesh);
    return mesh.build();
  };
  return {
    fixed: part((mesh) => {
      addHull(mesh, lines);
      addDeck(mesh, deck);
      addKeel(mesh, plan);
      addRigging(mesh, plan, deck);
      addRails(mesh, plan, deck);
      addCrew(mesh, plan, deck);
    }),
    rudder: part((mesh) => {
      const width = 0.055 * waterline;
      addFin(
        mesh,
        [0.02, rudder[2] - 0.25 * width, rudder[2] + 0.75 * width],
        [-0.78 * draft, rudder[2] - 0.15 * width, rudder[2] + 0.45 * width],
        0.07 * scale,
        BELOW
      );
    }),
    boom: part((mesh) =>
      mesh.bar(
        [0, main.tack - 0.06, mast.z + mast.radius],
        [0, main.tack - 0.06, mast.z + main.foot + 0.1],
        0.065 * scale,
        METAL,
        { flat: 1.4 }
      )
    ),
    // The sails when nobody uses them: one on the boom, one around the stay.
    cover: part((mesh) =>
      mesh.ball(
        [0, main.tack + 0.12 * scale, mast.z + main.foot * 0.5],
        [0.14 * scale, 0.2 * scale, main.foot * 0.5],
        CANVAS
      )
    ),
    roll: part((mesh) =>
      mesh.bar(
        [0, jib.tack + 0.1, jib.bow + 0.02],
        [0, mast.hounds - 0.6, mast.z - 0.12],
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
            [0, mast.top + 0.22, mast.z - 0.25 * scale],
            [0, mast.top + 0.22, mast.z + 0.35 * scale],
          ],
          [
            [0, mast.top + 0.18, mast.z - 0.25 * scale],
            [0, mast.top + 0.08, mast.z + 0.35 * scale],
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
      [0, mix(plan.freeboard, mast.top, 0.62), mast.z - 0.15],
      [0, mast.top + 0.1, mast.z],
    ],
  };
};

// Which lights the boat shows at night, as the rules for vessels say. The bearing is that
// of the viewer, from the bow.
const SIDE = 112.5 * RADIANS;
export const lightsOn = (activity, bearing) => {
  const [red, green, white] = [
    [1, 0.1, 0.06, 1],
    [0.1, 1, 0.35, 1],
    [1, 0.95, 0.8, 1],
  ];
  const none = null;
  if (activity === "anchored") return [none, none, none, none, white];
  if (activity === "moored") return [none, none, none, none, none];
  const isAhead = Math.abs(bearing) < SIDE;
  return [
    isAhead && bearing <= 0 ? red : none,
    isAhead && bearing >= 0 ? green : none,
    isAhead ? none : white,
    activity === "motoring" && isAhead ? white : none,
    none,
  ];
};
