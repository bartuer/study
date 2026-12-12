#!/usr/bin/env python3
"""Plan 17 re-dispatch 2/6 (owner 12-12 03:50Z): PEP 2019 textbook listening items re-solved from the books' recording
scripts.  The PEP e-books (smartedu) print no script and carry no audio (relation_audios.json = []); kekenet.com hosts
the PEP 2019 series (catid 18495-18501, one per book) with the publisher mp3 + timed English subtitle lines -- its
API (mob2015.kekenet.com/keke/mobile/index.php) answers AES-CBC hex; key/iv are the site's public JS constants.

usage:
  kb_listen_pep.py fetch OUTDIR                 # 7 books -> OUTDIR/<source>.kekenet.json [{title, mp3, lines:[{t,en}]}]
  kb_listen_pep.py solve OUTDIR [SOURCE..]      # per unit: opus-5-5 + neon each answer the unit's listening items from the
                                                #   whole book script + the item page images -> OUTDIR/<source>.solve.json
  kb_listen_pep.py settle OUTDIR [--write]      # pair agree (kv.same) and both say answerable -> verified (answer = pair);
                                                #   else review_reason written; writes tapescripts + passages + items
"""
import glob, json, os, re, sys, time, urllib.request
from concurrent.futures import ThreadPoolExecutor
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import kb_verify as kv
from pathlib import Path
if os.environ.get("KB_DIR"):
    kv.KB = Path(os.environ["KB_DIR"])

BOOKS = {18495: "tb-pep-bx1", 18496: "tb-pep-bx2", 18497: "tb-pep-bx3", 18498: "tb-pep-xb1", 18499: "tb-pep-xb2",
         18500: "tb-pep-xb3", 18501: "tb-pep-xb4"}
PAIR = ("claude-opus-5-5", "gemini-4-neon")
KK_KEY, KK_IV = b"51E881E6F2A6Y9K8", b"9F0885C2D686C418"   # kekenet web bundle constants (function Te)


def kk(method, params):
    from cryptography.hazmat.primitives.ciphers import Cipher, algorithms, modes
    from cryptography.hazmat.primitives import padding
    body = json.dumps({"Method": method, "Params": params, "Token": "", "Terminal": 13, "Version": "4.0", "UID": "",
                       "AppFlag": 18, "Sign": "", "ApTime": int(time.time() * 1000), "ApVersionCode": 100}).encode()
    rq = urllib.request.Request("https://mob2015.kekenet.com/keke/mobile/index.php", body,
                                {"Content-Type": "text/plain", "User-Agent": "Mozilla/5.0", "Referer": "https://www.kekenet.com/"})
    r = json.load(urllib.request.urlopen(rq, timeout=30))
    if r.get("IsDecode") != 1:
        return r.get("Data")
    d = Cipher(algorithms.AES(KK_KEY), modes.CBC(KK_IV)).decryptor()
    b = d.update(bytes.fromhex(r["Data"])) + d.finalize()
    u = padding.PKCS7(128).unpadder()
    return json.loads(u.update(b) + u.finalize())


def fetch(out):
    os.makedirs(out, exist_ok=True)
    for cid, src in BOOKS.items():
        L, p = [], 1
        while True:
            x = kk("web_waikan_wknewslist", {"catid": cid, "PageIndex": p, "PageSize": 20})
            new = [i for i in (x.get("list") or []) if i["news_id"] not in {j["news_id"] for j in L}]
            L += new
            if not new or len(L) >= int(x.get("rowcount") or 0):
                break
            p += 1
        res = []
        for it in L:
            c = kk("web_waikan_wkgetcontent", {"id": it["news_id"]})
            res.append({"news_id": it["news_id"], "title": it["title"], "mp3": "https://k6.kekenet.com/" + (c.get("mp3") or ""),
                        "lines": [{"t": r.get("time"), "en": r["en"]} for r in c.get("content") or []],
                        "page": f"https://www.kekenet.com/lesson/{cid}-{it['news_id']}"})
            time.sleep(0.3)
        json.dump(res, open(f"{out}/{src}.kekenet.json", "w"), ensure_ascii=False, indent=0)
        print(src, len(res), flush=True)


