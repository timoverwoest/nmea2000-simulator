// The instruments of the example boat: switch them on and off, add, change, and exchange
// them as a file. Every change sends the whole boat, so it applies completely or not.
import { attempt, request } from "./api.js";
import { control } from "./controls.js";
import {
  closeDialog,
  field,
  h,
  select,
  setText,
  showDialog,
  table,
  toast,
} from "./dom.js";
import { t } from "./i18n.js";
import { cardTitle } from "./links.js";

const EMPTY = "";
const SENDERS_MS = 5000;
// The heartbeat of a device comes once a minute.
const SILENT_SECONDS = 120;

const button = (text, onclick, properties = {}) =>
  h(
    "button",
    { type: "button", className: "button", onclick, ...properties },
    text
  );

const askFirst = (question, action, onConfirm) =>
  showDialog(
    question,
    [
      h(
        "div",
        { className: "row" },
        button(
          action,
          () => {
            closeDialog();
            onConfirm();
          },
          { className: "button primary" }
        )
      ),
    ],
    t("cancel")
  );

const createPgnRow = (item, names, onRemove) => {
  const [pgn] = item.pgn.split(":");
  const name = names.get(item.pgn) ?? item.pgn;
  const label = `${pgn} ${name}`;
  const enabled = h("input", {
    type: "checkbox",
    checked: item.enabled,
    "aria-label": label,
  });
  const interval = h("input", {
    type: "number",
    min: 50,
    max: 3600000,
    value: item.interval_ms ?? "",
    placeholder: t("usual"),
    "aria-label": `${t("interval")}: ${label}`,
  });
  const element = h(
    "tr",
    {},
    h("td", {}, enabled),
    h("td", { className: "number" }, pgn),
    h("td", {}, name),
    h("td", {}, interval),
    h(
      "td",
      {},
      button(t("remove"), onRemove, {
        "aria-label": `${t("remove")}: ${label}`,
      })
    )
  );
  const read = () => {
    // What this page does not show, such as fixed fields, stays as it was.
    const result = { ...item, enabled: enabled.checked };
    delete result.interval_ms;
    if (interval.value !== "") result.interval_ms = interval.valueAsNumber;
    return result;
  };
  return { key: item.pgn, element, read };
};

const editInstrument = (instrument, data, names, onSave) => {
  const text = (value, properties) =>
    h("input", { type: "text", value, required: true, ...properties });
  const whole = (value, max) =>
    h("input", { type: "number", min: 0, max, value, required: true });
  const options = (list) => list.map(([code, name]) => [code, name]);
  const inputs = {
    model: text(instrument.model, { maxLength: 32 }),
    manufacturer: select(
      options(data.manufacturers),
      instrument.manufacturer,
      () => undefined
    ),
    device_class: select(
      options(data.device_classes),
      instrument.device_class,
      () => undefined
    ),
    device_function: whole(instrument.device_function, 254),
    address: whole(instrument.address, 251),
  };
  const heartbeat = h("input", {
    type: "checkbox",
    checked: instrument.heartbeat,
  });
  const body = h("tbody");
  let rows = [];
  const add = (item) => {
    const row = createPgnRow(item, names, () => {
      rows = rows.filter((other) => other !== row);
      row.element.remove();
    });
    rows.push(row);
    body.append(row.element);
  };
  instrument.pgns.forEach(add);

  const choice = h("input", { type: "text", list: "pgn-names" });
  const list = h(
    "datalist",
    { id: "pgn-names" },
    [...names].map(([key, name]) => h("option", { value: key }, name))
  );
  const addChosen = () => {
    const key = choice.value.trim();
    if (!names.has(key)) {
      toast(t("pgn_unknown"));
      return;
    }
    if (!rows.some((row) => row.key === key)) add({ pgn: key, enabled: true });
    choice.value = "";
  };
  const save = async (event) => {
    event.preventDefault();
    const saved = await onSave({
      ...instrument,
      model: inputs.model.value,
      manufacturer: Number(inputs.manufacturer.value),
      device_class: Number(inputs.device_class.value),
      device_function: inputs.device_function.valueAsNumber,
      address: inputs.address.valueAsNumber,
      heartbeat: heartbeat.checked,
      pgns: rows.map((row) => row.read()),
    });
    if (saved) closeDialog();
  };
  showDialog(
    instrument.model,
    [
      h(
        "form",
        { className: "form", onsubmit: save },
        h(
          "div",
          { className: "row" },
          Object.entries(inputs).map(([key, input]) =>
            field(t(key), input, key === "model" ? "field wide" : "field")
          ),
          h("label", { className: "check" }, heartbeat, t("heartbeat"))
        ),
        table([t("on"), t("pgn"), t("name"), t("interval"), ""], body),
        h(
          "div",
          { className: "row" },
          field(t("pgn_add"), choice, "field wide"),
          list,
          button(t("add"), addChosen)
        ),
        h(
          "div",
          { className: "row" },
          h(
            "button",
            { type: "submit", className: "button primary" },
            t("save")
          )
        )
      ),
    ],
    t("cancel")
  );
};

