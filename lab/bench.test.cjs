const assert = require("node:assert/strict");
const fs = require("node:fs");
const vm = require("node:vm");
const { test } = require("node:test");

const metricsSource = fs.readFileSync(`${__dirname}/bench-metrics.js`, "utf8");
const metrics = import("data:text/javascript;base64," + Buffer.from(metricsSource).toString("base64"));

test("WER weights reference words; insertions and empty hypotheses are errors", async () => {
  const { errorRate } = await metrics;
  assert.deepEqual(errorRate([["A book!", "a"], ["tree", "tree tree"]]),
    { errors: 2, units: 3, rate: 2 / 3 });
  assert.equal(errorRate([["apple", ""]]).rate, 1);
  assert.equal(errorRate([["", ""]]).rate, null);
  assert.equal(errorRate([["book", "bok"]], true).rate, 0.25);
});

test("steady percentiles exclude the first inference and validate the full set", async () => {
  const { summarize, validateSet } = await metrics;
  const summary = summarize([900, 10, 20, 30].map(latency => ({ latency })), "tts");
  assert.equal(summary.p50_ms, 20);
  assert.equal(summary.p95_ms, 30);
  assert.equal(summary.steady_samples, 3);
  assert.throws(() => validateSet([{ text: "apple" }]), /exactly 20/);
  assert.throws(() => validateSet(Array(20).fill({ text: "  " })), /nonempty/);
});

async function browser({ online = true, prior = false, error = false } = {}) {
  const { summarize, validateSet } = await metrics;
  const elements = Object.fromEntries(["task", "runtime", "model", "device", "container",
    "setid", "references", "audio", "accepted", "run", "stop", "next", "send", "status", "results"]
    .map(id => [id, { value: "", files: [], checked: true, disabled: false, events: {},
      addEventListener(name, fn) { this.events[name] = fn; } }]));
  Object.assign(elements.task, { value: "tts" });
  Object.assign(elements.runtime, { value: "native" });
  Object.assign(elements.container, { value: "ipad-lark" });
  Object.assign(elements.device, { value: "wasm" });
  Object.assign(elements.setid, { value: "public-smoke" });
  const completedKey = "tts:native:browser-en-US:wasm:public-smoke";
  const storage = new Map([["study-bench-completed", JSON.stringify(prior ? { [completedKey]: true } : {})]]);
  const posts = [];
  let time = 0;
  const controller = { postMessage(message, ports) {
    ports[0].send(message.kind === "stats" ? { network_body_bytes: 0, cached_body_bytes: 0 } : { ok: true });
  } };
  const context = vm.createContext({
    summarize, validateSet, URLSearchParams, location: { search: "" },
    document: { getElementById: id => elements[id] },
    localStorage: { getItem: key => storage.get(key) || null, setItem: (key, value) => storage.set(key, value) },
    navigator: { onLine: online, userAgent: "UNIT TEST", platform: "test", maxTouchPoints: 5,
      serviceWorker: { controller, register: async () => {}, ready: Promise.resolve() } },
    AudioContext: class { async resume() {} async close() {} },
    MessageChannel: class {
      constructor() {
        this.port1 = { close() {} };
        this.port2 = { send: data => this.port1.onmessage({ data }) };
      }
    },
    performance: { now: () => (time += 10) },
    SpeechSynthesisUtterance: class {},
    window: { speechSynthesis: true },
    speechSynthesis: { speak(utterance) {
      if (error) utterance.onerror({ error: "private reference must not upload" });
      else { utterance.onstart(); utterance.onend(); }
    } },
    fetch: async (url, options) => {
      if (!online) throw new Error("offline");
      posts.push(JSON.parse(options.body));
      return { ok: true };
    }
  });
  const source = fs.readFileSync(`${__dirname}/bench.js`, "utf8").replace(/^import .*;\n/, "");
  vm.runInContext(source, context);
  return { elements, posts, storage, run: () => elements.run.events.click() };
}

test("native full-set report contains metrics, never reference text", async () => {
  const b = await browser();
  await b.run();
  assert.equal(b.posts.length, 1);
  const report = b.posts[0];
  assert.equal(report.status, "complete");
  assert.equal(report.metrics.samples, 20);
  assert.equal(report.metrics.steady_samples, 19);
  assert.equal(report.metrics.p95_ms, 10);
  assert.equal(report.offline_second_open, false);
  assert.doesNotMatch(JSON.stringify(report), /apple|Please say/);
});

test("offline pass requires a prior completed open; report queues until reconnect", async () => {
  for (const prior of [false, true]) {
    const b = await browser({ online: false, prior });
    await b.run();
    assert.equal(b.posts.length, 0);
    const [report] = JSON.parse(b.storage.get("study-bench-queue"));
    assert.equal(report.offline_second_open, prior);
    assert.equal(report.status, "complete");
  }
});

test("runtime failure is not success and private errors are not uploaded", async () => {
  const b = await browser({ error: true });
  await b.run();
  assert.equal(b.posts[0].status, "error");
  assert.equal(b.posts[0].metrics.samples, 0);
  assert.equal(b.posts[0].metrics.p50_ms, null);
  assert.doesNotMatch(JSON.stringify(b.posts[0]), /private reference/);
});

test("service worker caches response before runtime consumes original; offline query reopen works", async () => {
  const listeners = {}, stored = new Map(), messages = [];
  let calls = 0, network = true;
  const cache = {
    match: async key => stored.get(typeof key === "string" ? key : key.url)?.clone(),
    put: async (key, response) => {
      stored.set(typeof key === "string" ? key : key.url,
        new Response(await response.arrayBuffer(), { status: response.status }));
    }
  };
  const context = vm.createContext({
    URL, Response,
    self: { location: { origin: "https://lab.example" }, addEventListener: (name, fn) => { listeners[name] = fn; } },
    caches: { open: async () => cache, keys: async () => [] },
    fetch: async () => {
      if (!network) throw new Error("offline");
      calls++; return new Response("model");
    }
  });
  vm.runInContext(fs.readFileSync(`${__dirname}/bench-sw.js`, "utf8"), context);
  const waits = [];
  const message = kind => listeners.message({ data: { kind }, source: { id: "device" },
    ports: [{ postMessage: data => messages.push(data) }], waitUntil: work => waits.push(work) });
  message("reset");
  async function request(url) {
    let response;
    listeners.fetch({ request: { method: "GET", url }, clientId: "device",
      respondWith: work => { response = work; }, waitUntil: work => waits.push(work) });
    assert.equal(await (await response).text(), "model");
    await Promise.all(waits);
  }
  await request("https://huggingface.co/model/resolve/main/model.onnx");
  await request("https://huggingface.co/model/resolve/main/model.onnx");
  message("stats");
  await Promise.all(waits);
  assert.equal(messages.at(-1).network_body_bytes, 5);
  message("reset");
  network = false;
  await request("https://huggingface.co/model/resolve/main/model.onnx");
  message("stats");
  await Promise.all(waits);
  assert.equal(calls, 1);
  assert.equal(messages.at(-1).cached_body_bytes, 5);
  assert.equal(messages.at(-1).byte_measurement, "response-body");
  stored.set("https://lab.example/lab/bench.html", new Response("model"));
  await request("https://lab.example/lab/bench.html?task=tts&runtime=native");
});
