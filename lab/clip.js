// lab/clip.js -- play c16-prerendered speech for a line of text, else fall back to the device voice (owner 11:46Z, voice
// plan part 2: iOS web pages only get compact system voices, so lines the backend authors are synthesized on c16 by
// bin/tts.py with Kokoro v1.1-zh and saved as lab/tts/<sha1(text)[:16]>.m4a; index.json lists them).
// Classic script; sets window.clip = { has(text), play(text, {rate, onstart}) -> Promise<"clip"|"tts"|"none">, stop(), unlock() }.
(function () {
  const BASE = new URL("tts/", document.currentScript.src).href;
  let index = null, audio = null, ctx = null;
  // plan 05 D.2: index.json is 2.8 MB (574 KB gzipped, 16.7k rows) -- 73 % of a card page's bytes, fetched before the
  // first word could play.  play() no longer needs it: it asks for <sha1>.m4a directly and falls back only on an error
  // (404 = no clip).  The index is loaded lazily, only by has() / audit() / preload() (check tools, lesson pages).
  let readyP = null;
  const loadIndex = () => readyP ||= fetch(BASE + "index.json", { cache: "no-cache" }).then(r => r.ok ? r.json() : {}).then(j => { index = j; }).catch(() => { index = {}; });
  const ready = { then: (a, b) => loadIndex().then(a, b) };   // thenable: "await clip.ready" still works
  async function key(text) {
    const d = await crypto.subtle.digest("SHA-1", new TextEncoder().encode(text));
    return [...new Uint8Array(d)].map(b => b.toString(16).padStart(2, "0")).join("").slice(0, 16);
  }
  function stop() { if (audio) { audio.onended = audio.onerror = null; audio.pause(); audio = null; } window.speechSynthesis?.cancel(); }
  async function has(text) { await loadIndex(); return !!index[await key(text)]; }
  // iOS: the first play() must come from a tap -> call clip.unlock() inside the click handler
  function unlock() { try { const a = new Audio(); a.muted = true; a.play().catch(() => {}); } catch {} }
  // owner 11-30 08:46Z (translated): "the pronunciation is not timely".  MEASURED in lab/reports (Lark iPad 08:34-08:36):
  // fridge / cupboard / the Chinese word for fridge reported as device fallbacks in the same second although all three HAVE clips.  Cause: a
  // new play() called stop() -> pause() on the previous Audio -> iOS rejects that one's pending play() with AbortError ->
  // the old .catch spoke the OLD word with the device voice, late and on top of the new clip.  Now every play() gets a
  // sequence number; a superseded play resolves "stopped" and never falls back.  Clips of a page can be warmed with
  // clip.preload([...]) so the first tap does not wait for the tunnel.
  let seq = 0; const warm = new Map();
  function preload(texts) { (async () => { for (const t of texts) { const k = await key(t); if (!warm.has(k)) {
    const a = new Audio(); a.preload = "auto"; a.src = BASE + k + ".m4a"; warm.set(k, a); } } })(); }
  // owner 11-30 09:34Z (translated): "from now on, when generating word cards, always check the audio is ready".
  // clip.audit(texts) -> the texts that have NO prerendered clip; lab/check_audio.cjs calls it for every page.
  async function audit(texts) { await loadIndex(); const miss = []; for (const t of texts) if (t && !index[await key(t)]) miss.push(t); return miss; }
  async function play(text, { rate = 1, onstart = null, voice = null } = {}) {
    const my = ++seq; stop(); const k = await key(text);
    if (my !== seq) return "stopped";
    if (!index || index[k]) {            // no index loaded = just try the clip; a 404 lands in onerror -> fallback
      return new Promise(res => {
        const a = audio = warm.get(k) || new Audio(BASE + k + ".m4a"); warm.delete(k);
        a.currentTime = 0; a.playbackRate = rate; a.preservesPitch = true;
        const gone = () => my !== seq || audio !== a;
        a.onplaying = () => { if (!gone()) onstart?.(); a.onplaying = null; };
        a.onended = () => res("clip");
        a.onerror = () => res(gone() ? "stopped" : fallback(text, rate, onstart, voice));
        a.play().catch(e => res(gone() || e?.name === "AbortError" ? "stopped" : fallback(text, rate, onstart, voice)));
      });
    }
    return fallback(text, rate, onstart, voice);
  }
  // owner 11-30 04:04Z (translated): "the generated voice of the English example sentences is too quiet" -- MEASURED: the
  // prerendered clips are -22.6 LUFS like every other clip; the quiet voice was the DEVICE fallback for texts that had
  // no clip yet.  So the fallback speaks at full volume and reports itself (kind=tts_fallback, once per text per page)
  // so a missing clip shows up in lab/reports instead of as "quiet audio" on the iPad.
  const reported = new Set();
  function report(text, lang) {
    if (reported.has(text)) return; reported.add(text);
    try { const body = JSON.stringify({ kind: "tts_fallback", page: location.pathname, text: text.slice(0, 120), lang, timestamp: new Date().toISOString() });
      navigator.sendBeacon ? navigator.sendBeacon("/report", new Blob([body], { type: "application/json" })) : fetch("/report", { method: "POST", body, headers: { "Content-Type": "application/json" } }); } catch {}
  }
  function fallback(text, rate, onstart, voice) {
    report(text, voice?.lang || "zh-CN");
    if (!window.speechSynthesis) return Promise.resolve("none");
    return new Promise(res => {
      const u = new SpeechSynthesisUtterance(text); u.lang = voice?.lang || "zh-CN"; if (voice && voice.voiceURI) try { u.voice = voice; } catch {}   // {lang} alone = language hint
      u.rate = rate; u.volume = 1;
      u.onstart = () => onstart?.(); u.onend = () => res("tts"); u.onerror = () => res("tts"); speechSynthesis.speak(u);
    });
  }
  // setRate(r): change the speed of the clip that is playing now (lab/geo.html speed button, owner 12-05 12:19Z)
  function setRate(r) { if (audio) { audio.playbackRate = r; audio.preservesPitch = true; } }
  window.clip = { has, play, stop, unlock, ready, preload, audit, setRate };
})();
