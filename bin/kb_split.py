#!/usr/bin/env python3
"""kb_split -- Phase D of plans 06-11: OCR markdown -> items/<source>.jsonl + passages.jsonl, then a blind check.

    python3 bin/kb_split.py paper  <subject> <source> [--key <key-source>] [--year Y]   # one exam paper
    python3 bin/kb_split.py book   <subject> <source>                                  # one e-textbook, per unit
    python3 bin/kb_split.py gkb    <subject> <source>                                  # GAOKAO-Bench json (no OCR)
    python3 bin/kb_split.py blind  <subject> [--n 20] [--sources a,b]                  # D.2 vision blind check

Inputs: kb/<subject>/ocr/<source>/<name>.md + <name>_content_list.json + images/ (MinerU, bin/kb.py ocr).
Split: qwen4-max reads the whole markdown (+ the answer-key markdown when the key is a separate source) and returns
the paper's items and shared passages as JSON; it is told to COPY text, never rewrite.  Then a deterministic
fidelity gate: each stem/choice must be found in the OCR text (word 4-gram coverage >= 0.9, after whitespace and
punctuation folding); below that the item is kept but tagged needs_review.  page = the content_list block that holds
the stem's first words; figures = the OCR crops the item's region references.
Knowledge ids are not known in Phase D (the tree is Phase B, tagging is E.2): every item carries the placeholder
<subject>.K.0 + tag "knowledge-pending"; answer = the official key when the key is in the source, else "pending" +
tag "answer-pending" (E.1 fills it).  time_s = paper minutes x item score / paper points (Context "Item schema").
Blind check: N random items per source, page image (pdftoppm 110 dpi) + the item record -> qwen4-max: "does the
record match the page exactly (stem, choices, figure present)?"; result rows in kb/<subject>/blind.jsonl; a miss is
re-split or tagged needs_review.  kb.py check --items reads blind.jsonl (>= 95 % exact, every miss handled).
"""
import argparse
import base64
import json
import random
import re
import subprocess
import sys
import tempfile
import time
import urllib.request
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
KB = ROOT / "kb"
BASE = "https://token-plan.cn-beijing.maas.aliyuncs.com"
MODEL = "qwen4-max"


def key():
    L = [l.strip() for l in (ROOT / ".api_key/ali.md").read_text().splitlines() if l.strip()]
    return L[L.index("key:") + 1]


def chat(content, model=MODEL, js=True, timeout=900, tries=3):
    body = {"model": model, "messages": [{"role": "user", "content": content}]}
    if js:
        body["response_format"] = {"type": "json_object"}
    for i in range(tries):
        try:
            rq = urllib.request.Request(BASE + "/compatible-mode/v1/chat/completions", json.dumps(body).encode(),
                                        {"Authorization": "Bearer " + key(), "Content-Type": "application/json"})
            with urllib.request.urlopen(rq, timeout=timeout) as r:
                txt = json.loads(r.read())["choices"][0]["message"]["content"]
            return json.loads(re.search(r"\{.*\}", txt, re.S).group(0)) if js else txt
        except Exception as e:  # noqa: BLE001 -- retry transport and JSON errors alike
            err = e
            time.sleep(5 * (i + 1))
    raise SystemExit(f"model call failed: {err}")


def ocr_files(subject, source):
    d = KB / subject / "ocr" / source
    md = sorted(d.rglob("*.md"))
    if not md:
        raise SystemExit(f"no OCR markdown under {d}")
    cl = [json.loads(p.read_text()) for p in sorted(d.rglob("*_content_list.json"))]
    return md, cl


def fold(s):
    s = re.sub(r"<[^>]+>", " ", s)                   # MinerU tables are HTML
    s = s.replace("\u2019", "'").replace("\u2018", "'").replace("\u201c", '"').replace("\u201d", '"')
    s = re.sub(r"\$\\?\$?\s*", "", s)              # OCR money/TeX artefacts like $\$ 50$
    s = re.sub(r"[_\uff3f]+\s*\d*\s*[_\uff3f]+", " ", s)   # blank markers __36__
    w = re.findall(r"[A-Za-z0-9]+|[\u4e00-\u9fff]", s.lower())
    # blank numbers (OCR: "26", "(16)"; model: "__26__") and choice letters carry no text -> drop on both sides
    return [x for x in w if not (x.isdigit() and len(x) <= 2) and x not in ("a", "b", "c", "d", "e", "f", "g")]


