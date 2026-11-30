// bin/tts-en.cjs -- prerender ENGLISH lines on c16 with the same engine + voice as lab/kokoro.html (owner 14:35Z: "the
// English voice is too poor -- redo it with our local model's good voice").  kokoro-js 1.2.1 (full espeak-ng G2P, so no
// word is dropped -- the sherpa lexicon path skipped 'triangles', 'depends', 'directions', measured 14:41Z), Kokoro-82M
// q8, voice af_heart, run in headless Chromium against the lab server.  Output: the same contract as bin/tts.py --
// lab/tts/<sha1(text)[:16]>.m4a + an index.json entry {text, voice, lang:"en", seconds}; lab/clip.js plays them.
// usage: node bin/tts-en.cjs LINES.json [--voice af_heart] [--base http://127.0.0.1:8088]   (needs playwright-core)
const { chromium } = require(process.env.PLAYWRIGHT_CORE || 'playwright-core');
const fs = require('fs'), path = require('path'), crypto = require('crypto'), { execFileSync } = require('child_process');
const arg = (n, d) => { const i = process.argv.indexOf(n); return i > 0 ? process.argv[i + 1] : d; };
(async () => {
  const lines = JSON.parse(fs.readFileSync(process.argv[2], 'utf8')), voice = arg('--voice', 'af_heart'), base = arg('--base', 'http://127.0.0.1:8088');
  const out = process.env.TTS_OUT || path.join(__dirname, '..', 'lab', 'tts'); fs.mkdirSync(out, { recursive: true });   // TTS_OUT = staging dir
  const idxF = path.join(out, 'index.json'), idx = fs.existsSync(idxF) ? JSON.parse(fs.readFileSync(idxF, 'utf8')) : {};
  const key = t => crypto.createHash('sha1').update(t, 'utf8').digest('hex').slice(0, 16);
  const todo = lines.filter(t => !(idx[key(t)]?.voice === voice && (fs.existsSync(path.join(out, key(t) + '.m4a')) || fs.existsSync(path.join(out, key(t) + '.wav')))));
  if (!todo.length) { console.log('tts-en: nothing to do'); return; }
  const b = await chromium.launch(process.env.CHROMIUM ? { executablePath: process.env.CHROMIUM } : {});
  const p = await b.newPage(); await p.goto(base + '/lab/kokoro.html', { waitUntil: 'networkidle' });
  const t0 = Date.now(); let secs = 0;
  await p.evaluate(async () => { const kk = await import('./vendor/kokoro-js@1.2.1/kokoro.web.js');
    kk.env.wasmPaths = new URL('./vendor/transformers@3.5.1/', location.href).href;
    window.__tts = await kk.KokoroTTS.from_pretrained('onnx-community/Kokoro-82M-v1.0-ONNX', { dtype: 'q8', device: 'wasm' }); });
  for (const t of todo) {
    const { pcm, sr } = await p.evaluate(async ([t, v]) => { const a = await window.__tts.generate(t, { voice: v });
      return { pcm: Array.from(a.audio), sr: a.sampling_rate }; }, [t, voice]);
    const k = key(t), wav = path.join(out, k + '.wav'), buf = Buffer.alloc(44 + pcm.length * 2);
    buf.write('RIFF', 0); buf.writeUInt32LE(36 + pcm.length * 2, 4); buf.write('WAVEfmt ', 8); buf.writeUInt32LE(16, 16);
    buf.writeUInt16LE(1, 20); buf.writeUInt16LE(1, 22); buf.writeUInt32LE(sr, 24); buf.writeUInt32LE(sr * 2, 28);
    buf.writeUInt16LE(2, 32); buf.writeUInt16LE(16, 34); buf.write('data', 36); buf.writeUInt32LE(pcm.length * 2, 40);
    pcm.forEach((x, i) => buf.writeInt16LE(Math.round(Math.max(-1, Math.min(1, x)) * 32767), 44 + i * 2));
    fs.writeFileSync(wav, buf);
    // TTS_EN_WAV=1 (a fleet box without ffmpeg, plan 05 C.5): keep the wav; bin/ttsmerge.py encodes it on c16
    if (!process.env.TTS_EN_WAV) { execFileSync('ffmpeg', ['-loglevel', 'error', '-y', '-i', wav, '-c:a', 'aac', '-b:a', '64k', path.join(out, k + '.m4a')]); fs.unlinkSync(wav); }
    const d = +(pcm.length / sr).toFixed(2); secs += d; idx[k] = { text: t, voice, lang: 'en', engine: 'kokoro-js q8', seconds: d };
    if (Object.keys(idx).length % 20 === 0) fs.writeFileSync(idxF, JSON.stringify(idx, null, 1) + '\n');   // keep progress if killed
  }
  fs.writeFileSync(idxF, JSON.stringify(idx, null, 1) + '\n'); await b.close();
  console.log(`tts-en: ${todo.length} clips (${secs.toFixed(1)} s audio) in ${((Date.now() - t0) / 1000).toFixed(1)} s; index ${Object.keys(idx).length} -> ${out}`);
})().catch(e => { console.error('tts-en:', e.message); process.exit(1); });
