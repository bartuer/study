#!/usr/bin/env python3
"""Plan 17 re-dispatch 3/6 (owner 12-12 03:50Z): BNU (beishida) 2019 textbook listening items re-solved from the
books' recordings.  Same method as kb_listen_pep.py (2/6) -- only the script source differs:
the smartedu BNU e-books carry no audio either (relation_audios.json = []) and kekenet has no BNU 2019 senior series
(catid scan 17000-19500, 12-12), but one bilibili uploader (videos in VIDEOS) posted every BNU 2019 book's recordings,
one video per book, one part per track with the book page in the part title (e.g. "4.2 (p.7)"; '4.2 + tingli wenben'
= the listening-exercise track).
Audio (lowest DASH stream, Range GET -- the cosov mirror answers 567 to a full GET) -> faster-whisper small.en.

usage:
  kb_listen_bnu.py asr OUTDIR [bx1 ..]      # -> OUTDIR/tb-bnu-<b>.asr.json {cid: {page, part, text}} (resumable)
  kb_listen_bnu.py conv OUTDIR              # asr.json -> OUTDIR/<source>.kekenet.json (the shape kb_listen_pep reads)
  kb_listen_bnu.py solve OUTDIR [SOURCE..]  # = kb_listen_pep solve (opus-5-5 + neon, whole book script + page images)
  kb_listen_bnu.py settle OUTDIR [--write]  # = kb_listen_pep settle (pair agree -> verified; else review_reason)
"""
import json, os, re, subprocess, sys, urllib.request
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import kb_listen_pep as lp

VIDEOS = {"tb-bnu-bx1": "BV11YrABQEZc", "tb-bnu-bx2": "BV12SrVBDEWH", "tb-bnu-bx3": "BV1DgkABhEaD",
          "tb-bnu-xb1": "BV1QHrUBoEvN", "tb-bnu-xb2": "BV14MkMBMEcM", "tb-bnu-xb3": "BV11bznBhEBJ",
          "tb-bnu-xb4": "BV19XzuBLEuJ"}
H = {"User-Agent": "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 Chrome/130.0 Safari/537.36",
     "Referer": "https://www.bilibili.com/", "Cookie": "buvid3=7E1F3C2A-5B4D-4E6F-8A9B-0C1D2E3F4A5B11111infoc"}


def get(u, extra=None, raw=False, t=60):
    r = urllib.request.urlopen(urllib.request.Request(u, headers={**H, **(extra or {})}), timeout=t)
    return r.read() if raw else json.load(r)


def asr(out, books):
    import numpy as np
    from faster_whisper import WhisperModel   # venv: ~/.cache/purl/asr (purl bilibili.sh install)
    m = WhisperModel("small.en", device="cpu", compute_type="int8", cpu_threads=int(os.environ.get("THR", "6")))
    for b in books:
        src = b if b.startswith("tb-") else f"tb-bnu-{b}"
        v = get(f"https://api.bilibili.com/x/web-interface/view?bvid={VIDEOS[src]}")["data"]
        json.dump(v, open(f"{out}/{src}.view.json", "w"), ensure_ascii=False)
        f = f"{out}/{src}.asr.json"
        res = json.load(open(f)) if os.path.exists(f) else {}
        for p in v["pages"]:
            if re.search("单词|词汇", p["part"]) or str(p["cid"]) in res:
                continue
            a = sorted(get(f"https://api.bilibili.com/x/player/playurl?bvid={v['bvid']}&cid={p['cid']}&fnval=16")
                       ["data"]["dash"]["audio"], key=lambda x: x["bandwidth"])[0]
            urls = sorted([a["baseUrl"]] + (a.get("backupUrl") or []), key=lambda u: 0 if "akamaized" in u else 1)
            data = None
            for u in urls:
                try:
                    data = get(u, {"Range": "bytes=0-"}, raw=True, t=120); break
                except Exception:
                    continue
            if data is None:
                print(src, p["part"], "audio failed", flush=True); continue
            pcm = subprocess.run(["ffmpeg", "-loglevel", "error", "-i", "-", "-f", "s16le", "-ac", "1", "-ar", "16000", "-"],
                                 input=data, capture_output=True).stdout
            seg, _ = m.transcribe(np.frombuffer(pcm, np.int16).astype(np.float32) / 32768, beam_size=5)
            res[str(p["cid"])] = {"page": p["page"], "part": p["part"], "text": " ".join(s.text.strip() for s in seg)}
            json.dump(res, open(f, "w"), ensure_ascii=False, indent=0)
            print(src, p["page"], p["part"], flush=True)


def conv(out):
    for src, bv in VIDEOS.items():
        f = f"{out}/{src}.asr.json"
        if not os.path.exists(f):
            continue
        rows = sorted((r for k, r in json.load(open(f)).items() if not k.endswith("_err")), key=lambda r: r["page"])
        json.dump([{"title": f"{r['part']} [bilibili {bv} p{r['page']}]", "lines": [{"t": None, "en": r["text"]}],
                    "page": f"https://www.bilibili.com/video/{bv}?p={r['page']}"} for r in rows],
                  open(f"{out}/{src}.kekenet.json", "w"), ensure_ascii=False, indent=0)
        print(src, len(rows))


def patch():
    """point kb_listen_pep at the BNU books: BOOKS keys only feed the source URL; the prompt names the publisher."""
    lp.BOOKS = {bv: src for src, bv in VIDEOS.items()}
    lp.PROMPT = lp.PROMPT.replace("PEP (People's Education Press, 2019)", "BNU (Beijing Normal University Press, 2019)") \
        .replace("'### <unit + section title>'", "'### <section title (book page)>' -- titles are partly Chinese; "
                 "'(p.N)' is the textbook page and '听力文本' marks a listening-exercise track") \
        .replace('"Listening and Speaking", "Listening and\nTalking", "Using Language", "Workbook ..."',
                 '"Topic Talk", "Lesson N", "Viewing Workshop", "Workbook"; match the exercise page to the track page')
    orig = lp.settle

    def settle(out, write):
        import kb_verify as kv
        real_open = open

        def url_fix(s):
            return s.replace("https://www.kekenet.com/course/", "https://www.bilibili.com/video/").replace(
                "kekenet", "bilibili 柔软时光RRSG").replace("PEP recording scripts", "BNU recording scripts")
        # settle writes the text with these literals; rewrite them after the fact on the kb files it touched
        orig(out, write)
        if write:
            for src in VIDEOS:
                for p in [kv.KB / "english" / "items" / f"{src}.jsonl"]:
                    if p.exists():
                        p.write_text(url_fix(p.read_text()))
            pf = kv.KB / "english" / "passages.jsonl"
            L = pf.read_text().splitlines(True)
            pf.write_text("".join(url_fix(l) if '"english.tb-bnu-' in l and "tapescript" in l else l for l in L))
            td = kv.KB / "english" / "raw" / "tapescripts"
            for src in VIDEOS:
                k = td / f"{src}.kekenet.txt"
                if k.exists():
                    (td / f"{src}.bilibili.txt").write_text(url_fix(k.read_text())); k.unlink()
    lp.settle = settle


if __name__ == "__main__":
    cmd, out = sys.argv[1], sys.argv[2]
    if cmd == "asr":
        asr(out, sys.argv[3:] or list(VIDEOS))
    elif cmd == "conv":
        conv(out)
    else:
        patch()
        if cmd == "solve":
            lp.solve(out, sys.argv[3:] or list(VIDEOS))
        elif cmd == "settle":
            lp.settle(out, "--write" in sys.argv)
