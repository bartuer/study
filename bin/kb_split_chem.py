#!/usr/bin/env python3
"""kb_split_chem -- plan 08 Phase D (Chemistry) on top of the shared splitter bin/kb_split.py (plan 11 D).

    python3 bin/kb_split_chem.py papers [--only bjgk-2024,...]   # all Beijing papers (keys joined), parallel
    python3 bin/kb_split_chem.py books  [--only tb-pep-bx1,...]  # textbook exercises, chunked per chapter
    python3 bin/kb_split_chem.py db                              # GAOKAO-Bench + GAOKAO-MM chemistry (no OCR)
    then: python3 bin/kb_split.py blind chemtry; python3 bin/kb_split.py fix chemtry --review

What differs from the English papers (why a wrapper, not a copy):
- 2016-2019 are SCIENCE COMBINED papers (biology + chemistry + physics, 150 min / 300 pts): only the chemistry
  questions (choice 6-12, open 25-28) become items.  2020-2025 are chemistry-only (90 min / 100 pts).
- Open questions are one shared stem + numbered sub-questions (1)(2)... with circled parts: the shared stem (and its
  flow chart / data table) goes to passages.jsonl, each sub-question is one item, id <..>.q<N>.<sub>
  (Context "Item schema": chemtry.bjgk.2024.q18.2).
- Formulas: LaTeX \\mathrm{...} with _ / ^, never \\ce{} -- the vendored MathJax (lab/vendor/mathjax@3.2.2/tex-svg.js)
  cannot load the mhchem extension, so \\ce fails the render check (MEASURED 2026-12-01).
- Answer keys that are separate sources: bjgk-2016-key, bjgk-2019-key, bjgk-2023-key; 2025 has none (answer-pending).
- Textbooks: chapters are "di X zhang" headings, exercises are the end-of-section and end-of-chapter blocks; ids
  chemtry.tb-<edition>-<book>.<chapter>.<section>.<n>.
- GAOKAO-MM items carry their pictures (raw/gkmm-chemtry/img/...) as figures; ids chemtry.gkmm.<year>.mcqs<index>.
"""
import argparse
import json
import re
import sys
import time
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import kb_split as S  # noqa: E402

SUBJ = "chemtry"
SUBJ_EN = "chemistry"      # the subject word in inline prompts (kb_split_phys.py sets "physics")
NO_KEY = {"bjgk-2025"}    # papers with no official key anywhere: key_pass skips them
KEY_FORMULA = "formulas in LaTeX $\\mathrm{...}$, never \\ce; a structure drawn as a picture -> describe it as a structural formula in text"
KEYS = {"bjgk-2016": "bjgk-2016-key", "bjgk-2019": "bjgk-2019-key", "bjgk-2023": "bjgk-2023-key"}
PAPERS = [f"bjgk-{y}" for y in range(2016, 2026)]
BOOKS = [f"tb-{e}-{b}" for e in ("pep", "lk") for b in ("bx1", "bx2", "xb1", "xb2", "xb3")]

FORMULA = """Formulas: write every chemical formula, ion, equation and number with units in LaTeX inside $...$ using
\\mathrm{...}, _ and ^ (e.g. $\\mathrm{SO_4^{2-}}$, $\\mathrm{2H_2O_2 \\xrightarrow{MnO_2} 2H_2O + O_2\\uparrow}$);
NEVER use \\ce{...}.  Keep the OCR's LaTeX when it is already valid; repair only obvious OCR garbage."""

