// Tests of how the 3D view opens, draws, pauses, and closes. A small imitation of a browser
// is enough for that; what the picture looks like, it cannot tell. See test_scene.py.
import SHAPE from "../nmea2000_simulator/n2ksim/data/example_shape.json" with { type: "json" };

const check = (condition, text) => {
  if (!condition) throw new Error(text);
};
const ROOT = "../nmea2000_simulator/n2ksim/web/static/js/";

class Element {
  constructor(tag) {
    Object.assign(this, {
      tag, children: [], listeners: {}, attributes: {}, dataset: {}, style: {},
      hidden: false, className: "", clientWidth: 800, clientHeight: 400, parent: null,
    });
    Object.assign(this, { onclick: null, type: "", id: "", tabIndex: -1, title: "", value: "" });
    this.classList = { add() {}, remove() {}, toggle() {}, contains: () => false };
    this.open = false;
  }
  get textContent() {
    return this.children.map((child) => child.textContent ?? String(child)).join("");
  }
  set textContent(text) {
    this.children = [text];
  }
  addEventListener(name, listener, { once } = {}) {
    (this.listeners[name] ??= []).push({ listener, once });
  }
  send(name, event = {}) {
    const all = this.listeners[name] ?? [];
    this.listeners[name] = all.filter(({ once }) => !once);
    for (const { listener } of all) listener({ preventDefault() {}, ...event });
  }
  setAttribute(name, value) {
    this.attributes[name] = value;
  }
  append(...children) {
    for (const child of children) if (child instanceof Element) child.parent = this;
    this.children.push(...children);
  }
  replaceChildren(...children) {
    this.children = [];
    this.append(...children);
  }
  remove() {
    if (this.parent) this.parent.children = this.parent.children.filter((child) => child !== this);
    this.parent = null;
  }
  getBoundingClientRect() {
    return { left: 0, top: 0, width: 800, height: 400 };
  }
  showModal() {
    this.open = true;
  }
  close() {
    this.open = false;
    this.send("close");
  }
  getContext() {
    return createContext();
  }
  find(wanted) {
    for (const child of this.children) {
      if (!(child instanceof Element)) continue;
      const found = wanted(child) ? child : child.find(wanted);
      if (found) return found;
    }
    return null;
  }
}

// Only what the renderer asks for; everything else is a function which does nothing.
const graphics = { mode: "works", pictures: 0, lost: 0 };
const createContext = () => {
  if (graphics.mode === "none") return null;
  const known = {
    LINK_STATUS: "link",
    ACTIVE_UNIFORMS: "uniforms",
    getProgramParameter: (_, name) => (name === "link" ? graphics.mode !== "broken" : 0),
    getAttribLocation: () => 0,
    getShaderInfoLog: () => "",
    getProgramInfoLog: () => "",
    drawArrays: () => {
      graphics.pictures += 1;
    },
    getExtension: () => ({
      loseContext: () => {
        graphics.lost += 1;
      },
    }),
  };
  return new Proxy(known, {
    get: (target, name) =>
      name in target ? target[name] : /^[A-Z]/.test(String(name)) ? name : () => ({}),
  });
};

const frames = new Map();
let [nextFrame, clock] = [0, 0];
const draw = (count, milliseconds = 16) => {
  for (let index = 0; index < count; index++) {
    clock += milliseconds;
    const waiting = [...frames.values()];
    frames.clear();
    for (const frame of waiting) frame(clock);
  }
};
const elements = {};
const setGlobal = (name, value) =>
  Object.defineProperty(globalThis, name, { value, configurable: true, writable: true });
setGlobal("window", {
  devicePixelRatio: 2,
  localStorage: { getItem: () => "en", setItem() {} },
  matchMedia: () => ({ matches: false }),
});
setGlobal("navigator", { language: "en" });
setGlobal("document", {
  createElement: (tag) => new Element(tag),
  createElementNS: (_, tag) => new Element(tag),
  getElementById: (id) => (elements[id] ??= new Element(id)),
});
setGlobal("requestAnimationFrame", (frame) => {
  frames.set(++nextFrame, frame);
  return nextFrame;
});
setGlobal("cancelAnimationFrame", (frame) => frames.delete(frame));
setGlobal("setInterval", () => 1);
setGlobal("clearInterval", () => {});
const design = {
  length: 10.68, waterline: 9.23, beam: 3.45, draft: 2.2, displacement: 5870,
  sail_area: 78.5, sensor_height: 17.2, helm: "tiller",
};
const yacht = { design, shape: SHAPE };
// The test decides when the server answers.
let answer = null;
setGlobal("fetch", (address) =>
  new Promise((resolve) => {
    const reply = (body) => resolve({ ok: true, json: async () => body });
    if (address === "api/yacht") answer = () => reply({ yacht });
    else reply([]);
  })
);

const settle = async () => {
  for (let round = 0; round < 5; round++) {
    await new Promise((resolve) => setTimeout(resolve, 0));
  }
};
// Loading a module takes longer than a promise.
const until = async (condition) => {
  for (let round = 0; round < 1000 && !condition(); round++) await settle();
  check(condition(), "it takes too long");
};

const status = {
  controls: { scenario: "sailing" },
  boat: {
    activity: "sailing", latitude: 54, longitude: 8, heading: 90, heel: 20, rudder: 0,
    leeway: 3, speed_water: 6, wind_speed_apparent: 15, wind_angle_apparent: 315,
    wind_speed_true: 12, wind_angle_true: 300, wave_height: null, wave_period: null,
    wave_direction: null,
  },
};

