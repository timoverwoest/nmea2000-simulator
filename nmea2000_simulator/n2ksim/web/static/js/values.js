// Decoded values as text: exact in the details, and short with everyday units in a list.
import { number, t } from "./i18n.js";

export const showValue = (row) => {
  if (row.value === null) return t("not_available");
  const value =
    typeof row.value === "number" && !Number.isInteger(row.value)
      ? String(Number(row.value.toPrecision(9)))
      : String(row.value);
  let text = row.text ? ` (${row.text})` : "";
  if (row.unit === "rad") {
    text = ` (${number(row.value * (180 / Math.PI), 1)}°)`;
  }
  return `${value}${row.unit ? ` ${row.unit}` : ""}${text}`;
};

// Unit of the database: the unit on board, the factor, the offset and the decimals.
const UNITS = {
  rad: ["°", 180 / Math.PI, 0, 1],
  deg: ["°", 1, 0, 5],
  "rad/s": ["°/s", 180 / Math.PI, 0, 1],
  K: [" °C", 1, -273.15, 1],
  "m/s": [" kn", 3600 / 1852, 0, 1],
  Pa: [" hPa", 0.01, 0, 1],
  "Cos Phi": ["", 1, 0, 2],
};
// From this value on, a larger unit reads better: oil pressure, the log, engine hours.
const LARGE_UNITS = {
  Pa: [200000, [" bar", 0.00001, 0, 2]],
  m: [1852, [" NM", 1 / 1852, 0, 1]],
  s: [3600, [" h", 1 / 3600, 0, 1]],
};
const MAX_FIELDS = 12;

const unitFor = (unit, value) => {
  const [limit, large] = LARGE_UNITS[unit] ?? [Infinity];
  return Math.abs(value) >= limit ? large : UNITS[unit];
};

const readable = ([name, value, unit, text]) => {
  if (text) return `${name}: ${text}`;
  if (typeof value !== "number") return `${name}: ${value}`;
  const known = unitFor(unit, value);
  if (known) {
    const [symbol, factor, offset, digits] = known;
    return `${name}: ${number(value * factor + offset, digits)}${symbol}`;
  }
  const amount = Number.isInteger(value) ? String(value) : number(value, 2);
  return `${name}: ${amount}${unit ? ` ${unit}` : ""}`;
};

export const summarize = (values) => {
  // The sequence number only ties messages together.
  const useful = values.filter(([name]) => name !== "SID");
  const shown = useful.slice(0, MAX_FIELDS).map(readable);
  const rest = useful.length - shown.length;
  if (rest > 0) shown.push(t("more_fields", { rest }));
  return shown.join(" · ") || t("not_available");
};
