// All charts, drawn with Plotly from results that come from the Python model.
/* global Plotly */

const INK = "#223140";
const MUTED = "#566573";
const GRID = "#e3e9ed";
export const LIMIT_COLOURS = ["#ec4647", "#257de0", "#f2a600", "#6a4ce2", "#00b894"]; // braking, grip, torque, power, top speed
const SPEED_SCALE = [[0, "#9dc8f7"], [0.5, "#257de0"], [1, "#0e3d7e"]];

const isNarrow = () => matchMedia("(max-width: 700px)").matches;
const isTouch = () => matchMedia("(pointer: coarse)").matches;
const kmh = (speed) => speed.map((v) => v * 3.6);
const axis = (more) => ({ gridcolor: GRID, zeroline: false, linecolor: MUTED, tickfont: { color: MUTED }, fixedrange: true, ...more });

function draw(div, traces, layout, label) {
  div.setAttribute("role", "img");
  div.setAttribute("aria-label", label);
  const base = {
    font: { family: "Barlow, system-ui, sans-serif", size: 14, color: INK },
    margin: { l: 52, r: 14, t: 10, b: 44 },
    paper_bgcolor: "rgba(0,0,0,0)",
    plot_bgcolor: "rgba(0,0,0,0)",
    dragmode: false,
    hoverlabel: { bgcolor: "#fff", bordercolor: MUTED, font: { family: "Barlow, system-ui, sans-serif", size: 14, color: INK } },
    legend: { orientation: "h", x: 0, y: 1.02, yanchor: "bottom" },
  };
  return Plotly.react(div, traces, { ...base, ...layout }, { responsive: true, displayModeBar: false, doubleClick: "reset" });
}

// Dragging sideways zooms with a mouse. On touch it would block scrolling, so it is off.
const distanceAxis = (length, more) => axis({
  range: [0, length], fixedrange: isTouch(), title: { text: "Distance (m)", standoff: 8 }, hoverformat: ".0f",
  unifiedhovertitle: { text: "%{x:.0f} m" }, ...more,
});

export function speedChart(div, lap) {
  const { distance, limit, limitNames } = lap;
  const traces = [{
    x: distance, y: kmh(lap.speed), type: "scatter", mode: "lines", line: { color: INK, width: 2 },
    hovertemplate: "%{y:.0f} km/h<extra></extra>", showlegend: false,
  }];
  limitNames.forEach((name, k) => {
    const x = [], y = [];
    limit.forEach((which, cell) => {
      if (which !== k) return;
      if (x.length && x.at(-1) !== distance[cell]) { x.push(null); y.push(null); }
      if (!x.length || x.at(-1) === null) { x.push(distance[cell]); y.push(name); }
      x.push(distance[cell + 1]); y.push(name);
    });
    // One point keeps the row on the axis even if this factor never limits the car.
    if (!x.length) { x.push(null); y.push(name); }
    traces.push({
      x, y, yaxis: "y2", type: "scatter", mode: "lines", line: { color: LIMIT_COLOURS[k], width: 13 },
      hovertemplate: `limited by ${name}<extra></extra>`, showlegend: false,
    });
  });
  const rows = [...limitNames].reverse();
  return draw(div, traces, {
    height: isNarrow() ? 400 : 440,
    margin: { l: 78, r: 14, t: 10, b: 44 },
    hovermode: "x unified",
    dragmode: isTouch() ? false : "zoom",
    xaxis: distanceAxis(lap.length, { anchor: "y2" }),
    yaxis: axis({ domain: [0.42, 1], rangemode: "tozero", title: { text: "Speed (km/h)", standoff: 10 } }),
    yaxis2: axis({ domain: [0, 0.34], type: "category", categoryorder: "array", categoryarray: rows, range: [-0.6, rows.length - 0.4] }),
  }, `Speed and limiting factor against distance on ${lap.track}`);
}

