import { REST, SAILING, boatTiles, degrees, percent, tiles } from "./boat.js";
import { control, createChoice, createSlider } from "./controls.js";
import { h } from "./dom.js";
import { number, t } from "./i18n.js";
import { cardTitle } from "./links.js";
import { createLegend, createMap } from "./map.js";
import { createPlace } from "./place.js";
import { createPolar } from "./polar.js";
import { createSource, sourceLegend } from "./source.js";
import { createSteering } from "./steering.js";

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
  ["wind_speed", 0, 50, 1, (value) => `${number(value)} kn`],
  ["wind_direction", 0, 359, 1, degrees],
  ["depth", 1, 50, 0.5, (value) => `${number(value, 1)} m`],
];

// Live data takes the place of these settings.
const LIVE = { wind_speed: "wind", wind_direction: "wind", depth: "depth" };

export const createOverview = (info, open) => {
  const profile = createChoice("profile", info.profiles);
  const scenario = createChoice("scenario", info.scenarios);
  const place = createPlace();
  const polar = createPolar();
  const boat = boatTiles([...SAILING, ...REST]);
  const panelSource = createSource();
  const map = createMap({ zoom: 12, interactive: false });
  const legend = createLegend();
  const steering = createSteering(info);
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

  const panel = h(
    "section",
    { className: "card" },
    h("h2", {}, t("switches")),
    panelSource.element,
    h("p", { className: "hint" }, t("switches_hint")),
    h(
      "div",
      { className: "switches" },
      switches.map((input, index) => h("label", {}, input, `${index + 1}`))
    )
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
        cardTitle(t("map"), "de-kaart"),
        map.element,
        legend.element,
        h(
          "div",
          { className: "row" },
          h(
            "button",
            {
              type: "button",
              className: "button",
              onclick: () => open("chart"),
            },
            t("map_open")
          )
        )
      ),
      h(
        "section",
        { className: "card" },
        cardTitle(t("controls"), "de-webinterface"),
        h("h3", {}, t("profile")),
        profile.element,
        h("p", { className: "hint" }, t("profile_hint")),
        h(
          "div",
          { className: "row" },
          h(
            "button",
            {
              type: "button",
              className: "button",
              onclick: () => open("instruments"),
            },
            t("boat_change")
          )
        ),
        h("h3", {}, t("scenario")),
        scenario.element,
        sliders.map((slider) => slider.element),
        live
      ),
      h(
        "section",
        { className: "card" },
        cardTitle(t("steer"), "sturen"),
        steering.element
      ),
      place.element,
      polar.element,
      h(
        "section",
        { className: "card" },
        cardTitle(t("traffic"), "bescherming-tegen-overbelasting"),
        traffic.list
      ),
      h(
        "section",
        { className: "card" },
        cardTitle(t("protection"), "bescherming-tegen-overbelasting"),
        h(
          "p",
          { className: "hint" },
          t("protection_hint", { cpu: info.max_cpu })
        ),
        protection.list
      ),
      panel
    ),
    h(
      "section",
      { className: "card" },
      cardTitle(t("boat"), "waar-een-waarde-vandaan-komt"),
      boat.list,
      boat.note,
      sourceLegend()
    )
  );

  const update = (status) => {
    boat.update(status);
    map.update(status);
    legend.update(status);
    // A server can operate the panel, but only when the boat has one.
    const { sent } = status.sources.switches;
    panel.hidden = !sent.length;
    panelSource.update({ sent, received: true });
    steering.update(status);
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