def coverage(text, hay_grams, n=4):
    w = fold(text)
    if len(w) < n:
        return 1.0 if not w or " ".join(w) in hay_grams["_text"] else 0.0
    g = [" ".join(w[i:i + n]) for i in range(len(w) - n + 1)]
    return sum(x in hay_grams for x in g) / len(g)


def grams(text, n=4):
    w = fold(text)
    s = {" ".join(w[i:i + n]) for i in range(len(w) - n + 1)}
    s_d = dict.fromkeys(s, True)
    s_d["_text"] = " ".join(w)
    return s_d


PAPER_PROMPT = """You split a Beijing gaokao {subject} exam paper (OCR markdown below) into question items for a
question bank.  COPY text exactly as it appears (fix nothing except joining lines broken by the OCR); never translate
or paraphrase.  Return JSON:
{{"paper": {{"minutes": <exam minutes from the header>, "points": <total points from the header>}},
 "passages": [{{"pid": "p1", "title": "<section letter or first words>", "text": "<the full shared passage / dialogue
   instructions, with blanks kept as __N__>"}}],
 "items": [{{"q": "<question number as printed, e.g. 21; writing tasks w1, w2>",
   "section": "listening|single-choice|cloze|grammar-fill|reading|seven-choose-five|writing|other",
   "type": "choice|blank|open|essay|listening",
   "stem": "<the question text; for a cloze / grammar-fill blank: the sentence that contains the blank __N__;
     for seven-choose-five: the sentence around the blank; for writing: the whole task prompt>",
   "choices": ["A. ...", "B. ..."],
   "passage": "<pid of the shared passage or null>",
   "answer": "<the official answer from the answer key text when present (letter, word, or for writing the sample
     essay / 'rubric'); empty string when the key is not given>",
   "score": <points of this item from the section header>,
   "figure": <true when the item refers to a picture / chart>}}]}}
Every numbered question must be an item (listening questions too: their printed question + choices).  Do not invent
answers: copy them only from the answer key text.
{key_note}
=== PAPER ===
{md}
"""


def split_paper(subject, source, key_source=None, year=None):
    md_paths, cl = ocr_files(subject, source)
    md = "\n\n".join(p.read_text() for p in md_paths)
    key_md = ""
    if key_source:
        kd = KB / subject / "ocr" / key_source
        if kd.exists():
            key_md = "\n\n".join(p.read_text() for p in sorted(kd.rglob("*.md")))
        else:
            kraw = next((KB / subject / "raw" / key_source).iterdir())
            key_md = html_text(kraw) if kraw.suffix == ".html" else subprocess.run(
                ["pdftotext", str(kraw), "-"], capture_output=True, text=True).stdout
    note = ("The answer key is a separate document, given after the paper as === KEY ===." if key_md else
            "The answer key, when present, is inside the paper text (usually at the end).")
    prompt = PAPER_PROMPT.format(subject=subject, key_note=note, md=md) + (f"\n=== KEY ===\n{key_md}" if key_md else "")
    t0 = time.time()
    out = chat(prompt)
    write_items(subject, source, out, md, cl, year, time.time() - t0, md_paths[0].parent)
    return out


def html_text(p):
    import html
    s = p.read_text(encoding="utf-8", errors="ignore")
    s = re.sub(r"(?s)<script.*?</script>|<style.*?</style>", "", s)
    return re.sub(r"\n\s*\n+", "\n", html.unescape(re.sub(r"<[^>]+>", "\n", s)))


