import { control, createSlider } from "./controls.js";
import { h, setText } from "./dom.js";
import { number, t } from "./i18n.js";
import { createPlace } from "./place.js";
import { createPolar } from "./polar.js";

const degrees = (value) => `${number(value)}°`;
const knots = (value) => `${number(value, 1)} kn`;
const celsius = (value) => `${number(value, 1)} °C`;
const percent = (value) => `${number(value)} %`;
const meters = (value) => (value === null ? "–" : `${number(value, 1)} m`);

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
  ["polar_speed", (b) => knots(b.polar_speed)],
  ["performance_now", (b) => percent(b.performance)],
  ["water_depth", (b) => meters(b.depth)],
  ["chart_depth", (b) => meters(b.chart_depth)],
  ["tide", (b) => meters(b.tide)],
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
  ["pressure", (b) => `${number(b.pressure)} hPa`],
  [
    "waves",
    (b) =>
      b.wave_height === null || b.wave_period === null
        ? "–"
        : `${number(b.wave_height, 1)} m, ${number(b.wave_period, 1)} s`,
  ],
  ["current", (b) => `${knots(b.current_drift)} ${degrees(b.current_set)}`],
];

const TRAFFIC = [
  ["sent_rate", (s) => `${number(s.sent_rate)} ${t("per_second")}`],
  ["received_rate", (s) => `${number(s.received_rate, 1)} ${t("per_second")}`],
  ["bus_load", (s) => percent(s.bus_load)],
  ["longest_delay", (s) => `${number(s.longest_delay_ms)} ms`],
  ["total", (s) => `${number(s.sent)} / ${number(s.received)}`],
];

const PROTECTION = [
  ["cpu", (p) => percent(p.cpu)],
  ["skipped", (p) => number(p.skipped)],
  ["refused", (p) => number(p.refused)],
];

const SLIDERS = [
  ["target_heading", 0, 359, 1, degrees],
  ["wind_speed", 0, 50, 1, (value) => `${number(value)} kn`],
  ["wind_direction", 0, 359, 1, degrees],
  ["depth", 1, 50, 0.5, (value) => `${number(value, 1)} m`],
];

// Live data takes the place of these settings.
const LIVE = { wind_speed: "wind", wind_direction: "wind", depth: "depth" };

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
  const place = createPlace();
  const polar = createPolar();
  const boat = tiles(BOAT);
  const traffic = tiles(TRAFFIC);
  const protection = tiles(PROTECTION);
  const sliders = SLIDERS.map(createSlider);
  const live = h("p", { className: "hint", hidden: true }, t("live_hint"));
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
        sliders.map((slider) => slider.element),
        live
      ),
      place.element,
      polar.element,
      h(
        "section",
        { className: "card" },
        h("h2", {}, t("traffic")),
        traffic.list
      ),
      h(
        "section",
        { className: "card" },
        h("h2", {}, t("protection")),
        h(
          "p",
          { className: "hint" },
          t("protection_hint", { cpu: info.max_cpu })
        ),
        protection.list
      ),
      h(
        "section",
        { className: "card" },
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
    for (const slider of sliders) {
      const isLive = slider.key in LIVE && status.live[LIVE[slider.key]];
      slider.update(status.controls[slider.key], isLive);
    }
    live.hidden = !(status.live.wind || status.live.depth);
    place.update(status);
    polar.update(status);
    profile.update(status.controls.profile);
    scenario.update(status.controls.scenario);
    switches.forEach((input, index) => {
      input.checked = status.controls.switches[index];
    });
  };
  return { element, update };
};
