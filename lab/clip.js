// lab/clip.js -- play c16-prerendered speech for a line of text, else fall back to the device voice (owner 11:46Z, voice
// plan part 2: iOS web pages only get compact system voices, so lines the backend authors are synthesized on c16 by
// bin/tts.py with Kokoro v1.1-zh and saved as lab/tts/<sha1(text)[:16]>.m4a; index.json lists them).
// Classic script; sets window.clip = { has(text), play(text, {rate, onstart}) -> Promise<"clip"|"tts"|"none">, stop(), unlock() }.
(function () {
  const BASE = new URL("tts/", document.currentScript.src).href;
  let index = null, audio = null, ctx = null;
  const ready = fetch(BASE + "index.json", { cache: "no-cache" }).then(r => r.ok ? r.json() : {}).then(j => { index = j; }).catch(() => { index = {}; });
  async function key(text) {
    const d = await crypto.subtle.digest("SHA-1", new TextEncoder().encode(text));
    return [...new Uint8Array(d)].map(b => b.toString(16).padStart(2, "0")).join("").slice(0, 16);
  }
  function stop() { if (audio) { audio.onended = audio.onerror = null; audio.pause(); audio = null; } window.speechSynthesis?.cancel(); }
  async function has(text) { await ready; return !!index[await key(text)]; }
  // iOS: the first play() must come from a tap -> call clip.unlock() inside the click handler
  function unlock() { try { const a = new Audio(); a.muted = true; a.play().catch(() => {}); } catch {} }
  async function play(text, { rate = 1, onstart = null, voice = null } = {}) {
    stop(); await ready; const k = await key(text);
    if (index[k]) {
      return new Promise(res => {
        audio = new Audio(BASE + k + ".m4a"); audio.playbackRate = rate; audio.preservesPitch = true;
        audio.onplaying = () => { onstart?.(); audio && (audio.onplaying = null); };
        audio.onended = () => res("clip"); audio.onerror = () => res(fallback(text, rate, onstart, voice));
        audio.play().catch(() => res(fallback(text, rate, onstart, voice)));
      });
    }
    return fallback(text, rate, onstart, voice);
  }
  function fallback(text, rate, onstart, voice) {
    if (!window.speechSynthesis) return Promise.resolve("none");
    return new Promise(res => {
      const u = new SpeechSynthesisUtterance(text); u.lang = voice?.lang || "zh-CN"; if (voice && voice.voiceURI) try { u.voice = voice; } catch {}   // {lang} alone = language hint
      u.rate = rate;
      u.onstart = () => onstart?.(); u.onend = () => res("tts"); u.onerror = () => res("tts"); speechSynthesis.speak(u);
    });
  }
  window.clip = { has, play, stop, unlock, ready };
})();