def page_of(text, cl):
    """first page whose OCR blocks contain the item's first words; falls back to the page sharing the most 3-grams"""
    w = fold(text)
    if not w:
        return None
    pages = {}
    for blocks in cl:
        for b in blocks:
            if b.get("type") in ("text", "table", "list", "title"):
                t = b.get("text") or b.get("table_body") or " ".join(b.get("list_items") or [])
                pages.setdefault(b["page_idx"] + 1, []).append(" ".join(fold(t)))
    pages = {p: " ".join(v) for p, v in pages.items()}
    for k in (6, 4):
        probe = " ".join(w[:k])
        for p in sorted(pages):
            if probe in pages[p]:
                return p
    g = {" ".join(w[i:i + 3]) for i in range(len(w) - 2)}
    best = max(pages, key=lambda p: sum(x in pages[p] for x in g), default=None)
    return best if best and sum(x in pages[best] for x in g) >= max(2, len(g) // 3) else None


def write_items(subject, source, out, md, cl, year, secs, ocr_dir):
    hay = grams(md)
    src_rows = {json.loads(l)["id"]: json.loads(l) for l in (KB / subject / "sources.jsonl").read_text().splitlines() if l.strip()}
    srow = src_rows.get(source, {})
    year = year or srow.get("year")
    minutes = (out.get("paper") or {}).get("minutes") or 120
    points = (out.get("paper") or {}).get("points") or 150
    short = source.replace("bjgk-", "bjgk.") if source.startswith("bjgk-") else source
    pids = {}
    passages = []
    for i, p in enumerate(out.get("passages", []), 1):
        pid = f"{subject}.{short}.p{i}"
        pids[p.get("pid")] = pid
        passages.append({"id": pid, "source": source, "title": p.get("title"), "text": p.get("text", ""),
                         "fidelity": round(coverage(p.get("text", ""), hay), 3)})
    items, seen = [], set()
    imgs = sorted((ocr_dir / "images").glob("*")) if (ocr_dir / "images").exists() else []
    for it in out.get("items", []):
        segs = [re.sub(r"[^A-Za-z0-9-]", "", x) for x in str(it.get("q", "")).lower().split(".")]
        segs = [x for x in segs if x] or [f"x{len(items) + 1}"]
        if len(segs) == 1:   # exam paper: q21 / w1
            iid = f"{subject}.{short}.q{segs[0]}" if segs[0][0].isdigit() else f"{subject}.{short}.{segs[0]}"
        else:                # textbook exercise: u<unit>.<section>.<n>
            iid = f"{subject}.{short}.u" + ".".join(segs)
        if iid in seen:
            iid += f"-{len(items)}"
        seen.add(iid)
        cur = re.compile(r"(?<!\\)\$(?=\s?(?:\d|_{2,}))")   # a price, not TeX: escape for MathJax
        stem = cur.sub(r"\\$", it.get("stem") or "")
        choices = [cur.sub(r"\\$", c) for c in (it.get("choices") or []) if c]
        fid = min([coverage(stem, hay)] + [coverage(c, hay) for c in choices if len(fold(c)) >= 4])
        tags = ["knowledge-pending"]
        if fid < 0.9:
            tags.append("needs_review")
        ans = (it.get("answer") or "").strip()
        if not ans:
            ans = "pending"
            tags.append("answer-pending")
        score = float(it.get("score") or 0) or None
        typ = it.get("type") if it.get("type") in ("choice", "blank", "open", "essay", "listening") else "open"
        if it.get("section") == "listening":
            typ = "listening"
            tags.append("no-audio")
        row = {"id": iid, "knowledge": [f"{subject}.K.0"],
               "time_s": round(minutes * 60 * (score or 1) / points, 1), "answer": ans,
               "stem": stem, "type": typ, "choices": choices, "score": score,
               "answer_src": "official" if ans != "pending" else None,
               "solutions": [{"src": "official", "text": ans}] if ans != "pending" else [],
               "source": source, "source_kind": srow.get("kind"), "source_rank": srow.get("rank"),
               "page": page_of(stem, cl), "passage": pids.get(it.get("passage")), "year": year,
               "region": srow.get("region") or "beijing", "section": it.get("section"),
               "fidelity": round(fid, 3), "tags": tags}
        if it.get("figure") and imgs:
            row["figures"] = [str(p.relative_to(KB / subject)) for p in imgs if f"images/{p.name}" in
                              md[max(0, md.find(stem[:40]) - 3000): md.find(stem[:40]) + 6000]] if stem[:40] in md else []
        items.append({k: v for k, v in row.items() if v is not None})
    d = KB / subject / "items"
    d.mkdir(exist_ok=True)
    (d / f"{source}.jsonl").write_text("".join(json.dumps(r, ensure_ascii=False) + "\n" for r in items), encoding="utf-8")
    pf = KB / subject / "passages.jsonl"
    import fcntl
    with open(KB / subject / ".passages.lock", "w") as lk:   # parallel splits of one subject share this file
        fcntl.flock(lk, fcntl.LOCK_EX)
        old = [json.loads(l) for l in pf.read_text().splitlines() if l.strip()] if pf.exists() else []
        old = [p for p in old if p["source"] != source] + passages
        pf.write_text("".join(json.dumps(p, ensure_ascii=False) + "\n" for p in old), encoding="utf-8")
    nums = sorted(int(m.group(1)) for r in items for m in [re.search(r"\.q(\d+)$", r["id"])] if m)
    gaps = [n for n in range(1, (nums[-1] if nums else 0) + 1) if n not in nums]
    rev = sum("needs_review" in r["tags"] for r in items)
    pend = sum("answer-pending" in r["tags"] for r in items)
    print(f"{source}: {len(items)} items, {len(passages)} passages, needs_review {rev}, answer-pending {pend}, "
          f"q1..q{nums[-1] if nums else 0} gaps {gaps}, {secs:.0f} s")


BOOK_PROMPT = """You extract the EXERCISES from a chunk of a Chinese high-school {subject} textbook ({title}, OCR
markdown below).  An exercise = a numbered or lettered task the student must answer (fill in, choose, match,
rewrite, answer a question, write).  Skip reading texts themselves, discussion warm-ups with no checkable answer,
and teacher notes.  COPY text exactly; never paraphrase.  Return JSON:
{{"passages": [{{"pid": "p1", "title": "...", "text": "<text an exercise refers to, only when short (< 400 words)
   and needed to answer>"}}],
 "items": [{{"q": "<unit>.<section-or-page>.<exercise number>, e.g. 2.reading.3", "unit": "<unit number>",
   "type": "choice|blank|open|essay", "stem": "...", "choices": ["A. ..."], "passage": "<pid or null>",
   "answer": "<only when the book prints it, else empty>", "figure": <true|false>}}]}}
=== CHUNK ===
{md}
"""


def split_book(subject, source, chunk_chars=60000):
    md_paths, cl = ocr_files(subject, source)
    md = "\n\n".join(p.read_text() for p in md_paths)
    srow = {json.loads(l)["id"]: json.loads(l) for l in (KB / subject / "sources.jsonl").read_text().splitlines() if l.strip()}[source]
    parts = re.split(r"(?m)^(?=# .*(?:Unit|UNIT|单元)\s*\d)", md)
    chunks, cur = [], ""
    for p in parts:
        if len(cur) + len(p) > chunk_chars and cur:
            chunks.append(cur); cur = ""
        cur += p
    if cur:
        chunks.append(cur)
    allp, alli, t0 = [], [], time.time()
    from concurrent.futures import ThreadPoolExecutor
    with ThreadPoolExecutor(6) as ex:
        outs = list(ex.map(lambda c: chat(BOOK_PROMPT.format(subject=subject, title=srow.get("title"), md=c)), chunks))
    for ci, o in enumerate(outs):
        m = {}
        for p in o.get("passages", []):
            m[p.get("pid")] = f"c{ci}{p.get('pid')}"
            allp.append({**p, "pid": m[p.get("pid")]})
        for it in o.get("items", []):
            it["passage"] = m.get(it.get("passage"))
            it.setdefault("score", None)
            alli.append(it)
    write_items(subject, source, {"paper": {"minutes": 1, "points": 1}, "passages": allp, "items": alli}, md, cl, None,
                time.time() - t0, md_paths[0].parent)
    # textbook exercises: time is not paper-derived -> a flat 3 min suggestion per item, editable
    f = KB / subject / "items" / f"{source}.jsonl"
    rows = [json.loads(l) for l in f.read_text().splitlines() if l.strip()]
    for r in rows:
        r["time_s"] = 180.0
        r.pop("score", None)
        r["answer_src"] = "book" if r["answer"] != "pending" else r.get("answer_src")
        if r.get("solutions"):
            r["solutions"] = [{"src": "book", "text": r["answer"]}]
        if r.get("answer_src") is None:
            r.pop("answer_src", None)
    f.write_text("".join(json.dumps(r, ensure_ascii=False) + "\n" for r in rows), encoding="utf-8")


def split_gkb(subject, source):
    d = KB / subject / "raw" / source
    rows, n = [], 0
    for f in sorted(d.glob("*.json")):
        kind = f.stem.split("_", 2)[-1]
        for e in json.load(open(f))["example"]:
            n += 1
            ans = e.get("answer")
            ans = " ".join(json.loads(ans.replace("'", '"'))) if isinstance(ans, str) and ans.startswith("[") else str(ans)
            iid = f"{subject}.gkb.{e.get('year')}.{re.sub(r'[^a-z0-9]', '', kind.lower())[:12]}{e.get('index')}"
            rows.append({"id": iid, "knowledge": [f"{subject}.K.0"], "time_s": round(120 * 60 * float(e.get("score") or 1) / 150, 1),
                         "answer": ans or "pending", "stem": re.sub(r"(?<!\\)\$(?=\s?\d)", r"\\$", e.get("question", "")), "type": "choice" if "MCQ" in f.name else "open",
                         "solutions": [{"src": "official", "text": e.get("analysis") or ans}] if ans else [],
                         "answer_src": "official", "score": float(e.get("score") or 0), "source": source,
                         "source_kind": "db", "source_rank": 5, "year": int(e["year"]) if str(e.get("year", "")).isdigit() else None,
                         "region": "national", "section": kind, "fidelity": 1.0,
                         "tags": ["knowledge-pending", "national", str(e.get("category", "")).strip("（）() ")]})
    seen = {}
    for r in rows:
        seen[r["id"]] = seen.get(r["id"], 0) + 1
        if seen[r["id"]] > 1:
            r["id"] += f"-{seen[r['id']]}"
    (KB / subject / "items").mkdir(exist_ok=True)
    (KB / subject / "items" / f"{source}.jsonl").write_text("".join(json.dumps(r, ensure_ascii=False) + "\n" for r in rows), encoding="utf-8")
    print(f"{source}: {len(rows)} items from {n} db rows")


BLIND_PROMPT = """You check a question-bank record against the original page image.  The record was extracted by OCR
+ a model.  Compare ONLY what the record claims: the stem text (blank markers like __36__ or ____ may differ),
the choices (letters and wording), and, when "figures" is non-empty, that the page has such a figure.  Ignore
spacing, line breaks, full/half-width punctuation and Chinese/English quote style.  The question may continue on
the next page (second image).  By design a passage-based item (cloze, grammar fill, seven-choose-five) stores
only the sentence that holds its own blank; the rest of the passage is stored once elsewhere -- that is NOT a
problem.  A real problem is: a word in the record that differs from the page (misspelling, garbled OCR, missing or
extra word), a wrong or missing choice, a missing figure.
Reply JSON {{"exact": true|false, "problems": ["..."]}}.
=== RECORD ===
{rec}
"""


def page_png(pdf, page, dpi=110):
    tmp = Path(tempfile.mkdtemp(prefix="kbblind."))
    subprocess.run(["pdftoppm", "-f", str(page), "-l", str(page), "-r", str(dpi), "-png", str(pdf), str(tmp / "p")], check=True)
    return next(tmp.glob("*.png")).read_bytes()


def blind(subject, n=20, sources=None, seed=1):
    srows = {json.loads(l)["id"]: json.loads(l) for l in (KB / subject / "sources.jsonl").read_text().splitlines() if l.strip()}
    out = KB / subject / "blind.jsonl"
    prev = [json.loads(l) for l in out.read_text().splitlines() if l.strip()] if out.exists() else []
    done_ids = {r["id"] for r in prev}
    rows = list(prev)
    todo = []
    for f in sorted((KB / subject / "items").glob("*.jsonl")):
        src = f.stem
        if sources and src not in sources:
            continue
        s = srows.get(src, {})
        if s.get("kind") == "db" or not s.get("path", "").endswith(".pdf"):
            continue
        items = [json.loads(l) for l in f.read_text().splitlines() if l.strip()]
        items = [i for i in items if i.get("page")]
        rnd = random.Random(f"{seed}{src}")
        for it in rnd.sample(items, min(n, len(items))):
            if it["id"] not in done_ids:
                todo.append((it, KB / subject / s["path"]))
    from concurrent.futures import ThreadPoolExecutor

    def one(arg):
        it, pdf = arg
        rec = {k: it.get(k) for k in ("stem", "choices", "figures") if it.get(k)}
        imgs = [page_png(pdf, it["page"])]
        try:
            imgs.append(page_png(pdf, it["page"] + 1))
        except Exception:  # noqa: BLE001 -- last page
            pass
        content = [{"type": "image_url", "image_url": {"url": "data:image/png;base64," + base64.b64encode(b).decode()}} for b in imgs]
        content.append({"type": "text", "text": BLIND_PROMPT.format(rec=json.dumps(rec, ensure_ascii=False))})
        r = chat(content)
        return {"id": it["id"], "source": it["source"], "page": it["page"], "exact": bool(r.get("exact")),
                "first_exact": bool(r.get("exact")),
                "problems": r.get("problems", []), "model": MODEL, "ts": time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime())}
    with ThreadPoolExecutor(8) as ex:
        for r in ex.map(one, todo):
            rows.append(r)
            print(("ok  " if r["exact"] else "MISS") + f" {r['id']} p{r['page']} {'; '.join(r['problems'])[:120]}")
    out.write_text("".join(json.dumps(r, ensure_ascii=False) + "\n" for r in rows), encoding="utf-8")
    ex_n = sum(r["exact"] for r in rows)
    print(f"blind check {subject}: {ex_n}/{len(rows)} exact = {100 * ex_n / max(1, len(rows)):.1f} %")