// Show about one dot per screen pixel, not one per 0.25 m.
function thin(count, wanted = 900) {
  const every = Math.max(1, Math.floor(count / wanted));
  return Array.from({ length: Math.ceil(count / every) }, (_, i) => i * every);
}

function mapLayout(more = {}) {
  return {
    height: isNarrow() ? 380 : 440,
    margin: { l: 44, r: 8, t: 10, b: 30 },
    hovermode: "closest",
    xaxis: axis({ ticksuffix: " m", nticks: 6 }),
    yaxis: axis({ ticksuffix: " m", nticks: 6, scaleanchor: "x", scaleratio: 1 }),
    ...more,
  };
}

const colourBar = (title, more = {}) => ({
  orientation: "h", y: -0.12, yanchor: "top", thickness: 12, len: 0.9, outlinewidth: 0, title: { text: title, side: "bottom" }, ...more,
});

// The last trace is always the moving marker that follows the pointer on the linked chart.
function mapEnds(map, closed) {
  const { x, y } = map;
  const last = x.length - 1;
  const ends = closed && map.closes ? [["Start and finish", 0]] : [["Start", 0], ["End", last]];
  const middle = y.reduce((sum, value) => sum + value, 0) / y.length;
  return [
    ...ends.map(([name, i], n) => ({
      x: [x[i]], y: [y[i]], type: "scatter", mode: "markers+text", text: [name],
      textposition: y[i] > middle ? "top center" : "bottom center", cliponaxis: false, // away from the track
      marker: { symbol: n ? "square" : "circle", size: 11, color: INK, line: { color: "#fff", width: 2 } }, hoverinfo: "skip", showlegend: false,
    })),
    { x: [null], y: [null], type: "scatter", mode: "markers", marker: { size: 16, color: "#fff", line: { color: INK, width: 4 } }, hoverinfo: "skip", showlegend: false },
  ];
}

export function trackMap(div, lap, colour) {
  const { map, limitNames } = lap;
  const base = { type: "scatter", mode: "markers" };
  const traces = [];
  if (colour === "limit") {
    const cells = thin(lap.limit.length);
    limitNames.forEach((name, k) => {
      const mine = cells.filter((i) => lap.limit[i] === k);
      traces.push({
        ...base, name, x: mine.map((i) => map.x[i]), y: mine.map((i) => map.y[i]), text: mine.map((i) => `${lap.distance[i].toFixed(0)} m`),
        marker: { size: 7, color: LIMIT_COLOURS[k] }, hovertemplate: `%{text}: ${name}<extra></extra>`, showlegend: mine.length > 0,
      });
    });
  } else {
    const nodes = thin(map.x.length);
    const speed = nodes.map((i) => lap.speed[i] * 3.6);
    traces.push({
      ...base, x: nodes.map((i) => map.x[i]), y: nodes.map((i) => map.y[i]), text: nodes.map((i) => `${lap.distance[i].toFixed(0)} m`),
      marker: { size: 7, color: speed, colorscale: SPEED_SCALE, colorbar: colourBar("Speed (km/h)") },
      hovertemplate: "%{text}: %{marker.color:.0f} km/h<extra></extra>", showlegend: false,
    });
  }
  return draw(div, [...traces, ...mapEnds(map, lap.closed)],
    mapLayout(colour === "limit" ? { legend: { orientation: "h", x: 0, y: -0.1, yanchor: "top", itemclick: false, itemdoubleclick: false } } : {}),
    `Map of ${lap.track} coloured by ${colour === "limit" ? "limiting factor" : "speed"}`);
}

// The shape of a track. If it was made from points, they are drawn underneath, the same way round.
export function shapeMap(div, { map: own, closed, name, placed, source: points }) {
  const map = placed ? { ...own, ...placed } : own;
  const line = { type: "scatter", mode: "lines", hoverinfo: "skip", showlegend: false };
  return draw(div, [
    ...(points ? [{ ...line, ...points, line: { color: "#f2a600", width: 7 } }] : []),
    { ...line, x: map.x, y: map.y, line: { color: INK, width: 2.5 } },
    ...mapEnds(map, closed),
  ], mapLayout(), `Map of ${name}`);
}

