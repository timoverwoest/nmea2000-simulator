// The shape of the yacht in the 3D view: its numbers, its tables, and a drawing of them.
import { field, h, svg } from "./dom.js";
import { t } from "./i18n.js";
import { findProblem, outlines, parse } from "./shape-lines.js";

const join = (points) => points.map((point) => point.join(",")).join(" ");
const shapeOf = (points, className) =>
  svg("polygon", { points: join(points), class: className });
const line = (x1, y1, x2, y2, className) =>
  svg("line", { x1, y1, x2, y2, class: className });

const draw = (yacht) => {
  const { shape } = yacht;
  const { hull, keel, rudder, cabin, plan, mast, draft, wide } =
    outlines(yacht);
  const [foot, top] = mast;
  const boom = -shape.boom_height;
  return [
    svg(
      "svg",
      {
        viewBox: `-2 ${top} 104 ${draft + 2 - top}`,
        role: "img",
        "aria-label": t("shape_side"),
      },
      shapeOf(keel, "shape-fin"),
      shapeOf(rudder, "shape-fin"),
      shapeOf(hull, "shape-hull"),
      shapeOf(cabin, "shape-hull"),
      line(shape.mast, -foot, shape.mast, top, "shape-line"),
      line(
        shape.mast,
        boom,
        shape.mast + shape.boom_length,
        boom,
        "shape-line"
      ),
      line(-2, 0, 102, 0, "shape-water")
    ),
    svg(
      "svg",
      {
        viewBox: `-2 ${-wide / 2 - 1} 104 ${wide + 2}`,
        role: "img",
        "aria-label": t("shape_plan"),
      },
      shapeOf(plan, "shape-hull"),
      svg("rect", {
        x: shape.cockpit_start,
        y: -0.25 * wide,
        width: shape.cockpit_end - shape.cockpit_start,
        height: 0.5 * wide,
        class: "shape-well",
      })
    ),
  ];
};

const createTable = (key, limit, onchange) => {
  const hintId = `shape-${key}`;
  const input = h("textarea", {
    rows: 6,
    "aria-describedby": hintId,
    oninput: () => input.setCustomValidity(""),
    onchange: () => {
      const rows = parse(input.value);
      const problem = findProblem(rows, limit);
      input.setCustomValidity(problem ? t(...problem) : "");
      if (input.reportValidity()) onchange(rows);
    },
  });
  input.spellcheck = false;
  const element = h(
    "div",
    {},
    field(t(`shape_${key}`), input),
    h("p", { className: "hint", id: hintId }, t(`shape_${key}_hint`))
  );
  let shown = null;
  const update = (rows) => {
    if (document.activeElement === input) return;
    // A wrong text stays for a correction, until the table itself changes.
    const text = JSON.stringify(rows);
    if (!input.validity.valid && text === shown) return;
    shown = text;
    input.value = rows.map((row) => row.join("  ")).join("\n");
    input.setCustomValidity("");
  };
  return { element, update };
};

// The caller makes the inputs for a number and for a choice, as for the dimensions.
export const createShape = (createInput, change) => {
  const inputs = new Map();
  const drawing = h("div", { className: "shape-drawing" });
  const note = h("p", { className: "notice", hidden: true, role: "status" });
  note.textContent = t("shape_borrowed");
  const numbers = h("div", { className: "numbers" });
  const tables = h("div", { className: "errors" });
  const element = h(
    "div",
    { className: "stack" },
    note,
    drawing,
    h(
      "details",
      {},
      h("summary", {}, t("shape_edit")),
      h("p", { className: "hint" }, t("shape_edit_hint")),
      numbers,
      tables
    )
  );
  const build = (limits) => {
    for (const [key, limit] of Object.entries(limits)) {
      const set = (value) =>
        change(({ shape }) => ({ shape: { ...shape, [key]: value } }));
      const input = limit.columns
        ? createTable(key, limit, set)
        : createInput(`shape_${key}`, limit, set);
      inputs.set(key, input);
      (limit.columns ? tables : numbers).append(input.element);
    }
  };
  const show = (yacht, isBorrowed) => {
    for (const [key, input] of inputs) input.update(yacht.shape[key]);
    note.hidden = !isBorrowed;
    drawing.replaceChildren(...draw(yacht));
  };
  return { element, build, show };
};
