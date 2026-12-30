// The dashboard: the boat on a sea chart, how it is steered, and all traffic.
import { request } from "./api.js";
import { SAILING, boatTiles } from "./boat.js";
import { h } from "./dom.js";
import { t } from "./i18n.js";
import { cardTitle } from "./links.js";
import { createLegend, createMap } from "./map.js";
import { createTraffic } from "./receive.js";
import { sourceLegend } from "./source.js";
import { createSteering } from "./steering.js";

const SHIPS_MS = 5000;

export const createChart = (info) => {
  const map = createMap();
  const legend = createLegend();
  const boat = boatTiles(SAILING);
  const steering = createSteering(info);
  const traffic = createTraffic({
    title: t("all_traffic"),
    direction: "all",
    readable: true,
  });
  const element = h(
    "section",
    { className: "view" },
    h(
      "div",
      { className: "dashboard" },
      h(
        "section",
        { className: "card" },
        cardTitle(t("map"), "de-kaart"),
        map.element,
        legend.element,
        h("p", { className: "hint" }, t("map_hint"))
      ),
      h(
        "div",
        { className: "stack" },
        h(
          "section",
          { className: "card" },
          cardTitle(t("boat"), "waar-een-waarde-vandaan-komt"),
          boat.list,
          boat.note,
          sourceLegend()
        ),
        h(
          "section",
          { className: "card" },
          cardTitle(t("steer"), "sturen"),
          steering.element
        )
      )
    ),
    traffic.element
  );

  let timer = null;
  const refresh = async () => {
    const ships = await request("GET", "ships").catch(() => null);
    if (ships) map.setShips(ships);
  };
  const show = () => {
    clearInterval(timer);
    timer = setInterval(refresh, SHIPS_MS);
    refresh();
    traffic.show();
  };
  const hide = () => {
    clearInterval(timer);
    traffic.hide();
  };
  const update = (status) => {
    map.update(status);
    legend.update(status);
    boat.update(status);
    steering.update(status);
  };
  return { element, show, hide, update };
};
