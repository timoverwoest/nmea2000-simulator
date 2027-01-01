// Controls which change the settings of the boat.
import { attempt, request } from "./api.js";
import { field, h, setText } from "./dom.js";
import { t } from "./i18n.js";

export const control = (changes) =>
  attempt(() => request("PATCH", "controls", changes));

// Buttons of which one is chosen.
export const createChoice = (key, options) => {
  const buttons = options.map((option) =>
    h(
      "button",
      {
        type: "button",
        className: "button",
        "aria-pressed": "false",
        onclick: () => control({ [key]: option }),
      },
      t(option)
    )
  );
  const element = h(
    "div",
    { className: "row", role: "group", "aria-label": t(key) },
    buttons
  );
  const update = (value) =>
    options.forEach((option, index) =>
      buttons[index].setAttribute("aria-pressed", String(option === value))
    );
  return { element, update };
};

export const createSlider = ([key, min, max, step, format]) => {
  const output = h("output", {}, "");
  // While the user moves the slider, the status must not move it back.
  let held = 0;
  const input = h("input", {
    type: "range",
    min,
    max,
    step,
    "aria-label": t(key),
    oninput: () => {
      held = Date.now() + 1500;
      setText(output, format(input.valueAsNumber));
    },
    onchange: () => control({ [key]: input.valueAsNumber }),
  });
  const update = (value, disabled = false) => {
    input.disabled = disabled;
    if (Date.now() < held) return;
    input.valueAsNumber = value;
    setText(output, format(value));
  };
  const element = field(
    h("span", {}, `${t(key)}: `, output),
    input,
    "field wide"
  );
  return { key, element, update };
};

export const createSwitch = (key) => {
  const input = h("input", {
    type: "checkbox",
    onchange: () => control({ [key]: input.checked }),
  });
  const element = h("label", { className: "check" }, input, t(key));
  return { key, input, element };
};
