// Lap screen: one setup on one track.
import { linkToMap, speedChart, trackMap } from "./charts.js";
import { h, options } from "./dom.js";
import { Cancelled } from "./engine.js";
import * as f from "./format.js";
import { trackArguments, trackControl, trackHelp } from "./tracks.js";

export function mapNote(lap) {
  if (lap.map.closes) return "";
  const turned = lap.map.angle > 5 ? `, pointing ${lap.map.angle.toFixed(0)}° away from the start direction` : "";
  return `This track is marked as closed, but its segments end ${f.metres(lap.map.gap)} from where they start${turned}. ` +
    "The map shows the file as it is. The lap time does not depend on it: the model uses only lengths and radii.";
}

export function createLap(app) {
  const { store, engine } = app;
  let notice = { text: "", bad: false };
  let shown = null; // the result on screen
  let colour = "speed";

  const controls = h("div", { class: "toolbar" });
  const message = h("p", { class: "notice", role: "status", id: "lap-notice" });
  const stats = h("dl", { class: "stats", id: "lap-stats" });
  const note = h("p", { class: "note" });
  const chart = h("div", { class: "chart", id: "speed-chart" });
  const map = h("div", { class: "chart", id: "track-map" });
  const gap = h("p", { class: "notice is-error", id: "map-gap", hidden: true });
  const radio = (value, text) =>
    h("label", {}, h("input", { type: "radio", name: "map-colour", value, checked: value === colour, onchange: () => { colour = value; drawMap(); } }), text);
  const results = h("div", { class: "results", hidden: true },
    stats, note,
    h("div", { class: "columns" },
      h("div", {}, h("h2", {}, "Speed and what limits it"), chart),
      h("div", {}, h("h2", {}, "Track map"),
        h("fieldset", { class: "choice" }, h("legend", {}, "Colour by"), radio("speed", "Speed"), radio("limit", "Limiting factor")),
        map, gap)));
  const root = h("section", { class: "screen", id: "screen-lap" }, h("h1", {}, "Lap"), controls, message, results, trackHelp(store));

  const say = (text, bad = false) => {
    notice = { text, bad };
    message.textContent = text;
    message.className = bad ? "notice is-error" : "notice";
  };

  const stat = (name, value, raw, extra) => h("div", {}, h("dt", {}, name), h("dd", { "data-name": name, "data-value": String(raw) }, value, extra && h("small", {}, extra)));

  async function drawMap() {
    await trackMap(map, shown, colour);
    linkToMap(chart, map, shown.map, shown.distance);
  }

  async function show(lap) {
    shown = lap;
    results.hidden = false;
    const word = lap.closed ? "Lap" : "Run";
    const main = lap.limitNames.map((name, i) => [name, lap.limitShares[i]]).filter(([, s]) => s > 0).sort((a, b) => b[1] - a[1]);
    stats.replaceChildren(
      stat(`${word} time`, f.seconds(lap.time), lap.time),
      stat(`Energy per ${word.toLowerCase()}`, f.wattHours(lap.energy), lap.energy),
      ...(lap.endurance === null ? [] : [stat("Endurance energy", f.kilowattHours(lap.endurance), lap.endurance, `${f.kilometres(lap.enduranceDistance)}, every lap flat out`)]),
      stat("Speed range", `${f.kmh(Math.min(...lap.speed)).replace(/\D+$/, "")} to ${f.kmh(Math.max(...lap.speed))}`, Math.max(...lap.speed)),
      stat("Limited mostly by", main[0][0], main[0][1], main.map(([name, s]) => `${name} ${f.share(s)}`).join(", ")));
    note.textContent = [lap.track, f.metres(lap.length), lap.note].filter(Boolean).join(". ").replace(/\.?$/, ".");
    gap.textContent = mapNote(lap);
    gap.hidden = lap.map.closes;
    await speedChart(chart, lap);
    await drawMap();
  }

  async function update() {
    const setup = store.setup("setup");
    controls.replaceChildren(
      h("label", { class: "control" }, "Setup",
        h("select", { id: "lap-setup", onchange: (e) => store.choose("setup", e.target.value) }, options(store.setups, setup.id))),
      ...trackControl(app, say));
    engine.cancel("lap");
    results.classList.add("is-stale");
    try {
      const lap = await engine.run("lap", { setup: setup.config, ...trackArguments(store.track) }, "lap");
      if (store.setup("setup") !== setup || !root.isConnected) return;
      await show(lap);
      results.classList.remove("is-stale");
      if (notice.bad && notice.run) say("");
    } catch (error) {
      if (error instanceof Cancelled) return;
      results.hidden = true;
      say(`No result. ${error.message}`, true);
      notice.run = true;
    }
  }

  return { root, update, inUse: () => [store.setup("setup")] };
}