PAPER_PROMPT = """You split a Beijing gaokao CHEMISTRY exam paper (OCR markdown below) into question items for a
question bank.  COPY the Chinese text exactly as it appears (fix nothing except joining lines broken by the OCR and
undoing OCR column interleaving, e.g. choices of the next question that landed inside this one); never translate
or paraphrase.
{scope}
Sub-questions: a non-choice question has a shared stem (background text, flow chart description, data table, given
information) followed by sub-questions (1), (2), ... (each may have parts with circled numbers).  Put the shared stem
in "passages" and make EACH numbered sub-question (1), (2), ... one item with q "<N>-<sub>" (e.g. "18-2"); its circled
parts stay inside that item's stem.  A choice question is one item with q "<N>".
""" + FORMULA.replace("{", "{{").replace("}", "}}") + """
Return JSON:
{{"paper": {{"minutes": <exam minutes from the header>, "points": <total points from the header>}},
 "passages": [{{"pid": "p17", "title": "<question number>", "text": "<the shared stem>"}}],
 "items": [{{"q": "6" | "17-2",
   "section": "choice|open",
   "type": "choice|blank|open",
   "stem": "<the question / sub-question text; blanks as ____>",
   "choices": ["A. ...", "B. ...", "C. ...", "D. ..."],
   "passage": "<pid of the shared stem or null>",
   "answer": "<the official answer from the answer key text when present, copied; empty string when not given>",
   "score": <points of this item: choice from the section header; a sub-question from the key's marks when given,
     else the question's points divided evenly over its sub-questions>,
   "figure": <true when the item or its shared stem refers to a picture / chart / apparatus / structure>}}]}}
Every chemistry question in scope must be present.  Do not invent answers: copy them only from the answer key text.
{key_note}
=== PAPER ===
{md}
"""

SCOPE_COMBINED = ("This is a SCIENCE COMBINED paper (biology, chemistry, physics; 150 min, 300 pts).  Extract ONLY the "
                  "chemistry questions: choice questions 6-12 and open questions 25-28 (numbering as printed).  Skip "
                  "biology and physics entirely, and skip the solutions/analysis text except to read answers.")
SCOPE_CHEM = "This is a chemistry-only paper.  Extract every question."

BOOK_PROMPT = """You extract the EXERCISES from one chapter of a Chinese high-school chemistry textbook ({title}, OCR
markdown below).  An exercise = a numbered task the student must answer in the blocks titled like "lianxi yu yingyong"
(practice and application, after a section) or "fuxi yu tigao" (review, end of chapter), or the Lu-ke equivalents
(exercises at the end of a section / chapter).  Skip body text, examples with printed solutions, experiments,
"thinking and discussion" prompts and teacher notes.  COPY text exactly; never paraphrase.
""" + FORMULA.replace("{", "{{").replace("}", "}}") + """
Return JSON:
{{"passages": [],
 "items": [{{"q": "<chapter number>-<section number, 0 for the end-of-chapter review>-<exercise number>", e.g. "2-1-3",
   "type": "choice|blank|open", "stem": "...", "choices": ["A. ..."], "passage": null,
   "answer": "<only when the book prints it, else empty>", "figure": <true|false>}}]}}
=== CHAPTER ===
{md}
"""


def fold_chem(s):
    """fidelity tokens for Chinese + LaTeX: one token per CJK char / letter / digit, LaTeX command names, braces,
    spaces and punctuation dropped -- so the OCR's '\\mathbf { S O } _ { 3 }' and the model's '\\mathrm{SO_3}' agree.
    (The shared fold() splits on English words: on 2024 it put 30/35 chemistry items under needs_review.)"""
    s = re.sub(r"<[^>]+>|!\[\]\([^)]*\)", " ", s)
    s = re.sub(r"\\[A-Za-z]+", " ", s)
    return [c for c in s.lower() if re.match(r"[a-z0-9\u4e00-\u9fff]", c)]


S.fold = fold_chem
IMG = re.compile(r"images/([0-9a-f]{20,}\.(?:jpg|png))")


def tex_fix(s):
    """C_nH -> C_{n}H: MathJax 3.2.2 rejects an unbraced letter subscript followed by more letters inside \\mathrm
    (MEASURED: $\\mathrm{C_nH_{2n+2}}$ errors, $\\mathrm{C_{n}H_{2n+2}}$ renders)."""
    return re.sub(r"(?<=[A-Za-z)\]])_([a-z])(?=[A-Za-z])", r"_{\1}", s) if isinstance(s, str) else s


def fix_tex_file(source):
    f = S.KB / SUBJ / "items" / f"{source}.jsonl"
    rows = [json.loads(l) for l in f.read_text().splitlines() if l.strip()]
    for r in rows:
        r["stem"] = tex_fix(r.get("stem", "")); r["answer"] = tex_fix(r["answer"])
        if r.get("choices"):
            r["choices"] = [tex_fix(c) for c in r["choices"]]
        for x in r.get("solutions") or []:
            x["text"] = tex_fix(x["text"])
    f.write_text("".join(json.dumps(r, ensure_ascii=False) + "\n" for r in rows), encoding="utf-8")


