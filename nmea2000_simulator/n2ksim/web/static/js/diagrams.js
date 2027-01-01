// The diagrams of the yacht. Their colors are in the style sheet; every value can also
// be read as text, because a color or a place says nothing to everybody.
import { h, setText, svg, table } from "./dom.js";
import { number, t } from "./i18n.js";

const RADIANS = Math.PI / 180;
const SIZE = 480;
const CENTER = SIZE / 2;
const RADIUS = 205;
const STEPS = 10;

const path = (points) =>
  points.length ? `M${points.map((point) => point.join(" ")).join("L")}` : "";

const range = (from, to, step) =>
  Array.from(
    { length: Math.floor((to - from) / step) + 1 },
    (_, index) => from + index * step
  );

// A value between two points of a rising list; before the first point it starts at zero.
const locate = (points, value) => {
  const index = points.findIndex((point) => point > value);
  if (index < 0) return [points.length - 1, 1];
  const start = index ? points[index - 1] : 0;
  return [index, (value - start) / (points[index] - start)];
};

const between = (before, after, part) => before + part * (after - before);

const speedAt = ({ winds, angles, speeds }, wind, angle) => {
  const [column, across] = locate(winds, wind);
  const [row, down] = locate(angles, angle);
  const at = (index) =>
    index < 0
      ? 0
      : between(
          column ? speeds[index][column - 1] : 0,
          speeds[index][column],
          across
        );
  return between(at(row - 1), at(row), down);
};

const pointer = (element, event, [width, height]) => {
  const box = element.getBoundingClientRect();
  return [
    ((event.clientX - box.left) / box.width) * width,
    ((event.clientY - box.top) / box.height) * height,
  ];
};

const legendItem = (kind, label) =>
  h(
    "li",
    {},
    svg(
      "svg",
      { viewBox: "0 0 20 12", class: "key", "aria-hidden": "true" },
      kind === "best" || kind === "boat"
        ? svg("circle", { cx: 10, cy: 6, r: 4, class: kind })
        : svg("path", { d: "M0 6H20", class: `curve ${kind}` })
    ),
    label
  );

