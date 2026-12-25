// Find a place and show it from above. This is the only part of the site that contacts other servers,
// and only after the user asks: Photon for a place name, Esri for the pictures. Neither gets car data.
import { h } from "./dom.js";

const PLACES = "https://photon.komoot.io/api/";
const TILES = "https://ibasemaps-api.arcgis.com/arcgis/rest/services/World_Imagery/MapServer/tile";
const KEY = "lapsim:map-key"; // apart from the setups, so that no export ever contains it
const GET_KEY = "https://developers.arcgis.com/documentation/security-and-authentication/api-key-authentication/tutorials/create-an-api-key/";
const WIDTH = 1600, HEIGHT = 1200, TILE = 256, NEAREST = 19, FARTHEST = 4;
export const CREDIT = "Esri, Vantor, Earthstar Geographics, and the GIS User Community";

// Longitude and latitude to pixels of the whole world map at one zoom, and back.
const toPixels = ({ lat, lon }, zoom) => {
  const size = TILE * 2 ** zoom;
  return { x: ((lon + 180) / 360) * size, y: (0.5 - Math.asinh(Math.tan((lat * Math.PI) / 180)) / (2 * Math.PI)) * size };
};
const toPlace = ({ x, y }, zoom) => {
  const size = TILE * 2 ** zoom;
  return { lon: (x / size) * 360 - 180, lat: (Math.atan(Math.sinh((0.5 - y / size) * 2 * Math.PI)) * 180) / Math.PI };
};

// "10.8997, 77.0510" as copied from other maps; null if the text is a name.
export function coordinates(text) {
  const match = text.trim().match(/^\(?\s*(-?\d{1,3}(?:\.\d+)?)\s*[,;\s]\s*(-?\d{1,3}(?:\.\d+)?)\s*\)?$/);
  if (!match) return null;
  const [lat, lon] = [Number(match[1]), Number(match[2])];
  if (Math.abs(lat) > 84 || Math.abs(lon) > 180) throw new Error("Give latitude first, then longitude, in degrees.");
  return { lat, lon };
}