def chem_ids(source):
    """post-pass over items/<source>.jsonl: ids q18-2 -> q18.2 (papers), tb-..q2-1-3 -> tb-...2.1.3 (books), the
    plan's Item-schema rule; figures = the OCR crops the item's own text (stem, choices, answer, shared stem)
    references; page = MinerU's page of the stem, else the previous item's page (items are in paper order)."""
    f = S.KB / SUBJ / "items" / f"{source}.jsonl"
    rows = [json.loads(l) for l in f.read_text().splitlines() if l.strip()]
    pas = {p["id"]: p for p in (json.loads(l) for l in (S.KB / SUBJ / "passages.jsonl").read_text().splitlines() if l.strip())} \
        if (S.KB / SUBJ / "passages.jsonl").exists() else {}
    imgdir = next((S.KB / SUBJ / "ocr" / source).rglob("images"), None)
    seen, last = set(), None
    for r in rows:
        txt = " ".join([r.get("stem", ""), r["answer"], *r.get("choices", []), pas.get(r.get("passage"), {}).get("text", "")])
        figs = [str((imgdir / m).relative_to(S.KB / SUBJ)) for m in dict.fromkeys(IMG.findall(txt))
                if imgdir and (imgdir / m).exists()]
        if figs:
            r["figures"] = figs
        if r.get("source_kind") != "db" and not source.startswith("tb-") and "vision-split" not in r["tags"]:
            # vision split: the OCR-text fidelity gate measures the OCR, not the item -> the blind check (every
            # paper item, not a sample) decides needs_review instead
            r["tags"] = [t for t in r["tags"] if t != "needs_review"] + ["vision-split"]
        r["page"] = r.get("page") or last
        last = r["page"]
        if r["page"] is None:
            r.pop("page")
        i = r["id"]
        if source.startswith("tb-"):
            i = re.sub(r"\.q(\d+)-(\d+)-(\d+)(-\d+)?$", lambda m: f".{m[1]}.{m[2]}.{m[3]}" + (m[4] or ""), i)
        else:
            i = re.sub(r"\.q(\d+)-(\d+)(-\d+)?$", lambda m: f".q{m[1]}.{m[2]}" + (m[3] or ""), i)
        while i in seen:
            i += "x"
        seen.add(i)
        r["id"] = i
    f.write_text("".join(json.dumps(r, ensure_ascii=False) + "\n" for r in rows), encoding="utf-8")
    fix_tex_file(source)
    return rows


VISION_NOTE = """The PAGE IMAGES above are the ground truth: copy every stem, choice and answer from the images.  The OCR
markdown below is only a helper: it drops inline formulas (e.g. 'HCl' vanishes), garbles scanned pages and
interleaves columns, so never copy a gap from it.  Use the markdown for exactly one thing: figure references --
where the item's region of the page holds a picture / chart / structure, put the markdown's ![](images/...) line for
that picture into the stem (or the answer, for a structure drawn in the key) at the same place."""


def pages_png(pdf, dpi):
    import base64
    import subprocess
    import tempfile
    tmp = Path(tempfile.mkdtemp(prefix="kbchem."))
    subprocess.run(["pdftoppm", "-r", str(dpi), "-png", str(pdf), str(tmp / "p")], check=True)
    return [{"type": "image_url", "image_url": {"url": "data:image/png;base64," + base64.b64encode(f.read_bytes()).decode()}}
            for f in sorted(tmp.glob("*.png"))]


# photo PDFs (no text layer): chemistry pages MEASURED 2026-12-01 by one qwen4-max call over 50 dpi thumbnails
PHOTO_PAGES = {"bjgk-2019": [3, 4, 5, 6, 7, 13, 14, 15, 16, 17], "bjgk-2019-key": list(range(15, 27))}


