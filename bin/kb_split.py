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
import os
import urllib.error
import urllib.request
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
KB = ROOT / "kb"
MODEL = "qwen4-max"
FRESH = False   # --fresh: ignore a cached ocr/<source>/.../split.json


LSERVER = os.environ.get("KB_LSERVER", "http://127.0.0.1:11434/v1/chat/completions")
LMODEL = os.environ.get("KB_LMODEL", "gpt-6.1-sol")
_route = {"to": os.environ.get("KB_LLM", "ali")}   # ali (Token Plan qwen4-max) | lserver (fleet gpt-6.1-sol)


def _post(url, body, hdr, timeout):
    rq = urllib.request.Request(url, json.dumps(body).encode(), {"Content-Type": "application/json", **hdr})
    with urllib.request.urlopen(rq, timeout=timeout) as r:
        return json.loads(r.read())["choices"][0]["message"]["content"]


def chat(content, model=MODEL, js=True, timeout=900, tries=5):
    """one model call; the Token Plan quota running out (429 insufficient_quota) switches the rest of the run to
    the fleet lserver (plan 06-11 Dependencies: lserver gpt-6.1-sol or qwen) -- model used lands in MODEL_USED"""
    err = None
    for i in range(tries):
        try:
            if _route["to"] == "lserver":
                body = {"model": LMODEL, "messages": [{"role": "user", "content": content}]}
                if js:
                    body["response_format"] = {"type": "json_object"}
                txt = _post(LSERVER, body, {"Authorization": "Bearer x"}, timeout)
                MODEL_USED.add(LMODEL)
            else:
                body = {"model": model, "messages": [{"role": "user", "content": content}]}
                if js:
                    body["response_format"] = {"type": "json_object"}
                import aliyun   # plan 16 P.2/P.3: pay-as-you-go key first, Token Plan second; one ledger row per call
                txt = aliyun.post("/compatible-mode/v1/chat/completions", body, script="kb_split", model=model,
                                  units=aliyun.chat_tokens, timeout=timeout)["choices"][0]["message"]["content"]
                MODEL_USED.add(model)
            return loads_lenient(re.search(r"\{.*\}", txt, re.S).group(0)) if js else txt
        except urllib.error.HTTPError as e:
            err = e
            print(f"  chat retry {i + 1}: HTTP {e.code}", file=sys.stderr, flush=True)
            time.sleep(15 * (i + 1)); continue
        except RuntimeError as e:
            err = e
            if type(e).__name__ == "OutOfQuota" and _route["to"] == "ali":
                print(f"  {e} -> lserver {LMODEL}", file=sys.stderr)   # every Aliyun key out: the fleet model, said once
                _route["to"] = "lserver"
                continue
            print(f"  chat retry {i + 1}: {str(e)[:100]}", file=sys.stderr, flush=True)
            time.sleep(15 * (i + 1))   # 429 rate / 5xx backoff
        except Exception as e:  # noqa: BLE001 -- retry transport and JSON errors alike
            err = e
            print(f"  chat retry {i + 1}: {type(e).__name__} {str(e)[:100]}", file=sys.stderr, flush=True)
            time.sleep(15 * (i + 1))
    raise SystemExit(f"model call failed: {err}")


MODEL_USED = set()


