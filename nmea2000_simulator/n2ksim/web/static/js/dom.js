// Small helpers to build the page. Text always goes in as text, never as HTML: names and
// data can come from any device on the network.

export const h = (tag, properties = {}, ...children) => {
  const element = document.createElement(tag);
  for (const [name, value] of Object.entries(properties)) {
    if (value === undefined || value === null || value === false) continue;
    if (name.startsWith("on")) {
      element.addEventListener(name.slice(2), value);
    } else if (name in element && name !== "list") {
      // The property "list" of an input can only be read.
      element[name] = value;
    } else {
      element.setAttribute(name, value === true ? "" : value);
    }
  }
  element.append(...children.flat().filter((child) => child !== null));
  return element;
};

export const svg = (tag, attributes = {}, ...children) => {
  const element = document.createElementNS("http://www.w3.org/2000/svg", tag);
  for (const [name, value] of Object.entries(attributes)) {
    element.setAttribute(name, value);
  }
  element.append(...children);
  return element;
};

export const setText = (element, text) => {
  if (element.textContent !== text) element.textContent = text;
};

export const field = (label, control, className = "field") =>
  h("label", { className }, label, control);

export const select = (options, value, onchange) => {
  const element = h(
    "select",
    { onchange: () => onchange(element.value) },
    options.map(([key, text]) => h("option", { value: key }, text))
  );
  element.value = value;
  return element;
};

export const table = (headings, body) =>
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
          headings.map((text) => h("th", { scope: "col" }, text))
        )
      ),
      body
    )
  );

let toastTimer;

export const toast = (text) => {
  const element = document.getElementById("toast");
  element.textContent = text;
  element.hidden = false;
  clearTimeout(toastTimer);
  toastTimer = setTimeout(() => {
    element.hidden = true;
  }, 5000);
};

export const closeDialog = () => document.getElementById("dialog").close();

export const showDialog = (title, content, closeText, onclose) => {
  const dialog = document.getElementById("dialog");
  dialog.replaceChildren(
    h("h2", { id: "dialog-title" }, title),
    ...content,
    h(
      "div",
      { className: "row" },
      h(
        "button",
        {
          type: "button",
          className: "button",
          onclick: () => dialog.close(),
        },
        closeText
      )
    )
  );
  dialog.addEventListener("close", () => onclose?.(), { once: true });
  if (!dialog.open) dialog.showModal();
};