const A = "#257de0";
const B = "#f47230";
// Setup names are typed by people; Plotly would read "<" as markup.
const plain = (name) => name.replace(/&/g, "&amp;").replace(/</g, "&lt;");
const short = (name) => plain(name.length > 26 ? `${name.slice(0, 25)}\u2026` : name);

// Both speeds above, and below them how far B is behind (above zero) or ahead (below zero).
export function compareChart(div, { laps: [a, b], gained }, names) {
  const line = { type: "scatter", mode: "lines" };
  const top = Math.max(0, ...gained), bottom = Math.min(0, ...gained);
  const room = Math.max(top - bottom, 0.02) * 0.22;
  const side = (text, y, yanchor) => ({
    text, xref: "paper", x: 0.01, yref: "paper", y, yanchor, xanchor: "left", showarrow: false, font: { size: 13, color: MUTED },
  });
  return draw(div, [
    { ...line, name: `A: ${short(names[0])}`, x: a.distance, y: kmh(a.speed), line: { color: A, width: 2 }, hovertemplate: "A %{y:.0f} km/h<extra></extra>" },
    { ...line, name: `B: ${short(names[1])}`, x: b.distance, y: kmh(b.speed), line: { color: B, width: 2 }, hovertemplate: "B %{y:.0f} km/h<extra></extra>" },
    { ...line, x: a.distance, y: gained.map((s) => Math.max(s, 0)), yaxis: "y2", fill: "tozeroy", fillcolor: `${A}55`, line: { width: 0 }, hoverinfo: "skip", showlegend: false },
    { ...line, x: a.distance, y: gained.map((s) => Math.min(s, 0)), yaxis: "y2", fill: "tozeroy", fillcolor: `${B}66`, line: { width: 0 }, hoverinfo: "skip", showlegend: false },
    { ...line, x: a.distance, y: gained, yaxis: "y2", line: { color: INK, width: 2 }, hovertemplate: "B \u2212 A %{y:+.3f} s<extra></extra>", showlegend: false },
  ], {
    height: isNarrow() ? 460 : 500,
    margin: { l: 58, r: 14, t: 50, b: 44 },
    hovermode: "x unified",
    dragmode: isTouch() ? false : "zoom",
    xaxis: distanceAxis(a.length, { anchor: "y2" }),
    yaxis: axis({ domain: [0.45, 1], rangemode: "tozero", title: { text: "Speed (km/h)", standoff: 10 } }),
    yaxis2: axis({ domain: [0, 0.38], zeroline: true, zerolinecolor: MUTED, zerolinewidth: 1, nticks: 5, range: [bottom - room, top + room], title: { text: "B \u2212 A (s)", standoff: 10 } }),
    annotations: [side("A ahead above zero", 0.38, "top"), side("B ahead below zero", 0, "bottom")],
  }, `Speeds of both setups and the time between them against distance on ${a.track}`);
}

// Where on the track each setup is the quicker one.
export function gainMap(div, { laps: [a], map, pace }) {
  const cells = thin(pace.length);
  const sizes = pace.map(Math.abs).sort((p, q) => p - q);
  const most = Math.max(sizes[Math.floor(0.97 * (sizes.length - 1))], 1e-3);
  return draw(div, [{
    type: "scatter", mode: "markers", x: cells.map((i) => map.x[i]), y: cells.map((i) => map.y[i]),
    text: cells.map((i) => `${a.distance[i].toFixed(0)} m: ${Math.abs(pace[i]) < 0.05 ? "same" : pace[i] > 0 ? "A faster" : "B faster"}`),
    hovertemplate: "%{text}<extra></extra>", showlegend: false,
    marker: {
      size: 7, color: cells.map((i) => pace[i]), cmin: -most, cmax: most,
      colorscale: [[0, B], [0.5, "#c9d2d9"], [1, A]],
      colorbar: colourBar("", { tickvals: [-most, 0, most], ticktext: ["B faster", "same", "A faster"], ticklabelposition: "outside" }),
    },
  }, ...mapEnds(map, a.closed)], mapLayout(), `Map of ${a.track} showing which setup is faster where`);
}

