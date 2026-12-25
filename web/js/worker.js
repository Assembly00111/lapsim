// Runs the Python model with Pyodide, away from the page so it never freezes.
import { loadPyodide } from "../vendor/pyodide/pyodide.mjs";

const vendor = new URL("../vendor/pyodide/", import.meta.url).href;
const model = new URL("../data/model.zip", import.meta.url).href;

let handle; // the model's entry point, once Python is running

const failed = (reason) => postMessage({ type: "failed", message: String(reason?.message ?? reason) });
// Pyodide only logs a warning if its main file is damaged, and then waits forever.
const compile = WebAssembly.instantiateStreaming.bind(WebAssembly);
WebAssembly.instantiateStreaming = (...source) =>
  compile(...source).catch((error) => {
    failed(`The Python file arrived damaged (${error.message}).`);
    throw error;
  });

// Count the bytes of everything Pyodide fetches, for the progress bar. Failures are reported
// from here, because Pyodide waits forever if its main file does not arrive.
let loaded = 0;
let lastReport = 0;
const plainFetch = self.fetch.bind(self);
self.fetch = async (...request) => {
  const file = String(request[0]?.url ?? request[0]).split("/").at(-1);
  let response;
  try {
    response = await plainFetch(...request);
    if (!response.ok) throw new Error(`HTTP ${response.status}`);
  } catch (error) {
    failed(`${file} did not download (${error.message}).`);
    throw error;
  }
  const counter = new TransformStream({
    transform(chunk, controller) {
      loaded += chunk.byteLength;
      if (performance.now() - lastReport > 80) {
        lastReport = performance.now();
        postMessage({ type: "progress", loaded });
      }
      controller.enqueue(chunk);
    },
  });
  response.body.pipeTo(counter.writable).catch((error) => failed(`${file} stopped downloading (${error.message}).`));
  return new Response(counter.readable, { status: response.status, statusText: response.statusText, headers: response.headers });
};

async function start() {
  const python = await loadPyodide({
    indexURL: vendor,
    lockFileURL: vendor + "pyodide-lock.json",
    packageBaseUrl: vendor,
  });
  // web/build.py has already checked these files against their pinned hashes.
  await python.loadPackage(["numpy", "pyyaml"], { messageCallback: () => {}, checkIntegrity: false });
  const response = await fetch(model);
  postMessage({ type: "starting" });
  python.unpackArchive(await response.arrayBuffer(), "zip", { extractDir: "/lapsim-app" });
  python.runPython("import sys; sys.path.insert(0, '/lapsim-app')");
  handle = python.pyimport("lapsim.web").handle;
}

const ready = start();
ready.then(() => postMessage({ type: "ready" }), failed);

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
