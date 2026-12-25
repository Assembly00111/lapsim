// Compare screen: two setups on one track. Differences are always B minus A.
import { compareChart, gainMap, linkToMap } from "./charts.js";
import { h, options } from "./dom.js";
import { Cancelled } from "./engine.js";
import { valueInput } from "./fields.js";
import * as f from "./format.js";
import { mapNote } from "./lap.js";
import { trackArguments, trackControl } from "./tracks.js";

const PACKAGE = ["ClA", "CdA", "mass"]; // the three numbers of an aero package
const LETTERS = ["A", "B"];
const key = (letter) => h("span", { class: `key key-${letter.toLowerCase()}`, "aria-hidden": "true" });
const cell = (name, raw, text) => h("td", { "data-name": name, "data-value": String(raw) }, text);

export function createCompare(app) {
  const { store, engine } = app;
  const controls = h("div", { class: "toolbar" });
  const message = h("p", { class: "notice", role: "status", id: "compare-notice" });
  const inputs = h("div", { id: "compare-package" });
  const verdict = h("div", { "aria-live": "polite" });
  const figures = h("div", { class: "scroll" });
  const chart = h("div", { class: "chart", id: "compare-chart" });
  const map = h("div", { class: "chart", id: "gain-map" });
  const gap = h("p", { class: "note", hidden: true });
  const parts = h("div", { class: "scroll" });
  const tracks = h("div", { class: "scroll", id: "compare-tracks" });
  const results = h("div", { class: "results", hidden: true },
    verdict, figures,
    h("div", { class: "columns" },
      h("div", {}, h("h2", {}, "Speed, and time between the two"), chart),
      h("div", {}, h("h2", {}, "Which is faster where"), map, gap)),
    h("h2", {}, "Where the time comes from"), parts,
    h("h2", {}, "On every track"), tracks);
  const root = h("section", { class: "screen", id: "screen-compare" }, h("h1", {}, "Compare"), controls, message, inputs, results);

  const say = (text, bad = false) => {
    message.textContent = text;
    message.className = bad ? "notice is-error" : "notice";
  };

  const chosen = () => [store.setup("a"), store.setup("b")];

  function drawControls([a, b]) {
    const pick = (letter, setup) =>
      h("label", { class: "control" }, h("span", {}, key(letter), `Setup ${letter}`),
        h("select", { id: `compare-${letter.toLowerCase()}`, onchange: (e) => { say(""); store.choose(letter.toLowerCase(), e.target.value); } }, options(store.setups, setup.id)));
    controls.replaceChildren(pick("A", a), pick("B", b), ...trackControl(app, say));
  }

  function drawPackage(setups) {
    if (setups[0] === setups[1]) {
      inputs.replaceChildren(
        h("p", {}, "A and B are the same setup. Choose another one, or make a copy of A to change."),
        h("button", { type: "button", id: "compare-copy", class: "primary", onclick: copyToB }, "Copy A to a new B"));
      return;
    }
    const fields = PACKAGE.map((name) => store.fields.find((field) => field.name === name));
    const others = store.fields.filter((field) => !PACKAGE.includes(field.name) &&
      setups[0].config[field.name].value !== setups[1].config[field.name].value);
    const say = (value) => (typeof value === "boolean" ? (value ? "on" : "off") : value);
    inputs.replaceChildren(
      h("div", { class: "scroll" }, h("table", { class: "package" },
        h("thead", {}, h("tr", {}, h("th", { scope: "col" }, "Aero package"), LETTERS.map((l) => h("th", { scope: "col" }, key(l), l)))),
        h("tbody", {},
          fields.map((field) => h("tr", { "data-field": field.name },
            h("th", { scope: "row" }, `${field.label} (${f.plainUnit(field.unit)})`),
            setups.map((setup) => {
              const { control, message: hint } = valueInput(store, setup, field);
              return h("td", {}, control, hint);
            }))),
          others.map((field) => h("tr", {},
            h("th", { scope: "row" }, field.label + (field.unit === "-" ? "" : ` (${f.plainUnit(field.unit)})`)),
            setups.map((setup) => h("td", {}, String(say(setup.config[field.name].value))))))))),
      h("p", { class: "help" }, "Changes here are saved in the setup. Edit everything else on the ", h("a", { href: "#setup" }, "Setup screen"), "."));
  }

  function copyToB() {
    const { config } = store.setup("a");
    const before = store.state.choice.setup;
    store.add({ ...config, name: `${config.name}, changed` });
    store.state.choice.b = store.state.choice.setup;
    store.state.choice.setup = before;
    store.save();
  }

  function drawVerdict(result, setups) {
    const { laps: [a, b], faster, gripLoss } = result;
    const word = a.closed ? "lap" : "run";
    if (faster === null) {
      verdict.replaceChildren(
        h("h2", { class: "verdict", id: "verdict" }, "Too close to call"),
        h("p", {}, `The two are less than ${store.defaults.tie} s apart per ${word}, which is below what this model can resolve.`));
      return;
    }
    const [fast, slow] = faster ? [b, a] : [a, b];
    const letter = LETTERS[faster];
    const extra = fast.energy - slow.energy;
    const energy = Math.abs(extra) < 0.0005 * slow.energy
      ? "It uses the same battery energy."
      : `It uses ${f.wattHours(Math.abs(extra))} ${extra > 0 ? "more" : "less"} battery energy per ${word} (${f.percentChange(extra / slow.energy)}).`;
    verdict.replaceChildren(
      h("h2", { class: "verdict", id: "verdict" }, key(letter), `${letter} is ${f.secondsSize(a.time - b.time)} faster per ${word}`),
      h("p", {}, `${letter} is \u201c${setups[faster].config.name}\u201d. ${energy}`),
      h("p", { class: "caution", id: "grip-loss" },
        gripLoss !== null && gripLoss < 20
          ? `This lead is gone if ${letter}'s mu is about ${gripLoss.toFixed(1)}% lower than entered. Real tyres lose mu as load rises. This model keeps mu constant, so it makes downforce look better than it is.`
          : "Losing even 20% of mu would not cancel this lead."));
  }

  function drawFigures({ laps: [a, b] }) {
    const word = a.closed ? "Lap" : "Run";
    const low = (lap) => Math.min(...lap.speed), high = (lap) => Math.max(...lap.speed);
    const row = (name, x, y, show, change) => h("tr", {}, h("th", { scope: "row" }, name),
      cell(`${name} A`, x, show(x)), cell(`${name} B`, y, show(y)), cell(`${name} change`, y - x, change(y - x)));
    figures.replaceChildren(h("table", { id: "compare-figures" },
      h("thead", {}, h("tr", {}, h("th", {}), LETTERS.map((l) => h("th", { scope: "col" }, key(l), l)), h("th", { scope: "col" }, "B \u2212 A"))),
      h("tbody", {},
        row(`${word} time`, a.time, b.time, f.seconds, f.secondsChange),
        row(`Energy per ${word.toLowerCase()}`, a.energy, b.energy, f.wattHours, f.wattHoursChange),
        a.endurance !== null && row(
          a.enduranceDistance === b.enduranceDistance ? `Endurance energy, ${f.kilometres(a.enduranceDistance)}` : "Endurance energy",
          a.endurance, b.endurance, f.kilowattHours, f.kilowattHoursChange),
        a.closed && row("Slowest point", low(a), low(b), f.kmhFine, f.kmhChange),
        row("Fastest point", high(a), high(b), f.kmhFine, f.kmhChange))));
  }

  function drawParts({ parts: split }) {
    const names = { corners: "In corners", braking: "Braking on straights", accelerating: "Accelerating on straights" };
    const who = (s) => (Math.abs(s) < 0.0005 ? "same" : s < 0 ? "B faster" : "A faster");
    parts.replaceChildren(
      h("table", { id: "compare-parts" }, h("tbody", {},
        Object.entries(names).filter(([part]) => split[part] !== 0).map(([part, name]) =>
          h("tr", {}, h("th", { scope: "row" }, name), cell(part, split[part], f.secondsChange(split[part])), h("td", {}, who(split[part])))))),
      h("p", { class: "help" }, "Faster corners also help on the next straight, because the car starts it at a higher speed."));
  }

  async function drawTracks(setups) {
    const rows = [];
    tracks.classList.add("is-stale");
    for (const track of store.tracks) {
      const [a, b] = await engine.run("brief", { setups: setups.map((s) => s.config), ...trackArguments(track) }, "compare");
      const faster = Math.abs(b.time - a.time) < store.defaults.tie ? "too close to call" : b.time < a.time ? "B" : "A";
      rows.push(h("tr", {}, h("th", { scope: "row" }, track.name),
        cell(`${track.id} time`, b.time - a.time, f.secondsChange(b.time - a.time)),
        cell(`${track.id} energy`, b.energy - a.energy, f.wattHoursChange(b.energy - a.energy)),
        h("td", {}, faster)));
    }
    tracks.replaceChildren(h("table", {},
      h("thead", {}, h("tr", {}, h("th", { scope: "col" }, "Track"), h("th", { scope: "col" }, "Time, B\u00a0\u2212\u00a0A"), h("th", { scope: "col" }, "Energy, B\u00a0\u2212\u00a0A"), h("th", { scope: "col" }, "Faster"))),
      h("tbody", {}, rows)));
    tracks.classList.remove("is-stale");
  }

  async function update() {
    const focused = root.contains(document.activeElement) ? document.activeElement.id : null;
    const setups = chosen();
    const same = setups[0] === setups[1];
    drawControls(setups);
    drawPackage(setups);
    if (focused) document.getElementById(focused)?.focus();
    engine.cancel("compare");
    results.classList.add("is-stale");
    if (same) {
      results.hidden = true;
      return;
    }
    const [a, b] = setups;
    try {
      const result = await engine.run("compare", { setup_a: a.config, setup_b: b.config, ...trackArguments(store.track) }, "compare");
      if (!root.isConnected) return;
      results.hidden = false;
      drawVerdict(result, setups);
      drawFigures(result);
      drawParts(result);
      gap.textContent = mapNote({ map: result.map });
      gap.hidden = result.map.closes;
      await compareChart(chart, result, setups.map((s) => s.config.name));
      await gainMap(map, result);
      linkToMap(chart, map, result.map, result.laps[0].distance);
      results.classList.remove("is-stale");
      if (message.dataset.run) { say(""); delete message.dataset.run; }
      await drawTracks(setups);
    } catch (error) {
      if (error instanceof Cancelled) return;
      results.hidden = true;
      say(`No result. ${error.message}`, true);
      message.dataset.run = "failed";
    }
  }

  return { root, update, inUse: chosen };
}
