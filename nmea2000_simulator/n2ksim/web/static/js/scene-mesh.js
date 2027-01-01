// The triangles of the 3D view.
import {
  CIRCLE,
  cross,
  mix,
  normalize,
  steps,
  subtract,
} from "./scene-math.js";

// Place, normal, color, and how the surface looks.
export const VERTEX_SIZE = 10;
export const LOOK = { smooth: 0, hull: 1, sail: 2, glass: 3, teak: 4, flat: 5 };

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

  const ball = (center, [wide, high, deep], color) =>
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
      LOOK.smooth
    );

  // A wing: rows with the height, the front, the back, and half of the thickness.
  const foil = (rows, color) =>
    surface(
      rows.map(({ y, front, back, half }) =>
        steps(20).map((around) => {
          const along = (1 - Math.cos(around * CIRCLE)) / 2;
          const side = around < 0.5 ? 1 : -1;
          const wide = side * half * 2.6 * Math.sqrt(along) * (1 - along);
          return [wide, y, mix(front, back, along)];
        })
      ),
      color,
      LOOK.smooth
    );

  return {
    surface,
    bar,
    ball,
    foil,
    build: () => ({
      vertices: new Float32Array(vertices),
      indices: new Uint32Array(indices),
    }),
  };
};
