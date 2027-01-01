// The hull with what is below the water: the keel, the rudder, and the propeller. Their
// shape is part of the description of the yacht, in percents; see shape.py.
import {
  CIRCLE,
  clamp,
  curve,
  interpolate,
  mix,
  smoothstep,
  steps,
} from "./scene-math.js";
import { LOOK } from "./scene-mesh.js";

export const WHITE = [0.86, 0.87, 0.86];
const ANTIFOULING = [0.07, 0.13, 0.26];
const BRONZE = [0.55, 0.42, 0.22];
const TOE_RAIL = [0.5, 0.33, 0.19];
const DARK = [0.05, 0.06, 0.08];

// Turns the percents of the shape into meters on board.
export const createRuler = (length) => ({
  along: (percent) => (percent / 100 - 0.5) * length,
  up: (percent) => (percent / 100) * length,
});

// A place on the side of the hull, from the bow to the stern and from the keel to the deck.
export const createLines = ({ length, beam, draft, shape }) => {
  const ruler = createRuler(length);
  const percent = (z) => (z / length + 0.5) * 100;
  const lean = ruler.up(shape.transom);
  // Where the edge of the deck ends, and where the lowest line does.
  const last = 100 - Math.max(shape.transom, 0);
  const end = 100 + Math.min(shape.transom, 0);
  const sheer = (along) => ruler.up(curve(shape.sheer, along * last));
  const top = Math.min(...shape.sheer.map((row) => row[1]));
  const deepest = -Math.min(...shape.bottom.map((row) => row[1]));
  // A body which is deeper than the whole yacht becomes flatter.
  const flat = Math.min(1, (0.8 * draft) / Math.max(ruler.up(deepest), 0.01));
  const [front] = shape.bottom[0];
  const bottom = (z) => {
    const height = Math.min(curve(shape.bottom, percent(z)), 0.6 * top);
    return ruler.up(height) * (height < 0 ? flat : 1);
  };
  const place = (along, up) => {
    const low = bottom(ruler.along(mix(front, end, along)));
    const turned = (up * Math.PI) / 2;
    const round = smoothstep(0, 0.4, along);
    const high = sheer(along);
    const y = mix(low, high, (1 - Math.cos(turned)) ** mix(1.1, 1.32, round));
    const part = (y - low) / (high - low);
    return [
      (beam / 200) *
        curve(shape.deck, along * last) *
        Math.sin(turned) ** mix(1.45, 0.62, round),
      y,
      mix(
        ruler.along(interpolate(shape.stem, Math.max(percent(y) - 50, 0))),
        0.5 * length - (lean > 0 ? lean * part : lean * (part - 1)),
        along
      ),
    ];
  };
  // The place along the deck of something in percents of the hull.
  const onDeck = (value) => clamp(value / last, 0, 1);
  return { place, sheer, bottom, onDeck };
};

const mirror = ([x, y, z]) => [-x, y, z];

export const addHull = (mesh, { shape }, lines) => {
  // Near the ends the lines bend the most.
  const along = steps(52).map((part) =>
    mix(part, (1 - Math.cos(part * Math.PI)) / 2, 0.5)
  );
  const side = along.map((a) => steps(22).map((b) => lines.place(a, b)));
  const edge = along.map((a) => {
    const [x, y, z] = lines.place(a, 1);
    return [
      [x + 0.008, y - 0.045, z],
      [x + 0.012, y + 0.03, z],
    ];
  });
  // Small windows in the sides.
  const windows = shape.hull_windows.map((edges) => {
    const [from, to] = edges.map(lines.onDeck);
    return steps(6).map((a) =>
      [0, 1].map((b) => {
        const [x, y, z] = lines.place(mix(from, to, a), 0.9);
        const high = 0.045 * Math.sqrt(1 - (1.9 * a - 0.95) ** 2);
        return [x + 0.01, y + mix(-high, high, b), z];
      })
    );
  });
  for (const turned of [(row) => row, (row) => row.map(mirror)]) {
    mesh.surface(side.map(turned), WHITE, LOOK.hull);
    mesh.surface(edge.map(turned), TOE_RAIL, LOOK.smooth);
    for (const window of windows) {
      mesh.surface(window.map(turned), DARK, LOOK.glass);
    }
  }
  mesh.surface(
    side.at(-1).map((place) => [mirror(place), place]),
    WHITE,
    LOOK.hull
  );
};

// The rows of a keel or a rudder in meters, which begin inside the hull.
export const foilRows = ({ length, draft, scale }, table, lines) => {
  const ruler = createRuler(length);
  const rows = table.map(([depth, front, back, thickness]) => ({
    y: (-depth / 100) * draft,
    front: ruler.along(front),
    back: ruler.along(back),
    half: (thickness / 200) * ruler.up(back - front),
  }));
  const [{ y, front, back }] = rows;
  const ends = [front, mix(front, back, 0.5), back].map(lines.bottom);
  const root = Math.max(...ends) + 0.03 * scale;
  return root > y ? [{ ...rows[0], y: root }, ...rows] : rows;
};

const addFoil = (mesh, rows) => {
  mesh.foil(rows, ANTIFOULING);
  mesh.foil([rows.at(-1), { ...rows.at(-1), half: 0 }], ANTIFOULING);
};

export const addKeel = (mesh, plan, lines) =>
  addFoil(mesh, foilRows(plan, plan.shape.keel, lines));

export const addRudder = (mesh, plan, lines) =>
  addFoil(mesh, foilRows(plan, plan.shape.rudder, lines));

// The propeller, behind the leg of a saildrive or at the end of a shaft.
export const addPropeller = (mesh, plan, lines) => {
  const { scale, shape, length } = plan;
  if (shape.drive === "none") return;
  const blades = createRuler(length).along(shape.propeller);
  const shaft = lines.bottom(blades) - 0.26 * scale;
  if (shape.drive === "shaft") {
    const inside = blades - 1.6 * scale;
    mesh.bar(
      [0, lines.bottom(inside) + 0.05 * scale, inside],
      [0, shaft, blades + 0.06 * scale],
      0.02 * scale,
      BRONZE
    );
    mesh.bar(
      [0, lines.bottom(blades) + 0.05 * scale, blades - 0.15 * scale],
      [0, shaft + 0.02 * scale, blades - 0.12 * scale],
      0.02 * scale,
      BRONZE
    );
  } else {
    const leg = blades - 0.27 * scale;
    mesh.foil(
      [lines.bottom(leg) + 0.05 * scale, shaft - 0.08 * scale].map((y) => ({
        y,
        front: leg - 0.12 * scale,
        back: leg + 0.13 * scale,
        half: 0.045 * scale,
      })),
      ANTIFOULING
    );
    mesh.ball(
      [0, shaft, leg + 0.1 * scale],
      [0.06 * scale, 0.06 * scale, 0.27 * scale],
      ANTIFOULING
    );
  }
  for (const blade of [0, 1, 2]) {
    const angle = (blade / 3) * CIRCLE;
    mesh.surface(
      steps(5).map((part) => {
        const away = mix(0.04, 0.205, part) * scale;
        const half = 0.06 * scale * Math.sqrt(Math.max(0.05, 1 - part ** 3));
        // The blades are twisted: flatter towards their tips.
        const twist = mix(1.1, 0.35, part);
        return [-1, 0, 1].map((edge) => {
          const around = angle + (edge * half * Math.cos(twist)) / away;
          return [
            Math.sin(around) * away,
            shaft + Math.cos(around) * away,
            blades + edge * half * Math.sin(twist),
          ];
        });
      }),
      BRONZE,
      LOOK.smooth
    );
  }
};
