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
  if (typeof value !== "number") return degrees(value);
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
  // The simulator does not know these; a server such as Signal K can send them.
  ["optimum_wind_angle", (b) => degrees(b.optimum_wind_angle)],
  ["target_wind_angle", (b) => degrees(b.target_wind_angle)],
  ["target_speed", (b) => knots(b.target_speed)],
  ["vmg", (b) => knots(b.vmg)],
  ["vmg_performance", (b) => percent(b.vmg_performance)],
  ["mast_wind_angle", (b) => degrees(b.mast_wind_angle)],
  ["mean_wind_direction", (b) => degrees(b.mean_wind_direction)],
  ["chart_depth", (b) => meters(b.chart_depth)],
  ["tide", (b) => meters(b.tide)],
  ["roll", (b) => degrees(b.roll)],
  ["engine", (b) => `${number(b.engine_rpm)} rpm`],
  ["engine_temperature", (b) => celsius(b.engine_temperature)],
  [
    "battery",
    // Another device may send only one of the two.
    (b) =>
      [
        b.battery_voltage === undefined
          ? ""
          : `${number(b.battery_voltage, 2)} V`,
        b.battery_charge === undefined ? "" : percent(b.battery_charge),
      ]
        .filter(Boolean)
        .join(" "),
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

// More devices which send the same value would only make the page long.
const MAX_SENDERS = 3;

// The same value, as another device on the network sends it.
const createReceived = () => {
  const value = h("span", { className: "received-value" });
  const source = createSource();
  const element = h(
    "dd",
    { className: "origin", hidden: true },
    value,
    source.element
  );
  const update = (item, format) => {
    element.hidden = !item;
    if (!item) return;
    setText(value, format(item.values));
    source.update({ received: true, address: item.address });
  };
  return { element, update };
};

// The value which a sensor with an error sends.
const createMeasured = () => {
  const value = h("span", { className: "received-value" });
  const element = h(
    "dd",
    { className: "origin", hidden: true },
    value,
    h("span", { className: "badge source sent" }, t("with_error"))
  );
  const update = (values, format) => {
    element.hidden = !values;
    if (values) setText(value, format(values));
  };
  return { element, update };
};

// Values of the boat, each with where it comes from and what others say about it.
export const boatTiles = (specification) => {
  const { list, update: updateValues } = tiles(specification);
  const essential = new Set([...ALWAYS, ...SAILING.map(([key]) => key)]);
  const sources = specification.map(([key, format], index) => {
    const source = createSource();
    const element = list.children[index];
    const measured = createMeasured();
    const others = Array.from({ length: MAX_SENDERS }, createReceived);
    element.append(
      h("dd", { className: "origin" }, source.element),
      measured.element,
      ...others.map((other) => other.element)
    );
    return { key, format, element, source, measured, others };
  });
  const note = h("p", { className: "hint", hidden: true });
  const update = ({ boat, sources: found, received, measured, controls }) => {
    updateValues(boat);
    for (const row of sources) {
      const { key, format, element, source, others } = row;
      const own = found[key] ?? { sent: [], internet: false };
      const items = received[key] ?? [];
      source.update(own);
      // Only what an instrument sends can be wrong on the network.
      row.measured.update(own.sent.length ? measured[key] : null, format);
      // What the simulator only calculates is not shown as a value of the boat when
      // another device sends the real one.
      const isKnown = own.sent.length > 0 || own.internet || essential.has(key);
      element.classList.toggle("only-received", !isKnown);
      element.hidden = !(isKnown || items.length);
      others.forEach((other, index) => other.update(items[index], format));
    }
    note.hidden = controls.receiving && Object.keys(received).length > 0;
    setText(note, t(controls.receiving ? "nothing_received" : "receiving_off"));
  };
  return { list, note, update };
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