const LESS = "#1c5cab";
const MORE = "#c23b3b";

// Change of one result over ClA and CdA. Blue is faster or less energy, red the opposite, grey is no change.
export function aeroMap(div, { ClA, CdA }, change, [carClA, carCdA], { what, unit, digits, good, bad, track }) {
  const values = change.flat();
  const low = Math.min(...values), high = Math.max(...values);
  const most = Math.max(Math.abs(low), Math.abs(high), 1e-6);
  const rough = Math.max(high - low, 1e-6) / 9;
  const ten = 10 ** Math.floor(Math.log10(rough));
  const size = ten * [1, 2, 5, 10].find((n) => n * ten >= rough);
  const places = Math.max(0, -Math.floor(Math.log10(size) + 1e-9));
  const grid = { type: "contour", x: ClA, y: CdA, z: change };
  const lines = (start, end) => ({
    ...grid, showscale: false, showlegend: false, hoverinfo: "skip", line: { color: "#ffffff", width: 1 },
    contours: { start, end, size, coloring: "none", showlabels: true, labelformat: `+.${places}f`, labelfont: { size: 12, color: INK } },
  });
  const lowest = Math.ceil(low / size) * size;
  return draw(div, [
    {
      ...grid, type: "heatmap", zsmooth: "best", zmin: -most, zmax: most, zauto: false,
      colorscale: [[0, LESS], [0.25, "#8db4e3"], [0.5, "#eef1f3"], [0.75, "#e9a09a"], [1, MORE]],
      colorbar: colourBar("", { nticks: 7, y: isNarrow() ? -0.2 : -0.16 }),
      hovertemplate: `ClA %{x:.2f} m², CdA %{y:.2f} m²<br>%{z:+.${digits}f} ${unit}<extra></extra>`,
    },
    // Labelled lines on both sides of "no change", which gets the dashed line instead.
    ...(lowest < -size / 2 ? [lines(lowest, -size)] : []),
    ...(high >= size ? [lines(size, high)] : []),
    {
      ...grid, showscale: false, hoverinfo: "skip", contours: { type: "constraint", operation: "=", value: 0 },
      line: { color: INK, width: 2, dash: "dash" }, showlegend: false,
    },
    {
      type: "scatter", mode: "markers", x: [carClA], y: [carCdA], showlegend: false,
      marker: { size: 14, color: INK, line: { color: "#fff", width: 2 } }, hovertemplate: "Current car<extra></extra>",
    },
  ], {
    height: isNarrow() ? 380 : 440,
    margin: { l: 58, r: 14, t: 10, b: 44 },
    hovermode: "closest",
    xaxis: axis({ range: [ClA[0], ClA.at(-1)], title: { text: "ClA (m²)", standoff: 6 } }),
    yaxis: axis({ range: [CdA[0], CdA.at(-1)], title: { text: "CdA (m²)", standoff: 8 } }),
  }, `Change in ${what} over ClA and CdA on ${track}. Blue is ${good}, red is ${bad}.`);
}

// Pointing at the distance chart marks the same place on the map.
export function linkToMap(chart, mapDiv, map, distance) {
  chart.removeAllListeners?.("plotly_hover");
  chart.removeAllListeners?.("plotly_unhover");
  const mark = (x, y) => Plotly.restyle(mapDiv, { x: [[x]], y: [[y]] }, [mapDiv.data.length - 1]);
  chart.on("plotly_hover", ({ points, xvals }) => {
    const at = xvals?.[0] ?? points[0].x;
    const i = Math.max(0, Math.min(distance.length - 1, Math.round(at / (distance[1] - distance[0]))));
    mark(map.x[i], map.y[i]);
  });
  chart.on("plotly_unhover", () => mark(null, null));
}
