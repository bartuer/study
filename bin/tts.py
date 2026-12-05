#!/usr/bin/env python3
"""Prerender Chinese (or mixed zh/en) speech on c16 (owner 2026-11-29T11:46Z, voice plan part 2).

iOS web pages only get the compact system voices, so text the backend authors (lessons, read-aloud passages,
listening items) is synthesized HERE with Kokoro v1.1-zh (sherpa-onnx, 103 speakers) and the page plays files.

    tts.py OUT_DIR --text "<Chinese text, several sentences>" [--sid 3] [--speed 1.0]
    tts.py OUT_DIR --file passage.txt
    tts.py --lines lines.json [--sid 3]     # one clip per line into lab/tts/<sha1(text)[:16]>.mp3|.wav (page lookup by text)

Writes OUT_DIR/NN.wav per sentence + OUT_DIR/manifest.json [{i, text, file, seconds}].  The model lives in the
gitignored lab/models/sherpa/kokoro-multi-lang-v1_1 (lab/fetch-models.sh); runs in /tmp/tts-venv (pip sherpa-onnx).
"""
import argparse, hashlib, json, os, re, subprocess, sys, time, wave
from pathlib import Path
import sherpa_onnx

ROOT = Path(__file__).resolve().parents[1]
M = ROOT / "lab/models/sherpa/kokoro-multi-lang-v1_1"
# English is NOT rendered here: the sherpa lexicon path silently skips out-of-vocabulary words (MEASURED 14:41Z:
# 'triangles', 'depends', 'directions' dropped).  English clips come from bin/tts-en.cjs (kokoro-js, full espeak G2P,
# the same engine/voice as lab/kokoro.html) into the same lab/tts/<sha1>.m4a + index.json contract.


def engine(threads=4):
    cfg = sherpa_onnx.OfflineTtsConfig(model=sherpa_onnx.OfflineTtsModelConfig(
        kokoro=sherpa_onnx.OfflineTtsKokoroModelConfig(
            model=str(M / "model.onnx"), voices=str(M / "voices.bin"), tokens=str(M / "tokens.txt"),
            data_dir=str(M / "espeak-ng-data"), dict_dir=str(M / "dict"),
            lexicon=f"{M}/lexicon-us-en.txt,{M}/lexicon-zh.txt"),
        num_threads=threads, provider="cpu"),
        rule_fsts=f"{M}/phone-zh.fst,{M}/date-zh.fst,{M}/number-zh.fst", max_num_sentences=1)
    if not cfg.validate():
        raise SystemExit("tts: bad config / model missing: " + str(M))
    return sherpa_onnx.OfflineTts(cfg)


def sentences(text):
    return [s.strip() for s in re.findall(r"[^。！？；!?;\n]+[。！？；!?;]*[”’」』]?", text) if s.strip()]


def key(text):
    """file key a page computes too: sha1 of the exact UTF-8 line, first 16 hex chars"""
    return hashlib.sha1(text.encode("utf-8")).hexdigest()[:16]


def write_wav(path, audio):
    with wave.open(str(path), "wb") as w:
        w.setnchannels(1); w.setsampwidth(2); w.setframerate(audio.sample_rate)
        w.writeframes(b"".join(int(max(-1, min(1, x)) * 32767).to_bytes(2, "little", signed=True) for x in audio.samples))


ALI_URL = "https://token-plan.cn-beijing.maas.aliyuncs.com/api/v1/services/audio/tts/SpeechSynthesizer"
ALI_MODEL, ALI_VOICE = "qwen-audio-3.0-tts-plus", "longanhuan_v3.6"


def ali_key():
    """the owner's Aliyun Token Plan key (owner 15:08Z 'API key saved on c16'): study/.api_key/ali.md, gitignored, 0600.
    Never printed.  Works only against the token-plan endpoint (MEASURED 15:11Z: dashscope.aliyuncs.com -> 401), but from
    ANY box: owner 11-30 04:02Z "the key is gitignored and safe, copy it to all machines" -> copied over ssh stdin to the
    30 reachable boxes' study clones (0600, ignored, sha-checked); MEASURED 04:15Z c00/cj05/c14 synth in 1.9-2.4 s."""
    L = [l.strip() for l in (ROOT / ".api_key/ali.md").read_text().splitlines() if l.strip()]
    return L[L.index("key:") + 1]


ALI_PAYG_URL = "https://dashscope.aliyuncs.com/api/v1/services/audio/tts/SpeechSynthesizer"


def ali_payg_key():
    """pay-as-you-go Bailian key (owner 12-05 12:22Z: the token-plan quota is too small; chathook
    .github/REPL/fix.archive/aliyun.tts.payg.md + aliyun_tts_payg.sh install) -> None until the owner installs it."""
    f = ROOT / ".api_key/ali_payg.md"
    if not f.exists(): return None
    L = [l.strip() for l in f.read_text().splitlines() if l.strip()]
    return L[L.index("key:") + 1]


