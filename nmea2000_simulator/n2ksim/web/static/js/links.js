// Links to the documentation. The branch "stable" holds the version which Home Assistant
// installs, so the text belongs to this page. A test checks the names of the sections.
import { h } from "./dom.js";
import { getLanguage, t } from "./i18n.js";

const PROJECT = "https://github.com/timoverwoest/nmea2000-simulator";
const PAGES = `${PROJECT}/blob/stable/`;
const MANUAL = `${PAGES}nmea2000_simulator/DOCS.md`;
const CANBOAT = "https://canboat.github.io/canboat/canboat.html";

const link = (address, text, properties = {}) =>
  h(
    "a",
    { href: address, target: "_blank", rel: "noreferrer", ...properties },
    text
  );

// The heading of a card, with a link to the section of the manual about it.
export const cardTitle = (title, section) =>
  h(
    "div",
    { className: "title" },
    h("h2", {}, title),
    link(`${MANUAL}#${section}`, t("help"), {
      className: "help",
      "aria-label": t("help_about", { title }),
    })
  );

export const pgnLink = (pgn) =>
  link(`${CANBOAT}#pgn-${pgn}`, t("pgn_documentation", { pgn }));

export const createLinks = () => {
  const readme = getLanguage() === "nl" ? "README.nl.md" : "README.md";
  const pages = [
    ["doc_readme", `${PAGES}${readme}`],
    ["doc_manual", MANUAL],
    ["doc_boat", `${PAGES}docs/voorbeeldboot.md`],
    ["doc_pgns", `${PAGES}docs/pgns.md`],
    ["doc_api", `${PAGES}docs/api.md`],
    ["doc_sources", `${PAGES}docs/bronnen.md`],
    ["doc_changes", `${PAGES}nmea2000_simulator/CHANGELOG.md`],
    ["doc_canboat", CANBOAT],
    ["doc_signalk", "https://demo.signalk.org/documentation/"],
    ["doc_gateway", "https://www.yachtd.com/products/wifi_gateway.html"],
    ["doc_map", "https://map.openseamap.org/"],
  ];
  return [
    h("h2", {}, t("documentation")),
    h(
      "ul",
      {},
      pages.map(([key, address]) => h("li", {}, link(address, t(key))))
    ),
  ];
};