FIX_PROMPT = """The question-bank record below was extracted by OCR and has errors (listed).  The page images (the
item's page and its neighbours) show the original.  Re-read the item from the images and return the corrected record:
copy the text exactly as printed; for a passage-based item keep only the sentence that holds its blank (blank written
as __N__).  Return JSON {{"found": true|false, "page_offset": <index of the image that holds the stem, 0-based>,
"stem": "...", "choices": ["A. ...", ...]}}; found=false when the item is not on these pages.
=== PROBLEMS ===
{problems}
=== RECORD ===
{rec}
"""


def fix(subject, seed=1, review=False):
    """D.2 repair: every blind MISS -> vision re-read from pages p-1..p+1 -> item updated (tag vision-fixed) ->
    re-checked with the blind prompt; still wrong -> tag needs_review.  blind.jsonl keeps first_exact."""
    srows = {json.loads(l)["id"]: json.loads(l) for l in (KB / subject / "sources.jsonl").read_text().splitlines() if l.strip()}
    bf = KB / subject / "blind.jsonl"
    rows = [json.loads(l) for l in bf.read_text().splitlines() if l.strip()]
    miss = [r for r in rows if not r["exact"] and not r.get("fixed_tried")]
    if review:   # also every fidelity-gate needs_review item that the sample did not draw
        drawn = {r["id"] for r in rows}
        for f in sorted((KB / subject / "items").glob("*.jsonl")):
            if srows.get(f.stem, {}).get("kind") == "db" or not srows.get(f.stem, {}).get("path", "").endswith(".pdf"):
                continue
            for l in f.read_text().splitlines():
                it = json.loads(l)
                if "needs_review" in it["tags"] and it["id"] not in drawn and it.get("page"):
                    miss.append({"id": it["id"], "source": f.stem, "page": it["page"], "exact": False, "review": True,
                                 "problems": ["fidelity gate: stem/choices not found verbatim in the OCR text"]})
    from concurrent.futures import ThreadPoolExecutor

    def one(b):
        f = KB / subject / "items" / f"{b['source']}.jsonl"
        items = {json.loads(l)["id"]: json.loads(l) for l in f.read_text().splitlines() if l.strip()}
        it = items[b["id"]]
        pdf = KB / subject / srows[b["source"]]["path"]
        npages = int(next(l.split()[-1] for l in subprocess.run(["pdfinfo", str(pdf)], capture_output=True, text=True).stdout.splitlines() if l.startswith("Pages:")))
        pages = [p for p in (b["page"] - 1, b["page"], b["page"] + 1) if 1 <= p <= npages]
        content = [{"type": "image_url", "image_url": {"url": "data:image/png;base64," + base64.b64encode(page_png(pdf, p, 150)).decode()}} for p in pages]
        rec = {k: it.get(k) for k in ("stem", "choices") if it.get(k) is not None}
        content.append({"type": "text", "text": FIX_PROMPT.format(problems="; ".join(b["problems"]), rec=json.dumps(rec, ensure_ascii=False))})
        r = chat(content)
        new = dict(it)
        if r.get("found"):
            new["stem"] = r.get("stem") or it.get("stem")
            if it.get("choices"):
                new["choices"] = r.get("choices") or it["choices"]
            new["page"] = pages[min(max(int(r.get("page_offset") or 0), 0), len(pages) - 1)]
            new["tags"] = [t for t in it["tags"] if t != "needs_review"] + ["vision-fixed"]
        rc = {k: new.get(k) for k in ("stem", "choices", "figures") if new.get(k)}
        imgs = [page_png(pdf, new["page"])] + ([page_png(pdf, new["page"] + 1)] if new["page"] < npages else [])
        c2 = [{"type": "image_url", "image_url": {"url": "data:image/png;base64," + base64.b64encode(x).decode()}} for x in imgs]
        c2.append({"type": "text", "text": BLIND_PROMPT.format(rec=json.dumps(rc, ensure_ascii=False))})
        v = chat(c2)
        if not v.get("exact") and "needs_review" not in new["tags"]:
            new["tags"].append("needs_review")
        return b, new, bool(v.get("exact")), v.get("problems", [])

    with ThreadPoolExecutor(8) as ex:
        res = list(ex.map(one, miss))
    import fcntl
    for b, new, ok, probs in res:
        f = KB / subject / "items" / f"{b['source']}.jsonl"
        with open(f, "r+") as fh:
            fcntl.flock(fh, fcntl.LOCK_EX)
            lines = [json.loads(l) for l in fh.read().splitlines() if l.strip()]
            lines = [new if x["id"] == new["id"] else x for x in lines]
            fh.seek(0); fh.truncate()
            fh.write("".join(json.dumps(x, ensure_ascii=False) + "\n" for x in lines))
        if b.get("review"):
            print(("review FIXED " if ok else "review STILL ") + f"{b['id']} {'; '.join(probs)[:120]}")
            continue
        b.update({"first_exact": b.get("first_exact", False), "first_problems": b["problems"], "exact": ok,
                  "problems": probs, "fixed_tried": True, "page": new["page"]})
        print(("FIXED " if ok else "REVIEW") + f" {b['id']} {'; '.join(probs)[:120]}")
    rows = [r for r in rows]   # review-only rows are not part of the blind sample
    bf.write_text("".join(json.dumps(r, ensure_ascii=False) + "\n" for r in rows), encoding="utf-8")
    n = sum(r["exact"] for r in rows)
    print(f"after fix {subject}: {n}/{len(rows)} exact = {100 * n / max(1, len(rows)):.1f} % "
          f"(first pass {sum(r.get('first_exact', r['exact']) for r in rows)}/{len(rows)})")


