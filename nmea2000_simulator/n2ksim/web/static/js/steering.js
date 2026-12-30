// How the boat is steered: along a heading, in a zigzag, or with a fixed rudder.
import { degrees, rudder } from "./boat.js";
import { createChoice, createSlider } from "./controls.js";
import { h, setText } from "./dom.js";
import { t } from "./i18n.js";

const SLIDERS = [
  ["target_heading", 0, 359, 1, degrees],
  ["heading_variation", 0, 45, 1, (value) => `± ${degrees(value)}`],
  ["rudder_angle", -35, 35, 1, rudder],
];
// What a way of steering does not use.
const UNUSED = {
  keep_heading: ["rudder_angle"],
  zigzag: [],
  fixed_rudder: ["target_heading", "heading_variation"],
};

export const createSteering = (info) => {
  const steering = createChoice("steering", info.steerings);
  const sliders = SLIDERS.map(createSlider);
  const hint = h("p", { className: "hint" });
  const element = [
    h("h3", {}, t("way_of_steering")),
    steering.element,
    hint,
    ...sliders.map((slider) => slider.element),
  ];
  const update = ({ controls }) => {
    steering.update(controls.steering);
    setText(hint, t(`${controls.steering}_hint`));
    for (const slider of sliders) {
      slider.update(
        controls[slider.key],
        UNUSED[controls.steering].includes(slider.key)
      );
    }
  };
  return { element, update };
};
