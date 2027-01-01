// The 3D view of the yacht at sea. It only exists while it is open, and it draws with the
// values which the page gets anyway: the computer with Home Assistant does nothing extra.
import { request } from "./api.js";
import { degrees, knots } from "./boat.js";
import { h, setText } from "./dom.js";
import { number, t } from "./i18n.js";
import { createCamera } from "./scene-camera.js";
import {
  RADIANS,
  attitude,
  lookAt,
  multiply,
  perspective,
  swing,
  transform,
} from "./scene-math.js";
import { createMotion } from "./scene-motion.js";
import { createRenderer } from "./scene-render.js";
import { createSails } from "./scene-sails.js";
import {
  createSea,
  describeLight,
  describeSea,
  sunDirection,
} from "./scene-sea.js";
import { createSpray } from "./scene-spray.js";
import { buildYacht, lightsOn, planYacht } from "./scene-yacht.js";

const FIELD_OF_VIEW = 42 * RADIANS;
// The sharpness, and the rings and sectors of the sea. The view starts with the first, and
// takes the next when the device cannot draw fast enough.
const DETAILS = [
  [2, [170, 220]],
  [1.4, [140, 180]],
  [1, [110, 140]],
  [0.7, [80, 110]],
  [0.5, [64, 90]],
];
// Less than 27 pictures per second is too slow; a phone which saves power shows 30.
const SLOW_MS = 37;
const MEASURED = 40;
const ENOUGH_MS = 2000;
const BREAK_MS = 400;
const QUIET_MS = 5000;
const SUN_MS = 60000;
// How much of the movement is left for who wants less of it.
const CALM = 0.3;

const button = (text, label, onclick) =>
  h(
    "button",
    {
      type: "button",
      className: "button map-button",
      "aria-label": label,
      title: label,
      onclick,
    },
    text
  );

const describe = ({ boat }) =>
  [
    t(boat.activity),
    `${t("speed_water")} ${knots(boat.speed_water)}`,
    `${t("wind_apparent")} ${knots(boat.wind_speed_apparent)} ${degrees(boat.wind_angle_apparent)}`,
    `${t("heel")} ${degrees(Math.abs(boat.heel))}`,
    boat.wave_height === null
      ? t("scene_waves_guessed")
      : `${t("waves")} ${number(boat.wave_height, 1)} m`,
  ].join(" · ");

