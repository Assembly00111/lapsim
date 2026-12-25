// Starts the page: loads defaults, the store and the engine, and switches between screens.
import { createAbout } from "./about.js";
import { createCompare } from "./compare.js";
import { h } from "./dom.js";
import { Engine } from "./engine.js";
import { createLap } from "./lap.js";
import { createSensitivity } from "./sensitivity.js";
import { createSetup } from "./setup.js";
import { createTracks } from "./trackmaker.js";
import { isPlaceholder, isUnverified, Store } from "./store.js";

const SCREENS = [
  ["setup", "Setup", createSetup],
  ["tracks", "Tracks", createTracks],
  ["lap", "Lap", createLap],
  ["compare", "Compare", createCompare],
  ["sensitivity", "Sensitivity", createSensitivity],
  ["about", "About", createAbout],
];

const main = document.getElementById("main");
const nav = document.getElementById("nav");
const warning = document.getElementById("warning");
const enginePanel = document.getElementById("engine");

function showEngine(engine, { state, loaded, total, message }) {
  document.documentElement.dataset.engine = state;
  enginePanel.hidden = state === "ready";
  enginePanel.classList.toggle("is-failed", state === "failed");
  if (state === "loading") {
    const mb = (bytes) => (bytes / 1e6).toFixed(1);
    enginePanel.replaceChildren(
      h("p", {}, `Loading the simulator: ${mb(Math.min(loaded, total))} of ${mb(total)} MB. The first visit takes longest.`),
      h("progress", { max: String(total), value: String(Math.min(loaded, total)), "aria-label": "Loading the simulator" }));
  } else if (state === "starting") {
    enginePanel.replaceChildren(h("p", {}, "Starting the simulator."), h("progress", { "aria-label": "Starting the simulator" }));
  } else if (state === "failed") {
    enginePanel.replaceChildren(
      h("p", {}, h("strong", {}, "The simulator could not load, so no laps can be run.")),
      h("ul", {},
        h("li", {}, "Check the internet connection, then try again."),
        h("li", {}, "If it keeps failing, use a current version of Chrome, Edge, Firefox or Safari.")),
      h("p", { class: "help" }, `Details: ${message}`),
      h("button", { type: "button", id: "engine-retry", class: "primary", onclick: () => engine().retry() }, "Try again"));
  }
}

function showWarning(store, setups) {
  const lists = [...new Set(setups)].map((setup) => ({
    name: setup.config.name,
    placeholders: store.fields.filter((f) => isPlaceholder(setup.config[f.name])),
    unverified: store.fields.filter((f) => isUnverified(setup.config[f.name])),
  }));
  const used = lists.filter((l) => l.placeholders.length);
  warning.hidden = used.length === 0;
  if (!used.length) return;
  const count = used.map((l) => (lists.length > 1 ? `${l.placeholders.length} in \u201c${l.name}\u201d` : l.placeholders.length)).join(", ");
  const open = warning.querySelector("details")?.open;
  warning.replaceChildren(
    h("strong", {}, `Placeholder values in use: ${count}. `), "Results only illustrate the tool. ",
    h("details", { open }, h("summary", {}, "Show which"),
      lists.flatMap((l) => [
        l.placeholders.length > 0 && h("p", {}, `${l.name}: ${l.placeholders.map((f) => f.label).join(", ")}.`),
        l.unverified.length > 0 && h("p", {}, `${l.name}, check the current rulebook: ${l.unverified.map((f) => f.label).join(", ")}.`),
      ])));
}

async function start() {
  const response = await fetch(new URL("../data/defaults.json", import.meta.url));
  if (!response.ok) throw new Error(`defaults.json: HTTP ${response.status}`);
  const defaults = await response.json();
  if (typeof Plotly === "undefined") throw new Error("the chart library did not load");

  const store = new Store(defaults);
  let engine;
  engine = new Engine(defaults.engineBytes, (status) => {
    showEngine(() => engine, status);
    if (status.state === "ready" && current) refresh(); // rerun what was waiting before a failed load
  });
  const app = { store, engine };
  const screens = {};
  let current = null;

  for (const [id, title] of SCREENS) nav.append(h("a", { href: `#${id}`, id: `nav-${id}` }, title));

  function refresh() {
    showWarning(store, current.inUse());
    current.update();
  }

  function route() {
    const [id, title, create] = SCREENS.find(([name]) => `#${name}` === location.hash) ?? SCREENS[0];
    current = screens[id] ??= create(app);
    main.replaceChildren(current.root);
    if (store.warning) main.prepend(h("p", { class: "notice is-error", id: "store-warning" }, store.warning));
    for (const link of nav.children) {
      if (link.id === `nav-${id}`) link.setAttribute("aria-current", "page");
      else link.removeAttribute("aria-current");
    }
    document.title = `${title} | Lap simulator`;
    refresh();
  }

  store.addEventListener("change", refresh);
  addEventListener("hashchange", () => { route(); scrollTo(0, 0); });
  route();
}

start().catch((error) => {
  main.replaceChildren(
    h("h1", {}, "The page could not start"),
    h("p", {}, "A file did not load. Check the internet connection and reload the page."),
    h("p", { class: "help" }, `Details: ${error.message}`),
    h("button", { type: "button", class: "primary", onclick: () => location.reload() }, "Reload"));
});
