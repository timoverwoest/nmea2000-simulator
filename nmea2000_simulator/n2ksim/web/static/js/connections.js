import { h, table } from "./dom.js";
import { number, t } from "./i18n.js";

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

export const createConnections = (info) => {
  const ports = h("tbody");
  const clients = h("tbody");
  const devices = h("tbody");
  const none = h("p", { className: "hint" }, t("no_clients"));
  const clientTable = table(
    [
      t("format"),
      t("peer"),
      t("sent"),
      t("received"),
      t("dropped"),
      t("errors"),
    ],
    clients
  );
  const element = h(
    "section",
    { className: "view" },
    h(
      "section",
      { className: "card" },
      h("h2", {}, t("servers")),
      none,
      clientTable
    ),
    h(
      "div",
      { className: "columns" },
      h(
        "section",
        { className: "card" },
        h("h2", {}, t("connections")),
        h("p", { className: "hint" }, t("ports_hint")),
        table([t("format"), t("port"), t("state")], ports)
      ),
      h(
        "section",
        { className: "card" },
        h("h2", {}, t("devices")),
        table([t("name"), t("address"), t("state")], devices)
      )
    ),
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
    const connected = status.gateways.flatMap((gateway) => gateway.clients);
    none.hidden = connected.length > 0;
    clientTable.hidden = connected.length === 0;
    clients.replaceChildren(
      ...connected.map((client) =>
        cells([
          t(client.format),
          client.peer,
          client.sent,
          client.received,
          client.dropped,
          client.errors,
        ])
      )
    );
    const { udp } = status;
    ports.replaceChildren(
      ...status.gateways.map((gateway) =>
        cells([
          t(gateway.format),
          String(gateway.port),
          `${gateway.clients.length} / 10`,
        ])
      ),
      cells([
        t("udp"),
        String(udp.port),
        udp.targets === 1
          ? t("udp_targets_one")
          : t("udp_targets_many", { count: udp.targets }),
      ])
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