export const createPolarChart = () => {
  const grid = svg("g", { class: "grid" });
  const curves = svg("g");
  const now = svg("path", { class: "curve now" });
  const marks = svg("g");
  const boat = svg("circle", { r: 6, class: "boat" });
  const found = svg("circle", { r: 5, class: "found", visibility: "hidden" });
  const chart = svg(
    "svg",
    {
      viewBox: `0 0 ${SIZE} ${SIZE}`,
      class: "diagram polar",
      role: "img",
      "aria-label": t("polar_chart"),
    },
    grid,
    curves,
    now,
    marks,
    found,
    boat
  );
  const reading = h("p", { className: "reading" }, "\u00a0");
  const nowLabel = h("span");
  const legend = h(
    "ul",
    { className: "keys" },
    legendItem("now", nowLabel),
    legendItem("boat", t("boat_now")),
    legendItem("best", t("best_angles"))
  );
  const rows = h("tbody");
  const heading = h("tr");
  const element = h(
    "div",
    { className: "stack" },
    chart,
    reading,
    legend,
    h(
      "details",
      {},
      h("summary", {}, t("polar_table")),
      h(
        "div",
        { className: "table" },
        h("table", {}, h("thead", {}, heading), rows)
      )
    )
  );
  let polar = null;
  let top = 1;

  const place = (angle, speed) => [
    CENTER + (speed / top) * RADIUS * Math.sin(angle * RADIANS),
    CENTER - (speed / top) * RADIUS * Math.cos(angle * RADIANS),
  ];
  const curve = (wind) => {
    const { angles } = polar;
    const half = [...new Set([...range(0, 180, 3), ...angles])].sort(
      (one, other) => one - other
    );
    const side = (sign) =>
      half.map((angle) => place(sign * angle, speedAt(polar, wind, angle)));
    return path([...side(-1).reverse(), ...side(1)]);
  };

  const drawGrid = () => {
    const step = top > 12 ? 4 : 2;
    grid.replaceChildren(
      ...range(step, top, step).flatMap((speed) => [
        svg("circle", {
          cx: CENTER,
          cy: CENTER,
          r: (speed / top) * RADIUS,
        }),
        svg(
          "text",
          { x: CENTER + 3, y: CENTER - (speed / top) * RADIUS - 3 },
          `${speed} kn`
        ),
      ]),
      ...range(0, 330, 30).flatMap((angle) => {
        const [x, y] = place(angle, top);
        const [labelX, labelY] = place(angle, top * 1.09);
        return [
          svg("path", { d: `M${CENTER} ${CENTER}L${x} ${y}` }),
          svg(
            "text",
            { x: labelX, y: labelY + 4, class: "angle" },
            `${angle > 180 ? 360 - angle : angle}°`
          ),
        ];
      })
    );
  };

  const drawTable = () => {
    const { winds, angles, speeds, targets } = polar;
    const line = (title, values) =>
      h(
        "tr",
        {},
        h("th", { scope: "row" }, title),
        values.map((value) => h("td", { className: "number" }, value))
      );
    heading.replaceChildren(
      h("td"),
      ...winds.map((wind) => h("th", { scope: "col" }, `${number(wind)} kn`))
    );
    const best = ({ angle, speed }) =>
      `${number(angle, 1)}° ${number(speed, 1)} kn`;
    rows.replaceChildren(
      ...angles.map((angle, index) =>
        line(
          `${number(angle)}°`,
          speeds[index].map((speed) => number(speed, 2))
        )
      ),
      line(
        t("to_windward"),
        targets.map(({ up }) => best(up))
      ),
      line(
        t("to_leeward"),
        targets.map(({ down }) => best(down))
      )
    );
  };

  const draw = (fresh) => {
    polar = fresh;
    const { winds, speeds, targets } = polar;
    top = Math.max(2, Math.ceil(Math.max(...speeds.flat()) / 2) * 2);
    drawGrid();
    curves.replaceChildren(
      ...winds.flatMap((wind, index) => {
        const shade = Math.round(
          (index / Math.max(1, winds.length - 1)) * (STEPS - 1)
        );
        // Left and right in turn, because the lines are close together here.
        const side = index % 2 ? 1 : -1;
        const [x, y] = place(180, speedAt(polar, wind, 180));
        return [
          svg("path", { d: curve(wind), class: `curve shade-${shade}` }),
          svg(
            "text",
            {
              x: x + side * 2,
              y: y - 2,
              class: "wind",
              "text-anchor": side > 0 ? "start" : "end",
            },
            number(wind)
          ),
        ];
      })
    );
    marks.replaceChildren(
      ...targets.flatMap(({ up, down }) =>
        [up, down].flatMap(({ angle, speed }) =>
          [-1, 1].map((side) => {
            const [cx, cy] = place(side * angle, speed);
            return svg("circle", { cx, cy, r: 3, class: "best" });
          })
        )
      )
    );
    drawTable();
  };

  chart.addEventListener("pointermove", (event) => {
    if (!polar) return;
    const [x, y] = pointer(chart, event, [SIZE, SIZE]);
    const angle = Math.atan2(x - CENTER, CENTER - y) / RADIANS;
    const speed = (Math.hypot(x - CENTER, y - CENTER) / RADIUS) * top;
    const off = Math.abs(angle);
    const near = polar.winds
      .map((wind) => ({ wind, speed: speedAt(polar, wind, off) }))
      .reduce((one, other) =>
        Math.abs(other.speed - speed) < Math.abs(one.speed - speed)
          ? other
          : one
      );
    const [cx, cy] = place(angle, near.speed);
    found.setAttribute("cx", cx);
    found.setAttribute("cy", cy);
    found.setAttribute("visibility", "visible");
    setText(
      reading,
      t("polar_reading", {
        wind: number(near.wind),
        angle: number(off),
        speed: number(near.speed, 1),
      })
    );
  });
  chart.addEventListener("pointerleave", () => {
    found.setAttribute("visibility", "hidden");
    setText(reading, "\u00a0");
  });

  const update = ({ boat: state, controls, halt }) => {
    if (!polar) return;
    const wind = state.wind_speed_true;
    now.setAttribute("d", curve(wind));
    setText(nowLabel, t("polar_now", { wind: number(wind, 1) }));
    // At anchor or under engine, the speed has nothing to do with the diagram.
    boat.setAttribute(
      "visibility",
      controls.scenario === "sailing" && !halt ? "visible" : "hidden"
    );
    const [cx, cy] = place(
      state.wind_angle_true,
      Math.min(state.speed_water, top)
    );
    boat.setAttribute("cx", cx);
    boat.setAttribute("cy", cy);
  };
  return { element, draw, update };
};

const [WIDTH, HEIGHT] = [480, 240];
const [LEFT, RIGHT, TOP, BOTTOM] = [36, 384, 12, 208];
const LINES = ["heel", "leeway"];
const LABELS = { heel: "roll", leeway: "leeway" };