def script(out, src):
    """the book's recordings as one text: '### <lesson title>' + its lines (every lesson, so the model picks the part)"""
    return "\n\n".join(f"### {r['title']}\n" + "\n".join(l["en"] for l in r["lines"])
                       for r in json.load(open(f"{out}/{src}.kekenet.json")))


def open_items(src):
    rows = [json.loads(l) for l in open(kv.KB / "english" / "items" / f"{src}.jsonl") if l.strip()]
    return rows, [r for r in rows if "needs_review" in (r.get("tags") or []) and r.get("review_kind") == "listening"]


PROMPT = """You are a Beijing senior-high English teacher.  Below are the RECORDING SCRIPTS of every audio track of the
PEP (People's Education Press, 2019) textbook "{book}" -- each track starts with '### <unit + section title>'.  They are
speech-recognised subtitles of the publisher's recordings, so expect small spelling slips.  Then come some listening
exercises from {unit} of that book (the textbook page images are attached).

For EACH exercise: find the track it belongs to (same unit, same section: "Listening and Speaking", "Listening and
Talking", "Using Language", "Workbook ..."), then answer it from that script only.  If the exercise is NOT answerable from
the scripts (it is a video task with no track here, a speaking / discussion / writing task, a pre-listening guess, or
the matching track is missing), set "answerable": false and say why in "note" -- do not guess.

Answer format: a choice / true-false question -> the option letter(s) or T/F; a fill-in -> the word(s) heard, one per
blank, separated by a full-width semicolon "\uff1b"; a table / tick / order / short-answer task -> the complete expected
answer text, concise.
Return JSON {{"items": {{"<exercise id>": {{"answerable": true|false, "answer": "...", "track": "<### title used>",
"evidence": "<the script sentence(s)>", "note": "..."}}}}}}

=== RECORDING SCRIPTS ===
{script}

=== EXERCISES ===
{qs}"""


def unit_of(it):
    return it["id"].split(".")[2]


def solve(out, srcs):
    pas = kv.passages("english")
    jobs = []
    for src in srcs:
        _, L = open_items(src)
        units = {}
        for it in L:
            units.setdefault(unit_of(it), []).append(it)
        for u, its in units.items():
            jobs.append((src, u, its))

    def run(job):
        src, u, its = job
        qs = "\n\n".join(f"[{it['id']}] (type {it.get('type')}, page {it.get('page')})\n" + kv.item_text(it, pas) for it in its)
        imgs, seen = [], set()
        for it in its:
            for p in kv.figure_parts("english", it, pas, cap=3):
                k = p["image_url"]["url"][-200:]
                if k not in seen and len(imgs) < 6:
                    seen.add(k); imgs.append(p)
        txt = PROMPT.format(book=src, unit=u, script=script(out, src), qs=qs)
        res = {}
        for m in PAIR:
            r = kv.chat(m, [{"type": "text", "text": txt}] + imgs, timeout=900)
            res[m] = r.get("items") or {"_error": r.get("error") or "no items"}
        print(src, u, len(its), {m: len(v) for m, v in res.items()}, flush=True)
        return src, u, res

    allres = {}
    with ThreadPoolExecutor(int(os.environ.get("PEP_PAR", "6"))) as ex:
        for src, u, res in ex.map(run, jobs):
            allres.setdefault(src, {})[u] = res
    for src, d in allres.items():
        json.dump(d, open(f"{out}/{src}.solve.json", "w"), ensure_ascii=False, indent=1)