const { createScene } = await import(`${ROOT}scene.js`);
const { createChart } = await import(`${ROOT}chart.js`);
const canvasOf = (scene) => scene.element.find((child) => child.tag === "canvas");
const messageOf = (scene) => scene.element.find((child) => child.attributes.role === "status" || child.role === "status");
const buttonOf = (element, text) =>
  element.find((child) => child.tag === "button" && child.textContent === text);

const start = (mode = "works") => {
  Object.assign(graphics, { mode, pictures: 0, lost: 0 });
  frames.clear();
  return createScene(yacht);
};

const tests = {
  "it waits for values, draws, and stops when it closes": () => {
    const scene = start();
    draw(3);
    check(graphics.pictures === 0, "nothing to draw yet");
    scene.update(status);
    draw(10);
    check(graphics.pictures >= 10, "draws");
    scene.close();
    check(frames.size === 0 && graphics.lost === 1, "stopped, and the memory is free");
  },
  "a pause draws nothing until the camera moves": () => {
    const scene = start();
    scene.update(status);
    draw(5);
    buttonOf(scene.element, "Pause").send("click");
    draw(5);
    graphics.pictures = 0;
    draw(30);
    check(graphics.pictures === 0, "still");
    canvasOf(scene).send("keydown", { key: "ArrowLeft" });
    draw(5);
    check(graphics.pictures > 0, "the camera moves");
    scene.close();
  },
  "a slow device gets a simpler picture, also a very slow one": () => {
    for (const [milliseconds, count] of [[60, 200], [700, 60]]) {
      const scene = start();
      scene.update(status);
      draw(2);
      const before = canvasOf(scene).width;
      draw(count, milliseconds);
      check(canvasOf(scene).width < before / 2, `${milliseconds} ms`);
      scene.close();
    }
    const scene = start();
    scene.update(status);
    draw(20);
    const before = canvasOf(scene).width;
    draw(1, 60000);
    draw(200);
    check(canvasOf(scene).width === before, "one break is not slow");
    scene.close();
  },
  "without 3D it tells so, and that message stays": () => {
    for (const mode of ["none", "broken"]) {
      const scene = start(mode);
      canvasOf(scene).send("webglcontextlost");
      check(messageOf(scene).textContent.includes("WebGL 2"), mode);
      check(!messageOf(scene).hidden && frames.size === 0, mode);
      check(graphics.lost === (mode === "broken" ? 1 : 0), "the memory is free");
      scene.close();
    }
  },
  "it goes on after the device took the picture away": () => {
    const scene = start();
    scene.update(status);
    draw(3);
    let isAsked = false;
    canvasOf(scene).send("webglcontextlost", {
      preventDefault: () => {
        isAsked = true;
      },
    });
    check(isAsked, "the browser only gives it back after this");
    check(frames.size === 0 && !messageOf(scene).hidden, "interrupted");
    canvasOf(scene).send("webglcontextrestored");
    graphics.pictures = 0;
    draw(3);
    check(graphics.pictures > 0 && messageOf(scene).hidden, "restored");
    scene.close();
    canvasOf(scene)?.send("webglcontextrestored");
    check(frames.size === 0, "a closed view does not start again");
  },
  "the page opens it once, and not when the user has left": async () => {
    graphics.mode = "works";
    frames.clear();
    const chart = createChart({ steerings: [],tackings: [],tide_uses: [] });
    const dialog = document.getElementById("dialog");
    const open = buttonOf(chart.element, "Open the 3D view");
    chart.show();
    answer = null;
    open.send("click");
    open.send("click");
    await until(() => answer);
    check(!dialog.open, "not before the answer");
    answer();
    await until(() => dialog.open);
    check(frames.size === 1, "one view");
    // The cards around it also want to know where every value comes from.
    const sources = new Proxy({}, { get: () => ({ sent: [], internet: false }) });
    const faster = {
      ...status, sources, received: {}, measured: {}, online: { places: {}, ais: {} },
      boat: { ...status.boat, speed_water: 7.7 },
      controls: {
        ...status.controls, steering: "keep_heading", waypoint: [54, 8], target_heading: 90,
        steer_wind_angle: 45, heading_variation: 0, tack_length: 1, rudder_angle: 0,
        keel_clearance: 1, tacking: "fastest", tide_use: "lowest", avoid_shallows: false,
      },
      route: {},
    };
    chart.update(faster);
    check(dialog.textContent.includes("7.7 kn"), "new values");
    dialog.close();
    check(frames.size === 0, "closed");
    check(!dialog.find((child) => child.tag === "canvas"), "nothing is left");

    // Another dialog came first.
    answer = null;
    open.send("click");
    await until(() => answer);
    dialog.replaceChildren("another");
    dialog.showModal();
    answer();
    await settle();
    check(dialog.textContent === "another" && frames.size === 0, "another dialog");
    dialog.close();

    answer = null;
    open.send("click");
    await until(() => answer);
    chart.hide();
    answer();
    await settle();
    check(!dialog.open && frames.size === 0, "another page");
  },
};

const say = globalThis.print ?? globalThis.console.log;
for (const [name, run] of Object.entries(tests)) {
  try {
    await run();
  } catch (error) {
    throw new Error(`${name}: ${error.message}\n${error.stack}`);
  }
  say(`ok ${name}`);
}
say(`${Object.keys(tests).length} passed`);