export const createUpwindChart = () => {
  const content = svg("g");
  const cross = svg("path", { class: "cross", visibility: "hidden" });
  const boats = LINES.map((name) => ({
    name,
    dot: svg("circle", { r: 6, class: `boat ${name}`, visibility: "hidden" }),
  }));
  const chart = svg(
    "svg",
    {
      viewBox: `0 0 ${WIDTH} ${HEIGHT}`,
      class: "diagram",
      role: "img",
      "aria-label": t("upwind_chart"),
    },
    content,
    cross,
    ...boats.map(({ dot }) => dot)
  );
  const now = h("p", { className: "reading", hidden: true });
  const reading = h("p", { className: "reading" }, "\u00a0");
  const rows = h("tbody");
  const element = h(
    "div",
    { className: "stack" },
    chart,
    reading,
    now,
    h(
      "details",
      {},
      h("summary", {}, t("polar_table")),
      table([t("true_speed"), t("roll"), t("leeway")], rows)
    )
  );
  let points = [];
  let across = () => 0;
  let up = () => 0;
  let [lowest, highest, strongest] = [0, 10, 0];

  const draw = (fresh) => {
    points = fresh;
    const [first, last] = [points[0].wind, points.at(-1).wind];
    [lowest, strongest] = [first, last];
    highest = Math.max(
      10,
      Math.ceil(Math.max(...points.map((point) => point.heel)) / 10) * 10
    );
    across = (wind) =>
      LEFT + ((wind - first) / (last - first)) * (RIGHT - LEFT);
    up = (value) => BOTTOM - (value / highest) * (BOTTOM - TOP);
    content.replaceChildren(
      svg(
        "g",
        { class: "grid" },
        ...range(0, highest, 10).flatMap((value) => [
          svg("path", { d: `M${LEFT} ${up(value)}H${RIGHT}` }),
          svg(
            "text",
            { x: LEFT - 6, y: up(value) + 4, "text-anchor": "end" },
            `${value}°`
          ),
        ]),
        ...range(5, last, 5).map((wind) =>
          svg(
            "text",
            { x: across(wind), y: BOTTOM + 18, "text-anchor": "middle" },
            `${wind} kn`
          )
        )
      ),
      ...LINES.flatMap((name) => [
        svg("path", {
          d: path(points.map((item) => [across(item.wind), up(item[name])])),
          class: `curve ${name}`,
        }),
        svg(
          "text",
          { x: RIGHT + 8, y: up(points.at(-1)[name]) + 4, class: "name" },
          t(LABELS[name])
        ),
      ])
    );
    rows.replaceChildren(
      ...points.map((item) =>
        h(
          "tr",
          {},
          h("td", { className: "number" }, `${item.wind} kn`),
          LINES.map((name) =>
            h("td", { className: "number" }, `${number(item[name], 1)}°`)
          )
        )
      )
    );
  };
  chart.addEventListener("pointermove", (event) => {
    if (!points.length) return;
    const [x] = pointer(chart, event, [WIDTH, HEIGHT]);
    const near = points.reduce((one, other) =>
      Math.abs(across(other.wind) - x) < Math.abs(across(one.wind) - x)
        ? other
        : one
    );
    cross.setAttribute("d", `M${across(near.wind)} ${TOP}V${BOTTOM}`);
    cross.setAttribute("visibility", "visible");
    setText(
      reading,
      t("upwind_reading", {
        wind: near.wind,
        heel: number(near.heel, 1),
        leeway: number(near.leeway, 1),
      })
    );
  });
  chart.addEventListener("pointerleave", () => {
    cross.setAttribute("visibility", "hidden");
    setText(reading, "\u00a0");
  });
  const update = ({ boat, controls, halt }) => {
    const isSailing =
      points.length > 0 && controls.scenario === "sailing" && !halt;
    now.hidden = !isSailing;
    for (const { dot } of boats) {
      dot.setAttribute("visibility", isSailing ? "visible" : "hidden");
    }
    if (!isSailing) return;
    const wind = boat.wind_speed_true;
    // At the edge of the diagram when it is outside.
    const x = across(Math.min(Math.max(wind, lowest), strongest));
    const values = {
      heel: Math.abs(boat.roll),
      leeway: Math.abs(boat.leeway),
    };
    for (const { name, dot } of boats) {
      dot.setAttribute("cx", x);
      dot.setAttribute("cy", up(Math.min(values[name], highest)));
    }
    setText(
      now,
      t("upwind_now", {
        wind: number(wind, 1),
        heel: number(values.heel, 1),
        leeway: number(values.leeway, 1),
      })
    );
  };
  return { element, draw, update };
};
