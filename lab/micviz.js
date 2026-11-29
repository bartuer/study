// lab/micviz.js -- "is it recording?" for study pages (u4 07:30Z on poem.html: "can't tell whether it is recording").
// Same visual as asr.html (owner 07:27Z: the 64 coloured FFT bars, auto-gain so the iPad's ~-42 dBFS still moves
// them) + a dB line.  Started from the same tap as the recognizer; stop() releases the mic.
// u4 07:42Z "on the second run the Fourier wave is gone": each run built a NEW AudioContext after an await,
// i.e. outside the tap.  iOS leaves such a context 'suspended' (no samples -> flat bars) and caps live contexts.
// Now ONE context per page, created + resumed synchronously inside the tap by primeAudio(), reused every run;
// only the mic stream is re-acquired per run (and released on stop, so the iOS mic indicator goes off).
let shared = null;
export function primeAudio() {           // call FIRST thing in the click handler, before any await
  if (!shared || shared.state === "closed") shared = new (window.AudioContext || window.webkitAudioContext)();
  shared.resume();
  return shared;
}
export async function startMicViz(canvas, levelEl) {
  try {
    const ctx = primeAudio();
    const stream = await navigator.mediaDevices.getUserMedia({ audio: { echoCancellation: false, noiseSuppression: false } });
    if (ctx.state !== "running") await ctx.resume();
    const an = ctx.createAnalyser(); an.fftSize = 1024; an.smoothingTimeConstant = .25; an.minDecibels = -110; an.maxDecibels = -10;
    const fd = new Float32Array(an.frequencyBinCount), wave = new Float32Array(an.fftSize), g = canvas.getContext("2d");
    const hz = ctx.sampleRate / an.fftSize, N = 64, lo = Math.log(80), hi = Math.log(8000);
    const band = [...Array(N + 1)].map((_, i) => Math.min(fd.length - 1, Math.round(Math.exp(lo + (hi - lo) * i / N) / hz)));
    const floor = new Float32Array(N).fill(-90), ys = new Float32Array(N);
    const src = ctx.createMediaStreamSource(stream); src.connect(an);
    let gain = 25, raf = 0, peak = -100, frames = 0; const t0 = performance.now(); canvas.hidden = false;
    (function draw() {
      const w = canvas.clientWidth * devicePixelRatio, ht = canvas.clientHeight * devicePixelRatio;
      if (canvas.width !== w || canvas.height !== ht) { canvas.width = w; canvas.height = ht; }
      an.getFloatFrequencyData(fd); an.getFloatTimeDomainData(wave);
      let rms = 0; for (const v of wave) rms += v * v; rms = Math.sqrt(rms / wave.length);
      const db = rms > 0 ? 20 * Math.log10(rms) : -100; peak = Math.max(peak, db); frames++;
      let top = 0;
      for (let i = 0; i < N; i++) {
        let m = -200; for (let k = band[i]; k <= Math.max(band[i], band[i + 1] - 1); k++) m = Math.max(m, fd[k]);
        if (!isFinite(m)) m = -120;
        floor[i] = m < floor[i] ? m : floor[i] + .02 * (m - floor[i]);
        ys[i] = Math.max(0, m - floor[i]); top = Math.max(top, ys[i]);
      }
      gain = Math.max(20, top > gain ? top : gain * .985);
      g.clearRect(0, 0, w, ht); const bw = w / N;
      for (let i = 0; i < N; i++) {
        const v = Math.min(1, ys[i] / gain), bh = Math.max(2, v * ht);
        g.fillStyle = `hsl(${220 - 180 * v},90%,${45 + 20 * v}%)`; g.fillRect(i * bw + 1, ht - bh, bw - 2, bh);
      }
      if (levelEl) levelEl.textContent = db > -55 ? `🎙️ 正在录音 · ${db.toFixed(0)} dB` : `🎙️ 麦克风已打开 · 安静（${db.toFixed(0)} dB）`;
      raf = requestAnimationFrame(draw);
    })();
    return { peak: () => peak, fps: () => Math.round(frames / ((performance.now() - t0) / 1000)), state: () => ctx.state,
      stop() { cancelAnimationFrame(raf); src.disconnect(); stream.getTracks().forEach(t => t.stop()); canvas.hidden = true; if (levelEl) levelEl.textContent = ""; } };
  } catch (error) {
    if (levelEl) levelEl.textContent = `无法显示声谱（${error.name}），识别照常进行。`;
    return { peak: () => null, fps: () => null, state: () => shared?.state, stop() {}, error: error.name };
  }
}
