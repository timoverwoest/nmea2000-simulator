// The settings of the gateway: three TCP servers and UDP, like a Yacht Devices YDWG-02.
import { attempt, request } from "./api.js";
import { field, h, select, setText, toast } from "./dom.js";
import { t } from "./i18n.js";
import { cardTitle } from "./links.js";

const PROTOCOLS = ["ydwg_raw", "nmea0183", "n2k_ascii", "ebyte"];
const UDP_PROTOCOLS = ["ydwg_raw", "nmea0183"];
const DIRECTIONS = ["both", "transmit", "receive"];
const MAX_CLIENTS = 10;

const options = (names) => names.map((name) => [name, t(name)]);

// The status arrives twice per second; it must not overwrite what the user is typing.
const editable = (properties) => {
  const element = h("input", properties);
  element.addEventListener("input", () => {
    element.dataset.editing = "true";
  });
  for (const name of ["change", "blur"]) {
    element.addEventListener(name, () => delete element.dataset.editing);
  }
  return element;
};

const show = (control, name, value) => {
  if (!control.dataset.editing) control[name] = value;
};

const createForm = (title, path, protocols, extra) => {
  const change = async (changes) => {
    const answer = await attempt(() => request("PATCH", path, changes));
    if (answer) toast(t("saved"));
    return answer;
  };
  const enabled = h("input", {
    type: "checkbox",
    onchange: () => change({ enabled: enabled.checked }),
  });
  const direction = select(
    DIRECTIONS.map((name) => [name, t(`direction_${name}`)]),
    "both",
    (value) => change({ direction: value })
  );
  const protocol = select(options(protocols), protocols[0], (value) => {
    // NMEA 0183 only goes to the apps; the other formats go both ways.
    const only = value === "nmea0183";
    change({ protocol: value, direction: only ? "transmit" : "both" });
  });
  const state = h("p", { className: "hint" });
  const hint = h("p", { className: "hint" });
  const more = extra(change);
  const element = h(
    "fieldset",
    { className: "server" },
    h("legend", {}, title),
    h("label", { className: "check" }, enabled, t("on")),
    field(t("format"), protocol),
    field(t("direction"), direction),
    more.element,
    hint,
    state
  );
  const update = (settings) => {
    show(enabled, "checked", settings.enabled);
    show(protocol, "value", settings.protocol);
    show(direction, "value", settings.direction);
    direction.disabled = settings.protocol === "nmea0183";
    setText(hint, t(`hint_${settings.protocol}`));
    setText(state, more.update(settings));
  };
  return { element, update };
};

const createServer = (number) =>
  createForm(
    t("server_number", { number }),
    `gateway/servers/${number}`,
    PROTOCOLS,
    (change) => {
      const limit = editable({
        type: "number",
        min: 1,
        max: MAX_CLIENTS,
        onchange: () => change({ max_clients: limit.valueAsNumber }),
      });
      return {
        element: field(t("max_clients"), limit),
        update: (settings) => {
          show(limit, "value", settings.max_clients);
          const place = t("tcp_port", { port: settings.port });
          if (!settings.open) return `${place}: ${t("off")}`;
          const count = settings.clients.length;
          return `${place}: ${t("connected", { count, max: settings.max_clients })}`;
        },
      };
    }
  );

const createUdp = () =>
  createForm("UDP", "gateway/udp", UDP_PROTOCOLS, (change) => {
    const targets = editable({
      type: "text",
      placeholder: "host:port, host:port",
      autocapitalize: "off",
      onchange: () =>
        change({
          targets: targets.value
            .split(",")
            .map((text) => text.trim())
            .filter(Boolean),
        }),
    });
    targets.spellcheck = false;
    return {
      element: field(t("udp_targets"), targets),
      update: (settings) => {
        show(targets, "value", settings.targets.join(", "));
        const place = t("udp_port", { port: settings.port });
        if (!settings.open) return `${place}: ${t("off")}`;
        const count = settings.targets.length;
        const amount =
          count === 1 ? t("targets_one") : t("targets_many", { count });
        return `${place}: ${amount}`;
      },
    };
  });

export const createGateway = () => {
  const servers = [1, 2, 3].map(createServer);
  const udp = createUdp();
  const reset = async () => {
    const answer = await attempt(() => request("POST", "gateway/reset"));
    if (answer) toast(t("saved"));
  };
  const element = h(
    "section",
    { className: "card" },
    cardTitle(t("gateway"), "de-gateway-instellen"),
    h("p", { className: "hint" }, t("gateway_hint")),
    h(
      "div",
      { className: "servers" },
      [...servers, udp].map((form) => form.element)
    ),
    h(
      "div",
      { className: "row" },
      h(
        "button",
        { type: "button", className: "button", onclick: reset },
        t("on_board")
      ),
      h("p", { className: "hint" }, t("on_board_hint"))
    ),
    h("p", { className: "hint" }, t("ports_hint"))
  );
  const update = (gateway) => {
    servers.forEach((form, index) => form.update(gateway.servers[index]));
    udp.update(gateway.udp);
  };
  return { element, update };
};
