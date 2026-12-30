// Where the boat sails, and the live data of that place.
import { control } from "./controls.js";
import { field, h, setText } from "./dom.js";
import { t } from "./i18n.js";
import { cardTitle } from "./links.js";

const SOURCES = ["weather", "sea", "tide", "depth", "ais"];

const describe = (name, source) => {
  const parts = [t(`source_${source.state}`)];
  if (name === "ais" && source.state === "live") {
    parts.push(
      source.ships === 1 ? t("ships_one") : t("ships", { count: source.ships })
    );
  } else if (source.age !== null && source.age >= 60) {
    const minutes = Math.floor(source.age / 60);
    parts.push(minutes === 1 ? t("age_one") : t("age_many", { minutes }));
  }
  return parts.join(", ");
};

const createSwitch = (key) => {
  const input = h("input", {
    type: "checkbox",
    onchange: () => control({ [key]: input.checked }),
  });
  const element = h("label", { className: "check" }, input, t(key));
  return { key, input, element };
};

export const createPlace = () => {
  const [latitude, longitude] = [80, 180].map((limit) =>
    h("input", {
      type: "number",
      min: -limit,
      max: limit,
      step: "any",
      required: true,
    })
  );
  const form = h(
    "form",
    {
      className: "row",
      onsubmit: (event) => {
        event.preventDefault();
        control({
          position: [latitude.valueAsNumber, longitude.valueAsNumber],
        });
      },
    },
    field(t("latitude"), latitude),
    field(t("longitude"), longitude),
    h("button", { type: "submit", className: "button" }, t("position_set"))
  );
  const switches = ["real_surroundings", "real_ais", "sea_map"].map(
    createSwitch
  );
  const states = SOURCES.map((name) => {
    const value = h("dd", {}, "–");
    const row = h("div", {}, h("dt", {}, t(`live_${name}`)), value);
    return { name, value, row };
  });
  const credits = h("p", { className: "hint" });
  const element = h(
    "section",
    { className: "card" },
    cardTitle(t("place"), "positie-en-live-gegevens"),
    h("p", { className: "hint" }, t("place_hint")),
    form,
    switches.map((item) => item.element),
    h(
      "dl",
      { className: "tiles sources" },
      states.map((state) => state.row)
    ),
    h("p", { className: "hint" }, t("credits")),
    credits
  );
  // The fields follow the settings, but never while the user is typing.
  let shown = "";
  const update = (status) => {
    const { position } = status.controls;
    if (shown !== position.join()) {
      shown = position.join();
      [latitude.value, longitude.value] = position;
    }
    for (const { key, input } of switches) input.checked = status.controls[key];
    for (const { name, value } of states) {
      setText(value, describe(name, status.online[name]));
    }
    setText(credits, status.online.ais.credits.join(" "));
  };
  return { element, update };
};
