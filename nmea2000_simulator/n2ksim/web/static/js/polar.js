// The polar diagram of the yacht, and how well it is sailed.
import { attempt, request } from "./api.js";
import { createSlider } from "./controls.js";
import { field, h, setText, toast } from "./dom.js";
import { number, t } from "./i18n.js";
import { cardTitle } from "./links.js";

const SLIDERS = [
  ["performance", 10, 150, 1, (value) => `${number(value)} %`],
  ["performance_variation", 0, 50, 1, (value) => `± ${number(value)} %`],
];

export const createPolar = () => {
  const sliders = SLIDERS.map(createSlider);
  const range = h("p", { className: "hint" });
  const current = h("p", { role: "status" });
  const file = h("input", {
    type: "file",
    accept: ".csv,.pol,.txt,text/csv,text/plain",
    onchange: async () => {
      const [chosen] = file.files;
      if (!chosen) return;
      const saved = await attempt(async () =>
        request("PUT", "polar", {
          name: chosen.name,
          text: await chosen.text(),
        })
      );
      // The same file can be chosen again after a correction.
      file.value = "";
      if (saved) toast(t("saved"));
    },
  });
  const remove = h(
    "button",
    {
      type: "button",
      className: "button",
      onclick: () => attempt(() => request("DELETE", "polar")),
    },
    t("polar_remove")
  );
  const element = h(
    "section",
    { className: "card" },
    cardTitle(t("polar"), "zeilen-met-een-polar"),
    h("p", { className: "hint" }, t("polar_hint")),
    current,
    h("div", { className: "row" }, field(t("polar_choose"), file), remove),
    sliders.map((slider) => slider.element),
    range
  );
  const update = (status) => {
    const { polar, controls } = status;
    remove.disabled = !polar;
    setText(
      current,
      polar
        ? t("polar_current", {
            winds: polar.winds,
            angles: polar.angles,
            fastest: number(polar.fastest, 1),
            name: polar.name,
          })
        : t("polar_none")
    );
    for (const slider of sliders) slider.update(controls[slider.key]);
    const { performance, performance_variation: variation } = controls;
    setText(
      range,
      t("performance_range", {
        low: number(Math.max(0, performance - variation)),
        high: number(performance + variation),
      })
    );
  };
  return { element, update };
};
