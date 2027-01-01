// How the boat is steered: along a heading or the wind, to a waypoint, in a zigzag, or
// with a fixed rudder.
import { degrees, rudder } from "./boat.js";
import { control, createChoice, createSlider } from "./controls.js";
import { field, h, setText } from "./dom.js";
import { number, t } from "./i18n.js";

const SLIDERS = [
  ["target_heading", 0, 359, 1, degrees],
  ["steer_wind_angle", -180, 180, 1, rudder],
  ["heading_variation", 0, 45, 1, (value) => `± ${degrees(value)}`],
  ["rudder_angle", -35, 35, 1, rudder],
];
// What each way of steering uses.
const USED = {
  keep_heading: ["target_heading", "heading_variation"],
  wind_angle: ["steer_wind_angle", "heading_variation"],
  waypoint: ["heading_variation"],
  zigzag: ["target_heading", "heading_variation", "rudder_angle"],
  fixed_rudder: ["rudder_angle"],
};

const createWaypoint = () => {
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
    away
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
  const waypoint = createWaypoint();
  const hint = h("p", { className: "hint" });
  const element = [
    h("h3", {}, t("way_of_steering")),
    steering.element,
    hint,
    waypoint.element,
    ...sliders.map((slider) => slider.element),
  ];
  const update = (status) => {
    const { controls } = status;
    steering.update(controls.steering);
    setText(hint, t(`${controls.steering}_hint`));
    waypoint.update(status);
    for (const slider of sliders) {
      slider.update(
        controls[slider.key],
        !USED[controls.steering].includes(slider.key)
      );
    }
  };
  return { element, update };
};
