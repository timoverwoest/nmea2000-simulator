import { attempt, request } from "./api.js";
import { h, setText, table } from "./dom.js";
import { createGateway } from "./gateway.js";
import { number, t } from "./i18n.js";
import { cardTitle } from "./links.js";

const cells = (values) =>
  h(
    "tr",
    {},
    values.map((value) =>
      h(
        "td",
        { className: typeof value === "number" ? "number" : "" },
        typeof value === "number" ? number(value) : value
      )
    )
  );

const createDebug = () => {
  const enabled = h("input", {
    type: "checkbox",
    onchange: () =>
      attempt(() => request("PATCH", "debug", { enabled: enabled.checked })),
  });
  const lines = h("p", { className: "hint" });
  const element = h(
    "section",
    { className: "card" },
    cardTitle(t("debug"), "foutopsporing"),
    h("p", { className: "hint" }, t("debug_hint")),
    h(
      "div",
      { className: "row" },
      h("label", { className: "check" }, enabled, t("debug_on")),
      h(
        "a",
        { className: "button", href: "api/debug/log", download: "" },
        t("download")
      ),
      lines
    )
  );
  const update = (debug) => {
    enabled.checked = debug.enabled;
    setText(lines, t("debug_lines", { count: number(debug.lines) }));
  };
  return { element, update };
};

export const createConnections = (info) => {
  const debug = createDebug();
  const gateway = createGateway();
  const clients = h("tbody");
  const devices = h("tbody");
  const none = h("p", { className: "hint" }, t("no_clients"));
  const clientTable = table(
    [
      t("gateway"),
      t("format"),
      t("peer"),
      t("sent"),
      t("received"),
      t("dropped"),
      t("refused_short"),
      t("errors"),
    ],
    clients
  );
  const element = h(
    "section",
    { className: "view" },
    gateway.element,
    h(
      "section",
      { className: "card" },
      cardTitle(t("servers"), "je-servers-en-apps-verbinden"),
      none,
      clientTable
    ),
    h(
      "section",
      { className: "card" },
      h("h2", {}, t("devices")),
      table([t("name"), t("address"), t("state")], devices)
    ),
    debug.element,
    h(
      "p",
      { className: "hint" },
      t("about", {
        definitions: number(info.definitions),
        pgns: number(info.pgns),
        database: info.database_version,
      })
    )
  );

  const update = (status) => {
    gateway.update(status.gateway);
    debug.update(status.debug);
    const connected = status.gateway.servers.flatMap((server) =>
      server.clients.map((client) => [server.number, client])
    );
    none.hidden = connected.length > 0;
    clientTable.hidden = connected.length === 0;
    clients.replaceChildren(
      ...connected.map(([server, client]) =>
        cells([
          t("server_number", { number: server }),
          t(client.format),
          client.peer,
          client.sent,
          client.received,
          client.dropped,
          client.refused,
          client.errors,
        ])
      )
    );
    devices.replaceChildren(
      ...status.devices.map((device) =>
        cells([
          device.model,
          String(device.address),
          device.online ? t("online") : t("no_address"),
        ])
      )
    );
  };
  return { element, update };
};
