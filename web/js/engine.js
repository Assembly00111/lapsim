// Talks to the worker. One request runs at a time; waiting ones can still be cancelled.

export class Cancelled extends Error {}

const STALLED = 60_000; // ms without any progress before loading counts as failed

export class Engine {
  constructor(totalBytes, onStatus) {
    this.totalBytes = totalBytes;
    this.onStatus = onStatus;
    this.cache = new Map();
    this.start();
  }

  start() {
    this.queue = [];
    this.running = null;
    this.nextId = 1;
    this.setStatus({ state: "loading", loaded: 0, total: this.totalBytes });
    if (typeof WebAssembly !== "object" || typeof Worker !== "function") {
      this.setStatus({ state: "failed", message: "This browser is too old: it cannot run WebAssembly." });
      return;
    }
    this.worker = new Worker(new URL("./worker.js", import.meta.url), { type: "module" });
    this.worker.onmessage = ({ data }) => this.receive(data);
    this.worker.onerror = (event) => {
      event.preventDefault?.();
      this.fail(event.message || "A file could not be downloaded or this browser cannot run it.");
    };
  }

  retry() {
    this.worker?.terminate();
    this.start();
  }

  setStatus(status) {
    clearTimeout(this.watchdog);
    if (status.state === "loading") {
      this.watchdog = setTimeout(() => this.fail("Nothing has arrived for a minute."), STALLED);
    }
    this.status = status;
    this.onStatus(status);
  }

  fail(message) {
    this.worker?.terminate();
    const waiting = [this.running, ...this.queue].filter(Boolean);
    this.running = null;
    this.queue = [];
    this.setStatus({ state: "failed", message });
    for (const job of waiting) job.reject(new Cancelled(message));
  }

  receive(message) {
    if (message.type === "progress") {
      if (this.status.state === "loading") this.setStatus({ ...this.status, loaded: message.loaded });
    } else if (message.type === "starting") {
      this.setStatus({ state: "starting" });
    } else if (message.type === "ready") {
      this.setStatus({ state: "ready" });
      this.next();
    } else if (message.type === "failed") {
      if (this.status.state !== "failed") this.fail(message.message);
    } else if (message.type === "answer" && this.running?.id === message.id) {
      const job = this.running;
      this.running = null;
      if (message.error) job.reject(new Error(message.error));
      else {
        if (this.cache.size > 300) this.cache.delete(this.cache.keys().next().value);
        if (job.key) this.cache.set(job.key, message.result);
        job.resolve(message.result);
      }
      this.next();
    }
  }

  // Ask the model. `group` names a purpose, so cancel(group) can drop what is still waiting.
  // `remember` false: do not keep the answer, for large pictures and GPS logs.
  run(op, args, group = op, remember = true) {
    const key = remember ? JSON.stringify([op, args]) : null;
    if (key && this.cache.has(key)) return Promise.resolve(this.cache.get(key));
    if (this.status.state === "failed") return Promise.reject(new Cancelled(this.status.message));
    return new Promise((resolve, reject) => {
      // A copy: the setup may be edited while this request waits.
      const request = { op, args: structuredClone(args) };
      this.queue.push({ id: this.nextId++, request, key, group, resolve, reject });
      this.next();
    });
  }

  cancel(group) {
    const dropped = this.queue.filter((job) => job.group === group);
    this.queue = this.queue.filter((job) => job.group !== group);
    for (const job of dropped) job.reject(new Cancelled("cancelled"));
  }

  next() {
    if (this.running || this.status.state !== "ready") return;
    this.running = this.queue.shift() ?? null;
    if (this.running) this.worker.postMessage({ id: this.running.id, request: this.running.request });
  }
}
