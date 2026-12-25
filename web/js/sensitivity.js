// Sensitivity screen: what 1% of ClA, CdA, mass and mu is worth, and the ClA-CdA map.
// Runs only when asked, one short request at a time, so it can show progress and stop.
import { aeroMap } from "./charts.js";
import { h, options } from "./dom.js";
import { Cancelled } from "./engine.js";
import * as f from "./format.js";
import { trackArguments, trackControl } from "./tracks.js";

const PARAMETERS = ["ClA", "CdA", "mass", "mu"];
const EXTRA_CLA = 0.1; // m^2, for the break-even sentence
const MAP_STEP = 0.5; // m; the map shows differences, which this step resolves to about 0.001 s
const MAP_SIZE = [11, 9]; // points along ClA and CdA, as on the command line
const TOTAL = PARAMETERS.length + 1 + MAP_SIZE[0] * MAP_SIZE[1];

const spread = (low, high, count) => Array.from({ length: count }, (_, i) => low + ((high - low) * i) / (count - 1));

// The command line's default range, widened if the car is outside it or near its edge.
export function mapRange(ClA, CdA) {
  return {
    ClA: spread(Math.min(0, Math.floor(ClA - 1)), Math.max(5, Math.ceil(ClA + 1)), MAP_SIZE[0]),
    CdA: spread(CdA < 0.5 ? 0.5 * CdA : 0.4, CdA > 2.2 ? 1.25 * CdA : 2.4, MAP_SIZE[1]),
  };
}

