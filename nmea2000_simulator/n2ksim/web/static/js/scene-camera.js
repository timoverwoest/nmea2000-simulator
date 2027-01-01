// The camera of the 3D view: with a mouse, with fingers, with the keyboard, and with buttons.
import {
  RADIANS,
  clamp,
  mix,
  smoothstep,
  towards,
  turn,
} from "./scene-math.js";

const TURN_STEP = 10 * RADIANS;
const ZOOM_STEP = 1.2;
// Looking up from lower than this, the camera goes below the water.
const BELOW = -6 * RADIANS;
const [LOWEST, HIGHEST] = [-28 * RADIANS, 80 * RADIANS];

export const createCamera = (canvas, length) => {
  const start = { around: 125 * RADIANS, up: 11 * RADIANS, away: 2.5 * length };
  const wanted = { ...start };
  const now = { ...start };
  const pointers = new Map();
  let isBelow = false;

  const move = (around, up) => {
    wanted.around += around;
    wanted.up = clamp(wanted.up + up, LOWEST, HIGHEST);
  };
  const zoom = (factor) => {
    wanted.away = clamp(wanted.away * factor, 0.7 * length, 14 * length);
  };
  const reset = () => Object.assign(wanted, start);
  // To the keel and the rudder, and back.
  const dive = () => {
    if (wanted.up < BELOW) return reset();
    return Object.assign(wanted, { up: -14 * RADIANS, away: 1.15 * length });
  };

  const spread = () => {
    const [a, b] = [...pointers.values()];
    return Math.hypot(a[0] - b[0], a[1] - b[1]);
  };
  canvas.addEventListener("pointerdown", (event) => {
    if (event.button !== 0) return;
    canvas.setPointerCapture(event.pointerId);
    pointers.set(event.pointerId, [event.clientX, event.clientY]);
  });
  canvas.addEventListener("pointermove", (event) => {
    const last = pointers.get(event.pointerId);
    if (!last) return;
    const place = [event.clientX, event.clientY];
    if (pointers.size === 1) {
      move((last[0] - place[0]) * 0.006, (place[1] - last[1]) * 0.005);
      pointers.set(event.pointerId, place);
    } else if (pointers.size === 2) {
      const before = spread();
      pointers.set(event.pointerId, place);
      zoom(before / Math.max(spread(), 1));
    }
  });
  for (const name of ["pointerup", "pointercancel", "lostpointercapture"]) {
    canvas.addEventListener(name, (event) => pointers.delete(event.pointerId));
  }
  canvas.addEventListener(
    "wheel",
    (event) => {
      event.preventDefault();
      const size = event.deltaMode === 0 ? event.deltaY : event.deltaY * 30;
      zoom(Math.exp(clamp(size, -120, 120) * 0.002));
    },
    { passive: false }
  );
  const keys = {
    ArrowLeft: () => move(-TURN_STEP, 0),
    ArrowRight: () => move(TURN_STEP, 0),
    ArrowUp: () => move(0, TURN_STEP / 2),
    ArrowDown: () => move(0, -TURN_STEP / 2),
    "+": () => zoom(1 / ZOOM_STEP),
    "=": () => zoom(1 / ZOOM_STEP),
    "-": () => zoom(ZOOM_STEP),
    Home: reset,
  };
  canvas.addEventListener("keydown", (event) => {
    if (!keys[event.key] || event.ctrlKey || event.metaKey || event.altKey) {
      return;
    }
    event.preventDefault();
    keys[event.key]();
  });

  // The camera turns with the boat, so that it keeps looking at the same side.
  const look = (seconds, heading, plan, sea) => {
    for (const key of ["around", "up", "away"]) {
      now[key] = towards(now[key], wanted[key], seconds, 0.12);
    }
    const angle = heading + now.around;
    const flat = Math.cos(now.up) * now.away;
    // From nearby it looks at the deck, and from afar at the whole mast.
    const high =
      plan.mast.top * clamp(0.1 + (now.away / length) * 0.12, 0, 0.42);
    const target = [
      0,
      high * mix(0.3, 1, smoothstep(-12 * RADIANS, 5 * RADIANS, now.up)),
      0,
    ];
    const eye = [
      Math.sin(angle) * flat,
      target[1] + Math.sin(now.up) * now.away,
      -Math.cos(angle) * flat,
    ];
    // Never in the surface itself: the eye is above the water, or below it.
    const level = sea.height(eye[0], eye[2]);
    // Once below, it stays there until it looks up again, also when a wave passes.
    isBelow = now.up < BELOW && (isBelow || eye[1] < level - 0.5);
    eye[1] = isBelow
      ? Math.min(eye[1], level - 0.5, -0.5)
      : Math.max(eye[1], level + 0.5, 0.3);
    return { eye, target, bearing: turn(0, now.around) };
  };

  return {
    zoomIn: () => zoom(1 / ZOOM_STEP),
    zoomOut: () => zoom(ZOOM_STEP),
    turnLeft: () => move(-3 * TURN_STEP, 0),
    turnRight: () => move(3 * TURN_STEP, 0),
    turnUp: () => move(0, TURN_STEP),
    turnDown: () => move(0, -TURN_STEP),
    reset,
    dive,
    look,
    get isMoving() {
      return Object.keys(now).some(
        (key) => Math.abs(now[key] - wanted[key]) > 0.001
      );
    },
  };
};