PAGE_PROMPT = """These records were extracted by OCR from the page images shown (the page and the next one).  OCR
garbles words (missing letters, merged words, lost Chinese glosses in brackets).  Re-read each record's text from the images
and return it corrected: copy exactly as printed, keep blank markers as __N__ and the record's scope (a passage-based
item keeps only the sentence that holds its own blank; a writing task keeps the whole prompt).  Return JSON
{{"items": [{{"id": "...", "found": true|false, "stem": "...", "choices": ["A. ...", ...]}}]}} -- same ids, same order;
found=false when the item is not on these pages (then copy the record unchanged).
=== RECORDS ===
{recs}
"""


def repage(subject, sources):
    """fill missing page numbers (better page_of) without re-splitting"""
    for src in sources:
        _, cl = ocr_files(subject, src)
        f = KB / subject / "items" / f"{src}.jsonl"
        items = [json.loads(l) for l in f.read_text().splitlines() if l.strip()]
        n = 0
        for it in items:
            if not it.get("page"):
                p = page_of(it.get("stem", ""), cl)
                if p:
                    it["page"] = p; n += 1
        f.write_text("".join(json.dumps(r, ensure_ascii=False) + "\n" for r in items), encoding="utf-8")
        print(f"{src}: +{n} pages, {sum(1 for r in items if not r.get('page'))} still without page")