def chem_pages(pdf, y):
    """combined papers (<= 2019): only the pages that hold chemistry (text layer: questions 6-12 / 25-28 and the
    chemistry key), so the vision call stays small; a page without a text layer is kept."""
    import subprocess
    if Path(pdf).parent.name in PHOTO_PAGES:
        return PHOTO_PAGES[Path(pdf).parent.name]
    n = int(re.search(r"Pages:\s+(\d+)", subprocess.run(["pdfinfo", str(pdf)], capture_output=True, text=True).stdout)[1])
    if y > 2019:
        return list(range(1, n + 1))
    keep = []
    for p in range(1, n + 1):
        t = subprocess.run(["pdftotext", "-f", str(p), "-l", str(p), str(pdf), "-"], capture_output=True, text=True).stdout
        if len(t.strip()) < 50 or re.search(r"(?:^|\D)(?:[6-9]|1[0-2]|2[5-8])\s*[.\uff0e\u3001]", t) and \
                re.search(r"\u6eb6\u6db2|\u53cd\u5e94|\u5316\u5b66|mol", t):   # solution / reaction / chemistry
            keep.append(p)
    # a sub-question page may carry no question number (2016 p17 = q26 continued): fill gaps of <= 2 pages
    return sorted(set(keep) | {q for a, b in zip(keep, keep[1:]) if b - a <= 3 for q in range(a, b)})


def split_paper(source, dpi=110):
    """one vision call per paper: page images (truth) + OCR markdown (figure refs) + key images when separate"""
    y = int(re.search(r"(\d{4})", source)[1])   # bjgk-2021 / hd-ym-2023 (Phase M)
    srows = {json.loads(l)["id"]: json.loads(l) for l in (S.KB / SUBJ / "sources.jsonl").read_text().splitlines() if l.strip()}
    pdf = S.KB / SUBJ / srows[source]["path"]
    md_paths, cl = S.ocr_files(SUBJ, source)
    md = "\n\n".join(p.read_text() for p in md_paths)
    keep = chem_pages(pdf, y)
    imgs = [im for i, im in enumerate(pages_png(pdf, dpi), 1) if i in keep]
    note = "The answer key, when present, is inside the paper (usually at the end)."
    if KEYS.get(source):
        kpdf = S.KB / SUBJ / srows[KEYS[source]]["path"]
        kk = chem_pages(kpdf, y)
        imgs += [im for i, im in enumerate(pages_png(kpdf, dpi), 1) if i in kk]
        note = "The answer key is a separate document: the LAST pages among the images."
    prompt = PAPER_PROMPT.replace("{scope}", SCOPE_COMBINED if y <= 2019 else SCOPE_CHEM).format(
        key_note=note + "\n" + VISION_NOTE, md=md)
    t0 = time.time()
    for _ in range(3):   # a reply whose items are not objects (seen once on 2018) is asked again
        out = S.chat(imgs + [{"type": "text", "text": prompt}], timeout=1800)
        if out.get("items") and all(isinstance(i, dict) for i in out["items"]):
            break
    S.write_items(SUBJ, source, out, md, cl, y, time.time() - t0, md_paths[0].parent)
    print(f"{source}: {len(imgs)} page images")
    rows = chem_ids(source)
    key_pass(source)
    return rows


def key_pass(source, dpi=110):
    """items still answer-pending after the split while a key exists: one more vision call with ONLY the key pages
    and the pending items' ids + stems (2019: the 22-image split call answered 14/30, MEASURED)."""
    f = S.KB / SUBJ / "items" / f"{source}.jsonl"
    rows = [json.loads(l) for l in f.read_text().splitlines() if l.strip()]
    pend = [r for r in rows if "answer-pending" in r["tags"]]
    y = int(re.search(r"(\d{4})", source)[1])   # bjgk-2021 / hd-ym-2023 (Phase M)
    if not pend or not (KEYS.get(source) or source not in NO_KEY):
        return 0
    srows = {json.loads(l)["id"]: json.loads(l) for l in (S.KB / SUBJ / "sources.jsonl").read_text().splitlines() if l.strip()}
    kpdf = S.KB / SUBJ / srows[KEYS.get(source, source)]["path"]
    kk = chem_pages(kpdf, y)
    imgs = [im for i, im in enumerate(pages_png(kpdf, dpi), 1) if i in kk]
    ask = (f"The images are the official answer key / solutions of a Beijing gaokao {SUBJ_EN} paper.  For each item "
           f"below copy its official answer from the key exactly ({KEY_FORMULA}).  Reply JSON {{\"answers\": "
           "{\"<id>\": \"<answer or empty when the key does not give it>\"}}.\n" +
           json.dumps({r["id"]: r.get("stem", "")[:300] for r in pend}, ensure_ascii=False))
    got = S.chat(imgs + [{"type": "text", "text": ask}], timeout=1800).get("answers", {})
    n = 0
    for r in rows:
        a = str(got.get(r["id"]) or "").strip()
        if "answer-pending" in r["tags"] and a:
            r["answer"] = a; r["answer_src"] = "official"; r["solutions"] = [{"src": "official", "text": a}]
            r["tags"] = [t for t in r["tags"] if t != "answer-pending"]; n += 1
    f.write_text("".join(json.dumps(r, ensure_ascii=False) + "\n" for r in rows), encoding="utf-8")
    print(f"{source}: key pass filled {n}/{len(pend)}")
    return n


