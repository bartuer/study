// lab/loadbar.js -- a loading progress bar for the big model scenes (owner 11-30 07:29Z, translated: "probably the
// models are big and take long to load; for the larger model scenes can we add a loading progress bar").
//
//   import { loadBar, fetchText, trackManager } from "./loadbar.js";
//   const bar = loadBar(document.querySelector(".stage"));      // overlay inside the stage box
//   trackManager(THREE.DefaultLoadingManager, bar, 0, .9);      // GLB/texture files -> 0..90 %
//   const txt = await fetchText("lego/farm.mpd", f => bar.set(f * .85, "下载乐高零件"));   // bytes -> 0..85 %
//   bar.set(.9, "搭建场景"); ... bar.done();
// Byte progress: the server gzips text, so Content-Length is the compressed size while the stream yields decoded bytes;
// lab/serve.py therefore sends X-Raw-Length (the file size on disk) and fetchText divides by that.
// Style lives in cards.css (.loadbar) so a static copy in the page HTML is visible before any module has loaded.

const MARKUP = '<div class="box"><div class="msg"></div><div class="track"><div class="fill"></div></div><div class="pct"></div></div>';

export function loadBar(host, label = "加载中") {
  // the page may already carry the bar in its static HTML (so it shows while three.js itself downloads): adopt it
  let el = host.querySelector(".loadbar");
  if (!el) { el = document.createElement("div"); el.className = "loadbar"; el.innerHTML = MARKUP; host.append(el); }
  if (getComputedStyle(host).position === "static") host.style.position = "relative";
  const t0 = performance.now();
  let shown = 0;
  const bar = {
    set(frac, msg) {
      shown = Math.max(shown, Math.min(1, frac));                 // never moves backwards
      el.querySelector(".fill").style.width = (shown * 100).toFixed(1) + "%";
      el.querySelector(".pct").textContent = Math.round(shown * 100) + "%";
      if (msg) el.querySelector(".msg").textContent = msg;
    },
    done() { bar.set(1); window.__loadbar = { ms: Math.round(performance.now() - t0) }; el.style.opacity = 0; setTimeout(() => el.remove(), 320); },
    fail(msg) { el.querySelector(".msg").textContent = msg || "加载失败，请刷新"; },
  };
  bar.set(0, label);
  return bar;
}

// fetch a text file, reporting decoded-byte progress 0..1 (needs X-Raw-Length, else falls back to Content-Length)
export async function fetchText(url, onFrac) {
  const r = await fetch(url); if (!r.ok) throw new Error(url + " " + r.status);
  const total = +(r.headers.get("X-Raw-Length") || r.headers.get("Content-Length") || 0);
  if (!r.body || !total) { const t = await r.text(); onFrac?.(1); return t; }
  const rd = r.body.getReader(), parts = []; let got = 0;
  for (;;) { const { done, value } = await rd.read(); if (done) break; parts.push(value); got += value.length; onFrac?.(Math.min(1, got / total)); }
  const all = new Uint8Array(got); let o = 0; for (const p of parts) { all.set(p, o); o += p.length; }
  return new TextDecoder().decode(all);
}

// three.js LoadingManager (files counted as they are discovered) -> bar range [a, b]
export function trackManager(mgr, bar, a = 0, b = 1, msg = "加载模型") {
  mgr.onProgress = (url, loaded, total) => bar.set(a + (b - a) * loaded / Math.max(total, 1), `${msg} ${loaded}/${total}`);
}