export function createSensitivity(app) {
  const { store, engine } = app;
  let running = null; // the run in progress; replaced or cleared to stop it
  let shown = null; // the run whose results are on screen
  let tableDrawn = null, mapDrawn = null;

  const controls = h("div", { class: "toolbar" });
  const message = h("p", { class: "notice", role: "status", id: "sensitivity-notice" });
  const run = h("button", { type: "button", id: "study-run", class: "primary", onclick: start }, "Run study");
  const cancel = h("button", { type: "button", id: "study-cancel", onclick: () => stop("Cancelled. Run the study again to carry on from here.") }, "Cancel");
  const bar = h("progress", { max: String(TOTAL), value: "0", "aria-label": "Study progress" });
  const count = h("span", {});
  const progress = h("div", { class: "progress", hidden: true, id: "study-progress" }, bar, count, cancel);
  const heading = h("p", { class: "note" });
  const table = h("div", { class: "scroll" });
  const breakEven = h("p", { class: "caution", id: "break-even" });
  const timeMap = h("div", { class: "chart", id: "time-map" });
  const energyMap = h("div", { class: "chart", id: "energy-map" });
  const maps = h("div", { hidden: true, id: "aero-maps" },
    h("h2", {}, "ClA and CdA map, at constant mass"),
    h("p", {}, "The dot is the current car. The dashed line joins every ClA and CdA that gives the same result as now. To include mass, use the ",
      h("a", { href: "#compare" }, "Compare screen"), "."),
    h("div", { class: "columns even" },
      h("div", {}, h("h3", {}, "Change in time (s)"), timeMap),
      h("div", {}, h("h3", {}, "Change in battery energy (Wh)"), energyMap)));
  const results = h("div", { class: "results", hidden: true },
    h("h2", {}, "Effect of 1% more"), heading, table,
    h("p", { class: "help" }, "Weigh each row by how much you can really change that value, and how well you know it."),
    breakEven, maps);
  const root = h("section", { class: "screen", id: "screen-sensitivity" },
    h("h1", {}, "Sensitivity"),
    h("p", { class: "lead" }, "See which values matter most, and how much drag or mass extra downforce can pay for."),
    controls, h("div", { class: "actions" }, run, progress), message, results);

  const say = (text, bad = false) => {
    message.textContent = text;
    message.className = bad ? "notice is-error" : "notice";
  };

  // What a result depends on. Names and sources do not matter.
  const keyOf = (config, track) => JSON.stringify([store.fields.map(({ name }) => config[name].value), track.text]);
  const keyNow = () => keyOf(store.setup("setup").config, store.track);

  function showProgress(done, started) {
    const active = running !== null;
    progress.hidden = !active;
    run.hidden = active;
    if (!active) return;
    bar.value = done;
    const left = done >= 10 ? ((performance.now() - started) / done) * (TOTAL - done) / 1000 : null;
    count.textContent = `${done} of ${TOTAL} steps${left === null ? "" : `, about ${Math.max(1, Math.round(left))}\u00a0s left`}`;
  }

  function stop(text, bad = false) {
    running = null;
    engine.cancel("sensitivity");
    showProgress();
    say(text, bad);
  }

  async function start() {
    const config = structuredClone(store.setup("setup").config);
    const track = store.track;
    const job = { config, track, key: keyOf(config, track), effects: [], map: null };
    const started = performance.now();
    let done = 0;
    running = job;
    say("");
    showProgress(0, started);

    const ask = async (op, args) => {
      const answer = await engine.run(op, args, "sensitivity");
      if (running !== job) throw new Cancelled("replaced");
      return answer;
    };
    const step = (answer) => { done += 1; showProgress(done, started); return answer; };
    const place = { setup: config, ...trackArguments(track) };
    try {
      for (const parameter of PARAMETERS) job.effects.push(step(await ask("sensitivity", { ...place, parameter })));
      const slope = Object.fromEntries(job.effects.map((e) => [e.parameter, e.slope]));
      job.cancels = await ask("cancels", { slope, extra_ClA: EXTRA_CLA });
      shown = job;
      await show();

      const at = (ClA, CdA) => ask("map_point", { ...place, ClA, CdA, step: MAP_STEP });
      const now = step(await at(config.ClA.value, config.CdA.value));
      const range = mapRange(config.ClA.value, config.CdA.value);
      const time = [], energy = [];
      for (const CdA of range.CdA) {
        const row = [];
        for (const ClA of range.ClA) row.push(step(await at(ClA, CdA)));
        time.push(row.map((point) => point.time - now.time));
        energy.push(row.map((point) => point.energy - now.energy));
      }
      job.map = { ...range, time, energy };
      running = null;
      showProgress();
      await show();
    } catch (error) {
      if (error instanceof Cancelled) {
        if (running === job) stop("Stopped, because the simulator is not loaded. Run the study again when it is.", true);
        return;
      }
      if (running === job) stop(`No result. ${error.message}`, true);
    }
  }

  // Draws what is new. Charts need the page to be visible, so a run that ends elsewhere waits.
  async function show() {
    if (!shown || !root.isConnected) return;
    results.hidden = false;
    if (tableDrawn !== shown) drawTable(shown);
    tableDrawn = shown;
    maps.hidden = !shown.map;
    if (shown.map && mapDrawn !== shown) {
      mapDrawn = shown;
      const { map, config, track } = shown;
      const car = [config.ClA.value, config.CdA.value];
      await aeroMap(timeMap, map, map.time, car, { unit: "s", digits: 2, what: "time", good: "faster", bad: "slower", track: track.name });
      await aeroMap(energyMap, map, map.energy.map((row) => row.map((j) => j / 3600)), car, { unit: "Wh", digits: 0, what: "battery energy", good: "less", bad: "more", track: track.name });
    }
  }

  function drawTable({ config, track, effects, cancels }) {
    const word = track.closed ? "lap" : "run";
    const most = (what) => Math.max(...effects.map((e) => Math.abs(e[what])), 1e-12);
    const change = (effect, what, text) => h("td", { "data-name": `${effect.parameter} ${what}`, "data-value": String(effect[what]) }, text,
      h("span", { class: "bar", "aria-hidden": "true" },
        h("span", { class: effect[what] < 0 ? "less" : "more", style: `width: ${(50 * Math.abs(effect[what])) / most(what)}%` })));
    heading.textContent = `\u201c${config.name}\u201d on ${track.name}. Bars to the left mean faster, or less energy.`;
    table.replaceChildren(h("table", { class: "effects" },
      h("thead", {}, h("tr", {}, ["Value", "Now", `Time per ${word}`, `Energy per ${word}`].map((text) => h("th", { scope: "col" }, text)))),
      h("tbody", {}, effects.map((effect) => {
        const field = store.fields.find((x) => x.name === effect.parameter);
        return h("tr", {}, h("th", { scope: "row" }, field.label),
          h("td", {}, f.withUnit(config[field.name].value, field.unit)),
          change(effect, "seconds", f.secondsFine(effect.seconds)),
          change(effect, "energy", f.wattHoursFine(effect.energy)));
      }))));

    const gain = effects[0].slope[0] * EXTRA_CLA; // seconds for the extra ClA
    const [CdA, mass] = cancels;
    const extra = `${EXTRA_CLA}\u00a0m² more ClA`;
    const amount = (value, digits, unit) => (value === null ? null : `about ${value.toFixed(digits)}\u00a0${unit}`);
    const costs = [amount(CdA, 2, "m² more CdA"), amount(mass, 1, "kg more mass")].filter(Boolean);
    breakEven.replaceChildren(
      gain > -store.defaults.tie
        ? `On this track ${extra} does not save a useful amount of time (${f.secondsChange(gain)} per ${word}).`
        : `${extra} saves ${f.secondsSize(gain)} per ${word}. ` + (costs.length
          ? `Alone, ${costs.join(" or ")} would cancel that. A package that costs less than this is worth it here, in this model. Constant mu makes that look better than it is.`
          : "On this track no added CdA or mass would cancel that."));
  }

  async function update() {
    const setup = store.setup("setup");
    controls.replaceChildren(
      h("label", { class: "control" }, "Setup",
        h("select", { id: "sensitivity-setup", onchange: (e) => store.choose("setup", e.target.value) }, options(store.setups, setup.id))),
      ...trackControl(app, say));
    const key = keyNow();
    const old = shown !== null && shown.key !== key;
    results.classList.toggle("is-stale", old);
    if (running && running.key !== key) stop("The setup or track changed, so the study stopped. Run it again.");
    else if (old && !running) say("These results are for the values before your last change. Run the study again.");
    await show();
  }

  return { root, update, inUse: () => [store.setup("setup")] };
}