def png_b64(png):
    import base64
    return {"type": "image_url", "image_url": {"url": "data:image/png;base64," + base64.b64encode(png).decode()}}


def render(pdf, pages, dpi):
    import subprocess
    import tempfile
    out = {}
    tmp = Path(tempfile.mkdtemp(prefix="kbbook."))
    for p in pages:
        subprocess.run(["pdftoppm", "-f", str(p), "-l", str(p), "-r", str(dpi), "-png", str(pdf), str(tmp / f"x{p}")], check=True)
        out[p] = next(tmp.glob(f"x{p}*.png")).read_bytes()
    return out


def exercise_pages(pdf, n):
    """one cheap vision pass over 40 dpi thumbnails (35 per call): which pages hold end-of-section / end-of-chapter
    exercises.  Works the same on the PEP text PDFs and the scanned Lu-ke books."""
    th = render(pdf, range(1, n + 1), 40)
    keep = set()
    for a in range(1, n + 1, 35):
        ps = list(range(a, min(n, a + 34) + 1))
        ask = (f"These are pages {ps[0]}..{ps[-1]} (in order) of a Chinese high-school {SUBJ_EN} textbook.  Which pages "
               "contain student EXERCISES (numbered questions in a practice block after a section, or a review block "
               "at the end of a chapter; including a page that only continues such a block)?  Not body text, not "
               "examples, not experiments.  Reply JSON {\"pages\": [page numbers]}.")
        r = S.chat([png_b64(th[p]) for p in ps] + [{"type": "text", "text": ask}], timeout=900)
        keep |= {int(x) for x in r.get("pages", []) if str(x).isdigit() and ps[0] <= int(x) <= ps[-1]}
    return sorted(keep)


BOOK_VISION = """The images are consecutive pages {pages} of a Chinese high-school chemistry textbook ({title}).  Extract
every student EXERCISE on them (numbered questions of a practice / review block).  COPY the Chinese text exactly as
printed; never paraphrase.  Skip body text, worked examples, experiments.  An exercise cut off at the last page is
still extracted with what is visible; one that starts before the first page is skipped.
""" + FORMULA.replace("{", "{{").replace("}", "}}") + """
Return JSON {{"items": [{{"chapter": <chapter number as printed in the heading / running header, integer>,
  "section": <section number of the practice block, 0 for an end-of-chapter review block>, "n": <exercise number>,
  "page": <the page number (from {pages}) where the exercise starts>, "type": "choice|blank|open",
  "stem": "<the exercise text incl. its sub-questions (1)(2)...; blanks as ____; a table as an HTML table>",
  "choices": ["A. ..."], "answer": "<only when the book prints it, else empty>",
  "figures": [{{"page": <page>, "box": [x0, y0, x1, y1]}}]  -- every picture / apparatus / structure / chart the
     exercise uses, box in 0..1000 of that page image, origin top-left}}]}}
"""