def settle(out, write):
    pas = kv.passages("english")
    tally = {}
    newpas = []
    tdir = kv.KB / "english" / "raw" / "tapescripts"
    for src in BOOKS.values():
        f = f"{out}/{src}.solve.json"
        if not os.path.exists(f):
            continue
        sol = json.load(open(f))
        rows, L = open_items(src)
        tid = f"english.{src}.tapescript"
        url = f"https://www.kekenet.com/course/{[c for c, s in BOOKS.items() if s == src][0]}"
        for it in L:
            r = {m: (sol.get(unit_of(it), {}).get(m) or {}).get(it["id"]) or {} for m in PAIR}
            a = {m: str(r[m].get("answer") or "").strip() for m in PAIR}
            ok_ans = all(r[m].get("answerable") is True and a[m] for m in PAIR)
            pair = ok_ans and kv.same(it, a[PAIR[0]], a[PAIR[1]], pas)
            old = it.get("answer") or ""
            if pair:
                same_old = kv.same(it, a[PAIR[0]], old, pas) if old else False
                it["solutions"] = [s for s in it.get("solutions") or [] if s.get("model") not in PAIR] + [
                    {"src": "llm-checked", "model": m, "method": "answered from the recording script",
                     "text": f"{a[m]} (script, {r[m].get('track', '')}: {str(r[m].get('evidence', ''))[:400]})", "answer": a[m]}
                    for m in PAIR]
                if not same_old:
                    it["answer_prev"] = old
                    it["answer"] = a[PAIR[0]]
                it["answer_src"] = "llm-checked"
                it["transcript"] = tid
                it["verify"] = {"status": "verified", "agree": 2, "models": list(PAIR), "judge": "kv.same",
                                "note": f"re-solved from the recording script (publisher audio, speech-recognised subtitles at {url})"
                                        + ("" if same_old else "; the earlier no-audio answer was replaced")}
                it["tags"] = [t for t in it.get("tags") or [] if t not in ("needs_review", "unanswerable")]
                if it.get("review_reason"):
                    it["review_history"] = it.pop("review_reason")
                it.pop("review_kind", None)
                k = "verified-same" if same_old else "verified-changed"
            else:
                why = "; ".join(f"{m.split('-')[0]}: {str(r[m].get('note') or ('answer ' + a[m]) or 'no answer')[:160]}" for m in PAIR)
                if not all(r[m].get("answerable") for m in PAIR):
                    k = "not-in-scripts"
                    it["review_reason"] = ("listening: not answerable from the PEP recording scripts (kekenet, the book's "
                                           "audio tracks) -- " + why)
                else:
                    k = "pair-split"
                    it["review_reason"] = "listening: opus-5-5 and neon disagree on the recording script -- " + why
                it["transcript"] = tid
            tally.setdefault(src, {}).setdefault(k, 0)
            tally[src][k] += 1
        if write:
            kv.save("english", {src: rows})
            tdir.mkdir(parents=True, exist_ok=True)
            txt = script(out, src)
            (tdir / f"{src}.kekenet.txt").write_text(f"# {src} recording scripts: {url} (publisher mp3, speech-recognised subtitles)\n\n" + txt + "\n")
            if tid not in pas:
                newpas.append({"id": tid, "source": src, "title": "recording scripts", "origin": f"kekenet {url}: publisher mp3 + speech-recognised subtitles",
                               "text": f"Recording scripts of the book's audio tracks ({url}; speech-recognised subtitles of the publisher mp3).\n\n" + txt})
    if write and newpas:
        with open(kv.KB / "english" / "passages.jsonl", "a", encoding="utf-8") as f:
            for p in newpas:
                f.write(json.dumps(p, ensure_ascii=False) + "\n")
    print(json.dumps(tally, indent=1))
    tot = {}
    for d in tally.values():
        for k, n in d.items():
            tot[k] = tot.get(k, 0) + n
    print("TOTAL", tot)


if __name__ == "__main__":
    cmd, out = sys.argv[1], sys.argv[2]
    if cmd == "fetch":
        fetch(out)
    elif cmd == "solve":
        solve(out, sys.argv[3:] or list(BOOKS.values()))
    elif cmd == "settle":
        settle(out, "--write" in sys.argv)
