import { attempt, request } from "./api.js";
import { field, h, select, setText, showDialog, table } from "./dom.js";
import { getLanguage, number, t } from "./i18n.js";
import { showValue } from "./send.js";

const MAX_LOG_ROWS = 300;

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
      bytes,
      table([t("field"), t("value")], body),
    ],
    t("close"),
    () => clearInterval(timer)
  );
};

export const createReceive = () => {
  const filter = { direction: "received", search: "" };
  const rows = new Map();
  let mode = "latest";
  let frozen = false;
  let last = 0;
  let timer = null;
  let busy = false;

  const latest = h("tbody");
  const log = h("tbody");
  const empty = h("p", { className: "hint" }, t("nothing"));
  const latestTable = table(
    [
      t("pgn"),
      t("name"),
      t("source"),
      t("direction"),
      t("count"),
      t("measured"),
      t("age"),
      t("data"),
    ],
    latest
  );
  const logTable = table(
    [
      t("time"),
      t("pgn"),
      t("name"),
      t("source"),
      t("destination"),
      t("direction"),
      t("data"),
    ],
    log
  );

  const direction = (item) =>
    item.received ? t("from_servers") : t("from_simulator");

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
      data: h("td", { className: "bytes" }),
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
      h("td", {}, direction(item)),
      cells.count,
      cells.interval,
      cells.age,
      cells.data
    );
    return { element, cells };
  };

  const showLatest = (items) => {
    const shown = items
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
      setText(row.cells.data, item.data);
    });
    empty.hidden = shown.length > 0;
  };

  const showLog = (items) => {
    for (const item of items) {
      last = Math.max(last, item.id);
      if (matches(item)) {
        log.prepend(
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
            h("td", {}, direction(item)),
            h("td", { className: "bytes" }, item.data)
          )
        );
      }
    }
    while (log.children.length > MAX_LOG_ROWS) log.lastElementChild.remove();
    empty.hidden = log.children.length > 0;
  };

  const refresh = async () => {
    if (frozen || busy) return;
    busy = true;
    try {
      if (mode === "latest") showLatest(await request("GET", "streams"));
      else showLog(await request("GET", `history?after=${last}`));
    } catch {
      // The status line already tells that the connection is lost.
    } finally {
      busy = false;
    }
  };

  const restart = () => {
    last = 0;
    log.replaceChildren();
    latestTable.hidden = mode !== "latest";
    logTable.hidden = mode === "latest";
    refresh();
  };

  const search = h("input", {
    type: "search",
    oninput: () => {
      filter.search = search.value;
      restart();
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
    { className: "view" },
    h(
      "section",
      { className: "card" },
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
              restart();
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
              restart();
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
              restart();
            },
          },
          t("clear")
        )
      ),
      empty,
      latestTable,
      logTable
    )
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