// The devices outside the simulator, with everything they sent lately.
const createSenders = () => {
  const body = h("tbody");
  const none = h("p", { className: "hint" }, t("nothing_received"));
  const update = (streams) => {
    const senders = new Map();
    for (const stream of streams) {
      if (!stream.received || stream.age > SILENT_SECONDS) continue;
      const key = `${stream.origin} ${stream.source}`;
      const sender = senders.get(key) ?? { ...stream, names: new Set() };
      sender.names.add(`${stream.pgn} ${stream.name}`);
      senders.set(key, sender);
    }
    none.hidden = senders.size > 0;
    body.replaceChildren(
      ...[...senders.values()].map(({ source, origin, names }) =>
        h(
          "tr",
          {},
          h("td", { className: "number" }, String(source)),
          h("td", {}, origin),
          h("td", {}, [...names].sort().join(", "))
        )
      )
    );
  };
  const element = h(
    "section",
    { className: "card" },
    cardTitle(t("other_senders"), "waar-een-waarde-vandaan-komt"),
    h("p", { className: "hint" }, t("other_senders_hint")),
    table([t("address"), t("connection"), t("sends")], body),
    none
  );
  return { element, update };
};

export const createEquipment = () => {
  const senders = createSenders();
  let data = null;
  let names = new Map();

  const body = h("tbody");
  const none = h("p", { className: "hint" }, t("instruments_none"));
  const inactive = h(
    "div",
    { className: "row" },
    h("p", {}, t("boat_inactive")),
    button(t("boat_use"), () => control({ profile: "example_boat" }), {
      className: "button primary",
    })
  );
  const state = h("p", { className: "hint", role: "status" });
  const restore = button(t("boat_restore"), () =>
    askFirst(t("boat_restore_question"), t("boat_restore"), async () => {
      if (await attempt(() => request("DELETE", "boat"))) {
        toast(t("saved"));
        await load();
      }
    })
  );

  const send = async (changes) => {
    const boat = { ...data.boat, ...changes(data.boat) };
    const saved = await attempt(() => request("PUT", "boat", boat));
    if (saved) toast(t("saved"));
    // After a refusal, the page shows again what applies.
    await load();
    return Boolean(saved);
  };
  // One after the other, or a quick second change would undo the first one.
  let last = Promise.resolve();
  const change = (changes) => {
    last = last.catch(() => null).then(() => send(changes));
    return last;
  };
  const save = (edit) =>
    change(({ instruments }) => ({ instruments: edit(instruments) }));
  const replace = (instrument, changed) =>
    save((instruments) =>
      instruments.map((item) => (item.id === instrument.id ? changed : item))
    );

  const createRow = (instrument) => {
    const { model } = instrument;
    const enabled = h("input", {
      type: "checkbox",
      checked: instrument.enabled,
      "aria-label": model,
      onchange: () =>
        replace(instrument, { ...instrument, enabled: enabled.checked }),
    });
    const sent = instrument.pgns.filter((item) => item.enabled);
    return h(
      "tr",
      {},
      h("td", {}, enabled),
      h(
        "td",
        {},
        h(
          "button",
          {
            type: "button",
            className: "link",
            onclick: () =>
              editInstrument(instrument, data, names, (changed) =>
                replace(instrument, changed)
              ),
          },
          model
        )
      ),
      h("td", { className: "number" }, String(instrument.address)),
      h(
        "td",
        {},
        sent.map((item) => item.pgn.split(":")[0]).join(", ") ||
          t("only_network")
      ),
      h(
        "td",
        {},
        button(
          t("remove"),
          () =>
            askFirst(t("remove_question", { model }), t("remove"), () =>
              save((instruments) =>
                instruments.filter((item) => item.id !== instrument.id)
              )
            ),
          { "aria-label": `${t("remove")}: ${model}` }
        )
      )
    );
  };

  const name = h("input", { type: "text", maxLength: 20, required: true });
  const callsign = h("input", { type: "text", maxLength: 7 });
  const mmsi = h("input", {
    type: "text",
    inputMode: "numeric",
    pattern: "[2-7][0-9]{8}",
    title: t("mmsi_format"),
  });
  const saveVessel = (event) => {
    event.preventDefault();
    const vessel = {
      name: name.value,
      callsign: callsign.value.trim(),
      mmsi: mmsi.value === "" ? null : Number(mmsi.value),
    };
    return change(() => ({ vessel }));
  };

  const template = h("select");
  const addInstrument = () => {
    const chosen =
      template.value === EMPTY
        ? { model: t("instrument_new"), pgns: [] }
        : data.instruments[Number(template.value)];
    // The app chooses a free address.
    const added = { ...chosen, enabled: true };
    delete added.id;
    delete added.address;
    return save((instruments) => [...instruments, added]);
  };
  const file = h("input", {
    type: "file",
    accept: ".json,application/json",
    onchange: async () => {
      const [chosen] = file.files;
      if (!chosen) return;
      const saved = await attempt(async () => {
        let boat;
        try {
          boat = JSON.parse(await chosen.text());
        } catch {
          throw new Error(t("file_no_json"));
        }
        return request("PUT", "boat", boat);
      });
      // The same file can be chosen again after a correction.
      file.value = "";
      if (saved) toast(t("saved"));
      await load();
    },
  });

  const load = async () => {
    const [fresh, catalog] = await Promise.all([
      attempt(() => request("GET", "boat")),
      names.size ? null : attempt(() => request("GET", "catalog")),
    ]);
    if (catalog) {
      names = new Map(
        catalog
          .filter((entry) => entry.periodic)
          .map((entry) => [entry.key, entry.name])
      );
    }
    if (!fresh) return;
    data = fresh;
    const { instruments, vessel } = data.boat;
    name.value = vessel.name;
    callsign.value = vessel.callsign;
    mmsi.value = vessel.mmsi ?? "";
    body.replaceChildren(...instruments.map(createRow));
    none.hidden = instruments.length > 0;
    restore.disabled = !data.changed;
    setText(state, t(data.changed ? "boat_changed" : "boat_default"));
    if (!template.options.length) {
      template.append(
        ...data.instruments.map((item, index) =>
          h("option", { value: index }, item.model)
        ),
        h("option", { value: EMPTY }, t("instrument_empty"))
      );
    }
  };

  const element = h(
    "section",
    { className: "view" },
    h(
      "section",
      { className: "card" },
      cardTitle(t("example_boat"), "de-voorbeeldboot-aanpassen"),
      inactive,
      h("p", { className: "hint" }, t("equipment_hint")),
      state,
      table([t("on"), t("instrument"), t("address"), t("sends"), ""], body),
      none,
      h(
        "div",
        { className: "row" },
        field(t("instrument_add"), template, "field wide"),
        button(t("add"), addInstrument)
      )
    ),
    senders.element,
    h(
      "section",
      { className: "card" },
      cardTitle(t("vessel"), "naam-roepnaam-en-mmsi"),
      h("p", { className: "hint" }, t("vessel_hint")),
      h(
        "form",
        { className: "row", onsubmit: saveVessel },
        field(t("vessel_name"), name, "field wide"),
        field(t("callsign"), callsign),
        field(t("mmsi"), mmsi),
        h("button", { type: "submit", className: "button" }, t("save"))
      )
    ),
    h(
      "section",
      { className: "card" },
      cardTitle(t("boat_file"), "importeren-en-exporteren"),
      h("p", { className: "hint" }, t("boat_file_hint")),
      h(
        "div",
        { className: "row" },
        field(t("import"), file),
        h(
          "a",
          { className: "button", href: "api/boat/file", download: "" },
          t("export")
        ),
        restore
      )
    )
  );
  const update = (status) => {
    inactive.hidden = status.controls.profile === "example_boat";
  };
  let timer = null;
  const refresh = async () => {
    const streams = await request("GET", "streams").catch(() => null);
    if (streams) senders.update(streams);
  };
  const show = () => {
    clearInterval(timer);
    timer = setInterval(refresh, SENDERS_MS);
    refresh();
    return load();
  };
  const hide = () => clearInterval(timer);
  return { element, show, hide, update };
};
