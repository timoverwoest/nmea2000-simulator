import { attempt, request } from "./api.js";
import { field, h, setText } from "./dom.js";
import { number, t } from "./i18n.js";

const degrees = (value) => `${number(value)}°`;
const knots = (value) => `${number(value, 1)} kn`;
const celsius = (value) => `${number(value, 1)} °C`;
const percent = (value) => `${number(value)} %`;

const coordinate = (value, positive, negative) => {
  const size = Math.abs(value);
  const whole = Math.floor(size);
  const side = value < 0 ? negative : positive;
  return `${whole}° ${number((size - whole) * 60, 3)}′ ${side}`;
};

const BOAT = [
  [
    "position",
    (b) =>
      `${coordinate(b.latitude, "N", "S")} ${coordinate(b.longitude, "E", "W")}`,
  ],
  ["heading", (b) => degrees(b.heading)],
  ["course", (b) => degrees(b.course)],
  ["speed_water", (b) => knots(b.speed_water)],
  ["speed_ground", (b) => knots(b.speed_ground)],
  ["water_depth", (b) => `${number(b.depth, 1)} m`],
  [
    "wind_apparent",
    (b) => `${knots(b.wind_speed_apparent)} ${degrees(b.wind_angle_apparent)}`,
  ],
  [
    "wind_true",
    (b) => `${knots(b.wind_speed_true)} ${degrees(b.wind_angle_true)}`,
  ],
  ["roll", (b) => degrees(b.roll)],
  ["rudder", (b) => degrees(b.rudder)],
  ["engine", (b) => `${number(b.engine_rpm)} rpm`],
  ["engine_temperature", (b) => celsius(b.engine_temperature)],
  [
    "battery",
    (b) => `${number(b.battery_voltage, 2)} V ${percent(b.battery_charge)}`,
  ],
  ["fuel", (b) => percent(b.fuel)],
  ["water", (b) => percent(b.water)],
  ["water_temperature", (b) => celsius(b.water_temperature)],
  ["air_temperature", (b) => celsius(b.air_temperature)],
];

const TRAFFIC = [
  ["sent_rate", (s) => `${number(s.sent_rate)} ${t("per_second")}`],
  ["received_rate", (s) => `${number(s.received_rate, 1)} ${t("per_second")}`],
  ["bus_load", (s) => percent(s.bus_load)],
  ["total", (s) => `${number(s.sent)} / ${number(s.received)}`],
];

const PROTECTION = [
  ["cpu", (p) => percent(p.cpu)],
  ["skipped", (p) => number(p.skipped)],
  ["refused", (p) => number(p.refused)],
];

const MAX_LOAD = ["max_load", 10, 100, 5, percent];
const SLIDERS = [
  ["target_heading", 0, 359, 1, degrees],
  ["wind_speed", 0, 50, 1, (value) => `${number(value)} kn`],
  ["wind_direction", 0, 359, 1, degrees],
  ["depth", 1, 50, 0.5, (value) => `${number(value, 1)} m`],
];

const control = (changes) =>
  attempt(() => request("PATCH", "controls", changes));

const tiles = (specification) => {
  const values = new Map();
  const list = h(
    "dl",
    { className: "tiles" },
    specification.map(([key]) => {
      const value = h("dd", {}, "–");
      values.set(key, value);
      return h("div", {}, h("dt", {}, t(key)), value);
    })
  );
  const update = (data) => {
    for (const [key, format] of specification) {
      setText(values.get(key), format(data));
    }
  };
  return { list, update };
};

const createSlider = ([key, min, max, step, format]) => {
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
  const update = (value) => {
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

const createChoice = (key, options) => {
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

export const createOverview = (info) => {
  const profile = createChoice("profile", info.profiles);
  const scenario = createChoice("scenario", info.scenarios);
  const boat = tiles(BOAT);
  const traffic = tiles(TRAFFIC);
  const protection = tiles(PROTECTION);
  const maxLoad = createSlider(MAX_LOAD);
  const sliders = SLIDERS.map(createSlider);
  const switches = Array.from({ length: 28 }, (_, index) =>
    h("input", {
      type: "checkbox",
      "aria-label": t("switch", { number: index + 1 }),
      onchange: () =>
        control({ switches: switches.map((item) => item.checked) }),
    })
  );

  const element = h(
    "section",
    { className: "view" },
    h(
      "div",
      { className: "columns" },
      h(
        "section",
        { className: "card" },
        h("h2", {}, t("controls")),
        h("h3", {}, t("profile")),
        profile.element,
        h("p", { className: "hint" }, t("profile_hint")),
        h("h3", {}, t("scenario")),
        scenario.element,
        sliders.map((slider) => slider.element)
      ),
      h(
        "section",
        { className: "card" },
        h("h2", {}, t("traffic")),
        traffic.list,
        h("h2", {}, t("protection")),
        h(
          "p",
          { className: "hint" },
          t("protection_hint", { cpu: info.max_cpu })
        ),
        maxLoad.element,
        protection.list,
        h("h2", {}, t("switches")),
        h("p", { className: "hint" }, t("switches_hint")),
        h(
          "div",
          { className: "switches" },
          switches.map((input, index) => h("label", {}, input, `${index + 1}`))
        )
      )
    ),
    h("section", { className: "card" }, h("h2", {}, t("boat")), boat.list)
  );

  const update = (status) => {
    boat.update(status.boat);
    traffic.update(status.traffic);
    protection.update(status.protection);
    for (const slider of [maxLoad, ...sliders]) {
      slider.update(status.controls[slider.key]);
    }
    profile.update(status.controls.profile);
    scenario.update(status.controls.scenario);
    switches.forEach((input, index) => {
      input.checked = status.controls.switches[index];
    });
  };
  return { element, update };
};