// Returns the element, and what the page calls: "update" with each new status, and "close".
export const createScene = (yacht) => {
  const plan = planYacht(yacht);
  const parts = buildYacht(plan);
  const sails = createSails(plan);
  const sea = createSea();
  const spray = createSpray();
  const motion = createMotion();
  const stillness = window.matchMedia("(prefers-reduced-motion: reduce)");

  const canvas = h("canvas", {
    className: "scene-canvas",
    tabIndex: 0,
    // It has its own keys, so a screen reader has to let them through.
    role: "application",
    "aria-label": t("scene_label"),
    "aria-describedby": "scene-hint",
  });
  const message = h("p", {
    className: "map-hint",
    role: "status",
    hidden: true,
  });
  const values = h("p", { className: "reading" });
  const camera = createCamera(canvas, plan.length);

  let renderer = null;
  let frame = 0;
  let last = null;
  let status = null;
  let heard = 0;
  let time = 0;
  const clouds = [0, 0];
  let paused = false;
  let closed = false;
  let detail = 0;
  let measured = [];
  let wasLong = false;
  let isStale = true;
  let light = null;
  let lightTime = -Infinity;

  const say = (text) => {
    message.hidden = !text;
    setText(message, text);
  };

  const resize = () => {
    const ratio = Math.min(window.devicePixelRatio || 1, DETAILS[detail][0]);
    const width = Math.max(1, Math.round(canvas.clientWidth * ratio));
    const height = Math.max(1, Math.round(canvas.clientHeight * ratio));
    if (canvas.width === width && canvas.height === height) return;
    canvas.width = width;
    canvas.height = height;
    isStale = true;
  };

  const measure = (milliseconds) => {
    // One long break says nothing about the speed: the page was in the background.
    const isBreak = milliseconds > BREAK_MS && !wasLong;
    wasLong = milliseconds > BREAK_MS;
    if (isBreak) return;
    measured.push(milliseconds);
    const total = measured.reduce((sum, value) => sum + value, 0);
    if (measured.length < MEASURED && total < ENOUGH_MS) return;
    // The middle one, because a single hitch does not count.
    const middle = measured.sort((a, b) => a - b)[
      Math.floor(measured.length / 2)
    ];
    measured = [];
    if (middle > SLOW_MS && detail < DETAILS.length - 1) {
      detail += 1;
      renderer.setDetail(DETAILS[detail][1]);
    }
  };

  const findLights = (model, bearing) => {
    if (!light.isDark) return [];
    return lightsOn(motion.now.activity, bearing, plan.length)
      .map((tint, index) => tint && { place: parts.lights[index], tint })
      .filter(Boolean)
      .map(({ place, tint }) => ({ place: transform(model, place), tint }));
  };

  const moveWorld = (seconds) => {
    const calm = stillness.matches ? CALM : 1;
    const wanted = describeSea(status);
    sea.set({ ...wanted, height: wanted.height * calm }, seconds);
    const { heading, leeway, speed } = motion.now;
    const way = heading + leeway;
    const passing = [Math.sin(way) * speed, -Math.cos(way) * speed];
    sea.step(seconds * calm, passing[0] * seconds, passing[1] * seconds);
    motion.step(seconds, sea, plan);
    time += seconds;
    const drift = seconds * sea.wind * 0.0012 * calm;
    clouds[0] = (clouds[0] - Math.sin(sea.windFrom) * drift) % 256;
    clouds[1] = (clouds[1] + Math.cos(sea.windFrom) * drift) % 256;
    return passing;
  };

  const sailSpray = (seconds, model, passing) => {
    if (stillness.matches) {
      spray.clear();
      return;
    }
    const { heading, speed, sinking } = motion.now;
    const bow = transform(model, [0, 0.05, -plan.waterline * 0.47]);
    const [s, c] = [Math.sin(heading), Math.cos(heading)];
    spray.step(seconds, {
      bow: [bow[0], Math.max(0, sea.height(bow[0], bow[2])), bow[2]],
      aside: [c, s],
      ahead: [s, -c],
      speed,
      dive: sinking,
      wind: [
        -Math.sin(sea.windFrom) * sea.wind,
        Math.cos(sea.windFrom) * sea.wind,
      ],
      passing,
    });
  };

  const drawFrame = (now) => {
    frame = requestAnimationFrame(drawFrame);
    const past = last === null ? 0 : now - last;
    last = now;
    if (!status) return;
    resize();
    if (now - lightTime > SUN_MS) {
      lightTime = now;
      const { latitude, longitude } = status.boat;
      light = describeLight(sunDirection(latitude, longitude, Date.now()));
    }
    say(Date.now() - heard > QUIET_MS ? t("offline") : "");
    // A picture which stands still does not have to be drawn again.
    if (paused && !isStale && !camera.isMoving) return;
    isStale = false;
    measure(past);
    // After a break, the boat goes on where it was.
    const seconds = Math.min(past / 1000, 0.1);
    let passing = [0, 0];
    if (!paused) passing = moveWorld(seconds);
    const state = motion.now;
    const model = attitude(
      state.heave,
      state.heading,
      state.pitch,
      state.heel + state.roll
    );
    if (!paused) sailSpray(seconds, model, passing);

    const { eye, target, bearing } = camera.look(
      seconds,
      state.heading,
      plan,
      sea
    );
    const { view, right, up, back } = lookAt(eye, target);
    const aspect = canvas.width / canvas.height;
    // On an upright screen, the whole boat has to fit in the width.
    const field = Math.min(FIELD_OF_VIEW / Math.min(1, aspect ** 0.5), 1.25);
    const tall = Math.tan(field / 2);
    const mainAngle = state.side * state.main;
    const isSailing = state.hoist > 0.03;
    const movable = [
      ["rudder", swing(plan.rudder, state.rudder)],
      ["boom", swing([0, 0, plan.mast.at(plan.main.tack)], mainAngle)],
      ["vane", swing([0, 0, plan.mast.at(plan.mast.top)], -state.angle)],
      ...parts.follow(state),
    ];
    if (!isSailing) movable.push(["cover", movable[1][1]]);
    if (state.hoist < 0.95) movable.push(["roll", null]);
    if (state.activity === "anchored") movable.push(["chain", null]);
    const white = 0.25 + 0.7 * light.day;
    const dropCount = spray.write(
      [white, white, white],
      findLights(model, bearing)
    );
    renderer.draw({
      model,
      movable,
      sailVertices: isSailing
        ? sails.update({
            side: state.side,
            mainAngle: state.main,
            jibAngle: state.jib,
            flap: stillness.matches ? 0 : state.flap,
            reef: state.reef,
            hoist: state.hoist,
            time,
          })
        : null,
      dropData: spray.data,
      dropCount,
      values: {
        uCamera: multiply(perspective(field, aspect, 0.4, 5000), view),
        uEye: eye,
        uRight: right,
        uUp: up,
        uBack: back,
        uView: [tall * aspect, tall],
        uSun: light.direction,
        uSunColor: light.color,
        uZenith: light.zenith,
        uHorizon: light.horizon,
        uDay: light.day,
        uCloudsAt: clouds,
        uWaves: sea.shape,
        uPhases: sea.phases,
        uOffset: sea.offset,
        uWind: sea.wind,
        uTime: time % 8192,
        uBoat: [
          Math.sin(state.heading),
          Math.cos(state.heading),
          state.rate / Math.max(state.speed, 1),
          0,
        ],
        uHull: [plan.waterline / 2, plan.beam / 2, state.speed, 0],
        uPixels: canvas.height / (2 * tall),
      },
    });
  };

  const start = () => {
    renderer = createRenderer(canvas, parts, sails);
    if (!renderer) {
      say(t("scene_impossible"));
      return;
    }
    renderer.setDetail(DETAILS[detail][1]);
    last = null;
    isStale = true;
    frame = requestAnimationFrame(drawFrame);
  };
  canvas.addEventListener("webglcontextlost", (event) => {
    // After a failed start, the message about that stays.
    if (closed || !renderer) return;
    event.preventDefault();
    cancelAnimationFrame(frame);
    say(t("scene_interrupted"));
  });
  canvas.addEventListener("webglcontextrestored", () => {
    if (!closed) start();
  });

  const pause = h(
    "button",
    {
      type: "button",
      className: "button",
      "aria-pressed": "false",
      onclick: () => {
        paused = !paused;
        isStale = true;
        pause.setAttribute("aria-pressed", String(paused));
      },
    },
    t("scene_pause")
  );
  const element = h(
    "div",
    { className: "stack" },
    h(
      "div",
      { className: "map scene" },
      canvas,
      message,
      h(
        "div",
        { className: "map-buttons" },
        button("+", t("zoom_in"), () => camera.zoomIn()),
        button("−", t("zoom_out"), () => camera.zoomOut()),
        button("↺", t("scene_left"), () => camera.turnLeft()),
        button("↻", t("scene_right"), () => camera.turnRight()),
        button("↑", t("scene_up"), () => camera.turnUp()),
        button("↓", t("scene_down"), () => camera.turnDown()),
        button("⌂", t("scene_reset"), camera.reset),
        button("≈", t("scene_below"), camera.dive)
      )
    ),
    values,
    h("div", { className: "row" }, pause),
    h("p", { className: "hint", id: "scene-hint" }, t("scene_hint"))
  );

  const update = (fresh) => {
    status = fresh;
    heard = Date.now();
    motion.update(fresh);
    setText(values, describe(fresh));
  };
  const close = () => {
    closed = true;
    cancelAnimationFrame(frame);
    renderer?.remove();
    renderer = null;
    // The dialog would otherwise keep everything until it opens again.
    element.remove();
  };
  start();
  return { element, update, close };
};

// The yacht as the user described it.
export const loadScene = async () =>
  createScene((await request("GET", "yacht")).yacht);
