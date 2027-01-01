// A sea chart with the boat, its vectors and the vessels around it. The images come from
// the app itself, which gets them from OpenStreetMap and OpenSeaMap.
import { knots } from "./boat.js";
import { control } from "./controls.js";
import { h, setText, svg } from "./dom.js";
import { number, t } from "./i18n.js";
import { createSource } from "./source.js";

const TILE = 256;
const LAYERS = ["map", "seamark"];
const [MIN_ZOOM, MAX_ZOOM] = [5, 17];
const RETRY_MS = 60000;
const TRACK_POINTS = 600;
const TRACK_MS = 2000;
const PAN_PIXELS = 60;
// A finger always moves a little; this is still a tap.
const TAP_PIXELS = 8;
const RADIANS = Math.PI / 180;
const HULL = "M0-15C7-6 7 4 5 13H-5C-7 4-7-6 0-15Z";
const PAN_KEYS = {
  ArrowUp: [0, -1],
  ArrowDown: [0, 1],
  ArrowLeft: [-1, 0],
  ArrowRight: [1, 0],
};
// Pixels for each knot, and the longest vector.
const BOAT_SCALE = [16, 110];
const WIND_SCALE = [4, 100];
const BOAT_RADIUS = 18;

// Where the boat has been while this page is open, for every map.
const track = [];
let trackTime = 0;
let trackVoyage = null;

const follow = ({ latitude, longitude, voyage }) => {
  const last = track.at(-1);
  // The boat has been placed somewhere, or the app has started again.
  if (
    voyage !== trackVoyage ||
    (last && Math.hypot(last[0] - latitude, last[1] - longitude) > 0.05)
  ) {
    track.length = 0;
  }
  trackVoyage = voyage;
  if (Date.now() - trackTime < TRACK_MS) return;
  trackTime = Date.now();
  track.push([latitude, longitude]);
  if (track.length > TRACK_POINTS) track.shift();
};

// Web Mercator: the world as a square of pixels, with the north at the top.
const project = (latitude, longitude, zoom) => {
  const size = TILE * 2 ** zoom;
  const sine = Math.sin(latitude * RADIANS);
  return [
    ((longitude + 180) / 360) * size,
    (0.5 - Math.log((1 + sine) / (1 - sine)) / (4 * Math.PI)) * size,
  ];
};

const unproject = (x, y, zoom) => {
  const size = TILE * 2 ** zoom;
  const longitude = ((((x / size) % 1) + 1) % 1) * 360 - 180;
  const latitude = Math.atan(Math.sinh(Math.PI * (1 - (2 * y) / size)));
  return [latitude / RADIANS, longitude].map((value) =>
    Number(value.toFixed(5))
  );
};

const move = ([x, y], direction, length) => [
  x + Math.sin(direction * RADIANS) * length,
  y - Math.cos(direction * RADIANS) * length,
];

const arrow = (from, direction, length) => {
  const to = move(from, direction, length);
  const head = Math.min(9, length / 2);
  const [left, right] = [150, -150].map((turn) =>
    move(to, direction + turn, head)
  );
  return { to, path: `M${from}L${to}M${left}L${to}L${right}` };
};

const scaled = (speed, [scale, longest]) => Math.min(speed * scale, longest);

export const VECTORS = [
  ["through_water", (b) => knots(b.speed_water)],
  ["current", (b) => knots(b.current_drift)],
  ["over_ground", (b) => knots(b.speed_ground)],
  ["wind_true", (b) => knots(b.wind_speed_true)],
  ["wind_apparent", (b) => knots(b.wind_speed_apparent)],
];

// Below the map, with the name under which the server tells the source.
const SOURCES = { through_water: "speed_water", over_ground: "speed_ground" };
const LEGEND = [...VECTORS, ["vessels", (b) => number(b.vessels)]].map(
  ([name, format]) => ({ name, format, source: SOURCES[name] ?? name })
);

