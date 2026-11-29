const assert = require("node:assert/strict");
const fs = require("node:fs");
const vm = require("node:vm");
const { test } = require("node:test");

const source = fs.readFileSync(`${__dirname}/probe.html`, "utf8").match(/<script>([\s\S]*?)<\/script>/)[1];

function browser({ hidden = false, navigator = {}, speechSynthesis, webgl = null, fetch } = {}) {
  function element() {
    return { textContent: "", value: "", disabled: false, children: [], events: {},
      addEventListener(name, callback) { this.events[name] = callback; },
      replaceChildren() { this.children = []; },
      appendChild(child) { this.children.push(child); } };
  }
  const elements = Object.fromEntries(["run", "mic", "send", "container", "results", "json", "status", "pen"]
    .map(name => [name, element()]));
  const events = {};
  const posts = [];
  let time = 0;
  let frame = 0;
  const queued = new Map();
  const document = {
    hidden,
    getElementById: name => elements[name],
    createElement: name => name === "canvas" ? { getContext: () => webgl } : element(),
    addEventListener: (name, callback) => { events[name] = callback; },
    removeEventListener: name => { delete events[name]; }
  };
  const context = vm.createContext({
    document, navigator: { userAgent: "UNIT TEST - not a device report", platform: "test", ...navigator },
    self: { isSecureContext: true, crossOriginIsolated: true },
    window: speechSynthesis ? { speechSynthesis } : {},
    WebAssembly, SharedArrayBuffer, Uint8Array, File,
    requestAnimationFrame(callback) {
      const id = ++frame;
      queued.set(id, callback);
      setImmediate(() => {
        if (!queued.has(id)) return;
        queued.delete(id);
        time += 20;
        callback(time);
      });
      return id;
    },
    cancelAnimationFrame(id) { queued.delete(id); },
    fetch: fetch || (async (url, options) => {
      posts.push({ url, body: JSON.parse(options.body) });
      return { ok: true };
    })
  });
  vm.runInContext(source, context);
  return { elements, context, document, events, posts,
    evaluate: expression => vm.runInContext(expression, context) };
}

test("unsupported APIs stay explicit; five-second frame sample posts selected container", async () => {
  const b = browser();
  b.elements.container.value = "ipad-lark";
  await b.elements.run.events.click();
  assert.equal(b.posts.length, 1);
  const { url, body } = b.posts[0];
  assert.equal(url, "/report");
  assert.equal(body.kind, "foundation");
  assert.equal(body.container, "ipad-lark");
  assert.equal(body.metrics.webgl2.available, false);
  assert.equal(body.metrics.webgpu.api, false);
  assert.equal(body.metrics.asr.recognition, "not-tested");
  assert.equal(body.metrics.microphone.permission, "not-tested");
  assert.equal(body.metrics.pointer.pen, "not-tested");
  assert.equal(body.metrics.wasm.simd, true);
  assert.equal(body.metrics.wasm.threads, true);
  assert.equal(body.metrics.frame_time.status, "complete");
  assert.equal(body.metrics.frame_time.duration_ms, 5000);
  assert.equal(body.metrics.frame_time.samples, 250);
  assert.equal(body.metrics.frame_time.p50_ms, 20);
  assert.equal(body.metrics.frame_time.p95_ms, 20);
});

test("adapter failure and hidden page are recorded; no unlabeled upload", async () => {
  const b = browser({ hidden: true, navigator: {
    gpu: { requestAdapter: async () => { throw new Error("adapter denied"); } },
    canShare: () => { throw new Error("sharing denied"); }
  } });
  await b.elements.run.events.click();
  assert.equal(b.posts.length, 0);
  const metrics = b.evaluate("report.metrics");
  assert.match(metrics.webgpu.error, /adapter denied/);
  assert.match(metrics.share_files.error, /sharing denied/);
  assert.equal(metrics.frame_time.status, "not-measured-hidden");
  assert.equal(metrics.frame_time.p50_ms, null);
  await b.elements.send.events.click();
  assert.match(b.elements.status.textContent, /Choose the actual browser/);
});