def ali_tts(text, voice=ALI_VOICE, k=None):
    """pay-as-you-go key first (no monthly cap), then the token-plan key."""
    pk = ali_payg_key()
    if pk:
        try:
            return _ali_tts(text, voice, pk, ALI_PAYG_URL)
        except Exception as e:
            print(f"tts: aliyun pay-as-you-go failed ({str(e)[:80]}), trying the token plan", file=sys.stderr)
    return _ali_tts(text, voice, k, ALI_URL)


def _ali_tts(text, voice=ALI_VOICE, k=None, url=ALI_URL):
    """owner 15:18Z (translated) 'female voice G sounds best' (G = longanhuan_v3.6, Aliyun qwen-audio-3.0-tts-plus): -> mp3 bytes.
    MEASURED 15:11-15:14Z: 56-185 chars in 3.8-7.5 s (API + OSS download); ASR round-trip CER 0.08 on the poem
    explanation (Kokoro 0.22).  Only text the brain authors goes here -- never student data."""
    import urllib.request
    body = json.dumps({"model": ALI_MODEL, "input": {"text": text, "voice": voice, "format": "mp3", "sample_rate": 24000}}).encode()
    req = urllib.request.Request(url, body, {"Authorization": "Bearer " + (k or ali_key()), "Content-Type": "application/json"})
    r = json.load(urllib.request.urlopen(req, timeout=120))
    if "output" not in r:
        raise RuntimeError(f"tts: aliyun {r.get('code')} {r.get('message')}")
    return urllib.request.urlopen(r["output"]["audio"]["url"], timeout=60).read()   # OSS link expires -> download now


EDGE_VOICE = "zh-CN-XiaoxiaoNeural"


def edge_tts_bytes(text, voice=EDGE_VOICE, rate="+0%"):
    """Microsoft Edge neural voice via the edge-tts package (/tmp/tts-venv, pip edge-tts) -> mp3 bytes.  Owner 12-05 12:12Z
    (translated) 'the voice quality must improve' on lab/geo.html while the Aliyun token plan is 429 until 12-29: a neural
    zh voice that also reads embedded English terms (S2, Elasticsearch) that Kokoro's lexicon drops."""
    import asyncio, edge_tts
    async def go():
        buf = bytearray()
        async for ch in edge_tts.Communicate(text, voice, rate=rate).stream():
            if ch["type"] == "audio": buf += ch["data"]
        return bytes(buf)
    for t in range(3):
        try:
            b = asyncio.run(go())
            if b: return b
        except Exception as e:
            err = e
        time.sleep(2 + 3 * t)
    raise RuntimeError(f"edge-tts failed: {err if 'err' in dir() else 'empty audio'}")


def lines_mode_ali(lines, voice=ALI_VOICE, jobs=1, engine="ali"):
    """same lab/tts/<sha1>.m4a + index.json contract as lines_mode; engine recorded per clip.  --jobs N renders N clips at
    once (MEASURED 02:31Z: 1 -> 18 clips/min, 6 -> 90 clips/min, p50 3.5 s per clip either way); the index is re-read and
    written once at the end, so run one tts.py at a time (two writers lose entries -- seen 00:40Z)."""
    from concurrent.futures import ThreadPoolExecutor
    out = Path(os.environ.get("TTS_OUT") or ROOT / "lab/tts"); out.mkdir(parents=True, exist_ok=True)   # TTS_OUT = staging dir
    idx_f = out / "index.json"; idx = json.loads(idx_f.read_text()) if idx_f.exists() else {}
    if engine == "edge":
        voice = voice if voice != ALI_VOICE else EDGE_VOICE
        k_ali, t0, eng = None, time.time(), f"edge:{voice}"
    else:
        k_ali, t0, eng = ali_key(), time.time(), f"aliyun:{ALI_MODEL}:{voice}"
    todo = list(dict.fromkeys(l for l in lines if not ((out / f"{key(l)}.m4a").exists() and idx.get(key(l), {}).get("engine") == eng)))

    def one(line):
        k = key(line); dst = out / f"{k}.m4a"; tmp = out / f"{k}.mp3"
        if dst.exists() and engine != "edge":   # a crashed earlier run may have left the clip without its index row: index it, do not re-synthesise
            d = float(subprocess.run(["ffprobe", "-v", "error", "-show_entries", "format=duration", "-of", "csv=p=0", str(dst)],
                                     capture_output=True, text=True).stdout.strip() or 0)
            return k, {"text": line, "engine": eng, "lang": "zh", "seconds": round(d, 2)}
        try:
            tmp.write_bytes(edge_tts_bytes(line, voice) if engine == "edge" else ali_tts(line, voice, k_ali))
        except Exception as e:   # MEASURED 11-30 08:05Z: one bad line ("]") -> HTTP 400 killed a 2046-line run and its index write
            print(f"tts: skip {line[:40]!r}: {str(e)[:80]}", file=sys.stderr); return None
        subprocess.run(["ffmpeg", "-loglevel", "error", "-y", "-i", str(tmp), "-c:a", "aac", "-b:a", "64k", str(dst)], check=True)
        tmp.unlink()
        d = float(subprocess.run(["ffprobe", "-v", "error", "-show_entries", "format=duration", "-of", "csv=p=0", str(dst)],
                                 capture_output=True, text=True).stdout.strip() or 0)
        return k, {"text": line, "engine": eng, "lang": "zh", "seconds": round(d, 2)}

    with ThreadPoolExecutor(max(1, jobs)) as ex:
        res = [r for r in ex.map(one, todo) if r]
    idx = json.loads(idx_f.read_text()) if idx_f.exists() else {}
    idx.update(res)
    idx_f.write_text(json.dumps(idx, ensure_ascii=False, indent=1) + "\n")
    secs = sum(v["seconds"] for _, v in res)
    print(f"tts: {len(res)} new {engine} clips ({secs:.1f} s audio) in {time.time() - t0:.1f} s, jobs {jobs}; index {len(idx)} -> {out}")