// Each vector as the data of an SVG path, or nothing when it is too short to see.
const vectors = (boat, center) => {
  const fastest = Math.max(boat.speed_water, boat.speed_ground, 0.1);
  const [usual, longest] = BOAT_SCALE;
  // One scale for all three, or the triangle would not close.
  const scale = Math.min(usual, longest / fastest);
  const draw = (from, direction, length) =>
    length < 2 ? { to: from, path: "" } : arrow(from, direction, length);
  const water = draw(
    center,
    boat.heading + boat.leeway,
    boat.speed_water * scale
  );
  const wind = (angle, speed) => {
    const length = scaled(speed, WIND_SCALE);
    const from = boat.heading + angle;
    return draw(move(center, from, BOAT_RADIUS + length), from + 180, length)
      .path;
  };
  return {
    through_water: water.path,
    current: draw(water.to, boat.current_set, boat.current_drift * scale).path,
    over_ground: draw(center, boat.course, boat.speed_ground * scale).path,
    wind_true: wind(boat.wind_angle_true, boat.wind_speed_true),
    wind_apparent: wind(boat.wind_angle_apparent, boat.wind_speed_apparent),
  };
};

const createTiles = () => {
  const layers = LAYERS.map((name) => ({
    name,
    element: h("div", { className: "layer" }),
    images: new Map(),
  }));
  const broken = new Set();
  let failed = 0;

  const load = (layer, key, zoom) => {
    const [x, y] = key.split("/").map(Number);
    const count = 2 ** zoom;
    const image = h("img", {
      alt: "",
      draggable: "false",
      width: TILE,
      height: TILE,
      onerror: () => {
        failed = Date.now();
        broken.add(image);
      },
      onload: () => {
        image.hidden = false;
      },
    });
    image.hidden = true;
    // Around the world, the map starts again.
    const column = ((x % count) + count) % count;
    image.src = `api/tiles/${layer.name}/${zoom}/${column}/${y}`;
    layer.element.append(image);
    return { image, x, y };
  };

  const clear = () => {
    for (const { element, images } of layers) {
      element.replaceChildren();
      images.clear();
    }
    broken.clear();
    failed = 0;
  };

  let shownZoom = null;
  const show = ([left, top], width, height, zoom) => {
    if (zoom !== shownZoom) {
      clear();
      shownZoom = zoom;
    }
    const retry = failed && Date.now() - failed > RETRY_MS;
    if (retry) failed = 0;
    const wanted = new Set();
    for (let x = Math.floor(left / TILE); x * TILE < left + width; x += 1) {
      for (let y = Math.floor(top / TILE); y * TILE < top + height; y += 1) {
        if (y >= 0 && y < 2 ** zoom) wanted.add(`${x}/${y}`);
      }
    }
    for (const layer of layers) {
      for (const [key, { image }] of layer.images) {
        if (!wanted.has(key) || (retry && broken.has(image))) {
          image.remove();
          layer.images.delete(key);
          broken.delete(image);
        }
      }
      for (const key of wanted) {
        if (!layer.images.has(key)) {
          layer.images.set(key, load(layer, key, zoom));
        }
        const { image, x, y } = layer.images.get(key);
        const place = [x * TILE - left, y * TILE - top].map(Math.round);
        image.style.transform = `translate(${place[0]}px, ${place[1]}px)`;
      }
    }
  };
  return {
    elements: layers.map((layer) => layer.element),
    show,
    clear,
    isFailing: () => failed > 0,
  };
};

const credit = (address, text) =>
  h("a", { href: address, target: "_blank", rel: "noreferrer" }, text);