def loads_lenient(t):
    """model JSON with raw LaTeX: a backslash that is not a JSON escape (\\sqrt, \\in, \\{) is doubled, and so is one
    that IS a JSON escape but begins a TeX command (\\frac, \\neq, \\rho, \\times, \\beta: \\f \\n \\r \\t \\b + a letter
    would decode to a control character -- MEASURED physics render 2026-12-01, math books 2026-12-02 'Invalid \\escape')"""
    try:
        return json.loads(t)
    except json.JSONDecodeError:
        pass
    tex = r"(?:frac|forall|flat|neq|ne|nabla|neg|not|notin|ni|nu|nleq|ngeq|right|rho|rangle|rbrace|rceil|rfloor|rm|times|to|" \
          r"theta|tau|tan|text|textbf|top|triangle|tfrac|tilde|beta|bar|boldsymbol|bm|bot|backslash|big|bigl|bigr|binom|because|bullet|boxed)(?![a-zA-Z])"
    t = re.sub(r'(?<!\\)((?:\\\\)*)\\(?=' + tex + r'|[^"\\/bfnrtu])', r"\1\\\\", t)
    return json.loads(t)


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
 "items": [{{"q": "<question number as printed, e.g. 21; a sub-question (1)/(2) of question 15 is 15.1 / 15.2 (never 151);
   writing tasks w1, w2>",
   "section": "{sections}",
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


# plan 10 D: Chinese (yuwen) papers have no listening/cloze -- their own section names (the item's "section" field)
SECTIONS = {"english": "listening|single-choice|cloze|grammar-fill|reading|seven-choose-five|writing|other",
            "chinese": "informational-reading|classical-chinese|poetry|dictation|literary-reading|language-use|"
                       "micro-writing|essay|other"}


SCI_PROMPT = """You split a Beijing gaokao exam paper (OCR markdown below) into {subject} question items for a question
bank.  {scope}  COPY text exactly as it appears (fix nothing except joining lines broken by the OCR); keep LaTeX
($...$) as given; never translate or paraphrase.  Return JSON:
{{"paper": {{"minutes": <exam minutes for {subject} alone: 90 for a {subject}-only paper; for a combined science paper
   use 150 x {subject} points / 300>, "points": <{subject} points: 100 for a {subject}-only paper, else the sum of the
   {subject} item scores>}},
 "passages": [{{"pid": "p1", "title": "<question number>", "text": "<the shared stem of a multi-part question: the
   material, experiment description, figure/table captions, up to the first sub-question>"}}],
 "items": [{{"q": "<question number as printed; a sub-question of a multi-part question is <n>.<k>, e.g. 18.2 for (2)
     of question 18>",
   "section": "choice|non-choice",
   "type": "choice|blank|open",
   "stem": "<a choice question: its full question text; a sub-question: only its own text (the shared part is the
     passage)>",
   "choices": ["A. ...", "B. ..."],
   "passage": "<pid of the shared stem or null>",
   "answer": "<the official answer from the answer key text when present; empty string when no key is given>",
   "score": <points of this item when printed for it (a choice question: the per-question points), else null>,
   "q_points": <points of the whole numbered question as printed in its header, e.g. 12 when the header prints 12 points; null if none>,
   "figure": <true when the item or its shared stem refers to a figure / chart / table image>}}]}}
Every numbered {subject} question must be covered: a choice question is one item; a multi-part non-choice question is
one passage + one item per sub-question (a question with no sub-parts is one item).  Do not invent answers: copy them
only from the answer key text.
{key_note}
=== PAPER ===
{md}
"""
SCI_SCOPE = {"biology": "The paper may be a combined science paper (physics + chemistry + biology, 2016-2019): extract "
             "ONLY the biology questions (in Beijing combined science usually questions 1-5 and 29-31); skip the others."}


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
    tmpl = PAPER_PROMPT if subject in ("english", "chinese") else SCI_PROMPT
    prompt = tmpl.format(subject=subject, key_note=note, md=md, scope=SCI_SCOPE.get(subject, ""), sections=SECTIONS.get(subject, SECTIONS["english"])) + (f"\n=== KEY ===\n{key_md}" if key_md else "")
    t0 = time.time()
    raw = md_paths[0].parent / "split.json"     # the model's split, kept so write_items can be re-run without a call
    if raw.exists() and not FRESH:
        out = json.loads(raw.read_text())
    else:
        out = chat(prompt)
        raw.write_text(json.dumps(out, ensure_ascii=False, indent=1))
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


def _anchor(md, text, start=0):
    """offset of text in md: the longest of its first 30/15/8 chars found at or after start, else -1"""
    t = re.sub(r"\s+", " ", text or "").strip()
    for k in (30, 15, 8):
        if len(t) >= k:
            i = md.find(t[:k], start)
            if i >= 0:
                return i
    return -1


def fig_span(it, stem, passages, pids, md, all_items, imgs, subject):
    """science papers: the crops whose markdown link lies between this item's text (or its shared stem) and the next
    item's text -- a compact paper puts several figures per page, so a fixed window over-assigns"""
    mdn = re.sub(r"[ \t]+", " ", md)
    ptxt = next((x["text"] for x in passages if x["id"] == pids.get(it.get("passage"))), "")
    starts = [i for i in (_anchor(mdn, ptxt), _anchor(mdn, stem)) if i >= 0]
    if not starts:
        return []
    a = min(starts)
    b0 = max(starts)
    nxt = [_anchor(mdn, x.get("stem", ""), b0 + 10) for x in all_items if x is not it] + \
          [_anchor(mdn, x.get("text", ""), b0 + 10) for x in passages if x["text"] != ptxt]
    nxt = [i for i in nxt if i > b0]
    qn = str(it.get("q", "")).split(".")[0]
    for m in re.finditer(r"\n\s*#?\s*(\d{1,2})\s*[.．、]", mdn[b0 + 10:]):   # next printed question number
        if m.group(1) != qn:
            nxt.append(b0 + 10 + m.start())
            break
    b = min(nxt) if nxt else len(mdn)
    seg = mdn[a:b]
    return [str(p.relative_to(KB / subject)) for p in imgs if f"images/{p.name}" in seg]


def write_items(subject, source, out, md, cl, year, secs, ocr_dir):
    hay = grams(md)
    src_rows = {json.loads(l)["id"]: json.loads(l) for l in (KB / subject / "sources.jsonl").read_text().splitlines() if l.strip()}
    srow = src_rows.get(source, {})
    year = year or srow.get("year")
    minutes = (out.get("paper") or {}).get("minutes") or 120
    points = (out.get("paper") or {}).get("points") or 150
    mock = re.match(r"^(hd|xc|cy|dc)-(ym|em|qm)-(\d{4})$", source)   # plan 06-11 Phase M: Haidian / Xicheng yimo / ermo
    short = (source.replace("bjgk-", "bjgk.") if source.startswith("bjgk-")
             else f"{mock[1]}-{mock[2]}.{mock[3]}" if mock else source)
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
        elif source.startswith("bjgk-") or mock:   # exam paper sub-question: q18.2 (plan 06 Context id example)
            iid = f"{subject}.{short}.q" + ".".join(segs)
        else:                # textbook exercise: u<unit>.<section>.<n>
            iid = f"{subject}.{short}.u" + ".".join(segs)
        if iid in seen:
            iid += f"-{len(items)}"
        seen.add(iid)
        cur = re.compile(r"(?<!\\)\$(?=\s?(?:\d|_{2,}))" if subject == "english" else r"(?!)")   # English: a price, not TeX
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
        if score is None and it.get("q_points") and "." in str(it.get("q", "")):   # per-part points not printed
            nsub = sum(1 for x in out.get("items", []) if str(x.get("q", "")).split(".")[0] == str(it["q"]).split(".")[0])
            score = round(float(it["q_points"]) / max(1, nsub), 2)
            tags.append("score-split")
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
        if it.get("figure") and imgs and subject not in ("english", "chinese"):
            row["figures"] = fig_span(it, stem, passages, pids, md, out.get("items", []), imgs, subject)
        elif it.get("figure") and imgs:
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
    nums = sorted({int(m.group(1)) for r in items for m in [re.search(r"\.q(\d+)(?:\.\d+)?$", r["id"])] if m})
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
 "items": [{{"q": "<unit-or-chapter>.<section-or-page>.<exercise number>, e.g. 2.reading.3 or 3.2.1 (chapter 3, section
   2, exercise 1; chapter review exercises use review as the section)", "unit": "<unit or chapter number>",
   "type": "choice|blank|open|essay", "stem": "...", "choices": ["A. ..."], "passage": "<pid or null>",
   "answer": "<only when the book prints it, else empty>", "figure": <true|false>}}]}}
