#!/usr/bin/env python3
"""kb_split_phys -- plan 07 Phase D (Physics): the chemistry splitter (bin/kb_split_chem.py, plan 08 D) with a physics
layer.  Same pipeline and measured choices (vision split over page images as truth, OCR markdown only for figure
refs, key pass, textbook exercises by thumbnail page pick + box crops, GAOKAO-Bench/MM import); only the prompts,
the page pick of the combined papers and the source lists differ.

    python3 bin/kb_split_phys.py papers [--only bjgk-2024,...]   # Beijing papers 2016-2025 (separate keys joined)
    python3 bin/kb_split_phys.py books  [--only tb-pep-bx1,...]  # 12 e-textbooks (PEP 6, Jiaoke 6)
    python3 bin/kb_split_phys.py db                              # GAOKAO-Bench + GAOKAO-MM physics (no OCR)
    then: python3 bin/kb_split.py blind physics --n 100 --sources <papers>; python3 bin/kb_split.py blind physics;
          python3 bin/kb_split.py fix physics; python3 bin/kb.py check physics --items

Physics specifics:
- 2016-2019 are SCIENCE COMBINED papers: physics = choice 13-20 (6 pts each) + open 21-24.  The physics pages (and
  the physics pages of a combined key) are picked by ONE vision call over 50 dpi thumbnails, cached in
  ocr/<source>/physics_pages.json (the text-layer heuristic of the chemistry layer does not hold for the 2019 photo
  scans, and a physics question number alone (13..24) also hits biology / chemistry pages).
- Separate keys: bjgk-2016-key (physics-only), bjgk-2019-key (combined, photo), bjgk-2020-key, bjgk-2022-key (photo).
  2021 / 2023-2025 print their answers inside the paper.
- Formulas: inline LaTeX $...$; units upright (\\mathrm{m/s}), vectors \\vec{}; MathJax 3.2.2 core only.
"""
import json
import re
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import kb_split as S  # noqa: E402
import kb_split_chem as C  # noqa: E402

C.SUBJ = "physics"
C.SUBJ_EN = "physics"
C.NO_KEY = set()
C.KEYS = {"bjgk-2016": "bjgk-2016-key", "bjgk-2019": "bjgk-2019-key", "bjgk-2020": "bjgk-2020-key",
          "bjgk-2022": "bjgk-2022-key"}
# any Phase M mock source with a registered "<id>-key" sources row uses it as its separate key (xc-qm-2019, 2026-12-04)
for _l in (S.KB / "physics" / "sources.jsonl").read_text().splitlines():
    _id = json.loads(_l)["id"] if _l.strip() else ""
    if _id.endswith("-key") and re.match(r"^(hd|xc|cy|dc)-(ym|em|qm)-\d{4}$", _id[:-4]):
        C.KEYS.setdefault(_id[:-4], _id)
C.PAPERS = [f"bjgk-{y}" for y in range(2016, 2026)]
C.BOOKS = [f"tb-{e}-{b}" for e in ("pep", "jk") for b in ("bx1", "bx2", "bx3", "xb1", "xb2", "xb3")]
C.PHOTO_PAGES = {}
C.KEY_FORMULA = ("formulas, numbers and units in LaTeX inside $...$, units upright e.g. $3.0\\times10^{8}\\,\\mathrm{m/s}$; "
                 "for a derivation copy the final result of each part and the key equations")

FORMULA = """Formulas: write every symbol, equation, number with units and vector in LaTeX inside $...$ (e.g.
$v_0=2\\,\\mathrm{m/s}$, $E=\\frac{U}{d}$, $\\vec{F}$, $1.6\\times10^{-19}\\,\\mathrm{C}$); units upright with \\mathrm;
only core MathJax (no \\ce, no \\si, no \\unit, no packages).  Keep the OCR's LaTeX when it is already valid; repair
only obvious OCR garbage."""

C.PAPER_PROMPT = """You split a Beijing gaokao PHYSICS exam paper (OCR markdown below) into question items for a
question bank.  COPY the Chinese text exactly as it appears (fix nothing except joining lines broken by the OCR and
undoing OCR column interleaving, e.g. choices of the next question that landed inside this one); never translate
or paraphrase.
{scope}
Sub-questions: a non-choice question (experiment or calculation) has a shared stem (setup, apparatus or circuit
description, given data) followed by sub-questions (1), (2), ... (each may have parts with circled numbers or a, b).
Put the shared stem in "passages" and make EACH numbered sub-question (1), (2), ... one item with q "<N>-<sub>"
(e.g. "18-2"); its circled parts stay inside that item's stem.  A question without numbered sub-questions is one item
with q "<N>" (no passage).  A choice question is one item with q "<N>".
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
   "answer": "<the official answer from the answer key text when present, copied (choice: the letter(s); a
     calculation: the final result(s) with units and the key equations); empty string when not given>",
   "score": <points of this item: choice from the section header; a sub-question from the key's marks when given,
     else the question's points divided evenly over its sub-questions>,
   "figure": <true when the item or its shared stem refers to a picture / graph / circuit / apparatus>}}]}}
Every physics question in scope must be present.  Do not invent answers: copy them only from the answer key text.
{key_note}
=== PAPER ===
{md}
"""
C.SCOPE_COMBINED = ("This is a SCIENCE COMBINED paper (biology, chemistry, physics; 150 min, 300 pts).  Extract ONLY the "
                    "physics questions: choice questions 13-20 and open questions 21-24 (numbering as printed).  Skip "
                    "biology and chemistry entirely, and skip the solutions/analysis text except to read answers.")
