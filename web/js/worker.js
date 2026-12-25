// Runs the Python model with Pyodide, away from the page so it never freezes.
import { loadPyodide } from "../vendor/pyodide/pyodide.mjs";

const vendor = new URL("../vendor/pyodide/", import.meta.url).href;
const model = new URL("../data/model.zip", import.meta.url).href;

// Count the bytes of everything Pyodide fetches, for the progress bar.
let loaded = 0;
let lastReport = 0;
const plainFetch = self.fetch.bind(self);
self.fetch = async (...request) => {
  const response = await plainFetch(...request);
  if (!response.ok || !response.body) return response;
  const counted = response.body.pipeThrough(
    new TransformStream({
      transform(chunk, controller) {
        loaded += chunk.byteLength;
        if (performance.now() - lastReport > 80) {
          lastReport = performance.now();
          postMessage({ type: "progress", loaded });
        }
        controller.enqueue(chunk);
      },
    }),
  );
  return new Response(counted, { status: response.status, statusText: response.statusText, headers: response.headers });
};

let handle;

async function start() {
  const python = await loadPyodide({
    indexURL: vendor,
    lockFileURL: vendor + "pyodide-lock.json",
    packageBaseUrl: vendor,
  });
  await python.loadPackage(["numpy", "pyyaml"], { messageCallback: () => {} });
  const response = await fetch(model);
  if (!response.ok) throw new Error(`model.zip: HTTP ${response.status}`);
  postMessage({ type: "starting" });
  python.unpackArchive(await response.arrayBuffer(), "zip", { extractDir: "/lapsim-app" });
  python.runPython("import sys; sys.path.insert(0, '/lapsim-app')");
  handle = python.pyimport("lapsim.web").handle;
}

const ready = start();
ready.then(
  () => postMessage({ type: "ready" }),
  (error) => postMessage({ type: "failed", message: String(error?.message ?? error) }),
);

self.onmessage = async ({ data }) => {
  await ready;
  try {
    postMessage({ type: "answer", id: data.id, ...JSON.parse(handle(JSON.stringify(data.request))) });
  } catch (error) {
    // Anything the model did not expect; its last line says what went wrong.
    const lines = String(error?.message ?? error).trim().split("\n");
    postMessage({ type: "answer", id: data.id, error: `Unexpected problem in the model: ${lines.at(-1)}` });
  }
};