=== CHUNK ===
{md}
"""


def split_book(subject, source, chunk_chars=60000):
    md_paths, cl = ocr_files(subject, source)
    md = "\n\n".join(p.read_text() for p in md_paths)
    srow = {json.loads(l)["id"]: json.loads(l) for l in (KB / subject / "sources.jsonl").read_text().splitlines() if l.strip()}[source]
    parts = re.split(r"(?m)^(?=# .*(?:Unit|UNIT|单元|第\s*\d+\s*章)\s*\d?)", md)
    chunks, cur = [], ""
    for p in parts:
        if len(cur) + len(p) > chunk_chars and cur:
            chunks.append(cur); cur = ""
        cur += p
    if cur:
        chunks.append(cur)
    allp, alli, t0 = [], [], time.time()
    from concurrent.futures import ThreadPoolExecutor
    with ThreadPoolExecutor(3) as ex:   # Token Plan 429 at 6 when other subjects run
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


def tabular_html(q):
    """GAOKAO-Bench keeps some tables as LaTeX tabular (MathJax cannot typeset it): -> an HTML table like MinerU's,
    cells keep their inline TeX; \\multirow/\\multicolumn become rowspan/colspan, array line breaks become spaces"""
    def cell(c):
        c = c.strip()
        m = re.match(r"\\multicolumn\{(\d+)\}\{[^}]*\}\{(.*)\}$", c, re.S)
        if m:
            return f'<td colspan="{m.group(1)}">{cell(m.group(2))[4:-5]}</td>'
        m = re.match(r"\\multirow(?:\[\w\])?\{(\d+)\}\{\*\}\{(.*)\}$", c, re.S)
        if m:
            return f'<td rowspan="{m.group(1)}">{cell(m.group(2))[4:-5]}</td>'
        c = re.sub(r"\$\\begin\{array\}\{[^}]*\}(.*?)\\end\{array\}\$", lambda x: re.sub(r"\\text \{ ([^}]*) \}", r"\1", x.group(1)).replace("\\\\", " "), c, flags=re.S)
        c = re.sub(r"\$\\begin\{array\}\{[^}]*\}", "", c).replace("\\end{array}$", "").replace("\\\\", " ")
        c = re.sub(r"\\text \{ ([^}]*) \}", r"\1", c)
        if c.count("$") % 2:   # a broken nesting in the db row (array opened inside a math run): math-wrap the head
            c = "$" + c.lstrip() if not c.lstrip().startswith("$") else c.replace("$", "", 1)
        if "$" not in c and re.search(r"\\(?:mathrm|circ)|\^\{", c):   # bare TeX left after unwrapping an array
            c = "$" + c.strip() + "$"
        return f"<td>{c}</td>"

    def table(m):
        rows = [r for r in re.split(r"\\\\\s*\\hline|\\hline", m.group(1)) if r.strip()]
        return "<table>" + "".join("<tr>" + "".join(cell(c) for c in re.split(r"(?<!\\)&", r)) + "</tr>" for r in rows) + "</table>"
    return re.sub(r"\\begin\{tabular\}\{[^}]*\}(.*?)\\end\{tabular\}", table, q, flags=re.S)


def split_gkb(subject, source):
    d = KB / subject / "raw" / source
    rows, n = [], 0
    mpp = 150 / 300 if subject in ("physics", "chemtry", "biology") else 120 / 150   # national science paper: 150 min / 300 pts
    for f in sorted(d.glob("*.json")):
        kind = f.stem.split("_", 2)[-1]
        for e in json.load(open(f))["example"]:
            n += 1
            ans = e.get("answer")
            if isinstance(ans, list):
                ans = "".join(map(str, ans)).strip()
            elif isinstance(ans, str) and ans.startswith("["):
                ans = " ".join(json.loads(ans.replace("'", '"')))
            else:
                ans = str(ans or "").strip()
            pre = "gkmm" if source.startswith("gkmm") else "gkb"   # GAOKAO-MM ids must not collide with GAOKAO-Bench
            iid = f"{subject}.{pre}.{e.get('year')}.{re.sub(r'[^a-z0-9]', '', kind.lower())[:12]}{e.get('index')}"
            figs = [f"raw/{source}/img/{Path(x).name}" for x in e.get("picture") or [] if (d / "img" / Path(x).name).exists()]
            rows.append({"id": iid, "knowledge": [f"{subject}.K.0"], "time_s": round(mpp * 60 * float(e.get("score") or 1), 1),
                         "answer": ans or "pending", "stem": re.sub(r"(?<!\\)\$(?=\s?\d)", r"\\$", e.get("question", "")) if subject == "english" else tabular_html(e.get("question", "")), "type": "choice" if "MCQ" in f.name else "open",
                         "solutions": [{"src": "official", "text": e.get("analysis") or ans}] if ans else [],
                         "answer_src": "official", "score": float(e.get("score") or 0), "source": source,
                         "source_kind": "db", "source_rank": 5, "year": int(e["year"]) if str(e.get("year", "")).isdigit() else None,
                         "region": "national", "section": kind, "fidelity": 1.0,
                         "tags": ["knowledge-pending", "national", str(e.get("category", "")).strip("（）() ")],
                         **({"figures": figs} if figs else {})})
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
    with tempfile.TemporaryDirectory(prefix="kbblind.") as d:  # mkdtemp leaked 27k dirs / 13.7G -> c16 /tmp full
        tmp = Path(d)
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
        nopage = [i for i in items if not i.get("page") and i["id"] not in done_ids]
        if nopage and n >= len(items):   # full check (plan 16 I): an item with no page cannot be compared -> a MISS
            for it in nopage:            # row (fix() skips it: fixed_tried) + needs_review with a reason on the item
                rows.append({"id": it["id"], "source": src, "page": None, "exact": False, "first_exact": False,
                             "fixed_tried": True, "problems": ["no page: item not located in the source pdf (repage found none)"],
                             "model": None, "ts": time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime())})
                print(f"MISS {it['id']} no page -> needs_review")
            for it in items:
                if it in nopage:
                    if "needs_review" not in it["tags"]:
                        it["tags"].append("needs_review")
                    it.setdefault("review_reason", "题目在原卷中未能定位到页码，无法与原页比对题干（识别检查未做）")
            f.write_text("".join(json.dumps(r, ensure_ascii=False) + "\n" for r in items), encoding="utf-8")
            with open(out, "a", encoding="utf-8") as fh:
                fh.write("".join(json.dumps(r, ensure_ascii=False) + "\n" for r in rows[-len(nopage):]))
        items = [i for i in items if i.get("page")]
        rnd = random.Random(f"{seed}{src}")
        for it in rnd.sample(items, min(n, len(items))):
            if it["id"] not in done_ids:
                todo.append((it, KB / subject / s["path"]))
    from concurrent.futures import ThreadPoolExecutor

    def one(arg):
        it, pdf = arg
        rec = {k: it.get(k) for k in ("stem", "choices", "figures") if it.get(k)}
        try:
            imgs = [page_png(pdf, it["page"])]
        except Exception as e:  # noqa: BLE001 -- a render failure is not a verdict: skipped, a re-run retries it
            print(f"SKIP {it['id']}: page render failed ({type(e).__name__})")
            return None
        try:
            imgs.append(page_png(pdf, it["page"] + 1))
        except Exception:  # noqa: BLE001 -- last page
            pass
        content = [{"type": "image_url", "image_url": {"url": "data:image/png;base64," + base64.b64encode(b).decode()}} for b in imgs]
        content.append({"type": "text", "text": BLIND_PROMPT.format(rec=json.dumps(rec, ensure_ascii=False))})
        try:
            r = chat(content)
        except SystemExit as e:   # a failed call is not a verdict: the item stays unchecked, a re-run retries it
            print(f"SKIP {it['id']}: {e}")
            return None
        return {"id": it["id"], "source": it["source"], "page": it["page"], "exact": bool(r.get("exact")),
                "first_exact": bool(r.get("exact")),
                "problems": r.get("problems", []), "model": LMODEL if _route["to"] == "lserver" else MODEL, "ts": time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime())}
    with ThreadPoolExecutor(int(os.environ.get("KB_BLIND_W", "8"))) as ex, open(out, "a", encoding="utf-8") as fh:
        for r in ex.map(one, todo):   # appended per row: a long run (plan 16 I, 12k items) that dies keeps its verdicts
            if r is None:
                continue
            rows.append(r)
            fh.write(json.dumps(r, ensure_ascii=False) + "\n"); fh.flush()
            print(("ok  " if r["exact"] else "MISS") + f" {r['id']} p{r['page']} {'; '.join(r['problems'])[:120]}", flush=True)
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
    miss = [r for r in rows if not r["exact"] and (not r.get("fixed_tried") or
                                                   any("call failed" in x for x in r.get("problems", [])))]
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
        try:
            r = chat(content)
        except SystemExit:
            r = {"found": False}
        new = dict(it)
        if r.get("found"):
            new["stem"] = r.get("stem") or it.get("stem")
            if it.get("choices"):
                new["choices"] = r.get("choices") or it["choices"]
            new["page"] = pages[min(max(int(r.get("page_offset") or 0), 0), len(pages) - 1)]
            rr = it.get("review_reason") or ""   # a needs_review for an ANSWER reason (disagree, no audio, open writing)
            ocr_only = not rr or "题干识别检查" in rr   # survives a stem fix -- plan 16 I: 60 such tags were dropped
            new["tags"] = [t for t in it["tags"] if t != "needs_review" or not ocr_only] + ["vision-fixed"]
        rc = {k: new.get(k) for k in ("stem", "choices", "figures") if new.get(k)}
        imgs = [page_png(pdf, new["page"])] + ([page_png(pdf, new["page"] + 1)] if new["page"] < npages else [])
        c2 = [{"type": "image_url", "image_url": {"url": "data:image/png;base64," + base64.b64encode(x).decode()}} for x in imgs]
        c2.append({"type": "text", "text": BLIND_PROMPT.format(rec=json.dumps(rc, ensure_ascii=False))})
        try:
            v = chat(c2)
        except SystemExit as e:
            v = {"exact": False, "problems": [f"re-check call failed: {e}"]}
        if not v.get("exact") and "needs_review" not in new["tags"]:
            new["tags"].append("needs_review")
        if not v.get("exact") and not new.get("review_reason"):   # plan 16 I: a review tag carries its reason
            new["review_reason"] = "题干与原页比对（盲测 + 看图重读）仍有出入：" + "；".join(v.get("problems") or b["problems"])[:300]
        return b, new, bool(v.get("exact")), v.get("problems", [])

    with ThreadPoolExecutor(4) as ex:   # 8 hits the Token Plan 429 limit on vision calls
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
        b.update({"first_exact": b.get("first_exact", False), "first_problems": b.get("first_problems", b["problems"]), "exact": ok,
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
            try:
                return chat(content).get("items", [])
            except SystemExit as e:   # one bad page group keeps its OCR text; the blind check still samples it
                print(f"  {src} p{p}: re-read failed ({e}); {len(g)} items keep OCR text")
                return []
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
    ap.add_argument("--fresh", action="store_true", help="re-call the model even when split.json is cached")
    a = ap.parse_args()
    FRESH = a.fresh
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