C.SCOPE_CHEM = "This is a physics-only paper.  Extract every question."

C.BOOK_VISION = """The images are consecutive pages {pages} of a Chinese high-school physics textbook ({title}).  Extract
every student EXERCISE on them (numbered questions of a practice block after a section, e.g. "lianxi yu yingyong"
(practice and application), or of a review block at the end of a chapter, e.g. "fuxi yu tigao" (review and
improvement); Jiaoke books: the numbered exercises at the end of a section / chapter).  COPY the Chinese text exactly
as printed; never paraphrase.  Skip body text, worked examples with printed solutions, experiments, "thinking and
discussion" prompts.  An exercise cut off at the last page is still extracted with what is visible; one that starts
before the first page is skipped.
""" + FORMULA.replace("{", "{{").replace("}", "}}") + """
Return JSON {{"items": [{{"chapter": <chapter number as printed in the heading / running header, integer>,
  "section": <section number of the practice block, 0 for an end-of-chapter review block>, "n": <exercise number>,
  "page": <the page number (from {pages}) where the exercise starts>, "type": "choice|blank|open",
  "stem": "<the exercise text incl. its sub-questions (1)(2)...; blanks as ____; a table as an HTML table>",
  "choices": ["A. ..."], "answer": "<only when the book prints it, else empty>",
  "figures": [{{"page": <page>, "box": [x0, y0, x1, y1]}}]  -- every picture / graph / circuit / apparatus the
     exercise uses, box in 0..1000 of that page image, origin top-left}}]}}
"""


def phys_pages(pdf, y):
    """physics-only papers (>= 2020) and the physics-only 2016 key: every page.  Combined papers / keys (<= 2019): one
    vision call over 50 dpi thumbnails picks the pages that hold physics questions 13-24 or their answers; cached."""
    import re
    import subprocess
    src = Path(pdf).parent.name
    n = int(re.search(r"Pages:\s+(\d+)", subprocess.run(["pdfinfo", str(pdf)], capture_output=True, text=True).stdout)[1])
    if y > 2019 or src == "bjgk-2016-key" or not src.startswith("bjgk-"):   # Phase M mocks fetched are physics-only
        return list(range(1, n + 1))
    cache = S.KB / C.SUBJ / "ocr" / src / "physics_pages.json"
    if cache.exists():
        return json.loads(cache.read_text())
    th = C.render(pdf, range(1, n + 1), 50)
    keep = set()
    for a in range(1, n + 1, 25):
        ps = list(range(a, min(n, a + 24) + 1))
        ask = (f"These are pages {ps[0]}..{ps[-1]} (in order) of a Beijing gaokao SCIENCE COMBINED paper (biology, "
               "chemistry, physics) or its answer key.  Which pages contain PHYSICS questions (choice 13-20, open 21-24) "
               "or the answers / solutions of those physics questions (including a page that only continues one)?  Reply "
               "JSON {\"pages\": [page numbers]}.")
        r = S.chat([C.png_b64(th[p]) for p in ps] + [{"type": "text", "text": ask}], timeout=900)
        keep |= {int(x) for x in r.get("pages", []) if str(x).isdigit() and ps[0] <= int(x) <= ps[-1]}
    keep = sorted(keep | {q for a, b in zip(sorted(keep), sorted(keep)[1:]) if b - a <= 2 for q in range(a, b)})
    cache.parent.mkdir(parents=True, exist_ok=True)
    cache.write_text(json.dumps(keep))
    return keep


C.chem_pages = phys_pages
_split_paper = C.split_paper


def split_paper(source, dpi=110):
    """Phase M: every physics mock paper fetched is a physics-only paper (the 2016-2019 science-combined mocks are all
    unavailable), so a mock source dated <= 2019 must not get the combined-paper scope "questions 13-24 only"
    (MEASURED: hd-qm-2019 lost choices 1-12).  Real papers keep the year rule."""
    if source.startswith("bjgk-"):
        return _split_paper(source, dpi)
    keep = C.SCOPE_COMBINED
    C.SCOPE_COMBINED = C.SCOPE_CHEM
    try:
        return _split_paper(source, dpi)
    finally:
        C.SCOPE_COMBINED = keep


