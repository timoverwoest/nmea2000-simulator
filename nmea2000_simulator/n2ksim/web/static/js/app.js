import { attempt, live, request } from "./api.js";
import { createChart } from "./chart.js";
import { createConnections } from "./connections.js";
import { h, setText } from "./dom.js";
import { createEquipment } from "./equipment.js";
import { getLanguage, number, setLanguage, t } from "./i18n.js";
import { createLinks } from "./links.js";
import { createOverview } from "./overview.js";
import { createReceive } from "./receive.js";
import { createSend } from "./send.js";
import { createYacht } from "./yacht.js";

const VIEWS = [
  ["overview", createOverview],
  ["chart", createChart],
  ["instruments", createEquipment],
  ["yacht", createYacht],
  ["send", createSend],
  ["receive", createReceive],
  ["connections", createConnections],
];

const statusLine = document.getElementById("status");
const switches = ["sending", "receiving"].map((name) => [
  name,
  document.getElementById(name),
]);
const notice = document.getElementById("notice");
const noticeTitle = document.getElementById("notice-title");
const noticeText = document.getElementById("notice-text");
const languageSelect = document.getElementById("language");
const tabList = document.getElementById("tabs");
const main = document.getElementById("views");
const links = document.getElementById("links");

let info = null;
let views = new Map();
let tabs = new Map();
let current = "overview";
let status = null;

const showNotice = () => {
  const state = status?.bus.state ?? "calm";
  notice.hidden = state === "calm";
  notice.classList.toggle("overloaded", state === "overloaded");
  if (state === "calm") {
    setText(noticeTitle, "");
    return;
  }
  const { skipping, examples } = status.bus;
  const names = examples.join(", ");
  const rest = skipping - examples.length;
  const missing = rest > 0 ? t("and_more", { names, rest }) : names;
  setText(noticeTitle, t(`bus_${state}`));
  setText(
    noticeText,
    [
      t(`bus_${state}_text`, {
        load: number(status.traffic.bus_load),
        delay: number(status.traffic.longest_delay_ms),
      }),
      skipping > 0 ? t("bus_skipping", { missing }) : "",
    ]
      .filter(Boolean)
      .join(" ")
  );
};

const showStatus = () => {
  showNotice();
  statusLine.classList.toggle("offline", !status);
  for (const [, button] of switches) button.hidden = !status;
  if (!status) {
    setText(statusLine, t("offline"));
    return;
  }
  const clients = status.gateway.servers.reduce(
    (count, server) => count + server.clients.length,
    0
  );
  const { tripped } = status.protection;
  statusLine.classList.toggle("offline", tripped);
  setText(
    statusLine,
    t(tripped ? "tripped" : "status_on", { pgns: status.enabled, clients })
  );
  for (const [name, button] of switches) {
    const on = status.controls[name];
    button.setAttribute("aria-checked", String(on));
    button.setAttribute("aria-label", t(name));
    setText(button, `${t(name)}: ${t(on ? "switch_on" : "switch_off")}`);
  }
  views.get(current)?.update?.(status);
};

const open = (name) => {
  views.get(current)?.hide?.();
  current = name;
  for (const [key, view] of views) {
    const selected = key === name;
    view.element.hidden = !selected;
    tabs.get(key).setAttribute("aria-selected", String(selected));
    tabs.get(key).tabIndex = selected ? 0 : -1;
  }
  views.get(name).show?.();
  showStatus();
};

const moveFocus = (press) => {
  const step = { ArrowRight: 1, ArrowLeft: -1 }[press.key];
  if (!step) return;
  const names = [...tabs.keys()];
  const next =
    names[(names.indexOf(current) + step + names.length) % names.length];
  open(next);
  tabs.get(next).focus();
};

const build = () => {
  views.get(current)?.hide?.();
  document.documentElement.lang = getLanguage();
  languageSelect.value = getLanguage();
  languageSelect.setAttribute("aria-label", t("language"));
  views = new Map(VIEWS.map(([name, create]) => [name, create(info, open)]));
  tabs = new Map(
    VIEWS.map(([name]) => [
      name,
      h(
        "button",
        {
          type: "button",
          className: "tab",
          role: "tab",
          id: `tab-${name}`,
          "aria-controls": `view-${name}`,
          onclick: () => open(name),
          onkeydown: moveFocus,
        },
        t(name)
      ),
    ])
  );
  for (const [name, view] of views) {
    view.element.id = `view-${name}`;
    view.element.setAttribute("role", "tabpanel");
    view.element.setAttribute("aria-labelledby", `tab-${name}`);
  }
  tabList.replaceChildren(...tabs.values());
  main.replaceChildren(...[...views.values()].map((view) => view.element));
  links.replaceChildren(...createLinks());
  open(current);
};

languageSelect.addEventListener("change", () => {
  setLanguage(languageSelect.value);
  if (info) build();
});
for (const [name, button] of switches) {
  button.addEventListener("click", () =>
    attempt(() =>
      request("PATCH", "controls", { [name]: !status.controls[name] })
    )
  );
}

const start = async () => {
  info = await request("GET", "info").catch(() => null);
  if (!info) {
    showStatus();
    setTimeout(start, 3000);
    return;
  }
  build();
  live(
    (fresh) => {
      status = fresh;
      showStatus();
    },
    () => {
      status = null;
      showStatus();
    }
  );
};

start();
