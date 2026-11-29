// lab/dl.js -- model download progress + cache status for the in-browser model pages (owner 10:16Z: "show the download
// progress and size; once downloaded in the Feishu webview, is it cached next time?").
// Transformers.js (browser) stores every model file it fetches in the Cache API bucket "transformers-cache" and reads
// it from there next time.  Whether a webview KEEPS that storage across app restarts is up to the app/iOS, so we
// measure it: before loading we count which of the model's files are already in the cache, show it, and report it.
const BUCKET = "transformers-cache";

/** bytes of this model already in the browser cache: { files, bytes } (0/0 if none or no Cache API) */
export async function cachedBytes(model) {
  try {
    if (!("caches" in self) || !(await caches.has(BUCKET))) return { files: 0, bytes: 0 };
    const c = await caches.open(BUCKET); let files = 0, bytes = 0;
    for (const req of await c.keys()) {
      if (!req.url.includes("/" + model + "/")) continue;
      const r = await c.match(req); const len = +r.headers.get("content-length") || (await r.clone().blob()).size;
      files++; bytes += len;
    }
    return { files, bytes };
  } catch { return { files: 0, bytes: 0 }; }
}

/** ask the browser not to evict our storage (returns true/false/null) + overall usage */
export async function storageInfo() {
  const s = navigator.storage; if (!s) return { persisted: null };
  let persisted = await s.persisted?.().catch(() => null);
  if (!persisted) persisted = await s.persist?.().catch(() => null);
  const est = await s.estimate?.().catch(() => null);
  return { persisted: persisted ?? null, usage: est?.usage ?? null, quota: est?.quota ?? null };
}

const mb = b => (b / 1e6).toFixed(b < 1e7 ? 1 : 0) + " MB";

/** A progress box: call .cb as Transformers.js progress_callback; .finish() returns the measured summary. */
export function progressBox(host, label, before) {
  const box = document.createElement("div");
  box.style.cssText = "margin:.4rem 0;font-size:1rem";
  box.innerHTML = `<div class="dl-t"></div><div style="height:10px;border-radius:5px;background:#8883;overflow:hidden">` +
    `<i style="display:block;height:100%;width:0;background:#3b82f6;transition:width .15s"></i></div><div class="dl-s" style="opacity:.75;font-size:.9rem"></div>`;
  host.append(box);
  const [title, bar, sub] = [box.querySelector(".dl-t"), box.querySelector("i"), box.querySelector(".dl-s")];
  const files = {}, t0 = performance.now();
  const cachedNote = before.files ? `本机缓存里已有 ${before.files} 个文件、${mb(before.bytes)}，这次直接从缓存读取` : "本机还没有缓存，第一次需要下载";
  title.textContent = `${label}：准备中…`; sub.textContent = cachedNote;
  const draw = () => {
    const fs = Object.values(files), total = fs.reduce((a, f) => a + (f.total || 0), 0), got = fs.reduce((a, f) => a + (f.loaded || 0), 0);
    const pct = total ? 100 * got / total : 0, secs = (performance.now() - t0) / 1000, speed = secs > .3 ? got / secs : 0;
    bar.style.width = pct.toFixed(1) + "%";
    title.textContent = `${label}：${before.files ? "读取缓存" : "下载"} ${mb(got)} / ${total ? mb(total) : "?"}（${pct.toFixed(0)}%）` +
      (speed && pct < 100 ? ` · ${mb(speed)}/秒` : "");
  };
  return {
    cb(p) {
      if (!p.file) return;
      if (p.status === "initiate" || p.status === "download") files[p.file] ??= { loaded: 0, total: 0 };
      if (p.status === "progress") { files[p.file] = { loaded: p.loaded ?? 0, total: p.total ?? 0 }; draw(); }
      if (p.status === "done" && files[p.file]) { files[p.file].loaded = files[p.file].total; draw(); }
    },
    finish() {
      const fs = Object.values(files), bytes = fs.reduce((a, f) => a + (f.total || 0), 0), ms = Math.round(performance.now() - t0);
      bar.style.width = "100%"; bar.style.background = "#16a34a";
      title.textContent = `${label}：完成，共 ${mb(bytes)}，用时 ${(ms / 1000).toFixed(1)} 秒`;
      sub.textContent = (before.files ? `从本机缓存读取（${mb(before.bytes)}）` : `已下载并存入本机缓存`) + "，下次打开这个页面会直接用缓存。";
      return { bytes, files: fs.length, ms, from_cache: before.files > 0, cached_bytes_before: before.bytes };
    },
    fail(msg) { bar.style.background = "#dc2626"; title.textContent = `${label}：失败 ${msg}`; },
  };
}

// owner 10:25Z: "download it to the backend first -- the download never started from the devtunnel site".  The iPad
// fetched huggingface.co / jsdelivr directly (blocked or very slow from there).  Now the library, the onnxruntime wasm
// and the model files are mirrored on c16 under lab/vendor/ + lab/models/ (gitignored, fetched by
// lab/fetch-models.sh) and served same-origin through the devtunnel; the hub is only a fallback if a file is missing.
export const LIB = new URL("./vendor/transformers@3.8.1/", import.meta.url).href;
export async function loadTransformers() {
  const tf = await import(LIB + "transformers.min.js");
  tf.env.allowLocalModels = true; tf.env.localModelPath = new URL("./models/", import.meta.url).href;
  tf.env.allowRemoteModels = true;                    // fallback only: local path is tried first
  tf.env.backends.onnx.wasm.wasmPaths = LIB;          // ort-wasm-simd-threaded.jsep.{mjs,wasm} from c16 too
  tf.env.backends.onnx.wasm.numThreads = Math.max(1, Math.min(4, navigator.hardwareConcurrency || 1));
  return tf;
}