def lines_mode(lines, sid, speed):
    """one clip per line -> lab/tts/<key>.m4a (AAC, ~10x smaller than wav; plays in iOS WebKit) + index.json"""
    out = Path(os.environ.get("TTS_OUT") or ROOT / "lab/tts"); out.mkdir(parents=True, exist_ok=True)   # TTS_OUT = staging dir
    idx_f = out / "index.json"; idx = json.loads(idx_f.read_text()) if idx_f.exists() else {}
    tts, t0, n, secs = None, time.time(), 0, 0.0
    for line in lines:
        k = key(line); dst = out / f"{k}.m4a"
        if dst.exists() and idx.get(k, {}).get("sid") == sid: continue
        tts = tts or engine()
        audio = tts.generate(line, sid=sid, speed=speed); tmp = out / f"{k}.wav"; write_wav(tmp, audio)
        subprocess.run(["ffmpeg", "-loglevel", "error", "-y", "-i", str(tmp), "-c:a", "aac", "-b:a", "64k", str(dst)], check=True)
        tmp.unlink(); d = round(len(audio.samples) / audio.sample_rate, 2)
        idx[k] = {"text": line, "sid": sid, "speed": speed, "lang": "zh", "seconds": d}; n += 1; secs += d
    idx_f.write_text(json.dumps(idx, ensure_ascii=False, indent=1) + "\n")
    print(f"tts: {n} new clips ({secs:.1f} s audio) in {time.time() - t0:.1f} s; index {len(idx)} -> {out}")


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("out", type=Path, nargs="?")
    g = ap.add_mutually_exclusive_group(required=True)
    g.add_argument("--text"); g.add_argument("--file", type=Path); g.add_argument("--lines", type=Path)
    ap.add_argument("--jobs", type=int, default=1, help="ali: clips rendered at once (6 -> ~90 clips/min)")
    ap.add_argument("--engine", choices=["ali", "kokoro", "edge"], default="ali",
                    help="ali = Aliyun qwen-audio-3.0-tts-plus longanhuan_v3.6 (owner 15:18Z pick, default); kokoro = local Kokoro v1.1-zh; edge = Microsoft Edge neural zh-CN-XiaoxiaoNeural (owner 12-05 12:12Z voice quality, Aliyun 429)")
    ap.add_argument("--voice", default=ALI_VOICE)
    ap.add_argument("--sid", type=int, default=4, help="speaker id: 3-57 zh female, 58-102 zh male (default 4 = zf_002: lowest ASR round-trip error of 10 tried, 11:58Z)")
    ap.add_argument("--speed", type=float, default=1.0)
    a = ap.parse_args()
    if a.lines:
        L = json.loads(a.lines.read_text(encoding="utf-8"))
        return lines_mode_ali(L, a.voice, a.jobs, a.engine) if a.engine in ("ali", "edge") else lines_mode(L, a.sid, a.speed)
    text = a.text if a.text is not None else a.file.read_text(encoding="utf-8")
    a.out.mkdir(parents=True, exist_ok=True)
    tts, man, t0 = engine(), [], time.time()
    for i, s in enumerate(sentences(text)):
        audio = tts.generate(s, sid=a.sid, speed=a.speed)
        f = a.out / f"{i:02d}.wav"; write_wav(f, audio)
        man.append({"i": i, "text": s, "file": f.name, "seconds": round(len(audio.samples) / audio.sample_rate, 2)})
    (a.out / "manifest.json").write_text(json.dumps({"sid": a.sid, "speed": a.speed, "items": man}, ensure_ascii=False, indent=1) + "\n")
    print(f"tts: {len(man)} sentences, {sum(m['seconds'] for m in man):.1f} s audio in {time.time() - t0:.1f} s -> {a.out}")


if __name__ == "__main__":
    sys.exit(main())