test("mic stops every track, pointer distinguishes finger from pen, voices refresh", async () => {
  let stops = 0;
  const speechEvents = {};
  let available = [];
  const b = browser({ navigator: { mediaDevices: {
    getUserMedia: async () => ({ getTracks: () => [{ stop() { stops++; } }, { stop() { stops++; } }] })
  } }, speechSynthesis: {
    getVoices: () => available,
    addEventListener: (name, callback) => { speechEvents[name] = callback; }
  } });
  await b.elements.run.events.click();
  await b.elements.mic.events.click();
  assert.equal(stops, 2);
  assert.match(b.evaluate("report.metrics.microphone.permission"), /granted/);
  b.elements.pen.events.pointerdown({ pointerType: "touch" });
  assert.equal(b.evaluate("report.metrics.pointer.pen"), "not-tested");
  b.elements.pen.events.pointerdown({ pointerType: "pen" });
  assert.equal(b.evaluate("report.metrics.pointer.pen"), "observed");
  available = [{ lang: "en-US" }, { lang: "zh-CN" }];
  speechEvents.voiceschanged();
  assert.equal(b.evaluate("report.metrics.tts.en"), 1);
  assert.equal(b.evaluate("report.metrics.tts.zh"), 1);
});

test("mic denial remains a permission result; failed POST is retryable", async () => {
  let success = false;
  const b = browser({ navigator: { mediaDevices: {
    getUserMedia: async () => { throw Object.assign(new Error("denied"), { name: "NotAllowedError" }); }
  } }, fetch: async () => ({ ok: success, status: 503 }) });
  b.elements.container.value = "mac-safari";
  await b.elements.run.events.click();
  assert.match(b.elements.status.textContent, /HTTP 503/);
  await b.elements.mic.events.click();
  assert.match(b.evaluate("report.metrics.microphone.permission"), /NotAllowedError/);
  success = true;
  await b.elements.send.events.click();
  assert.match(b.elements.status.textContent, /Report saved/);
  assert.equal(b.elements.send.disabled, false);
});

test("WebGPU inherited limits and f16, WebGL parameters and file sharing are captured", async () => {
  let released = false;
  const names = ["VERSION", "SHADING_LANGUAGE_VERSION", "VENDOR", "RENDERER", "MAX_TEXTURE_SIZE",
    "MAX_CUBE_MAP_TEXTURE_SIZE", "MAX_RENDERBUFFER_SIZE", "MAX_VERTEX_ATTRIBS",
    "MAX_TEXTURE_IMAGE_UNITS", "MAX_DRAW_BUFFERS", "MAX_SAMPLES", "MAX_VIEWPORT_DIMS"];
  const gl = Object.fromEntries(names.map(name => [name, name]));
  gl.getParameter = name => name === "MAX_VIEWPORT_DIMS" ? new Int32Array([8192, 8192]) : `value:${name}`;
  gl.getExtension = () => ({ loseContext() { released = true; } });
  const b = browser({ webgl: gl, navigator: {
    gpu: { requestAdapter: async () => ({
      limits: Object.create({ maxTextureDimension2D: 8192 }),
      features: new Set(["shader-f16"])
    }) },
    canShare: data => data.files[0].name === "study-probe.txt"
  } });
  await b.elements.run.events.click();
  assert.equal(b.evaluate("report.metrics.webgpu.limits.maxTextureDimension2D"), 8192);
  assert.equal(b.evaluate("report.metrics.webgpu.shader_f16"), true);
  assert.equal(b.evaluate("report.metrics.webgl2.params.MAX_VIEWPORT_DIMS[0]"), 8192);
  assert.equal(b.evaluate("report.metrics.share_files.can_share"), true);
  assert.equal(released, true);
});

test("pending mic permission cannot be overwritten by another run or uploaded prematurely", async () => {
  let grant;
  const b = browser({ navigator: { mediaDevices: {
    getUserMedia: () => new Promise(resolve => { grant = resolve; })
  } } });
  await b.elements.run.events.click();
  const pending = b.elements.mic.events.click();
  b.elements.container.value = "ipad-safari";
  await b.elements.run.events.click();
  await b.elements.send.events.click();
  assert.equal(b.posts.length, 0);
  assert.equal(b.evaluate("report.container"), "");
  grant({ getTracks: () => [{ stop() {} }] });
  await pending;
  await b.elements.send.events.click();
  assert.equal(b.posts.length, 1);
  assert.match(b.posts[0].body.metrics.microphone.permission, /granted/);
});
