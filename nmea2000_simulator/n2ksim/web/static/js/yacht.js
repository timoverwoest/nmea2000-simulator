// The yacht: its dimensions and polar diagram, the errors of its sensors, and what
// becomes of them on a server.
import { attempt, request } from "./api.js";
import { knots } from "./boat.js";
import { createPolarChart, createUpwindChart } from "./diagrams.js";
import { closeDialog, field, h, setText, showDialog, toast } from "./dom.js";
import { number, t } from "./i18n.js";
import { cardTitle } from "./links.js";
import { createPolar } from "./polar.js";
import { createShape } from "./yacht-shape.js";

const precise = (value) => `${number(value, 1)}°`;
// The text, the tile, the value in it, how to show it, and whether it is a direction.
const COMPARISON = [
  ["apparent_speed", "wind_apparent", "wind_speed_apparent", knots, false],
  ["apparent_angle", "wind_apparent", "wind_angle_apparent", precise, true],
  ["speed_water", "speed_water", "speed_water", knots, false],
  ["heading", "heading", "heading", precise, true],
  ["roll", "roll", "roll", precise, false],
  ["true_speed", "wind_true", "wind_speed_true", knots, false],
  ["true_angle", "wind_true", "wind_angle_true", precise, true],
];

const button = (text, onclick, properties = {}) =>
  h(
    "button",
    { type: "button", className: "button", onclick, ...properties },
    text
  );

const difference = (value, real, format, isDirection) => {
  let gap = value - real;
  if (isDirection) gap = ((((gap + 180) % 360) + 360) % 360) - 180;
  return `${gap > 0 ? "+" : ""}${format(gap)}`;
};

const createComparison = () => {
  const rows = COMPARISON.map(([text, tile, name, format, isDirection]) => {
    const [real, sensor, received] = [0, 1, 2].map(() =>
      h("td", { className: "number" })
    );
    const compare = (value, truth) =>
      `${format(value)} (${difference(value, truth, format, isDirection)})`;
    const element = h(
      "tr",
      {},
      h("th", { scope: "row" }, t(text)),
      real,
      sensor,
      received
    );
    const update = (status) => {
      const truth = status.boat[name];
      setText(real, format(truth));
      const { sent } = status.sources[tile] ?? { sent: [] };
      const measured = status.measured[tile]?.[name];
      // The simulator sends the real true wind, but only when an instrument does.
      let own = "–";
      if (sent.length) {
        own = measured === undefined ? format(truth) : compare(measured, truth);
      }
      setText(sensor, own);
      setText(
        received,
        (status.received[tile] ?? [])
          .filter(({ values }) => name in values)
          .map(({ values }) => compare(values[name], truth))
          .join(", ") || "–"
      );
    };
    return { element, update };
  });
  const element = h(
    "section",
    { className: "card" },
    cardTitle(t("comparison"), "meetfouten-testen-met-signal-k"),
    h("p", { className: "hint" }, t("comparison_hint")),
    h(
      "div",
      { className: "table" },
      h(
        "table",
        {},
        h(
          "thead",
          {},
          h(
            "tr",
            {},
            ["quantity", "reality", "sensor", "source_received"].map((key) =>
              h("th", { scope: "col" }, t(key))
            )
          )
        ),
        h(
          "tbody",
          {},
          rows.map((row) => row.element)
        )
      )
    )
  );
  const update = (status) => rows.forEach((row) => row.update(status));
  return { element, update };
};

// A number with its unit and limits; onchange gets only a value which fits.
const createNumber = (label, { low, high, unit }, onchange) => {
  const input = h("input", {
    type: "number",
    min: low,
    max: high,
    step: "any",
    required: true,
    onchange: () => {
      if (input.reportValidity()) onchange(input.valueAsNumber);
    },
  });
  const element = field(unit ? `${label} (${unit})` : label, input);
  const update = (value) => {
    if (document.activeElement !== input) input.value = value;
  };
  return { element, update };
};

const createSelect = (key, { choices }, onchange) => {
  const select = h(
    "select",
    { onchange: () => onchange(select.value) },
    choices.map((choice) =>
      h("option", { value: choice }, t(`${key}_${choice}`))
    )
  );
  const update = (value) => {
    select.value = value;
  };
  return { element: field(t(key), select), update };
};
const createInput = (key, limit, onchange) =>
  limit.choices
    ? createSelect(key, limit, onchange)
    : createNumber(t(key), limit, onchange);