def split_book(source, dpi=110):
    """textbook exercises -> items, vision first (as the papers): thumbnails pick the exercise pages, runs of <= 3
    pages go to qwen4-max at 110 dpi, figures are cropped from the page by the boxes it returns (PNG, LFS) into
    ocr/<source>/figures/.  The MinerU markdown is not needed (Lu-ke books are scans; MinerU runs ~25 s/page on CPU)."""
    import io
    import subprocess
    from PIL import Image
    srows = {json.loads(l)["id"]: json.loads(l) for l in (S.KB / SUBJ / "sources.jsonl").read_text().splitlines() if l.strip()}
    srow = srows[source]
    pdf = S.KB / SUBJ / srow["path"]
    n = int(re.search(r"Pages:\s+(\d+)", subprocess.run(["pdfinfo", str(pdf)], capture_output=True, text=True).stdout)[1])
    t0 = time.time()
    cache = S.KB / SUBJ / "ocr" / source / "exercise_pages.json"   # the page-pick pass costs ~3 min per book
    if cache.exists():
        ex = json.loads(cache.read_text())
    else:
        ex = exercise_pages(pdf, n)
        cache.parent.mkdir(parents=True, exist_ok=True); cache.write_text(json.dumps(ex))
    runs, cur = [], []
    for p in ex:
        if cur and (p != cur[-1] + 1 or len(cur) == 3):
            runs.append(cur); cur = []
        cur.append(p)
    if cur:
        runs.append(cur)
    hi = render(pdf, ex, dpi)

    def one(run):
        ask = BOOK_VISION.format(pages=run, title=srow.get("title") or source)
        for _ in range(3):
            r = S.chat([png_b64(hi[p]) for p in run] + [{"type": "text", "text": ask}], timeout=1200)
            if all(isinstance(i, dict) for i in r.get("items", [])):
                its = r.get("items", [])
                for i in its:   # the model sometimes answers the PRINTED page number: clamp to the pages it saw
                    try:
                        ok = int(i.get("page")) in run
                    except (TypeError, ValueError):
                        ok = False
                    if not ok:
                        i["page"] = run[0]
                return its
        return []
    with ThreadPoolExecutor(6) as tp:
        found = [it for its in tp.map(one, runs) for it in its]
    figdir = S.KB / SUBJ / "ocr" / source / "figures"
    figdir.mkdir(parents=True, exist_ok=True)
    rows, seen = [], set()
    short = source   # tb-pep-bx1
    for it in found:
        try:
            ch, sec, k = int(it.get("chapter") or 0), int(it.get("section") or 0), int(it.get("n") or 0)
        except (TypeError, ValueError):
            continue
        iid = f"{SUBJ}.{short}.{ch}.{sec}.{k}"
        if iid in seen:   # the same exercise seen at a run edge: keep the first (it started on its own page)
            continue
        seen.add(iid)
        figs = []
        for j, fg in enumerate(it.get("figures") or [], 1):
            try:
                pg, (x0, y0, x1, y1) = int(fg["page"]), [max(0, min(1000, float(v))) for v in fg["box"]]
                im = Image.open(io.BytesIO(hi.get(pg) or render(pdf, [pg], dpi)[pg]))
                W, H = im.size
                if x1 - x0 < 20 or y1 - y0 < 20:
                    continue
                out = figdir / f"{ch}.{sec}.{k}-f{j}.png"
                im.crop((int(x0 * W / 1000), int(y0 * H / 1000), int(x1 * W / 1000), int(y1 * H / 1000))).save(out)
                figs.append(str(out.relative_to(S.KB / SUBJ)))
            except (KeyError, TypeError, ValueError):
                continue
        ans = str(it.get("answer") or "").strip()
        tags = ["knowledge-pending", "vision-split"] + ([] if ans else ["answer-pending"])
        row = {"id": iid, "knowledge": [f"{SUBJ}.K.0"], "time_s": 180.0, "answer": ans or "pending",
               "stem": it.get("stem") or "", "type": it.get("type") if it.get("type") in ("choice", "blank", "open") else "open",
               "choices": [c for c in it.get("choices") or [] if c], "source": source, "source_kind": srow.get("kind"),
               "source_rank": srow.get("rank") or 3, "page": int(it.get("page") or 0) or None, "year": srow.get("year"),
               "region": "national", "section": f"{ch}.{sec}", "tags": tags}
        if ans:
            row["answer_src"] = "book"; row["solutions"] = [{"src": "book", "text": ans}]
        if figs:
            row["figures"] = figs
        rows.append({k: v for k, v in row.items() if v is not None})
    rows.sort(key=lambda r: [int(x) for x in r["id"].split(".")[-3:]])
    (S.KB / SUBJ / "items").mkdir(exist_ok=True)
    (S.KB / SUBJ / "items" / f"{source}.jsonl").write_text("".join(json.dumps(r, ensure_ascii=False) + "\n" for r in rows), encoding="utf-8")
    fix_tex_file(source)
    print(f"{source}: {n} pages, {len(ex)} exercise pages in {len(runs)} runs, {len(rows)} exercises, "
          f"{sum(bool(r.get('figures')) for r in rows)} with figures, {time.time() - t0:.0f} s")


