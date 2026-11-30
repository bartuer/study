#!/usr/bin/env python3
"""Render English lines (Kokoro, bin/tts-en.cjs) on idle fleet boxes and merge them on c16 (plan 05 C.5).

    python3 bin/ttsfan.py LINES.json [--boxes c03,c05,...] [--per 2]   # -> staged wavs pulled to run/decks/en-fan/<box>/
    python3 bin/ttsfan.py --merge DIR [DIR ...]                         # encode wav -> m4a, copy, ONE index.json write

MEASURED 2026-11-30T15:3xZ: Kokoro in headless Chromium is CPU-bound (~5 clips/min per worker on a loaded c16), so the
2176 missing English lines of the full bank would take ~90 min on c16 alone.  The odsp boxes (32 cores) run the same
page from a bundle (lab/kokoro.html + vendor kokoro-js/transformers + the Kokoro-82M q8 model + bin/tts-en.cjs +
playwright-core) unpacked in /tmp and served by `python3 -m http.server` on 127.0.0.1; TTS_EN_WAV=1 keeps wavs because
the boxes have no ffmpeg.  The single lab/tts/index.json writer stays on c16 (--merge).
"""
import argparse
import hashlib
import json
import shutil
import subprocess
import sys
import time
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
FAN = ROOT / "run/decks/en-fan"
BUNDLE = Path("/tmp/kbundle")
SSH = ["ssh", "-o", "BatchMode=yes", "-o", "ConnectTimeout=15"]


def sh(box, cmd, inp=None, timeout=7200):
    return subprocess.run(SSH + [f"{box}wsl", cmd], input=inp, capture_output=True, timeout=timeout,
                          text=isinstance(inp, str) or inp is None)


def bundle():
    if (BUNDLE / "k.tgz").exists():
        return
    BUNDLE.mkdir(parents=True, exist_ok=True)
    subprocess.run(["tar", "-C", str(ROOT), "-czf", str(BUNDLE / "k.tgz"), "lab/kokoro.html", "lab/dl.js", "lab/boot.js",
                    "lab/cards.css", "lab/icons.css", "lab/icons.woff2", "lab/vendor/kokoro-js@1.2.1",
                    "lab/vendor/transformers@3.5.1", "lab/models/onnx-community/Kokoro-82M-v1.0-ONNX", "bin/tts-en.cjs"], check=True)
    subprocess.run(["tar", "-C", "/tmp", "-czf", str(BUNDLE / "pw.tgz"), "node_modules/playwright-core"], check=True)


def run_box(box, lines, per, port):
    t0 = time.time()
    for f in ("k.tgz", "pw.tgz"):
        subprocess.run(SSH + [f"{box}wsl", f"mkdir -p /tmp/kfan && cat > /tmp/kfan/{f}"], stdin=open(BUNDLE / f, "rb"), check=True, timeout=600)
    parts = [lines[i::per] for i in range(per)]
    sh(box, "cd /tmp/kfan && tar xzf k.tgz && tar xzf pw.tgz && rm -rf out-* && mkdir -p out")
    for i, p in enumerate(parts):
        sh(box, f"cat > /tmp/kfan/lines{i}.json", json.dumps(p, ensure_ascii=False))
    chrome = "$(ls -d ~/.cache/ms-playwright/chromium_headless_shell-1228/*/chrome-headless-shell)"
    # MEASURED 15:52Z: "a && b && (w0) & (w1) & wait" started ONLY w0 (the && chain binds the first & only) -> one line each
    workers = "\n".join(f"TTS_EN_WAV=1 TTS_OUT=/tmp/kfan/out-{i} PLAYWRIGHT_CORE=/tmp/kfan/node_modules/playwright-core "
                        f"CHROMIUM={chrome} node bin/tts-en.cjs lines{i}.json --base http://127.0.0.1:{port} > w{i}.log 2>&1 & pids=\"$pids $!\""
                        for i in range(per))
    cmd = (f"cd /tmp/kfan || exit 1\npython3 -m http.server {port} --bind 127.0.0.1 >/dev/null 2>&1 &\nsrv=$!\nsleep 1\n"
           f"pids=\n{workers}\nwait $pids\nkill $srv\ntail -n1 w*.log")
    r = sh(box, cmd)
    dst = FAN / box; dst.mkdir(parents=True, exist_ok=True)
    for i in range(per):
        tar = subprocess.run(SSH + [f"{box}wsl", f"tar -C /tmp/kfan/out-{i} -cf - ."], capture_output=True, timeout=1200)
        d = dst / f"out-{i}"; d.mkdir(exist_ok=True)
        subprocess.run(["tar", "-C", str(d), "-xf", "-"], input=tar.stdout, check=True)
    n = sum(len(list((dst / f"out-{i}").glob("*.wav"))) for i in range(per))
    out = {"box": box, "lines": len(lines), "wavs": n, "wall_s": round(time.time() - t0, 1), "log": (r.stdout or r.stderr)[-300:]}
    print(json.dumps(out), flush=True)
    return out


def merge(dirs):
    """wav/m4a + per-dir index.json -> lab/tts (encode wav on c16); ONE write of lab/tts/index.json"""
    tts = ROOT / "lab/tts"; idx_f = tts / "index.json"
    new, t0 = {}, time.time()
    jobs = []
    for d in dirs:
        for sub in [Path(d)] + [p for p in Path(d).rglob("*") if p.is_dir()]:
            ix = sub / "index.json"
            if not ix.exists():
                continue
            for k, v in json.loads(ix.read_text()).items():
                m4a, wav = sub / f"{k}.m4a", sub / f"{k}.wav"
                if hashlib.sha1(v["text"].encode()).hexdigest()[:16] != k:
                    continue
                if m4a.exists() or wav.exists():
                    jobs.append((k, v, m4a, wav))

    def one(j):
        k, v, m4a, wav = j; dst = tts / f"{k}.m4a"
        if m4a.exists():
            shutil.copyfile(m4a, dst)
        else:
            subprocess.run(["ffmpeg", "-loglevel", "error", "-y", "-i", str(wav), "-c:a", "aac", "-b:a", "64k", str(dst)], check=True)
        return k, v

    with ThreadPoolExecutor(8) as ex:
        for k, v in ex.map(one, jobs):
            new[k] = v
    idx = json.loads(idx_f.read_text())
    before = len(idx); idx.update(new)
    idx_f.write_text(json.dumps(idx, ensure_ascii=False, indent=1) + "\n")
    print(json.dumps({"merged": len(new), "index_before": before, "index_after": len(idx), "s": round(time.time() - t0, 1)}))


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("lines", nargs="?")
    ap.add_argument("--boxes", default="c03,c05,c06,c08,c17,c01")
    ap.add_argument("--per", type=int, default=3)
    ap.add_argument("--merge", nargs="+")
    a = ap.parse_args()
    if a.merge:
        return merge(a.merge)
    bundle()
    L = json.loads(Path(a.lines).read_text())
    boxes = a.boxes.split(",")
    shards = [L[i::len(boxes)] for i in range(len(boxes))]
    with ThreadPoolExecutor(len(boxes)) as ex:
        res = list(ex.map(lambda x: run_box(x[0], x[1], a.per, 18090 + x[2]), [(b, s, i) for i, (b, s) in enumerate(zip(boxes, shards))]))
    print(json.dumps({"boxes": len(res), "lines": len(L), "wavs": sum(r["wavs"] for r in res)}))


if __name__ == "__main__":
    sys.exit(main())
