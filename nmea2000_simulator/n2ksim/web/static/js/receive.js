import { attempt, request } from "./api.js";
import { field, h, select, setText, showDialog, table } from "./dom.js";
import { getLanguage, number, t } from "./i18n.js";
import { cardTitle, pgnLink } from "./links.js";
import { sourceOf } from "./source.js";
import { showValue, summarize } from "./values.js";

const MAX_LOG_ROWS = 300;
// As many messages as the server remembers.
const MAX_HISTORY = 1000;

const openStream = async (id) => {
  const stream = await attempt(() => request("GET", `streams/${id}`));
  if (!stream) return;
  const body = h("tbody");
  const bytes = h("p", { className: "bytes" });
  const update = (data) => {
    setText(bytes, data.data);
    body.replaceChildren(
      ...data.fields.map((row) =>
        h(
          "tr",
          {},
          h("td", {}, row.name),
          h("td", { className: "number" }, showValue(row))
        )
      )
    );
  };
  update(stream);
  const timer = setInterval(async () => {
    const fresh = await request("GET", `streams/${id}`).catch(() => null);
    if (fresh) update(fresh);
  }, 1000);
  showDialog(
    `${stream.pgn} ${stream.name}`,
    [
      h(
        "p",
        { className: "hint" },
        `${t("source")} ${stream.source}, ${t("destination").toLowerCase()} ` +
          `${stream.destination}, ${t("priority").toLowerCase()} ${stream.priority}`
      ),
      h("p", {}, pgnLink(stream.pgn)),
      bytes,
      table([t("field"), t("value")], body),
    ],
    t("close"),
    () => clearInterval(timer)
  );
};