C.split_paper = split_paper
_chem_ids = C.chem_ids


def phys_ids(source):
    """chem_ids, then for papers: figures = ONLY the crops the item's own text (stem, choices, answer, shared stem)
    references.  write_items' fallback (every crop within +-3000 chars of the stem in the markdown) gave 2016 q23.2
    14 unrelated crops (MEASURED); a vision-split stem carries its own ![](images/..) refs."""
    rows = _chem_ids(source)
    if source.startswith("tb-"):
        fix_tex_all()
        return rows
    f = S.KB / C.SUBJ / "items" / f"{source}.jsonl"
    pf = S.KB / C.SUBJ / "passages.jsonl"
    pas = {p["id"]: p for p in (json.loads(l) for l in pf.read_text().splitlines() if l.strip())} if pf.exists() else {}
    rows = [json.loads(l) for l in f.read_text().splitlines() if l.strip()]
    for r in rows:
        txt = " ".join([r.get("stem", ""), r["answer"], *r.get("choices", []), pas.get(r.get("passage"), {}).get("text", "")])
        refs = set(C.IMG.findall(txt))
        figs = [x for x in r.get("figures", []) if Path(x).name in refs]
        if figs:
            r["figures"] = figs
        else:
            r.pop("figures", None)
    f.write_text("".join(json.dumps(r, ensure_ascii=False) + "\n" for r in rows), encoding="utf-8")
    fix_tex_all()
    return rows


C.chem_ids = phys_ids
CTRL = {"\x0c": "\\f", "\r": "\\r", "\x08": "\\b", "\t": "\\t"}   # \frac \rho \beta \theta eaten by JSON


def phys_tex(s, paper):
    """repair the two TeX breakages MEASURED on the first physics pass (render check, 2026-12-01):
    - a model reply with an unescaped backslash in JSON: '\\frac' arrives as form-feed + 'rac', '\\rho' as CR + 'ho';
    - write_items escapes '$' before a digit (an English price fix): '$0.10\\,\\mathrm{s}$' -> '\\$0.10...' breaks the
      math pairing (40 paper fields).  Physics papers print no prices, so the escape is undone on paper items."""
    if not isinstance(s, str):
        return s
    for k, v in CTRL.items():
        s = s.replace(k, v)
    return s.replace("\\$", "$") if paper else s


def fix_tex_all():
    for f in sorted((S.KB / C.SUBJ / "items").glob("*.jsonl")):
        if f.stem.startswith(("gkb-", "gkmm-")):
            continue
        paper = f.stem.startswith(("bjgk-", "hd-", "xc-", "cy-", "dc-"))   # Phase M mock papers print no prices either (plan 22: cy/dc too)
        rows = [json.loads(l) for l in f.read_text().splitlines() if l.strip()]
        for r in rows:
            r["stem"] = phys_tex(r.get("stem", ""), paper); r["answer"] = phys_tex(r["answer"], paper)
            if r.get("choices"):
                r["choices"] = [phys_tex(c, paper) for c in r["choices"]]
            for x in r.get("solutions") or []:
                x["text"] = phys_tex(x["text"], paper)
        f.write_text("".join(json.dumps(r, ensure_ascii=False) + "\n" for r in rows), encoding="utf-8")
    pf = S.KB / C.SUBJ / "passages.jsonl"
    if pf.exists():
        ps = [json.loads(l) for l in pf.read_text().splitlines() if l.strip()]
        for p in ps:
            p["text"] = phys_tex(p.get("text", ""), True)
        pf.write_text("".join(json.dumps(p, ensure_ascii=False) + "\n" for p in ps), encoding="utf-8")

if __name__ == "__main__":
    import argparse
    import time
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("cmd", choices=["papers", "books", "db", "tex"])
    ap.add_argument("--only")
    ap.add_argument("-j", type=int, default=1, help="sources in parallel (prompts are module-level constants here)")
    a = ap.parse_args()
    if a.cmd == "db":
        C.split_db()
    elif a.cmd == "tex":
        fix_tex_all()
    else:
        todo = a.only.split(",") if a.only else (C.PAPERS if a.cmd == "papers" else C.BOOKS)
        fn = C.split_paper if a.cmd == "papers" else C.split_book

        def run(s):
            t0 = time.time()
            try:
                fn(s)
            except SystemExit as e:
                print(f"{s}: FAILED {e}")
            print(f"{s}: done {time.time() - t0:.0f} s", flush=True)
        from concurrent.futures import ThreadPoolExecutor
        with ThreadPoolExecutor(a.j) as tp:
            list(tp.map(run, todo))
