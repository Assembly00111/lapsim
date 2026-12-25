// Tracks screen: look at a track, and make one from pieces, a GPS log, a picture or a satellite map.
// Pictures and logs are not stored, only the finished track.
import { shapeMap } from "./charts.js";
import { h, saveFile } from "./dom.js";
import { Cancelled } from "./engine.js";
import * as f from "./format.js";
import { CREDIT, createSatellite } from "./satellite.js";
import { trackArguments, trackControl } from "./tracks.js";

const LARGEST = 1000; // pixels on the long side of a picture; more adds time, not accuracy
const RADIANS = Math.PI / 180;
const plainName = (file) => file.name.replace(/\.[^.]*$/, "").slice(0, 60);

function number(input, what) {
  const text = input.value.trim();
  if (text.includes(",")) throw new Error(`${what}: use a point for decimals.`);
  const value = Number(text);
  if (text === "" || !Number.isFinite(value) || value <= 0) throw new Error(`${what}: enter a number above zero.`);
  return value;
}

export function createTracks(app) {
  const { store, engine } = app;
  const message = h("p", { class: "notice", role: "status", id: "tracks-notice" });
  const controls = h("div", { class: "toolbar" });
  const facts = h("p", { class: "note", id: "track-facts" });
  const map = h("div", { class: "chart", id: "shape-map" });
  const say = (text, bad = false) => {
    message.replaceChildren(text);
    message.className = bad ? "notice is-error" : "notice";
  };

  // --- the draft: the track being made ---
  let draft = null; // the latest answer of the model
  let job = 0;
  const draftNote = h("p", { class: "notice", role: "status", id: "draft-notice" });
  const draftFacts = h("p", { class: "note", id: "draft-facts" });
  const draftMap = h("div", { class: "chart", id: "draft-map" });
  const nameInput = h("input", { type: "text", id: "draft-name", maxlength: "60", autocomplete: "off", value: "My track", onchange: () => redraw() });
  const endurance = h("input", { type: "checkbox", id: "draft-endurance", onchange: () => redraw() });
  const save = h("button", { type: "button", id: "draft-save", class: "primary", disabled: true, onclick: saveDraft }, "Save track");
  const draftBox = h("div", { hidden: true, id: "draft" },
    h("h3", {}, "Result"), draftFacts, draftMap,
    h("div", { class: "options" },
      h("label", { class: "control" }, "Track name", nameInput),
      h("label", { class: "tick" }, endurance, "Estimate endurance energy on it"), save));

  const tell = (text, bad = false) => {
    draftNote.textContent = text;
    draftNote.className = bad ? "notice is-error" : "notice";
  };

  const describe = (track) => [
    `${f.metres(track.length)} long`,
    track.tightest === null ? "no corners" : `tightest radius ${track.tightest.toFixed(1)}\u00a0m`,
    !track.closed ? "a run from a standing start"
      : track.map.closes ? "closed lap"
        : `marked as a lap, but it ends ${f.metres(track.map.gap)} from the start${track.map.angle > 5 ? `, pointing ${track.map.angle.toFixed(0)}° away` : ""}`,
  ].join(", ") + ".";

  function forget(text = "", bad = false) {
    job += 1;
    engine.cancel("draft");
    draft = null;
    draftBox.hidden = true;
    save.disabled = true;
    tell(text, bad);
  }

  // Ask the model for the draft. Only the answer to the latest question counts.
  async function make(op, args, after = () => {}) {
    const mine = ++job;
    engine.cancel("draft");
    save.disabled = true;
    draftBox.classList.add("is-stale");
    try {
      const answer = await engine.run(op, { ...args, name: nameInput.value.trim() || "My track", endurance: endurance.checked }, "draft", false);
      if (mine !== job) return;
      draft = answer;
      draftBox.hidden = false;
      draftBox.classList.remove("is-stale");
      save.disabled = false;
      draftFacts.textContent = describe(answer);
      tell("");
      after(answer);
      if (root.isConnected) await shapeMap(draftMap, answer);
    } catch (error) {
      if (error instanceof Cancelled || mine !== job) return;
      forget(error.message.replace(/^./, (c) => c.toUpperCase()).replace(/\.?$/, "."), true);
    }
  }

  function saveDraft() {
    const { text, name, note, closed, length } = draft;
    store.addTrack({ text, name, note, closed, length, endurance: draft.endurance });
    forget();
    say(h("span", {}, `Saved \u201c${name}\u201d in this browser. It is now selected on every screen: `, h("a", { href: "#lap" }, "run a lap"), "."));
    root.scrollIntoView({ block: "start" });
  }

  // --- from pieces ---
  let pieces = [
    { kind: "straight", size: "60", radius: "" }, { kind: "left", size: "180", radius: "12" },
    { kind: "straight", size: "60", radius: "" }, { kind: "left", size: "180", radius: "12" },
  ];
  const rows = h("tbody", {});
  const closedBox = h("input", { type: "checkbox", id: "pieces-closed", checked: true, onchange: () => redraw() });
  const closeRadius = h("input", { type: "text", id: "close-radius", inputmode: "decimal", value: "10" });

  function pieceRow(piece, i) {
    const straight = piece.kind === "straight";
    const set = (key) => (e) => { piece[key] = e.target.value; redraw(); };
    const move = (to) => { pieces.splice(to, 0, ...pieces.splice(i, 1)); drawPieces(); redraw(); };
    const field = (key, unit, label) => [
      h("input", { type: "text", inputmode: "decimal", value: piece[key], "aria-label": `${label} of piece ${i + 1}`, onchange: set(key) }), " ", h("span", { class: "unit" }, unit)];
    return h("tr", {},
      h("td", {}, h("select", {
        "aria-label": `Kind of piece ${i + 1}`,
        onchange: (e) => {
          const was = piece.kind;
          piece.kind = e.target.value;
          if ((was === "straight") !== (piece.kind === "straight")) Object.assign(piece, piece.kind === "straight" ? { size: "20", radius: "" } : { size: "90", radius: "10" });
          drawPieces(); redraw();
        },
      }, [["straight", "Straight"], ["left", "Left"], ["right", "Right"]].map(([value, text]) => h("option", { value, selected: value === piece.kind }, text)))),
      h("td", {}, field("size", straight ? "m" : "°", straight ? "Length" : "Angle")),
      h("td", {}, !straight && field("radius", "m", "Radius")),
      h("td", {}, h("div", { class: "buttons" },
        h("button", { type: "button", "aria-label": `Move piece ${i + 1} up`, disabled: i === 0, onclick: () => move(i - 1) }, "↑"),
        h("button", { type: "button", "aria-label": `Remove piece ${i + 1}`, disabled: pieces.length === 1, onclick: () => { pieces.splice(i, 1); drawPieces(); redraw(); } }, "✕"))));
  }

  const drawPieces = () => rows.replaceChildren(...pieces.map(pieceRow));

  const pieceNumbers = () => pieces.map((piece, i) => {
    const read = (key, what) => number({ value: piece[key] }, `Piece ${i + 1}, ${what}`);
    if (piece.kind === "straight") return [read("size", "length"), null];
    const radius = read("radius", "radius");
    return [read("size", "angle") * RADIANS * radius, piece.kind === "left" ? radius : -radius];
  });

  const tidy = (value) => String(Number(value.toFixed(2)));
  const asPiece = ([length, radius]) => radius === null
    ? { kind: "straight", size: tidy(length), radius: "" }
    : { kind: radius > 0 ? "left" : "right", size: tidy(length / Math.abs(radius) / RADIANS), radius: tidy(Math.abs(radius)) };

  function fromPieces(closing = null) {
    try {
      const args = { pieces: pieceNumbers(), closed: closedBox.checked };
      if (closing === null) return make("track_from_pieces", args);
      closedBox.checked = true;
      return make("track_from_pieces", { ...args, closed: true, closing_radius: number(closeRadius, "Closing radius") }, ({ added }) => {
        pieces.push(...added.map(asPiece));
        drawPieces();
        tell(added.length ? `Added ${added.length} ${added.length === 1 ? "piece" : "pieces"} at the end to lead back to the start.` : "The loop is already closed.");
      });
    } catch (error) {
      return forget(error.message, true);
    }
  }

  async function copyTrack() {
    try {
      const shape = await engine.run("track_shape", trackArguments(store.track));
      if (shape.pieces > 60) return tell(`\u201c${shape.name}\u201d has ${shape.pieces} pieces, too many to edit by hand.`, true);
      pieces = shape.segments.map(asPiece);
      closedBox.checked = shape.closed;
      nameInput.value = `${shape.name}, changed`.slice(0, 60);
      drawPieces();
      await fromPieces();
    } catch (error) {
      if (!(error instanceof Cancelled)) tell(error.message, true);
    }
  }

  const add = (kind, text) => h("button", {
    type: "button", id: `add-${kind}`,
    onclick: () => { pieces.push(kind === "straight" ? { kind, size: "20", radius: "" } : { kind, size: "90", radius: "10" }); drawPieces(); redraw(); },
  }, text);
  const piecesPanel = h("div", { id: "maker-pieces" },
    h("p", {}, "Put straights and corners one after another. The map shows the result as you type."),
    h("div", { class: "scroll" }, h("table", { class: "pieces" },
      h("thead", {}, h("tr", {}, ["Piece", "Length or angle", "Radius", ""].map((text) => h("th", { scope: "col" }, text)))), rows)),
    h("div", { class: "options" }, h("div", { class: "buttons" }, add("straight", "Add straight"), add("left", "Add left corner"), add("right", "Add right corner"))),
    h("div", { class: "options" },
      h("label", { class: "tick" }, closedBox, "Closed lap"),
      h("label", { class: "control" }, "Closing radius (m)", closeRadius),
      h("button", { type: "button", id: "close-loop", onclick: () => fromPieces(true) }, "Close the loop")),
    h("button", { type: "button", id: "copy-track", onclick: copyTrack }, "Start from the selected track"));

  // --- shared by GPS and picture ---
  function followOptions(id) {
    const smoothing = h("input", { type: "range", id: `${id}-smoothing`, min: "2", max: "40", step: "1", value: "15", oninput: () => { shown.textContent = `${smoothing.value}\u00a0m`; }, onchange: () => redraw() });
    const shown = h("span", {}, "15\u00a0m");
    const closed = h("input", { type: "checkbox", id: `${id}-closed`, checked: true, onchange: () => redraw() });
    const reverse = h("input", { type: "checkbox", id: `${id}-reverse`, onchange: () => redraw() });
    return {
      smoothing, closed, reverse,
      box: h("div", {},
        h("div", { class: "options" },
          h("label", { class: "control" }, h("span", {}, "Smooth out wiggles shorter than ", shown), smoothing),
          h("label", { class: "tick" }, closed, "Closed lap"),
          h("label", { class: "tick" }, reverse, "Drive it the other way")),
        h("p", { class: "help" }, "Too little smoothing turns noise into corners that do not exist, and the lap gets slower. Too much cuts real corners. On the result map, the dark line is the track and the yellow one is what it was made from.")),
      values: () => ({ smoothing: Number(smoothing.value), closed: closed.checked, reverse: reverse.checked }),
    };
  }

  // --- from a GPS log ---
  let log = null;
  const gps = followOptions("gps");
  const gpsFile = h("input", { type: "file", id: "gps-file", accept: ".gpx,.csv,.txt", hidden: true, onchange: () => readLog(gpsFile.files[0]) });
  const lapSelect = h("select", { id: "gps-lap", onchange: () => { gps.closed.checked = lapSelect.value !== "whole" || log.closed; redraw(); } });
  const gpsNote = h("p", { class: "note", id: "gps-note" });
  const gpsOptions = h("div", { hidden: true }, gpsNote, h("div", { class: "options" }, h("label", { class: "control" }, "Use", lapSelect)), gps.box);
  const gpsPanel = h("div", { id: "maker-gps", hidden: true },
    h("p", {}, "Use a log from a phone app or data logger, as GPX or as CSV with latitude and longitude. This is the best way to add a real track: the line you drove becomes the track."),
    h("div", { class: "options" }, h("button", { type: "button", onclick: () => gpsFile.click() }, "Choose GPS file"), gpsFile), gpsOptions);

  async function readLog(file) {
    gpsFile.value = "";
    if (!file) return;
    forget(`Reading ${file.name}.`);
    log = null;
    gpsOptions.hidden = true;
    const mine = job;
    try {
      if (file.size > 40_000_000) throw new Error(`${file.name}: larger than 40 MB.`);
      const answer = await engine.run("read_gps", { text: await file.text(), name: file.name }, "draft", false);
      if (mine !== job) return;
      log = answer;
      nameInput.value = plainName(file);
      lapSelect.replaceChildren(
        ...log.laps.map((lap, i) => h("option", { value: String(i) }, `Lap ${i + 1}: ${f.metres(lap.length)}`)),
        h("option", { value: "whole" }, `The whole log: ${f.metres(log.whole.length)}`));
      gps.closed.checked = log.laps.length > 0 || log.closed;
      gpsNote.textContent = (log.laps.length ? `Found ${log.laps.length} similar ${log.laps.length === 1 ? "lap" : "laps"}.` : "Found no repeated laps, so the whole log is used.") +
        ` The points are about ${f.metres(log.spacing)} apart.` + (log.spacing > 4 ? " That is too far apart for tight corners: their radius will come out wrong. Log at 5 Hz or more if you can." : "");
      gpsOptions.hidden = false;
      await fromLog();
    } catch (error) {
      if (!(error instanceof Cancelled)) forget(error.message, true);
    }
  }

  function fromLog() {
    if (!log) return;
    const line = lapSelect.value === "whole" ? log.whole : log.laps[Number(lapSelect.value)];
    const { reverse, ...values } = gps.values();
    const points = reverse ? { x: [...line.x].reverse(), y: [...line.y].reverse() } : line;
    return make("track_from_points", { x: points.x, y: points.y, ...values, metres: 1, note: "Made from a GPS log" });
  }

  // --- from a picture ---
  let picture = null; // { back, pixels, width, height, view }; view: place and zoom, for a map
  let line = null; // what was found
  let hand = [], marks = [], tool = "line";
  let road = null; // the clicked line, pulled to the middle of the road
  const look = followOptions("picture");
  const canvas = h("canvas", { id: "picture-canvas", "aria-label": "The picture. Click to use the chosen tool.", onclick: clicked });
  const pictureFile = h("input", { type: "file", id: "picture-file", accept: "image/*", hidden: true, onchange: () => readPicture(pictureFile.files[0]) });
  const tolerance = h("input", { type: "range", id: "picture-tolerance", min: "10", max: "90", value: "40", onchange: () => trace() });
  const manyColours = h("input", { type: "checkbox", id: "picture-colours", onchange: () => trace() });
  const lengthInput = h("input", { type: "text", id: "picture-length", inputmode: "decimal", onchange: () => redraw() });
  const distanceInput = h("input", { type: "text", id: "picture-distance", inputmode: "decimal", onchange: () => redraw() });
  const pictureNote = h("p", { class: "note", id: "picture-note", role: "status" });
  let seed = null;
  const undoButton = h("button", { type: "button", id: "picture-undo", hidden: true, onclick: undo }, "Undo last point");
  const findOptions = h("div", { class: "options" },
    h("label", { class: "control" }, "Colour difference allowed", tolerance),
    h("label", { class: "tick" }, manyColours, "The line changes colour"));
  const follow = h("input", { type: "checkbox", id: "picture-follow", checked: true, onchange: () => redraw() });
  const followOption = h("div", { class: "options", hidden: true }, h("label", { class: "tick" }, follow, "Pull the line to the middle of the road"));
  function useTool(value) {
    tool = value;
    undoButton.hidden = value === "line";
    findOptions.hidden = value !== "line";
    followOption.hidden = value !== "hand";
    pictureOptions.querySelector(`[value=${value}]`).checked = true;
  }
  const toolChoice = (value, text) => h("label", {}, h("input", { type: "radio", name: "picture-tool", value, checked: value === tool, onchange: () => { useTool(value); paint(); redraw(); } }), text);
  const mapScale = h("p", { class: "note", id: "map-scale", hidden: true });
  const sizeOptions = h("div", {},
    h("h3", {}, "Size"),
    h("p", { class: "help" }, "A picture has no scale, so give one real distance. An error here changes every corner by the same percentage."),
    h("div", { class: "options" },
      h("label", { class: "control" }, "Track length (m)", lengthInput),
      h("span", { class: "tick" }, "or"),
      h("label", { class: "control" }, "Distance between marks (m)", distanceInput)));
  const pictureOptions = h("div", { hidden: true },
    h("fieldset", { class: "choice stacked" }, h("legend", {}, "Clicking the picture will"),
      toolChoice("line", "Pick the track line, which is then followed automatically"),
      toolChoice("hand", "Add a point to a line traced by hand, in driving order"),
      toolChoice("marks", "Mark the two ends of a known distance, such as the map's scale bar")),
    h("div", { class: "picture" }, canvas), pictureNote,
    h("div", { class: "options" },
      undoButton, findOptions, followOption),
    mapScale, sizeOptions, look.box);
  const picturePanel = h("div", { id: "maker-picture", hidden: true },
    h("p", {}, "Use a screenshot of a GPS trace, a track map or a satellite photo seen from straight above. A bold line on a plain map works best. The picture stays on this device."),
    h("div", { class: "options" }, h("button", { type: "button", onclick: () => pictureFile.click() }, "Choose picture"), pictureFile), pictureOptions);

  async function readPicture(file) {
    pictureFile.value = "";
    if (!file) return;
    forget(`Reading ${file.name}.`);
    try {
      let image;
      try { image = await createImageBitmap(file); } catch { throw new Error(`${file.name}: this browser cannot open it as a picture. Use PNG or JPEG.`); }
      const shrink = Math.min(1, LARGEST / Math.max(image.width, image.height));
      const width = Math.max(1, Math.round(image.width * shrink)), height = Math.max(1, Math.round(image.height * shrink));
      if (Math.min(width, height) < 40) throw new Error(`${file.name}: the picture is too small.`);
      usePicture(image, width, height);
      nameInput.value = plainName(file);
      useTool("line");
      maker.classList.remove("is-wide");
      await trace();
    } catch (error) {
      if (!(error instanceof Cancelled)) forget(error.message, true);
    }
  }

  function usePicture(image, width, height, view = null) {
    canvas.width = width;
    canvas.height = height;
    const pen = canvas.getContext("2d", { willReadFrequently: true });
    pen.fillStyle = "#fff"; // behind transparent pictures
    pen.fillRect(0, 0, width, height);
    pen.drawImage(image, 0, 0, width, height);
    const rgba = pen.getImageData(0, 0, width, height);
    let bytes = "";
    const rgb = new Uint8Array(width * height * 3);
    for (let i = 0, j = 0; i < rgba.data.length; i += 4) { rgb[j++] = rgba.data[i]; rgb[j++] = rgba.data[i + 1]; rgb[j++] = rgba.data[i + 2]; }
    for (let i = 0; i < rgb.length; i += 30_000) bytes += String.fromCharCode(...rgb.subarray(i, i + 30_000));
    picture = { back: rgba, pixels: btoa(bytes), width, height, view };
    line = null; seed = null; road = null; hand = []; marks = [];
    pictureOptions.hidden = false;
    mapScale.hidden = !view;
    sizeOptions.hidden = Boolean(view);
    pictureOptions.querySelector("[value=marks]").parentElement.hidden = Boolean(view);
  }

  // A view of the satellite map: its scale is known, and a road needs clicks to be followed.
  function useMap(image, view, title) {
    usePicture(image, image.width, image.height, view);
    nameInput.value = (title || "Satellite track").slice(0, 60);
    look.closed.checked = true;
    mapScale.textContent = `The scale comes from the map. Pictures: ${CREDIT}`;
    pictureNote.textContent = "Click along the middle of the road, once round the lap in driving order: every 50 m or so, and closer together in corners.";
    useTool("hand");
    choose("picture");
    paint();
    canvas.scrollIntoView({ block: "nearest" });
  }

  async function trace() {
    if (!picture) return;
    forget();
    const mine = job;
    line = null;
    paint();
    pictureNote.textContent = "Looking for the track line.";
    try {
      const { pixels, width, height } = picture;
      const answer = await engine.run("read_picture", { width, height, pixels, seed, tolerance: Number(tolerance.value), any_colour: manyColours.checked }, "draft", false);
      if (mine !== job) return;
      line = answer;
      look.closed.checked = line.closed;
      pictureNote.textContent = `Found a ${line.closed ? "closed" : "open"} line, drawn in black.` +
        (line.joined ? ` It bridges ${line.joined} covered ${line.joined === 1 ? "place" : "places"}.` : "") +
        (line.coverage < 0.75 ? " Parts of the line were left out, so check it closely." : "") +
        " If it is wrong, click on the track line, or trace it by hand.";
    } catch (error) {
      if (error instanceof Cancelled || mine !== job) return;
      pictureNote.textContent = error.message.replace(/^./, (c) => c.toUpperCase()).replace(/\.?$/, ".");
    }
    paint();
    redraw();
  }

  function clicked(event) {
    if (!picture) return;
    const box = canvas.getBoundingClientRect();
    const at = [((event.clientX - box.left) / box.width) * canvas.width, ((event.clientY - box.top) / box.height) * canvas.height];
    if (tool === "line") {
      seed = at;
      trace();
      return;
    }
    if (tool === "hand") hand.push(at);
    else marks = marks.length === 2 ? [at] : [...marks, at];
    paint();
    redraw();
  }

  function undo() {
    if (tool === "hand") hand.pop();
    else marks.pop();
    paint();
    redraw();
  }

  const byHand = () => tool === "hand" || (hand.length > 0 && !line);

  function paint() {
    if (!picture) return;
    const pen = canvas.getContext("2d");
    pen.putImageData(picture.back, 0, 0);
    const thick = Math.max(2, canvas.width / 350);
    const stroke = (points, colour, width, closed) => {
      pen.beginPath();
      points.forEach(([x, y], i) => (i ? pen.lineTo(x, y) : pen.moveTo(x, y)));
      if (closed) pen.closePath();
      pen.strokeStyle = colour; pen.lineWidth = width; pen.lineJoin = "round"; pen.stroke();
    };
    const dots = (points, colour, size) => points.forEach(([x, y]) => {
      pen.beginPath(); pen.arc(x, y, size * thick, 0, 7); pen.fillStyle = colour; pen.fill();
      pen.strokeStyle = "#fff"; pen.lineWidth = thick / 1.5; pen.stroke();
    });
    const path = byHand() ? (road ? road.x.map((x, i) => [x, road.y[i]]) : hand) : line ? line.x.map((x, i) => [x, line.y[i]]) : [];
    if (path.length) { stroke(path, "#fff", 2.5 * thick, look.closed.checked); stroke(path, "#000", thick, look.closed.checked); }
    if (byHand()) dots(hand, "#223140", 1.4);
    if (marks.length) { stroke(marks, "#6a4ce2", thick); dots(marks, "#6a4ce2", 2.5); }
  }

  async function fromPicture() {
    if (!picture) return;
    const clicked = byHand();
    if (!clicked && !line) return forget();
    if (clicked && follow.checked && hand.length >= 4) {
      const closed = look.closed.checked, of = JSON.stringify([hand, closed]);
      if (road?.of !== of) {
        const mine = ++job;
        engine.cancel("draft");
        save.disabled = true;
        draftBox.classList.add("is-stale");
        try {
          const { pixels, width, height } = picture;
          const answer = await engine.run("follow_road", { width, height, pixels, x: hand.map((p) => p[0]), y: hand.map((p) => p[1]), closed }, "draft", false);
          if (mine !== job) return;
          road = { ...answer, of };
        } catch (error) {
          if (error instanceof Cancelled || mine !== job) return;
          road = null;
          paint();
          return forget(error.message.replace(/^./, (c) => c.toUpperCase()).replace(/\.?$/, "."), true);
        }
      }
    } else road = null;
    paint();
    const chosen = clicked ? road ?? { x: hand.map((p) => p[0]), y: hand.map((p) => p[1]) } : line;
    const points = { x: [...chosen.x], y: chosen.y.map((v) => -v) };
    if (clicked && hand.length < 4) return forget(`Click at least 4 points around the track; ${hand.length} so far. More points in corners give a better shape.`);
    const size = {};
    try {
      if (picture.view) {
        size.view = [picture.view.latitude, picture.view.zoom];
      } else if (distanceInput.value.trim() && marks.length === 2) {
        const apart = Math.hypot(marks[0][0] - marks[1][0], marks[0][1] - marks[1][1]);
        if (apart < 5) throw new Error("The two marks are too close together.");
        size.metres = number(distanceInput, "Distance between marks") / apart;
      } else if (lengthInput.value.trim()) {
        size.length = number(lengthInput, "Track length");
      } else {
        return forget(distanceInput.value.trim() ? "Mark both ends of that distance on the picture." : "Enter the track length, or mark a known distance.");
      }
    } catch (error) {
      return forget(error.message, true);
    }
    const { reverse, ...values } = look.values();
    if (reverse) { points.x.reverse(); points.y.reverse(); }
    return make("track_from_points", { ...points, ...values, ...size, by_hand: clicked && !road, road_width: clicked && road ? road.width : null, note: picture.view ? `Traced by hand from satellite pictures by ${CREDIT}` : "Traced from a picture" }, (answer) => {
      const coarse = answer.metres > 0.6 ? " One pixel is that wide, so tight corners will be inaccurate. A closer picture helps." : "";
      draftFacts.textContent += ` The picture shows ${answer.metres.toFixed(2)}\u00a0m per pixel.${coarse}`;
      if (!clicked || !road) return;
      if (answer.smoothing > values.smoothing) draftFacts.textContent += ` Wiggles shorter than ${answer.smoothing.toFixed(0)}\u00a0m were smoothed out, because the road is about ${(road.width * answer.metres).toFixed(0)}\u00a0m wide.`;
      if (road.sure < 0.85) tell(`The road does not stand out from its surroundings along ${((1 - road.sure) * 100).toFixed(0)} % of the lap. Compare the black line with the picture, and click more points where it leaves the road.`);
    });
  }

  const satellite = createSatellite(useMap);

  // --- the ways ---
  const ways = [
    ["pieces", "Build from pieces", piecesPanel, () => fromPieces()],
    ["gps", "GPS log", gpsPanel, fromLog],
    ["satellite", "Satellite map", satellite.root, () => {}],
    ["picture", "Picture", picturePanel, fromPicture],
  ];
  let way = null;
  const redraw = () => ways.find(([id]) => id === way)?.[3]();
  const tabs = h("div", { class: "tabs", role: "group", "aria-label": "Way to make a track" },
    ways.map(([id, text]) => h("button", { type: "button", id: `way-${id}`, "aria-pressed": "false", onclick: () => choose(id) }, text)));

  function choose(id) {
    way = id;
    ways.forEach(([name, , panel]) => {
      panel.hidden = name !== id;
      tabs.querySelector(`#way-${name}`).setAttribute("aria-pressed", String(name === id));
    });
    maker.classList.toggle("is-wide", id === "satellite" || (id === "picture" && Boolean(picture?.view)));
    forget();
    redraw();
  }

  piecesPanel.hidden = true;
  drawPieces();
  const maker = h("div", { class: "maker" }, h("div", {}, piecesPanel, gpsPanel, satellite.root, picturePanel), h("div", {}, draftNote, draftBox));
  const root = h("section", { class: "screen", id: "screen-tracks" },
    h("h1", {}, "Tracks"), controls, message,
    h("div", { class: "results" }, facts, map),
    h("h2", {}, "Make a new track"), tabs,
    maker);

  async function update() {
    const track = store.track;
    controls.replaceChildren(...trackControl(app, say));
    controls.querySelector(".make-track").remove();
    controls.querySelector(".buttons").append(
      h("button", { type: "button", id: "track-download", onclick: () => saveFile(`${track.name.replace(/[^\p{L}\p{N}]+/gu, "-").replace(/^-|-$/g, "") || "track"}.csv`, track.text) }, "Download CSV"));
    try {
      const shape = await engine.run("track_shape", trackArguments(track));
      if (store.track !== track || !root.isConnected) return;
      facts.textContent = [`${shape.name}: ${describe(shape)}`, shape.note && `${shape.note}.`].filter(Boolean).join(" ");
      await shapeMap(map, shape);
      map.dataset.track = track.id;
      if (draft && !draftBox.hidden) await shapeMap(draftMap, draft);
    } catch (error) {
      if (!(error instanceof Cancelled)) say(error.message, true);
    }
  }

  return { root, update, inUse: () => [] };
}
