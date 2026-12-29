import { attempt, request } from "./api.js";
import { field, h, select, setText, showDialog, table, toast } from "./dom.js";
import { number, t } from "./i18n.js";

const announceSent = ({ messages }) =>
  toast(messages === 1 ? t("sent_one") : t("sent_many", { count: messages }));

const showValue = (row) => {
  if (row.value === null) return t("not_available");
  const value =
    typeof row.value === "number" && !Number.isInteger(row.value)
      ? String(Number(row.value.toPrecision(9)))
      : String(row.value);
  let text = row.text ? ` (${row.text})` : "";
  if (row.unit === "rad") {
    text = ` (${number(row.value * (180 / Math.PI), 1)}°)`;
  }
  return `${value}${row.unit ? ` ${row.unit}` : ""}${text}`;
};

const TEXT_TYPES = new Set([
  "STRING_FIX",
  "STRING_LZ",
  "STRING_LAU",
  "BINARY",
  "ISO_NAME",
  "DECIMAL",
]);

const createInput = (row, override) => {
  const label = `${t("fixed_value")}: ${row.name}`;
  if (row.options) {
    const element = select(
      [
        ["", t("follow")],
        ...row.options.map((o) => [o.value, `${o.value} ${o.name}`]),
      ],
      override ?? "",
      () => undefined
    );
    element.setAttribute("aria-label", label);
    return element;
  }
  const isText = TEXT_TYPES.has(row.type) || typeof row.value === "string";
  return h("input", {
    type: isText ? "text" : "number",
    step: "any",
    value: override ?? "",
    placeholder: t("follow"),
    "aria-label": label,
  });
};

const readInput = (row, input) => {
  if (input.value === "") return undefined;
  return input.type === "text" ? input.value : Number(input.value);
};

const openDetails = async (key, onChange) => {
  const path = `catalog/${encodeURIComponent(key)}`;
  const entry = await attempt(() => request("GET", path));
  if (!entry) return;
  const inputs = new Map();
  const cells = new Map();
  const mode = select(
    [
      ["realistic", t("realistic")],
      ["sweep", t("sweep")],
    ],
    entry.mode,
    () => undefined
  );
  const body = h(
    "tbody",
    {},
    entry.fields.map((row) => {
      const cell = h("td", { className: "number" }, showValue(row));
      cells.set(row.path, cell);
      let control = "";
      if (!row.fixed) {
        control = field("", createInput(row, entry.overrides[row.path]));
        inputs.set(row, control.querySelector("input, select"));
      }
      const parts = row.path.split(".");
      const position = parts.length > 1 ? ` ${Number(parts[1]) + 1}` : "";
      return h(
        "tr",
        {},
        h("td", {}, `${row.name}${position}`),
        cell,
        h("td", {}, control)
      );
    })
  );

  const save = async () => {
    const overrides = {};
    for (const [row, input] of inputs) {
      const value = readInput(row, input);
      if (value !== undefined) overrides[row.path] = value;
    }
    const changed = await attempt(() =>
      request("PATCH", path, { mode: mode.value, overrides })
    );
    if (changed) {
      onChange(changed);
      toast(t("saved"));
    }
    return changed;
  };
  const timer = setInterval(async () => {
    const fresh = await request("GET", path).catch(() => null);
    for (const row of fresh?.fields ?? []) {
      const cell = cells.get(row.path);
      if (cell) setText(cell, showValue(row));
    }
  }, 1000);

  const hints = [
    entry.explanation,
    entry.complete ? "" : t("incomplete"),
    entry.documented_interval || !entry.periodic ? "" : t("assumed_interval"),
  ].filter(Boolean);
  showDialog(
    `${entry.pgn} ${entry.name}`,
    [
      h(
        "p",
        { className: "hint" },
        t("device", { device: entry.device, address: entry.source })
      ),
      ...hints.map((text) => h("p", { className: "hint" }, text)),
      entry.error ? h("p", { className: "error" }, entry.error) : "",
      h(
        "div",
        { className: "row" },
        field(t("mode"), mode),
        h(
          "button",
          { type: "button", className: "button primary", onclick: save },
          t("save")
        ),
        h(
          "button",
          {
            type: "button",
            className: "button",
            onclick: async () => {
              const answer = await attempt(() =>
                request("POST", `${path}/send`)
              );
              if (answer) announceSent(answer);
            },
          },
          t("send_now")
        )
      ),
      h("p", { className: "hint" }, t("fixed_hint")),
      table([t("field"), t("value_now"), t("fixed_value")], body),
    ],
    t("close"),
    () => clearInterval(timer)
  );
};

const createRawForm = () => {
  const inputs = {
    pgn: h("input", { type: "number", min: 1, required: true, value: 127250 }),
    data: h("input", {
      type: "text",
      required: true,
      placeholder: "00 10 27 ff 7f ff 7f fd",
    }),
    source: h("input", { type: "number", min: 0, max: 253, value: 46 }),
    destination: h("input", { type: "number", min: 0, max: 255, value: 255 }),
    priority: h("input", { type: "number", min: 0, max: 7, value: 6 }),
  };
  const send = async (submit) => {
    submit.preventDefault();
    const answer = await attempt(() =>
      request("POST", "raw", {
        pgn: inputs.pgn.valueAsNumber,
        data: inputs.data.value,
        source: inputs.source.valueAsNumber,
        destination: inputs.destination.valueAsNumber,
        priority: inputs.priority.valueAsNumber,
      })
    );
    if (answer) announceSent(answer);
  };
  return h(
    "form",
    { className: "card", onsubmit: send },
    h("h2", {}, t("raw")),
    h(
      "div",
      { className: "row" },
      Object.entries(inputs).map(([name, input]) =>
        field(t(name), input, name === "data" ? "field wide" : "field")
      ),
      h(
        "button",
        { type: "submit", className: "button primary" },
        t("send_now")
      )
    )
  );
};