def tabular_html(s):
    """GAOKAO-Bench writes tables as LaTeX tabular outside math mode (MathJax cannot render that) -> an HTML table,
    the form MinerU uses for paper tables; cells keep their inline $...$."""
    def one(m):
        rows = [r.replace("\\hline", "").strip() for r in re.split(r"\\\\", m[1])]
        rows = [r for r in rows if r]
        return "<table>" + "".join("<tr>" + "".join(f"<td>{c.strip()}</td>" for c in r.split("&")) + "</tr>" for r in rows) + "</table>"
    return re.sub(r"\\begin\{tabular\}\{[^}]*\}(.*?)\\end\{tabular\}", one, s, flags=re.S)


def split_db():
    """GAOKAO-Bench / GAOKAO-MM chemistry via the shared mapper, then: the raw question text back (the shared mapper
    escapes '$' before a digit, an English money fix that breaks '$1.0 \\mathrm{L}$'), tabular -> HTML, GAOKAO-MM
    pictures as figures, ids chemtry.gkmm.*."""
    for src in (f"gkb-{SUBJ}", f"gkmm-{SUBJ}"):
        S.split_gkb(SUBJ, src)
        f = S.KB / SUBJ / "items" / f"{src}.jsonl"
        raw = {}
        for jf in sorted((S.KB / SUBJ / "raw" / src).glob("*.json")):
            kind = jf.stem.split("_", 2)[-1]
            for e in json.load(open(jf))["example"]:
                raw[(str(e.get("year")), re.sub(r"[^a-z0-9]", "", kind.lower())[:12] + str(e.get("index")))] = e
        rows = [json.loads(l) for l in f.read_text().splitlines() if l.strip()]
        for r in rows:
            y, k = r["id"].split(".")[2:4]
            e = raw[(y, k.split("-")[0])]
            r["stem"] = tabular_html(e["question"])
            if "\\end{tabular}" in r["stem"]:   # source row starts mid-table (truncated upstream): not repairable
                r["drop"] = True
            if r.get("solutions"):
                r["solutions"][0]["text"] = tabular_html(r["solutions"][0]["text"])
        bad = [r["id"] for r in rows if r.get("drop")]
        rows = [r for r in rows if not r.get("drop")]
        if bad:
            print(f"{src}: dropped {len(bad)} truncated upstream rows: {bad}")
        f.write_text("".join(json.dumps(r, ensure_ascii=False) + "\n" for r in rows), encoding="utf-8")
    f = S.KB / SUBJ / "items" / f"gkmm-{SUBJ}.jsonl"
    raw = {str(e["index"]): e for e in json.load(open(next((S.KB / SUBJ / f"raw/gkmm-{SUBJ}").glob("*.json"))))["example"]}
    rows = [json.loads(l) for l in f.read_text().splitlines() if l.strip()]
    for r in rows:
        r["id"] = r["id"].replace(f"{SUBJ}.gkb.", f"{SUBJ}.gkmm.", 1)
        idx = re.search(r"mcqs(\d+)", r["id"])[1]
        pics = [f"raw/gkmm-{SUBJ}/img/{Path(p).name}" for p in raw[idx].get("picture") or []]
        r["figures"] = [p for p in pics if (S.KB / SUBJ / p).exists()]
    f.write_text("".join(json.dumps(r, ensure_ascii=False) + "\n" for r in rows), encoding="utf-8")


if __name__ == "__main__":
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("cmd", choices=["papers", "books", "db"])
    ap.add_argument("--only")
    a = ap.parse_args()
    if a.cmd == "db":
        split_db()
    else:
        todo = a.only.split(",") if a.only else (PAPERS if a.cmd == "papers" else BOOKS)
        fn = split_paper if a.cmd == "papers" else split_book
        for s in todo:   # one at a time: split_paper swaps the module-level prompt
            try:
                fn(s)
            except SystemExit as e:
                print(f"{s}: FAILED {e}")