// All messages, as the last value of each PGN or as a log.
export const createTraffic = ({
  title,
  direction: chosen = "received",
  readable: startReadable = false,
}) => {
  const filter = { direction: chosen, search: "" };
  const rows = new Map();
  let mode = "latest";
  let readable = startReadable;
  let frozen = false;
  // What the server sent, so that a filter also works on a frozen view.
  let streams = [];
  let history = [];
  let timer = null;
  let busy = false;

  const latest = h("tbody");
  const log = h("tbody");
  const empty = h("p", { className: "hint" }, t("nothing"));
  const latestTable = table(
    [
      t("pgn"),
      t("name"),
      t("address"),
      t("origin"),
      t("count"),
      t("measured"),
      t("age"),
      t("show_data"),
    ],
    latest
  );
  const logTable = table(
    [
      t("time"),
      t("pgn"),
      t("name"),
      t("address"),
      t("destination"),
      t("origin"),
      t("show_data"),
    ],
    log
  );

  const showData = (cell, item) => {
    cell.className = readable ? "values" : "bytes";
    setText(cell, readable ? summarize(item.values) : item.data);
    return cell;
  };

  const matches = (item) =>
    (filter.direction === "all" ||
      (filter.direction === "received") === item.received) &&
    `${item.pgn} ${item.name}`
      .toLowerCase()
      .includes(filter.search.toLowerCase());

  const createRow = (item) => {
    const cells = {
      count: h("td", { className: "number" }),
      interval: h("td", { className: "number" }),
      age: h("td", { className: "number" }),
      data: h("td"),
    };
    const element = h(
      "tr",
      {},
      h("td", { className: "number" }, String(item.pgn)),
      h(
        "td",
        {},
        h(
          "button",
          {
            type: "button",
            className: "link",
            onclick: () => openStream(item.id),
          },
          item.name
        ),
        item.known ? null : h("span", { className: "badge" }, t("unknown_pgn"))
      ),
      h("td", { className: "number" }, String(item.source)),
      h("td", {}, sourceOf(item)),
      cells.count,
      cells.interval,
      cells.age,
      cells.data
    );
    return { element, cells };
  };

  const showLatest = () => {
    const shown = streams
      .filter(matches)
      .sort((a, b) => a.pgn - b.pgn || a.source - b.source || a.id - b.id);
    const ids = new Set(shown.map((item) => item.id));
    for (const [id, row] of rows) {
      if (!ids.has(id)) {
        row.element.remove();
        rows.delete(id);
      }
    }
    shown.forEach((item, index) => {
      let row = rows.get(item.id);
      if (!row) {
        row = createRow(item);
        rows.set(item.id, row);
      }
      // Only move a row when needed: moving it would take the focus away.
      if (latest.children[index] !== row.element) {
        latest.insertBefore(row.element, latest.children[index] ?? null);
      }
      setText(row.cells.count, number(item.count));
      setText(
        row.cells.interval,
        item.interval_ms === null ? "–" : `${number(item.interval_ms)} ms`
      );
      setText(row.cells.age, `${number(item.age, 1)} s`);
      showData(row.cells.data, item);
    });
    empty.hidden = shown.length > 0;
  };

  const createLogRow = (item) =>
    h(
      "tr",
      {},
      h(
        "td",
        { className: "number" },
        new Date(item.time * 1000).toLocaleTimeString(getLanguage(), {
          hour: "2-digit",
          minute: "2-digit",
          second: "2-digit",
          fractionalSecondDigits: 3,
        })
      ),
      h("td", { className: "number" }, String(item.pgn)),
      h("td", {}, item.name),
      h("td", { className: "number" }, String(item.source)),
      h("td", { className: "number" }, String(item.destination)),
      h("td", {}, sourceOf(item)),
      showData(h("td"), item)
    );

  const addToLog = (items) => {
    const shown = items.filter(matches).slice(-MAX_LOG_ROWS).reverse();
    log.prepend(...shown.map(createLogRow));
    while (log.children.length > MAX_LOG_ROWS) log.lastElementChild.remove();
    empty.hidden = log.children.length > 0;
  };

  const refresh = async () => {
    // A view which was still empty is filled once, also when frozen.
    const filled = (mode === "latest" ? streams : history).length > 0;
    if (busy || (frozen && filled)) return;
    busy = true;
    try {
      if (mode === "latest") {
        streams = await request("GET", "streams");
        if (mode === "latest") showLatest();
      } else {
        const last = history.at(-1)?.id ?? 0;
        const fresh = await request("GET", `history?after=${last}`);
        history = [...history, ...fresh].slice(-MAX_HISTORY);
        if (mode === "log") addToLog(fresh);
      }
    } catch {
      // The status line already tells that the connection is lost.
    } finally {
      busy = false;
    }
  };

  const render = () => {
    latestTable.hidden = mode !== "latest";
    logTable.hidden = mode === "latest";
    log.replaceChildren();
    if (mode === "latest") showLatest();
    else addToLog(history);
  };

  const search = h("input", {
    type: "search",
    oninput: () => {
      filter.search = search.value;
      render();
    },
  });
  const freeze = h(
    "button",
    {
      type: "button",
      className: "button",
      "aria-pressed": "false",
      onclick: () => {
        frozen = !frozen;
        freeze.setAttribute("aria-pressed", String(frozen));
      },
    },
    t("freeze")
  );
  const element = h(
    "section",
    { className: "card" },
    cardTitle(title, "zenden-en-ontvangen"),
    h(
      "div",
      { className: "row" },
      field(
        t("direction"),
        select(
          [
            ["received", t("from_servers")],
            ["sent", t("from_simulator")],
            ["all", t("all")],
          ],
          filter.direction,
          (value) => {
            filter.direction = value;
            render();
          }
        )
      ),
      field(
        t("view"),
        select(
          [
            ["latest", t("latest")],
            ["log", t("log")],
          ],
          mode,
          (value) => {
            mode = value;
            render();
            refresh();
          }
        )
      ),
      field(
        t("show_data"),
        select(
          [
            ["hexadecimal", t("hexadecimal")],
            ["values", t("values")],
          ],
          readable ? "values" : "hexadecimal",
          (value) => {
            readable = value === "values";
            render();
          }
        )
      ),
      field(t("search"), search, "field wide"),
      freeze,
      h(
        "button",
        {
          type: "button",
          className: "button",
          onclick: async () => {
            await attempt(() => request("DELETE", "streams"));
            streams = [];
            history = [];
            render();
            refresh();
          },
        },
        t("clear")
      )
    ),
    empty,
    latestTable,
    logTable
  );
  logTable.hidden = true;

  const show = () => {
    clearInterval(timer);
    timer = setInterval(refresh, 1000);
    refresh();
  };
  const hide = () => clearInterval(timer);
  return { element, show, hide };
};

export const createReceive = () => {
  const { element, ...traffic } = createTraffic({ title: t("receive") });
  return { element: h("section", { className: "view" }, element), ...traffic };
};
