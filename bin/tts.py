#!/usr/bin/env python3
"""Prerender Chinese (or mixed zh/en) speech on c16 (owner 2026-11-29T11:46Z, voice plan part 2).

iOS web pages only get the compact system voices, so text the backend authors (lessons, read-aloud passages,
listening items) is synthesized HERE with Kokoro v1.1-zh (sherpa-onnx, 103 speakers) and the page plays files.

    tts.py OUT_DIR --text "一段中文。第二句。" [--sid 3] [--speed 1.0]
    tts.py OUT_DIR --file passage.txt
    tts.py --lines lines.json [--sid 3]     # one clip per line into lab/tts/<sha1(text)[:16]>.mp3|.wav (page lookup by text)

Writes OUT_DIR/NN.wav per sentence + OUT_DIR/manifest.json [{i, text, file, seconds}].  The model lives in the
gitignored lab/models/sherpa/kokoro-multi-lang-v1_1 (lab/fetch-models.sh); runs in /tmp/tts-venv (pip sherpa-onnx).
"""
import argparse, hashlib, json, re, subprocess, sys, time, wave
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


def lines_mode(lines, sid, speed):
    """one clip per line -> lab/tts/<key>.m4a (AAC, ~10x smaller than wav; plays in iOS WebKit) + index.json"""
    out = ROOT / "lab/tts"; out.mkdir(parents=True, exist_ok=True)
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
    ap.add_argument("--sid", type=int, default=4, help="speaker id: 3-57 zh female, 58-102 zh male (default 4 = zf_002: lowest ASR round-trip error of 10 tried, 11:58Z)")
    ap.add_argument("--speed", type=float, default=1.0)
    a = ap.parse_args()
    if a.lines:
        return lines_mode(json.loads(a.lines.read_text(encoding="utf-8")), a.sid, a.speed)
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