def reread(subject, sources, per_call=12):
    """D.1 vision pass for scans / poor OCR: every item of the given sources is re-read from its page images (one
    call per page group), tag vision-read; items the model cannot find keep their OCR text."""
    srows = {json.loads(l)["id"]: json.loads(l) for l in (KB / subject / "sources.jsonl").read_text().splitlines() if l.strip()}
    from concurrent.futures import ThreadPoolExecutor
    for src in sources:
        f = KB / subject / "items" / f"{src}.jsonl"
        items = [json.loads(l) for l in f.read_text().splitlines() if l.strip()]
        pdf = KB / subject / srows[src]["path"]
        npages = int(next(l.split()[-1] for l in subprocess.run(["pdfinfo", str(pdf)], capture_output=True, text=True).stdout.splitlines() if l.startswith("Pages:")))
        groups = {}
        for it in items:
            if it.get("page"):
                groups.setdefault(it["page"], []).append(it)
        jobs = [(p, g[i:i + per_call]) for p, g in groups.items() for i in range(0, len(g), per_call)]

        def one(job):
            p, g = job
            pages = [x for x in (p, p + 1) if x <= npages]
            content = [{"type": "image_url", "image_url": {"url": "data:image/png;base64," + base64.b64encode(page_png(pdf, x, 150)).decode()}} for x in pages]
            recs = [{"id": it["id"], "stem": it.get("stem", ""), "choices": it.get("choices", [])} for it in g]
            content.append({"type": "text", "text": PAGE_PROMPT.format(recs=json.dumps(recs, ensure_ascii=False))})
            return chat(content).get("items", [])
        with ThreadPoolExecutor(8) as ex:
            outs = [x for r in ex.map(one, jobs) for x in r]
        by = {o.get("id"): o for o in outs if o.get("found")}
        n = 0
        for it in items:
            o = by.get(it["id"])
            if o and o.get("stem"):
                if o["stem"] != it.get("stem") or (it.get("choices") and o.get("choices") and o["choices"] != it["choices"]):
                    n += 1
                it["stem"] = o["stem"]
                if it.get("choices") and o.get("choices"):
                    it["choices"] = o["choices"]
                it["tags"] = [t for t in it["tags"] if t != "needs_review"] + (["vision-read"] if "vision-read" not in it["tags"] else [])
        f.write_text("".join(json.dumps(r, ensure_ascii=False) + "\n" for r in items), encoding="utf-8")
        print(f"{src}: {len(jobs)} page calls, {len(by)}/{len(items)} items re-read, {n} changed")


if __name__ == "__main__":
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("cmd", choices=["paper", "book", "gkb", "blind", "fix", "reread", "repage"])
    ap.add_argument("subject")
    ap.add_argument("source", nargs="?")
    ap.add_argument("--key"); ap.add_argument("--year", type=int); ap.add_argument("--n", type=int, default=20)
    ap.add_argument("--sources"); ap.add_argument("--review", action="store_true")
    a = ap.parse_args()
    if a.cmd == "paper":
        split_paper(a.subject, a.source, a.key, a.year)
    elif a.cmd == "book":
        split_book(a.subject, a.source)
    elif a.cmd == "gkb":
        split_gkb(a.subject, a.source)
    elif a.cmd == "repage":
        repage(a.subject, a.sources.split(","))
    elif a.cmd == "reread":
        reread(a.subject, a.sources.split(","))
    elif a.cmd == "fix":
        fix(a.subject, review=a.review)
    else:
        blind(a.subject, a.n, a.sources.split(",") if a.sources else None)