export const createYacht = () => {
  let data = null;
  let shownPolar = null;
  let isShown = false;
  const polar = createPolar();
  const diagram = createPolarChart();
  const upwind = createUpwindChart();
  const comparison = createComparison();

  const load = async () => {
    const fresh = await attempt(() => request("GET", "yacht"));
    if (!fresh) return;
    data = fresh;
    if (!errors.size) build();
    show(data);
  };
  // One after the other, or a quick second change would undo the first one.
  let last = Promise.resolve();
  const save = (action) => {
    const send = async () => {
      if (await attempt(action)) toast(t("saved"));
      // After a refusal, the page shows again what applies.
      await load();
    };
    last = last.catch(() => null).then(send);
    return last;
  };
  const change = (edit) =>
    save(() => {
      const { yacht } = data;
      return request("PUT", "yacht", { ...yacht, ...edit(yacht) });
    });

  const type = h("input", {
    type: "text",
    maxLength: 40,
    required: true,
    onchange: () => {
      if (type.reportValidity()) change(() => ({ name: type.value }));
    },
  });
  const designFields = h("div", { className: "numbers" });
  const design = new Map();
  const shape = createShape(createInput, change);
  const errorList = h("div", { className: "errors" });
  const errors = new Map();

  const createError = (key, limits) => {
    const set = (changes) =>
      change(({ errors: all }) => ({
        errors: { ...all, [key]: { ...all[key], ...changes } },
      }));
    const hintId = `error-${key}`;
    const enabled = h("input", {
      type: "checkbox",
      "aria-describedby": hintId,
      onchange: () => set({ enabled: enabled.checked }),
    });
    const numbers = Object.entries(limits).map(([name, limit]) => [
      name,
      createNumber(t(`setting_${name}`), limit, (value) =>
        set({ [name]: value })
      ),
    ]);
    const element = h(
      "div",
      {
        className: "error-item",
        role: "group",
        "aria-label": t(`error_${key}`),
      },
      h("label", { className: "check" }, enabled, t(`error_${key}`)),
      h("p", { className: "hint", id: hintId }, t(`error_${key}_hint`)),
      h(
        "div",
        { className: "row", hidden: !numbers.length },
        numbers.map(([, input]) => input.element)
      )
    );
    const update = (values) => {
      enabled.checked = values.enabled;
      for (const [name, input] of numbers) input.update(values[name]);
    };
    return { element, update };
  };

  const build = () => {
    const { limits } = data;
    for (const [key, limit] of Object.entries(limits.design)) {
      const set = (value) =>
        change(({ design: all }) => ({ design: { ...all, [key]: value } }));
      const input = createInput(`design_${key}`, limit, set);
      design.set(key, input);
      designFields.append(input.element);
    }
    shape.build(limits.shape);
    for (const [key, limit] of Object.entries(limits.errors)) {
      const item = createError(key, limit);
      errors.set(key, item);
      errorList.append(item.element);
    }
  };

  const errorsOff = button(t("errors_off"), () =>
    change(({ errors: all }) => ({
      errors: Object.fromEntries(
        Object.entries(all).map(([key, item]) => [
          key,
          { ...item, enabled: false },
        ])
      ),
    }))
  );
  const restore = button(t("yacht_restore"), () =>
    showDialog(
      t("yacht_restore_question"),
      [
        h(
          "div",
          { className: "row" },
          button(
            t("yacht_restore"),
            () => {
              closeDialog();
              return save(() => request("DELETE", "yacht"));
            },
            { className: "button primary" }
          )
        ),
      ],
      t("cancel")
    )
  );
  const file = h("input", {
    type: "file",
    accept: ".json,application/json",
    onchange: async () => {
      const [chosen] = file.files;
      if (!chosen) return;
      await save(async () => {
        let content;
        try {
          content = JSON.parse(await chosen.text());
        } catch {
          throw new Error(t("file_no_json"));
        }
        return request("PUT", "yacht", content);
      });
      // The same file can be chosen again after a correction.
      file.value = "";
    },
  });

  const show = (answer) => {
    const { yacht, changed, polar: table, upwind: points } = answer;
    if (document.activeElement !== type) type.value = yacht.name;
    for (const [key, input] of design) input.update(yacht.design[key]);
    shape.show(yacht, answer.borrowed_shape);
    for (const [key, item] of errors) item.update(yacht.errors[key]);
    errorsOff.disabled = !Object.values(yacht.errors).some(
      (item) => item.enabled
    );
    restore.disabled = !changed;
    diagram.draw(table);
    upwind.draw(points);
  };

  const element = h(
    "section",
    { className: "view" },
    h(
      "section",
      { className: "card" },
      cardTitle(t("sensor_errors"), "meetfouten-van-de-sensoren"),
      h("p", { className: "hint" }, t("errors_hint")),
      errorList,
      h("div", { className: "row" }, errorsOff)
    ),
    comparison.element,
    h(
      "div",
      { className: "columns" },
      h(
        "section",
        { className: "card" },
        cardTitle(t("polar_chart"), "zeilen-met-een-polar"),
        h("p", { className: "hint" }, t("polar_chart_hint")),
        diagram.element
      ),
      h(
        "div",
        { className: "stack" },
        h(
          "section",
          { className: "card" },
          cardTitle(t("yacht_design"), "het-jacht"),
          h("p", { className: "hint" }, t("yacht_design_hint")),
          field(t("yacht_name"), type),
          designFields
        ),
        h(
          "section",
          { className: "card" },
          cardTitle(t("upwind_chart"), "het-jacht"),
          h("p", { className: "hint" }, t("upwind_chart_hint")),
          upwind.element
        )
      )
    ),
    h(
      "section",
      { className: "card" },
      cardTitle(t("yacht_shape"), "de-vorm-van-het-jacht"),
      h("p", { className: "hint" }, t("yacht_shape_hint")),
      shape.element
    ),
    h(
      "div",
      { className: "columns" },
      polar.element,
      h(
        "section",
        { className: "card" },
        cardTitle(t("yacht_file"), "het-jacht-importeren-en-exporteren"),
        h("p", { className: "hint" }, t("yacht_file_hint")),
        h(
          "div",
          { className: "row" },
          field(t("import"), file),
          h(
            "a",
            { className: "button", href: "api/yacht/file", download: "" },
            t("export")
          ),
          restore
        )
      )
    )
  );
  const update = (status) => {
    polar.update(status);
    comparison.update(status);
    diagram.update(status);
    upwind.update(status);
    // Another polar diagram was chosen, here or on another page.
    const key = JSON.stringify(status.polar);
    if (isShown && shownPolar !== null && key !== shownPolar) load();
    shownPolar = key;
  };
  const showPage = () => {
    isShown = true;
    shownPolar = null;
    return load();
  };
  const hide = () => {
    isShown = false;
  };
  return { element, show: showPage, hide, update };
};