export const createSend = (info) => {
  const rows = new Map();
  const filter = { search: "", category: "", enabled: "on" };
  const counter = h("p", { className: "hint", role: "status" });
  const body = h("tbody");
  let total = 0;

  const applyFilter = () => {
    const words = filter.search.toLowerCase().split(/\s+/).filter(Boolean);
    let count = 0;
    for (const row of rows.values()) {
      const visible =
        (!filter.category || row.entry.category === filter.category) &&
        (!filter.enabled || row.entry.enabled) &&
        words.every((word) => row.text.includes(word));
      row.element.hidden = !visible;
      if (visible) count += 1;
    }
    setText(counter, t("shown", { count, total }));
  };

  const change = async (entry, changes) => {
    const changed = await attempt(() =>
      request("PATCH", `catalog/${encodeURIComponent(entry.key)}`, changes)
    );
    updateRow(changed ?? entry);
  };

  const createRow = (entry) => {
    const names = { pgn: entry.pgn, name: entry.name };
    const enabled = h("input", {
      type: "checkbox",
      disabled: !entry.periodic,
      "aria-label": t("turn_on", names),
      onchange: () => change(row.entry, { enabled: enabled.checked }),
    });
    const interval = h("input", {
      type: "number",
      min: 50,
      max: 3600000,
      disabled: !entry.periodic,
      "aria-label": t("interval_of", names),
      onchange: () =>
        change(row.entry, { interval_ms: interval.valueAsNumber }),
    });
    const adjusted = h("span", { className: "badge" }, t("adjusted"));
    const element = h(
      "tr",
      {},
      h("td", {}, enabled),
      h("td", { className: "number" }, String(entry.pgn)),
      h(
        "td",
        {},
        h(
          "button",
          {
            type: "button",
            className: "link",
            onclick: () => openDetails(entry.key, updateRow),
          },
          entry.name
        ),
        adjusted,
        entry.periodic
          ? null
          : h("span", { className: "badge" }, t("on_request"))
      ),
      h("td", {}, t(entry.category)),
      h("td", {}, interval),
      h(
        "td",
        {},
        h(
          "button",
          {
            type: "button",
            className: "button",
            "aria-label": `${t("send_now")}: ${entry.pgn} ${entry.name}`,
            onclick: async () => {
              const answer = await attempt(() =>
                request("POST", `catalog/${encodeURIComponent(entry.key)}/send`)
              );
              if (answer) announceSent(answer);
            },
          },
          t("send_now")
        )
      )
    );
    const row = {
      entry,
      element,
      enabled,
      interval,
      adjusted,
      text: `${entry.pgn} ${entry.name} ${entry.id}`.toLowerCase(),
    };
    return row;
  };

  const updateRow = (entry) => {
    const row = rows.get(entry.key);
    row.entry = entry;
    row.enabled.checked = entry.enabled;
    row.interval.value = entry.interval_ms;
    row.adjusted.hidden =
      entry.mode === "realistic" && !Object.keys(entry.overrides).length;
  };

  const load = async () => {
    const entries = await attempt(() => request("GET", "catalog"));
    if (!entries) return;
    total = entries.length;
    for (const entry of entries) {
      if (!rows.has(entry.key)) {
        const row = createRow(entry);
        rows.set(entry.key, row);
        body.append(row.element);
      }
      updateRow(entry);
    }
    applyFilter();
  };

  const bulk = (action, label) =>
    h(
      "button",
      {
        type: "button",
        className: "button",
        onclick: async () => {
          const answer = await attempt(() =>
            request("POST", "catalog", {
              action,
              category: filter.category || null,
            })
          );
          if (answer) toast(t("changed", { count: answer.changed }));
          await load();
        },
      },
      label
    );

  const search = h("input", {
    type: "search",
    oninput: () => {
      filter.search = search.value;
      applyFilter();
    },
  });
  const element = h(
    "section",
    { className: "view" },
    h(
      "section",
      { className: "card" },
      h(
        "div",
        { className: "row" },
        field(t("search"), search, "field wide"),
        field(
          t("category"),
          select(
            [["", t("all")], ...info.categories.map((name) => [name, t(name)])],
            "",
            (value) => {
              filter.category = value;
              applyFilter();
            }
          )
        ),
        field(
          t("show"),
          select(
            [
              ["", t("all")],
              ["on", t("only_enabled")],
            ],
            filter.enabled,
            (value) => {
              filter.enabled = value;
              applyFilter();
            }
          )
        )
      ),
      h(
        "div",
        { className: "row", role: "group", "aria-label": t("bulk_hint") },
        bulk("enable", t("enable_all")),
        bulk("disable", t("disable_all")),
        bulk("reset", t("reset_all")),
        h("p", { className: "hint" }, t("bulk_hint"))
      ),
      counter,
      table(
        [
          t("on"),
          t("pgn"),
          t("name"),
          t("category"),
          t("interval"),
          t("send_now"),
        ],
        body
      )
    ),
    createRawForm()
  );
  return { element, show: load };
};

export { showValue };
