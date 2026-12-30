import { h, table } from "./dom.js";
import { createGateway } from "./gateway.js";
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
      h("h2", {}, t("servers")),
      none,
      clientTable
    ),
    h(
      "section",
      { className: "card" },
      h("h2", {}, t("devices")),
      table([t("name"), t("address"), t("state")], devices)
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
    gateway.update(status.gateway);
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
