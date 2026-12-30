// The values of the boat as text.
import { h, setText } from "./dom.js";
import { number, t } from "./i18n.js";
import { createSource } from "./source.js";

export const degrees = (value) => `${number(value)}°`;
export const knots = (value) => `${number(value, 1)} kn`;
export const percent = (value) => `${number(value)} %`;
const celsius = (value) => `${number(value, 1)} °C`;
const meters = (value) => (value === null ? "–" : `${number(value, 1)} m`);

const coordinate = (value, positive, negative) => {
  const size = Math.abs(value);
  const whole = Math.floor(size);
  const side = value < 0 ? negative : positive;
  return `${whole}° ${number((size - whole) * 60, 3)}′ ${side}`;
};

export const rudder = (value) => {
  const size = degrees(Math.abs(value));
  if (Math.abs(value) < 0.5) return size;
  return `${size} ${t(value > 0 ? "starboard" : "port_side")}`;
};

export const SAILING = [
  [
    "position",
    (b) =>
      `${coordinate(b.latitude, "N", "S")} ${coordinate(b.longitude, "E", "W")}`,
  ],
  ["heading", (b) => degrees(b.heading)],
  ["course", (b) => degrees(b.course)],
  ["speed_water", (b) => knots(b.speed_water)],
  ["speed_ground", (b) => knots(b.speed_ground)],
  ["rudder", (b) => rudder(b.rudder)],
  ["water_depth", (b) => meters(b.depth)],
  [
    "wind_apparent",
    (b) => `${knots(b.wind_speed_apparent)} ${degrees(b.wind_angle_apparent)}`,
  ],
  [
    "wind_true",
    (b) => `${knots(b.wind_speed_true)} ${degrees(b.wind_angle_true)}`,
  ],
  ["current", (b) => `${knots(b.current_drift)} ${degrees(b.current_set)}`],
];

// Of the rest, only this is shown when the boat has no instrument for it, and the
// internet does not tell it either.
const ALWAYS = new Set(["polar_speed", "performance_now"]);

export const REST = [
  ["polar_speed", (b) => knots(b.polar_speed)],
  ["performance_now", (b) => percent(b.performance)],
  ["chart_depth", (b) => meters(b.chart_depth)],
  ["tide", (b) => meters(b.tide)],
  ["roll", (b) => degrees(b.roll)],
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
];

// Values of the boat, each with where it comes from.
export const boatTiles = (specification) => {
  const { list, update: updateValues } = tiles(specification);
  const essential = new Set([...ALWAYS, ...SAILING.map(([key]) => key)]);
  const sources = specification.map(([key], index) => {
    const source = createSource();
    const element = list.children[index];
    element.append(h("dd", { className: "origin" }, source.element));
    return { key, element, source };
  });
  const update = ({ boat, sources: found }) => {
    updateValues(boat);
    for (const { key, element, source } of sources) {
      const { sent, internet } = found[key];
      source.update(found[key]);
      element.hidden = !(essential.has(key) || sent.length || internet);
    }
  };
  return { list, update };
};

export const tiles = (specification) => {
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
