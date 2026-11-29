// lab/hwsrv/server.mjs -- handwritten formula -> LaTeX on the c16 CPU (owner 2026-11-29T13:39Z: "the handwriting
// recognition is best run on the remote CPU; grading is remote anyway").  Same model + files as the in-page version
// (lab/hw2tex.html, Xenova/texify q8 from lab/models), run by Transformers.js on onnxruntime-node.  The model is loaded
// once at start and kept warm; requests are serialised (one generate at a time) so a burst cannot oversubscribe the CPU.
//   POST /hw2tex   body = image bytes (png/jpeg, <= 8 MB)  ->  {"latex","raw","ms"}
//   GET  /health   -> {"ok","model","loaded"}
// Listens on 127.0.0.1:8089 only; lab/serve.py proxies /hw2tex to it, so it is reachable through the same devtunnel
// origin as the pages.  The image is never written to disk and never logged.
// Install: cd lab/hwsrv && npm ci --ignore-scripts   (the onnxruntime-node postinstall only fetches the CUDA build;
// the CPU binaries ship inside the package).
import { createServer } from "node:http";
import { fileURLToPath } from "node:url";
import { pipeline, env, RawImage } from "@huggingface/transformers";

const MODEL = "Xenova/texify", PORT = +(process.env.HW2TEX_PORT || 8089), MAX = 8 * 1024 * 1024;
env.allowRemoteModels = false; env.allowLocalModels = true;
env.localModelPath = fileURLToPath(new URL("../models/", import.meta.url));
env.backends.onnx.numThreads = +(process.env.HW2TEX_THREADS || 4);

export const unwrap = s => s.trim().replace(/^\$\$([\s\S]*)\$\$$/, "$1").replace(/^\$([\s\S]*)\$$/, "$1").trim();

let pipe = null, loading = null, queue = Promise.resolve();
async function model() {
  if (pipe) return pipe;
  loading ??= pipeline("image-to-text", MODEL, { dtype: "q8", device: "cpu" }).then(p => (pipe = p));
  return loading;
}
async function recognise(buf) {
  const p = await model(), img = await RawImage.fromBlob(new Blob([buf]));
  const t0 = performance.now(), out = await p(img, { max_new_tokens: 384 });
  const raw = out[0]?.generated_text ?? "";
  return { latex: unwrap(raw), raw, ms: Math.round(performance.now() - t0) };
}
const json = (res, code, o) => { const b = Buffer.from(JSON.stringify(o)); res.writeHead(code, { "Content-Type": "application/json", "Content-Length": b.length }); res.end(b); };

export const server = createServer((req, res) => {
  if (req.method === "GET" && req.url === "/health") return json(res, 200, { ok: true, model: MODEL, loaded: !!pipe });
  if (req.method !== "POST" || req.url !== "/hw2tex") return json(res, 404, { error: "not found" });
  const chunks = []; let n = 0;
  req.on("data", c => { n += c.length; if (n > MAX) { json(res, 413, { error: "image too large" }); req.destroy(); } else chunks.push(c); });
  req.on("end", () => {
    if (n > MAX) return;
    if (!n) return json(res, 400, { error: "empty body" });
    const job = queue.then(() => recognise(Buffer.concat(chunks)));
    queue = job.catch(() => {});
    job.then(r => json(res, 200, r), e => json(res, 500, { error: String(e.message || e).slice(0, 200) }));
  });
});

if (process.argv[1] === fileURLToPath(import.meta.url)) {
  server.listen(PORT, "127.0.0.1", () => console.log(`hw2tex on http://127.0.0.1:${PORT} (model ${MODEL}, warming up)`));
  const t0 = Date.now(); model().then(() => console.log(`model loaded in ${Date.now() - t0} ms`), e => console.error("model load failed", e));
}