// onTrace(canvas, { latitude, zoom }, name) receives the view the user chose.
export function createSatellite(onTrace) {
  const read = () => { try { return localStorage.getItem(KEY) ?? ""; } catch { return ""; } };
  let key = read();
  let place = null, zoom = 17, name = "";
  let drag = null, search = 0, visit = 0;
  const tiles = new Map(); // "zoom/row/column" -> picture, or a promise of one

  const note = h("p", { class: "notice", role: "status", id: "satellite-notice" });
  const say = (text, bad = false) => { note.textContent = text; note.className = bad ? "notice is-error" : "notice"; };

  // --- the key ---
  const keyInput = h("input", { type: "password", id: "map-key", autocomplete: "off", spellcheck: "false" });
  const keyForm = h("form", { id: "map-key-form", onsubmit: (event) => { event.preventDefault(); saveKey(keyInput.value.trim()); } },
    h("p", {}, "The satellite pictures come from Esri, which asks every user for a free key. ",
      h("a", { href: GET_KEY, target: "_blank", rel: "noopener noreferrer" }, "How to get a key"),
      ". Tick only the basemap permission when you make it. The key is kept in this browser and sent only to Esri."),
    h("div", { class: "options" }, h("label", { class: "control" }, "Esri key", keyInput), h("button", { type: "submit" }, "Save key")));
  const keySaved = h("p", { class: "note" }, "Esri key saved in this browser. ", h("button", { type: "button", id: "map-key-forget", onclick: () => saveKey("") }, "Remove key"));

  function saveKey(value) {
    key = value;
    keyInput.value = "";
    try {
      if (key) localStorage.setItem(KEY, key); else localStorage.removeItem(KEY);
    } catch { /* not allowed to save: the key works until the page closes */ }
    tiles.clear();
    say("");
    show();
  }

  // --- the place ---
  const query = h("input", { type: "text", id: "place", autocomplete: "off", maxlength: "120", placeholder: "Name, or latitude, longitude" });
  const found = h("div", { class: "buttons", id: "places" });
  const finder = h("form", { id: "place-form", onsubmit: (event) => { event.preventDefault(); find(); } },
    h("div", { class: "options" }, h("label", { class: "control wide" }, "Circuit or place", query), h("button", { type: "submit", id: "place-find" }, "Find")),
    h("p", { class: "help" }, "The name goes to the Photon place search (data © OpenStreetMap contributors). For a private venue, type its coordinates instead: then only Esri sees which area you look at."),
    found);

  async function find() {
    const mine = ++search;
    found.replaceChildren();
    const text = query.value.trim();
    if (!text) return say("Type the name of a circuit, or its latitude and longitude.", true);
    try {
      const at = coordinates(text);
      if (at) return go(at, 17, "");
      say("Searching.");
      let answer;
      try {
        answer = await fetch(`${PLACES}?${new URLSearchParams({ q: text, limit: "5", lang: "en" })}`, { credentials: "omit" });
        if (!answer.ok) throw new Error();
        answer = await answer.json();
      } catch {
        throw new Error("The place search did not answer. Try again, or type the latitude and longitude.");
      }
      if (mine !== search) return;
      const seen = new Set();
      const places = (answer.features ?? []).map(({ properties: p, geometry }) => ({
        name: String(p.name ?? text), extent: p.extent, lon: geometry.coordinates[0], lat: geometry.coordinates[1],
        label: [p.name, p.city ?? p.county, p.state, p.country].filter(Boolean).join(", "),
      })).filter(({ label }) => !seen.has(label) && seen.add(label));
      if (!places.length) return say("Nothing found. Try another spelling, or type the latitude and longitude.", true);
      say(places.length === 1 ? "" : "Choose the right place.");
      found.replaceChildren(...places.map((p) => h("button", { type: "button", onclick: () => open(p) }, p.label)));
      if (places.length === 1) open(places[0]);
    } catch (error) {
      if (mine === search) say(error.message, true);
    }
  }

  function open({ lat, lon, extent, name: title }) {
    if (!extent) return go({ lat, lon }, 17, title);
    const [west, north, east, south] = extent;
    const centre = { lat: (north + south) / 2, lon: (west + east) / 2 };
    let fit = 18;
    const fits = () => {
      const a = toPixels({ lat: north, lon: west }, fit), b = toPixels({ lat: south, lon: east }, fit);
      return b.x - a.x < WIDTH && b.y - a.y < HEIGHT;
    };
    while (fit > 14 && !fits()) fit -= 1;
    return go(centre, fit, title);
  }

  function go(at, closeness, title) {
    place = at;
    zoom = closeness;
    name = title;
    say("");
    show();
  }

  // --- the map ---
  const canvas = h("canvas", { id: "satellite-map", width: WIDTH, height: HEIGHT, tabindex: "0", "aria-label": "Satellite picture. Drag it, or use the arrow keys, to move." });
  const nearer = h("button", { type: "button", id: "zoom-in", onclick: () => closer(1) }, "Zoom in");
  const farther = h("button", { type: "button", id: "zoom-out", onclick: () => closer(-1) }, "Zoom out");
  const trace = h("button", { type: "button", class: "primary", id: "trace-view", disabled: true, onclick: () => onTrace(canvas, { latitude: place.lat, zoom }, name) }, "Trace this view");
  const mapBox = h("div", { hidden: true },
    h("p", {}, "Move the map until the whole track is in view and as large as possible, then press Trace this view."),
    h("div", { class: "picture" }, canvas), h("p", { class: "help" }, `Powered by Esri. Pictures: ${CREDIT}`),
    h("div", { class: "options" }, h("div", { class: "buttons" }, nearer, farther), trace));

  function closer(by) {
    zoom = Math.min(NEAREST, Math.max(FARTHEST, zoom + by));
    show();
  }

  function move(right, down) {
    const centre = toPixels(place, zoom);
    const size = TILE * 2 ** zoom;
    place = toPlace({ x: (centre.x + right + size) % size, y: Math.min(size - 1, Math.max(1, centre.y + down)) }, zoom);
  }

  const scale = () => WIDTH / canvas.getBoundingClientRect().width;
  canvas.addEventListener("pointerdown", (event) => {
    if (drag) return;
    canvas.setPointerCapture(event.pointerId);
    drag = { id: event.pointerId, x: event.clientX, y: event.clientY };
  });
  canvas.addEventListener("pointermove", (event) => {
    if (drag?.id !== event.pointerId) return;
    move((drag.x - event.clientX) * scale(), (drag.y - event.clientY) * scale());
    Object.assign(drag, { x: event.clientX, y: event.clientY });
    paint();
  });
  for (const type of ["pointerup", "pointercancel"]) canvas.addEventListener(type, (event) => { if (drag?.id === event.pointerId) { drag = null; show(); } });
  canvas.addEventListener("keydown", (event) => {
    const step = { ArrowLeft: [-1, 0], ArrowRight: [1, 0], ArrowUp: [0, -1], ArrowDown: [0, 1] }[event.key];
    if (!step) return;
    event.preventDefault();
    move(step[0] * 200, step[1] * 200);
    show();
  });

  function visible() {
    const centre = toPixels(place, zoom), count = 2 ** zoom;
    const left = Math.round(centre.x - WIDTH / 2), top = Math.round(centre.y - HEIGHT / 2);
    const list = [];
    for (let row = Math.floor(top / TILE); row * TILE < top + HEIGHT; row++) {
      for (let column = Math.floor(left / TILE); column * TILE < left + WIDTH; column++) {
        if (row < 0 || row >= count) continue;
        list.push({ id: `${zoom}/${row}/${((column % count) + count) % count}`, x: column * TILE - left, y: row * TILE - top });
      }
    }
    return list;
  }

  function paint() {
    const pen = canvas.getContext("2d");
    pen.fillStyle = "#d5dbe1";
    pen.fillRect(0, 0, WIDTH, HEIGHT);
    let missing = 0;
    for (const { id, x, y } of visible()) {
      const tile = tiles.get(id);
      if (tile instanceof ImageBitmap) pen.drawImage(tile, x, y, TILE, TILE);
      else missing += 1;
    }
    trace.disabled = missing > 0;
    return missing;
  }

  async function load(id) {
    // The address of this site, without the page, lets a key be limited to this site.
    const answer = await fetch(`${TILES}/${id}?${new URLSearchParams({ token: key })}`, { credentials: "omit", referrerPolicy: "origin" });
    const type = answer.headers.get("content-type") ?? "";
    if (answer.ok && type.startsWith("image/")) return createImageBitmap(await answer.blob());
    const code = answer.ok ? (await answer.json().catch(() => ({}))).error?.code : answer.status;
    const refused = [401, 403, 498, 499].includes(code);
    throw Object.assign(new Error(refused ? "Esri did not accept the key. Check that it is complete, still valid and allowed to use basemaps, then remove it here and enter it again." : `Esri has no picture for part of this view (answer ${code}). Zoom out, or try again.`), { refused });
  }

  // Show the current state and fetch what is missing.
  async function show() {
    const mine = ++visit;
    keyForm.hidden = Boolean(key);
    keySaved.hidden = !key;
    finder.hidden = !key;
    mapBox.hidden = !key || !place;
    if (mapBox.hidden) return;
    nearer.disabled = zoom >= NEAREST;
    farther.disabled = zoom <= FARTHEST;
    if (!paint()) return;
    say("Loading the pictures.");
    const wanted = visible().filter(({ id }) => !tiles.has(id));
    for (const { id } of wanted) {
      tiles.set(id, load(id).then((picture) => { tiles.set(id, picture); }, (error) => { tiles.delete(id); throw error; }));
    }
    const results = await Promise.allSettled(visible().map(async ({ id }) => { await tiles.get(id); if (mine === visit) paint(); }));
    if (mine !== visit) return;
    const failed = results.find((r) => r.status === "rejected")?.reason;
    if (failed) say(failed instanceof TypeError ? "The satellite pictures could not be loaded. Check your internet connection, then try again." : failed.message, true);
    else say("");
    while (tiles.size > 400) tiles.delete(tiles.keys().next().value);
    paint();
  }

  const root = h("div", { id: "maker-satellite", hidden: true },
    h("p", {}, "Find a circuit from above and click along its road. The scale comes from the map, so you do not need to know its length."),
    keyForm, keySaved, finder, note, mapBox);
  show();
  return { root };
}
