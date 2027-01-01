// The sails of the 3D view: how the crew trims them for the wind, and their shape.
import {
  CIRCLE,
  RADIANS,
  clamp,
  interpolate,
  mix,
  smoothstep,
  turn,
} from "./scene-math.js";
import { LOOK, VERTEX_SIZE } from "./scene-mesh.js";

const ROWS = 16;
const COLUMNS = 12;
const CLOTH = [0.9, 0.9, 0.87];
// The crew makes the sails smaller in a strong apparent wind, in knots.
const REEF = [
  [20, 1],
  [23, 0.86],
  [28, 0.84],
  [32, 0.68],
];

// How the crew sets the sails. The wind angle is in radians from the bow, and to starboard
// is positive; 315 degrees is the same as -45.
export const trim = (angle, speed) => {
  const off = Math.abs(turn(0, angle)) / RADIANS;
  return {
    // The boom and the foresail go to the other side than the wind.
    side: -Math.sign(Math.sin(angle)) || 1,
    main: clamp(off * 0.9 - 24, 3, 78) * RADIANS,
    jib: clamp(off * 0.75 - 13, 9, 62) * RADIANS,
    // Too close to the wind, the sails flap.
    flap: 1 - smoothstep(18, 27, off),
    reef: interpolate(REEF, speed),
  };
};

// The places of a sail between its luff and its leech, row by row from the foot. This runs
// for every picture, so it makes no small arrays.
const shape = (
  places,
  { luff, foot, roach, belly, twist, angle, side, flap, time }
) => {
  const lee = side < 0 ? -1 : 1;
  const strength = Math.abs(side);
  let at = 0;
  for (let row = 0; row <= ROWS; row++) {
    const up = row / ROWS;
    const [x, y, z] = luff(up);
    const width = foot * (1 - up + roach * Math.sin(up * Math.PI) + 0.02);
    const open = side * (angle + twist * up ** 1.3);
    const [s, c] = [Math.sin(open), Math.cos(open)];
    for (let column = 0; column <= COLUMNS; column++) {
      const part = column / COLUMNS;
      // The deepest place is before the middle.
      const curve = 4.185 * part * (1 - part) ** 2 + part * (1 - part);
      const wave = Math.sin(part * 9 - time * 17 + up * 5) * part;
      // The belly is at right angles to the sail, to leeward.
      const depth =
        lee *
        width *
        (belly * curve * (1 - 0.8 * flap) * strength + 0.07 * flap * wave);
      places[at] = x + s * width * part + c * depth;
      places[at + 1] = y;
      places[at + 2] = z + c * width * part - s * depth;
      at += 3;
    }
  }
};

export const createSails = (plan) => {
  const count = (ROWS + 1) * (COLUMNS + 1);
  const vertices = new Float32Array(2 * count * VERTEX_SIZE);
  const indices = [];
  for (const first of [0, count]) {
    for (let row = 0; row < ROWS; row++) {
      for (let column = 0; column < COLUMNS; column++) {
        const a = first + row * (COLUMNS + 1) + column;
        const b = a + COLUMNS + 1;
        indices.push(a, a + 1, b, a + 1, b + 1, b);
      }
    }
  }
  for (let index = 0; index < 2 * count; index++) {
    vertices.set([...CLOTH, LOOK.sail], index * VERTEX_SIZE + 6);
  }
  const places = new Float32Array(3 * count);
  const write = (first) => {
    const line = COLUMNS + 1;
    for (let index = 0; index < count; index++) {
      const column = index % line;
      const a = 3 * (column < COLUMNS ? index + 1 : index);
      const b = 3 * (column > 0 ? index - 1 : index);
      const c = 3 * (index + line < count ? index + line : index);
      const d = 3 * (index >= line ? index - line : index);
      const [px, py, pz] = [
        places[a] - places[b],
        places[a + 1] - places[b + 1],
        places[a + 2] - places[b + 2],
      ];
      const [qx, qy, qz] = [
        places[c] - places[d],
        places[c + 1] - places[d + 1],
        places[c + 2] - places[d + 2],
      ];
      const x = py * qz - pz * qy;
      const y = pz * qx - px * qz;
      const z = px * qy - py * qx;
      const length = Math.hypot(x, y, z) || 1;
      const at = (first + index) * VERTEX_SIZE;
      vertices[at] = places[3 * index];
      vertices[at + 1] = places[3 * index + 1];
      vertices[at + 2] = places[3 * index + 2];
      vertices[at + 3] = x / length;
      vertices[at + 4] = y / length;
      vertices[at + 5] = z / length;
    }
  };
  const { mast, main, jib } = plan;
  // Everything is a part from 0 to 1, except the angles; the side goes from -1 to 1.
  const update = ({ side, mainAngle, jibAngle, flap, reef, hoist, time }) => {
    const size = Math.max(0.01, reef * hoist);
    shape(places, {
      luff: (up) => {
        const y = mix(main.tack, mix(main.tack, main.head, size), up);
        return [0, y, mast.at(y) + mast.radius];
      },
      foot: main.foot * Math.min(1, 0.35 + 0.65 * size ** 0.5),
      roach: 0.09,
      belly: 0.13,
      twist: 11 * RADIANS,
      angle: mainAngle,
      side,
      flap,
      time: time % CIRCLE,
    });
    write(0);
    // The foresail turns around its stay until it is gone.
    const end = mix(0.86, 0.97, size);
    shape(places, {
      luff: (up) => [
        0,
        mix(jib.tack, mast.hounds, up * end),
        mix(jib.bow, mast.at(mast.hounds), up * end),
      ],
      foot: jib.foot * size,
      roach: -0.05,
      belly: 0.15,
      twist: 9 * RADIANS,
      angle: jibAngle,
      side,
      flap,
      time: (time + 0.4) % CIRCLE,
    });
    write(count);
    return vertices;
  };
  return { update, indices: new Uint32Array(indices), vertices };
};
