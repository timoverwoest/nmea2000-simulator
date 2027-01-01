// The little mathematics of the 3D view. Matrices are in the order of WebGL: column by
// column. In the scene, x points to the east, y up, and z to the south; on board, x points
// to starboard, y up, and z aft.
export const RADIANS = Math.PI / 180;
export const CIRCLE = 2 * Math.PI;

export const clamp = (value, low, high) => Math.min(Math.max(value, low), high);
export const mix = (from, to, part) => from + (to - from) * part;
export const mix3 = (from, to, part) =>
  from.map((value, index) => mix(value, to[index], part));
export const smoothstep = (low, high, value) => {
  const part = clamp((value - low) / (high - low), 0, 1);
  return part * part * (3 - 2 * part);
};
// The shortest way from one direction to another.
export const turn = (from, to) => {
  const angle = (to - from) % CIRCLE;
  if (angle > Math.PI) return angle - CIRCLE;
  return angle < -Math.PI ? angle + CIRCLE : angle;
};

// Moves a value to another one, most of the way in the given time.
export const towards = (from, to, seconds, time) =>
  from + (to - from) * (1 - Math.exp(-seconds / time));

// The value at a place in a table of pairs, with straight lines in between.
export const interpolate = (table, place) => {
  const next = table.findIndex(([key]) => key >= place);
  if (next === -1) return table.at(-1)[1];
  if (next === 0) return table[0][1];
  const [from, low] = table[next - 1];
  const [to, high] = table[next];
  return mix(low, high, (place - from) / (to - from));
};

// The same, but with a smooth line through the pairs, which never goes beyond them.
export const curve = (table, place) => {
  const next = table.findIndex(([key]) => key >= place);
  if (next < 1) return interpolate(table, place);
  const rise = (at) =>
    (table[at][1] - table[at - 1][1]) / (table[at][0] - table[at - 1][0]);
  const slope = (at) => {
    const before = rise(Math.max(at, 1));
    const after = rise(Math.min(at + 1, table.length - 1));
    if (before * after <= 0) return 0;
    const most = 3 * Math.min(Math.abs(before), Math.abs(after));
    return clamp((before + after) / 2, -most, most);
  };
  const [[from, low], [to, high]] = [table[next - 1], table[next]];
  const size = to - from;
  const part = (place - from) / size;
  const rest = 1 - part;
  return (
    low * rest ** 2 * (1 + 2 * part) +
    high * part ** 2 * (1 + 2 * rest) +
    slope(next - 1) * size * part * rest ** 2 -
    slope(next) * size * part ** 2 * rest
  );
};
export const steps = (count) =>
  Array.from({ length: count + 1 }, (_, index) => index / count);

export const subtract = (a, b) => [a[0] - b[0], a[1] - b[1], a[2] - b[2]];
export const cross = (a, b) => [
  a[1] * b[2] - a[2] * b[1],
  a[2] * b[0] - a[0] * b[2],
  a[0] * b[1] - a[1] * b[0],
];
export const normalize = (a) => {
  const length = Math.hypot(...a) || 1;
  return [a[0] / length, a[1] / length, a[2] / length];
};

export const multiply = (a, b) => {
  const result = new Float32Array(16);
  for (let column = 0; column < 4; column++) {
    for (let row = 0; row < 4; row++) {
      let sum = 0;
      for (let item = 0; item < 4; item++) {
        sum += a[item * 4 + row] * b[column * 4 + item];
      }
      result[column * 4 + row] = sum;
    }
  }
  return result;
};

export const transform = (matrix, [x, y, z]) =>
  [0, 1, 2].map(
    (row) =>
      matrix[row] * x +
      matrix[4 + row] * y +
      matrix[8 + row] * z +
      matrix[12 + row]
  );

const translation = ([x, y, z]) =>
  new Float32Array([1, 0, 0, 0, 0, 1, 0, 0, 0, 0, 1, 0, x, y, z, 1]);

const aroundX = (angle) => {
  const [s, c] = [Math.sin(angle), Math.cos(angle)];
  return new Float32Array([1, 0, 0, 0, 0, c, s, 0, 0, -s, c, 0, 0, 0, 0, 1]);
};

const aroundY = (angle) => {
  const [s, c] = [Math.sin(angle), Math.cos(angle)];
  return new Float32Array([c, 0, -s, 0, 0, 1, 0, 0, s, 0, c, 0, 0, 0, 0, 1]);
};

const aroundZ = (angle) => {
  const [s, c] = [Math.sin(angle), Math.cos(angle)];
  return new Float32Array([c, s, 0, 0, -s, c, 0, 0, 0, 0, 1, 0, 0, 0, 0, 1]);
};

// The heading, the bow up, and the heel to starboard are positive.
export const attitude = (heave, heading, pitch, roll) =>
  [aroundY(-heading), aroundX(pitch), aroundZ(-roll)].reduce(
    multiply,
    translation([0, heave, 0])
  );

// Turns a part of the boat around an upright line through a place.
export const swing = (place, angle) =>
  [aroundY(angle), translation(place.map((value) => -value))].reduce(
    multiply,
    translation(place)
  );

// Puts a bar with a length of one, which lies along z, between two places.
export const span = (from, to) => {
  const along = subtract(to, from);
  const aside = normalize(
    cross(
      along,
      Math.abs(along[0]) > Math.abs(along[1]) ? [0, 1, 0] : [1, 0, 0]
    )
  );
  const over = normalize(cross(along, aside));
  return new Float32Array([
    ...[...aside, 0],
    ...[...over, 0],
    ...[...along, 0],
    ...[...from, 1],
  ]);
};

// Puts a part somewhere on board, and mirrors it when the side is -1.
export const mirrored = ([x, y, z], side) =>
  new Float32Array([side, 0, 0, 0, 0, 1, 0, 0, 0, 0, 1, 0, x, y, z, 1]);

export const perspective = (height, aspect, near, far) => {
  const f = 1 / Math.tan(height / 2);
  const depth = 1 / (near - far);
  return new Float32Array([
    ...[f / aspect, 0, 0, 0],
    ...[0, f, 0, 0],
    ...[0, 0, (far + near) * depth, -1],
    ...[0, 0, 2 * far * near * depth, 0],
  ]);
};

// Looking from one place to another: the matrix, and the axes of the picture.
export const lookAt = (eye, target) => {
  const back = normalize(subtract(eye, target));
  const right = normalize(cross([0, 1, 0], back));
  const up = cross(back, right);
  const view = new Float32Array([
    ...[right[0], up[0], back[0], 0],
    ...[right[1], up[1], back[1], 0],
    ...[right[2], up[2], back[2], 0],
    ...[right, up, back].map(
      (axis) => -(axis[0] * eye[0] + axis[1] * eye[1] + axis[2] * eye[2])
    ),
    1,
  ]);
  return { view, right, up, back };
};
