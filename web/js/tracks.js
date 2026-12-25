// Track chooser with CSV upload, shared by Lap, Compare and Sensitivity.
import { h, options, saveFile } from "./dom.js";

export function trackControl({ store, engine }, say) {
  const track = store.track;
  const uploaded = store.state.tracks.some((t) => t.id === track.id);

  async function upload(input) {
    const file = input.files[0];
    if (!file) return;
    try {
      if (file.size > 2_000_000) throw new Error(`${file.name}: too large to be a track file.`);
      say(`Checking ${file.name}.`);
      const text = await file.text();
      const details = await engine.run("read_track", { text, name: file.name.replace(/\.[^.]*$/, "") });
      store.addTrack({ ...details, text });
      say(`Added "${details.name}". It is saved in this browser only.`);
    } catch (error) {
      say(`Track not added. ${error.message}`, true);
    }
  }

  const file = h("input", { type: "file", accept: ".csv,.txt,text/csv", hidden: true, id: "track-file", onchange: () => upload(file) });
  return [
    h("label", { class: "control" }, "Track",
      h("select", { id: "track-select", onchange: (e) => { say(""); store.choose("track", e.target.value); } }, options(store.tracks, track.id))),
    h("div", { class: "buttons" },
      h("button", { type: "button", id: "track-upload", onclick: () => file.click() }, "Upload track CSV"),
      uploaded && h("button", { type: "button", id: "track-remove", onclick: () => { store.removeTrack(track.id); say("Track removed."); } }, "Remove track"),
      h("a", { class: "make-track", href: "#tracks" }, "Make a track"),
      file),
  ];
}

export function trackHelp(store) {
  const sample = store.defaults.tracks.find((t) => t.id === "autocross");
  return h("details", { class: "help" },
    h("summary", {}, "Track file format"),
    h("p", {}, "One row per segment: length in metres and radius of the driven line in metres. Left turns are positive, right turns negative, straights inf. The lines starting with # describe the track."),
    h("pre", {}, "# name: My track\n# closed: yes\n# endurance: yes\nlength_m,radius_m\n40,inf\n15.7,10\n12.6,-8"),
    h("p", {}, "Use \u201cclosed: no\u201d for a run from a standing start. \u201cendurance: yes\u201d adds the endurance energy estimate."),
    h("button", { type: "button", onclick: () => saveFile("sample-track.csv", sample.text) }, "Save a sample file"));
}

export const trackArguments = ({ text, name }) => ({ track_text: text, track_name: name });
