// Where a value or message comes from. Always as text, never as a color alone.
import { h } from "./dom.js";
import { t } from "./i18n.js";

const badge = (kind) =>
  h("span", { className: `badge source ${kind}` }, t(`source_${kind}`));

// The prefix is on every simulated model, so here it says nothing.
const short = (model) => model.replace(/^SIM /, "");

export const createSource = (className = "sources") => {
  const element = h("span", { className });
  let shown = null;
  const update = ({
    sent = [],
    internet = false,
    received = false,
    // The address of the device which it was received from.
    address = null,
    // A message on the bus is always sent, also when the user made it.
    isSent = sent.length > 0,
  }) => {
    const key = JSON.stringify([sent, internet, received, address, isSent]);
    if (key === shown) return;
    shown = key;
    element.replaceChildren(
      ...[
        isSent && badge("sent"),
        sent.length > 0 &&
          h("span", { className: "senders" }, sent.map(short).join(", ")),
        received && badge("received"),
        address !== null &&
          h("span", { className: "senders" }, t("from_address", { address })),
        internet && badge("internet"),
        !isSent && !received && !internet && badge("calculated"),
      ].filter(Boolean)
    );
  };
  return { element, update };
};

export const sourceOf = (item) => {
  const source = createSource();
  source.update({ ...item, isSent: !item.received });
  return source.element;
};

export const sourceLegend = () =>
  h(
    "dl",
    { className: "source-legend" },
    ["sent", "received", "internet", "calculated"].map((kind) =>
      h("div", {}, h("dt", {}, badge(kind)), h("dd", {}, t(`about_${kind}`)))
    )
  );