export const createMap = ({ zoom = 13, interactive = true } = {}) => {
  const images = createTiles();
  const ships = svg("g", { class: "ships" });
  const trail = svg("path", { class: "track" });
  const leg = svg("path", { class: "leg" });
  const flag = svg(
    "g",
    { class: "waypoint", visibility: "hidden" },
    svg("circle", { r: 9 }),
    svg("path", { d: "M0 0V-26L16-20L0-14" })
  );
  // A white line below each vector keeps it visible on every color of the map.
  const lines = VECTORS.map(([name]) => ({
    name,
    paths: ["halo", `vector ${name}`].map((style) =>
      svg("path", { class: style })
    ),
  }));
  const hull = svg("path", { class: "hull", d: HULL });
  const drawing = svg(
    "svg",
    { "aria-hidden": "true" },
    trail,
    leg,
    ships,
    flag,
    ...lines.flatMap(({ paths }) => paths),
    hull
  );
  const message = h("p", {
    className: "map-hint",
    role: "status",
    hidden: true,
  });
  const chart = h(
    "div",
    {
      className: "chart",
      role: "group",
      "aria-label": t(interactive ? "map_label" : "map"),
      tabIndex: interactive ? 0 : -1,
    },
    images.elements,
    drawing
  );
  const element = h(
    "div",
    { className: interactive ? "map" : "map small" },
    chart,
    message,
    h(
      "p",
      { className: "map-credits" },
      "© ",
      credit("https://www.openstreetmap.org/copyright", "OpenStreetMap"),
      ", ",
      credit("https://www.openseamap.org/", "OpenSeaMap"),
      ` ${t("contributors")}`
    )
  );

  let status = null;
  let vessels = [];
  // Where the user has moved the map to, in pixels from the boat.
  let shift = [0, 0];
  let corner = [0, 0];
  // What the next tap on the map chooses: "position", "waypoint", or nothing.
  let picking = null;
  let voyage = null;

  const render = () => {
    const [width, height] = [chart.clientWidth, chart.clientHeight];
    if (!status || !width) return;
    const { boat, controls, route } = status;
    const here = project(boat.latitude, boat.longitude, zoom);
    corner = [here[0] + shift[0] - width / 2, here[1] + shift[1] - height / 2];
    const place = (latitude, longitude) => {
      const [x, y] = project(latitude, longitude, zoom);
      // The short way around the world, also where east meets west.
      const world = TILE * 2 ** zoom;
      const near = x - Math.round((x - here[0]) / world) * world;
      return [near - corner[0], y - corner[1]].map((value) => value.toFixed(1));
    };
    if (controls.sea_map) images.show(corner, width, height, zoom);
    else images.clear();
    const isMissing = controls.sea_map && images.isFailing();
    message.hidden = !(picking || isMissing);
    setText(message, t(picking ? `${picking}_tap` : "map_missing"));

    const center = [here[0] - corner[0], here[1] - corner[1]];
    hull.setAttribute(
      "transform",
      `translate(${center}) rotate(${boat.heading})`
    );
    const toWaypoint = controls.steering === "waypoint";
    flag.setAttribute("visibility", toWaypoint ? "visible" : "hidden");
    leg.setAttribute("d", "");
    if (toWaypoint) {
      const goal = place(...controls.waypoint);
      flag.setAttribute("transform", `translate(${goal})`);
      // The safe way around the land, when it is known.
      const places = route.places.map((point) => place(...point));
      if (!places.length) places.push(goal);
      leg.setAttribute("d", `M${center}L${places.join("L")}`);
    }
    const paths = vectors(boat, center);
    for (const { name, paths: elements } of lines) {
      for (const path of elements) path.setAttribute("d", paths[name]);
    }
    trail.setAttribute(
      "d",
      track.length > 1
        ? `M${track.map((point) => place(...point).join()).join("L")}`
        : ""
    );
    ships.replaceChildren(
      ...vessels
        .map((ship) => ({
          ship,
          at: place(ship.latitude, ship.longitude),
        }))
        .filter(
          ({ at: [x, y] }) =>
            x > -20 && y > -20 && x < width + 20 && y < height + 20
        )
        .map(({ ship, at }) => {
          const title = svg("title");
          title.textContent = [
            ship.name || String(ship.mmsi),
            ship.speed === null ? "" : knots(ship.speed),
          ]
            .filter(Boolean)
            .join(", ");
          return ship.course === null
            ? svg("circle", { cx: at[0], cy: at[1], r: 5 }, title)
            : svg(
                "path",
                {
                  d: "M0-9L5 7H-5Z",
                  transform: `translate(${at}) rotate(${ship.course})`,
                },
                title
              );
        })
    );
  };

  const setZoom = (value) => {
    const next = Math.max(MIN_ZOOM, Math.min(MAX_ZOOM, value));
    shift = shift.map((part) => part * 2 ** (next - zoom));
    zoom = next;
    render();
  };
  let frame = 0;
  const pan = (x, y) => {
    shift = [shift[0] + x, shift[1] + y];
    // A pointer can move several times before the screen shows anything.
    frame ||= requestAnimationFrame(() => {
      frame = 0;
      render();
    });
  };
  const center = () => {
    shift = [0, 0];
    render();
  };

  if (interactive) {
    const button = (content, label, action) =>
      h(
        "button",
        {
          type: "button",
          className: "button map-button",
          "aria-label": label,
          title: label,
          onclick: action,
        },
        content
      );
    const boat = svg(
      "svg",
      { viewBox: "-8 -16 16 30", "aria-hidden": "true" },
      svg("path", { d: HULL })
    );
    const picks = [
      ["position", boat],
      ["waypoint", "⚑"],
    ].map(([name, content]) => {
      const element = button(content, t(`${name}_pick`), () =>
        setPicking(picking === name ? null : name)
      );
      element.setAttribute("aria-pressed", "false");
      return { name, element };
    });
    const setPicking = (value) => {
      picking = value;
      for (const { name, element } of picks) {
        element.setAttribute("aria-pressed", String(name === value));
      }
      chart.classList.toggle("picking", value !== null);
      // For the arrow keys and Enter.
      if (value) chart.focus({ preventScroll: true });
      render();
    };
    const startFrom = (position) => {
      const { steering, waypoint } = status.controls;
      // A new position forgets the waypoint; here the user still sees it.
      const kept = steering === "waypoint" ? { waypoint } : {};
      control({ position, ...kept });
    };
    const choose = (x, y) => {
      const place = unproject(corner[0] + x, corner[1] + y, zoom);
      if (picking === "position") startFrom(place);
      else control({ waypoint: place, steering: "waypoint" });
      setPicking(null);
    };
    let last = null;
    let first = null;
    chart.addEventListener("pointerdown", (event) => {
      // Only the first finger: two fingers are not a tap.
      if (event.button !== 0 || !event.isPrimary) {
        first = null;
        return;
      }
      first = last = [event.clientX, event.clientY];
      chart.setPointerCapture(event.pointerId);
    });
    chart.addEventListener("pointermove", (event) => {
      if (!event.isPrimary || !last) return;
      pan(last[0] - event.clientX, last[1] - event.clientY);
      last = [event.clientX, event.clientY];
    });
    chart.addEventListener("pointerup", (event) => {
      if (!event.isPrimary) return;
      const isTap =
        first &&
        Math.hypot(event.clientX - first[0], event.clientY - first[1]) <
          TAP_PIXELS;
      last = null;
      if (!picking || !isTap) return;
      const box = chart.getBoundingClientRect();
      choose(event.clientX - box.left, event.clientY - box.top);
    });
    chart.addEventListener("pointercancel", () => {
      last = null;
    });
    chart.addEventListener("keydown", (event) => {
      const step = PAN_KEYS[event.key];
      if (step) pan(step[0] * PAN_PIXELS, step[1] * PAN_PIXELS);
      else if (event.key === "+" || event.key === "=") setZoom(zoom + 1);
      else if (event.key === "-") setZoom(zoom - 1);
      else if (event.key === "Enter" && picking) {
        choose(chart.clientWidth / 2, chart.clientHeight / 2);
      } else return;
      event.preventDefault();
    });
    // Also while one of the buttons has the focus.
    element.addEventListener("keydown", (event) => {
      if (event.key === "Escape" && picking) setPicking(null);
    });
    element.append(
      h(
        "div",
        { className: "map-buttons" },
        button("+", t("zoom_in"), () => setZoom(zoom + 1)),
        button("−", t("zoom_out"), () => setZoom(zoom - 1)),
        button("◎", t("map_center"), center),
        picks.map((pick) => pick.element)
      )
    );
  }

  const update = (fresh) => {
    status = fresh;
    follow(fresh.boat);
    // At a new start, the map goes back to the boat.
    if (voyage !== fresh.boat.voyage) shift = [0, 0];
    voyage = fresh.boat.voyage;
    render();
  };
  const setShips = (fresh) => {
    vessels = fresh;
    render();
  };
  return { element, update, setShips };
};

export const createLegend = () => {
  const rows = LEGEND.map(({ name, format, source }) => {
    const value = h("dd", {}, "–");
    const origin = createSource();
    const image =
      name === "vessels"
        ? svg("path", { class: "ships", d: "M9 1L21 6L9 11Z" })
        : svg("path", {
            class: `vector ${name}`,
            d: "M1 6H31M25 2L31 6L25 10",
          });
    const icon = svg(
      "svg",
      { viewBox: "0 0 32 12", "aria-hidden": "true" },
      image
    );
    const element = h(
      "div",
      {},
      h("dt", {}, icon, t(name)),
      value,
      h("dd", { className: "origin" }, origin.element)
    );
    return { element, value, origin, format, source };
  });
  const element = h(
    "dl",
    { className: "legend" },
    rows.map((row) => row.element)
  );
  const update = ({ boat, sources, online }) => {
    for (const { value, origin, format, source } of rows) {
      const isEmpty = source === "vessels" && online.ais.state === "nothing";
      setText(value, isEmpty ? t("vessels_nothing") : format(boat));
      origin.update(sources[source]);
    }
  };
  return { element, update };
};
