// How the boat is steered: along a heading or the wind, to a waypoint, in a zigzag, or
// with a fixed rudder.
import { degrees, rudder } from "./boat.js";
import {
  control,
  createChoice,
  createSlider,
  createSwitch,
} from "./controls.js";
import { field, h, setText } from "./dom.js";
import { number, t, time } from "./i18n.js";

const SLIDERS = [
  ["target_heading", 0, 359, 1, degrees],
  ["steer_wind_angle", -180, 180, 1, rudder],
  ["heading_variation", 0, 45, 1, (value) => `± ${degrees(value)}`],
  [
    "tack_length",
    0.2,
    10,
    0.1,
    (value) => t("miles", { value: number(value, 1) }),
  ],
  ["rudder_angle", -35, 35, 1, rudder],
];
// What each way of steering uses.
const USED = {
  keep_heading: ["target_heading", "heading_variation"],
  wind_angle: ["steer_wind_angle", "heading_variation"],
  waypoint: ["heading_variation", "tack_length"],
  zigzag: ["target_heading", "heading_variation", "rudder_angle"],
  fixed_rudder: ["rudder_angle"],
};

const describeBarrier = (barrier, tideUse) => {
  const { depth, needed, tide_helps: tideHelps } = barrier;
  const tide = tideHelps ? ` ${t("barrier_tide")}` : "";
  if (depth === null || (depth <= 0 && !tideHelps)) return t("barrier_land");
  if (depth <= 0) return `${t("barrier_dry")}${tide}`;
  if (depth >= needed) return t("barrier_time");
  const values = {
    depth: number(depth, 1),
    missing: number(needed - depth, 1),
  };
  return `${t(`barrier_${tideUse}`, values)}${tide}`;
};

const describeRoute = ({ route, controls }) => {
  const { state, complete, distance, waiting, barrier } = route;
  const isWaypoint = controls.steering === "waypoint";
  if (!controls.avoid_shallows) return t("route_ignored");
  if (["moored", "anchored"].includes(controls.scenario)) return "";
  if (route.paused) return t("route_paused");
  if (state === "nothing" && route.has_chart) return t("route_straight");
  if (state === "error" && route.has_chart) return t("route_retry");
  if (state !== "live") return t(`route_${state}`);
  if (!isWaypoint) return t("chart_live");
  const texts = [
    t(complete ? "route_live" : "route_partly", {
      distance: number(distance, 1),
    }),
  ];
  // Less than five minutes is not worth a word.
  if (waiting > 0.08) {
    texts.push(t("route_waiting_tide", { hours: number(waiting, 1) }));
  }
  if (barrier) texts.push(describeBarrier(barrier, controls.tide_use));
  return texts.join(" ");
};

const describeHalt = ({ halt, controls }) => {
  if (halt.reason === "tide") {
    return t("halt_tide", { time: time(halt.until) });
  }
  if (halt.reason === "end") return t("halt_end");
  return t(controls.steering === "waypoint" ? "halt_waypoint" : "halt_shallow");
};

const createWaypoint = (tackings) => {
  const tacking = createChoice("tacking", tackings);
  const hint = h("p", { className: "hint" });
  const inputs = [
    ["latitude", 80],
    ["longitude", 180],
  ].map(([key, limit]) => ({
    key,
    input: h("input", {
      type: "number",
      min: -limit,
      max: limit,
      step: "any",
      required: true,
    }),
  }));
  const away = h("p", { role: "status" });
  const element = h(
    "form",
    {
      className: "stack",
      onsubmit: (event) => {
        event.preventDefault();
        control({ waypoint: inputs.map(({ input }) => input.valueAsNumber) });
      },
    },
    h(
      "div",
      { className: "row" },
      inputs.map(({ key, input }) => field(t(key), input)),
      h("button", { type: "submit", className: "button" }, t("waypoint_set"))
    ),
    away,
    h("h3", {}, t("tacking")),
    tacking.element,
    hint
  );
  // The fields follow the settings, but never while the user is typing.
  let shown = "";
  const update = ({ boat, controls }) => {
    element.hidden = controls.steering !== "waypoint";
    if (shown !== controls.waypoint.join()) {
      shown = controls.waypoint.join();
      inputs.forEach(({ input }, index) => {
        input.value = Number(controls.waypoint[index].toFixed(5));
      });
    }
    tacking.update(controls.tacking);
    setText(hint, t(`tacking_${controls.tacking}_hint`));
    setText(
      away,
      t("waypoint_away", {
        distance: number(boat.waypoint_distance, 1),
        direction: number(boat.waypoint_bearing),
      })
    );
  };
  return { element, update };
};

export const createSteering = (info) => {
  const steering = createChoice("steering", info.steerings);
  const sliders = SLIDERS.map(createSlider);
  const waypoint = createWaypoint(info.tackings);
  const avoids = createSwitch("avoid_shallows");
  const tideUse = createChoice("tide_use", info.tide_uses);
  const clearance = createSlider([
    "keel_clearance",
    0,
    10,
    0.5,
    (value) => t("meters", { value: number(value, 1) }),
  ]);
  const hint = h("p", { className: "hint" });
  const tideHint = h("p", { className: "hint" });
  const route = h("p", { role: "status" });
  const halt = h("p", { className: "notice overloaded", hidden: true });
  // Only of use while the boat looks at the depths.
  const wishes = h(
    "div",
    { className: "stack" },
    tideUse.element,
    tideHint,
    clearance.element
  );
  const element = [
    // The outer element stays on the page, so that a screen reader tells the change.
    h("div", { role: "status" }, halt),
    h("h3", {}, t("way_of_steering")),
    steering.element,
    hint,
    waypoint.element,
    ...sliders.map((slider) => slider.element),
    h("h3", {}, t("shallow_water")),
    avoids.element,
    h("p", { className: "hint" }, t("avoid_shallows_hint")),
    route,
    wishes,
  ];
  const update = (status) => {
    const { controls } = status;
    steering.update(controls.steering);
    setText(hint, t(`${controls.steering}_hint`));
    waypoint.update(status);
    halt.hidden = !status.halt;
    setText(halt, status.halt ? describeHalt(status) : "");
    avoids.input.checked = controls.avoid_shallows;
    wishes.hidden = !controls.avoid_shallows;
    setText(route, describeRoute(status));
    tideUse.update(controls.tide_use);
    setText(tideHint, t(`tide_${controls.tide_use}_hint`));
    clearance.update(controls.keel_clearance, false);
    for (const slider of sliders) {
      if (slider.key === "tack_length") {
        slider.element.hidden = controls.steering !== "waypoint";
      }
      slider.update(
        controls[slider.key],
        !USED[controls.steering].includes(slider.key) ||
          (slider.key === "tack_length" && controls.tacking !== "fixed")
      );
    }
  };
  return { element, update };
};
