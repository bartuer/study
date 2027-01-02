#!/usr/bin/env python3
"""kb_split_mock_math -- plan 06 Phase M.2: Mathematics district mock papers (Haidian / Xicheng yimo / ermo) through the
chemistry vision splitter (bin/kb_split_chem.py, plan 08 D) with a mathematics layer -- the same choice the physics
layer made (bin/kb_split_phys.py): page images are the truth, MinerU markdown only gives figure references, answers are
copied from the solutions printed in the same PDF (every free mock copy found carries its key, fix.archive/48).
    python3 bin/kb.py ocr kb/math/raw/<id>/paper.pdf            # MinerU first (A.4)
    python3 bin/kb_split_mock_math.py papers --only xc-em-2025,hd-em-2024,...
    then: python3 bin/kb_split.py blind math --n 100 --sources <ids>; python3 bin/kb.py check math --items
Item ids: math.<hd|xc|cy|dc>-<ym|em|qm>.<year>[-li].q<N>[.<k>] (plan M.2 rule; kb_split.write_items maps the source id).
Differences from the real papers (kb_split_math.py reads DxAThing LaTeX, which has no mock papers):
- xdf reprints (2018-2020) interleave each question with its worked solution (per-question analysis):
  the question is the stem, the solution is the official answer + solution text.
- hd-em-2020 and hd-ym-2020 have a separate xdf key (<id>-key): its pages follow the paper's.
- Open questions: one item per sub-question (I)/(II)/(III) or (1)/(2)/(3), shared setup in passages, like physics.
"""
import argparse
import json
import re
import sys
from pathlib import Path
sys.path.insert(0, str(Path(__file__).resolve().parent))
import kb_split as S  # noqa: E402
import kb_split_chem as C  # noqa: E402

_post = S._post


def _post_noformat(url, body, hdr, timeout):
    """MEASURED 2026-12-02: lserver answers 502 for claude-* with response_format json_object (gpt-* accept it); the
    reply is parsed by regex either way (kb_split.loads_lenient), so drop the field for non-gpt models."""
    if not str(body.get("model", "")).startswith("gpt"):
        body = {k: v for k, v in body.items() if k != "response_format"}
    return _post(url, body, hdr, timeout)


S._post = _post_noformat
C.SUBJ = "math"
C.SUBJ_EN = "mathematics"
C.NO_KEY = set()
C.KEYS = {"hd-em-2020": "hd-em-2020-key", "hd-ym-2020": "hd-ym-2020-key", "xc-em-2018-li": "xc-em-2018-li-key",
          "cy-em-2022": "cy-em-2022-key", "dc-qm-2023": "dc-qm-2023-key"}   # plan 22: owner zips with paper + answer key as two docx
C.PHOTO_PAGES = {}
C.KEY_FORMULA = "every formula in LaTeX inside $...$; for a proof or derivation copy the conclusion and key steps"
C.chem_pages = lambda pdf, y: list(range(1, int(__import__("re").search(
    r"Pages:\s+(\d+)", __import__("subprocess").run(["pdfinfo", str(pdf)], capture_output=True, text=True).stdout)[1]) + 1))

FORMULA = """Formulas: write every symbol, expression, equation, set, interval, vector and number in LaTeX inside $...$
(e.g. $f(x)=\\frac{1}{x}$, $\\{x\\mid x>0\\}$, $\\overrightarrow{AB}$, $\\sqrt{2}$, $\\angle A$); only core MathJax (no
packages).  Keep the OCR's LaTeX when it is already valid; repair only obvious OCR garbage."""

C.PAPER_PROMPT = """You split a Beijing grade-12 district MOCK exam paper in MATHEMATICS (page images + OCR markdown below)
into question items for a question bank.  COPY the Chinese text exactly as it appears (fix nothing except joining lines
broken by the OCR and undoing column interleaving); never translate or paraphrase.
{scope}
Some copies print each question's worked solution right after it (headings like "\u3010\u7b54\u6848\u3011" (answer), "\u3010\u89e3\u6790\u3011" (analysis), "\u89e3\uff1a" (solution:), "\u8003\u70b9" (topic), "\u96be\u5ea6" (difficulty),
"\u9010\u9898\u89e3\u6790" = per-question analysis): those parts are NOT the stem -- put the final answer in "answer" and the worked
solution in "solution".  Skip teacher commentary (difficulty stars, topic notes, overall review) entirely.
Sub-questions: a non-choice question has a shared setup followed by numbered parts (I)/(II)/(III) or (1)/(2)/(3)
(Roman or Arabic, full- or half-width brackets).  Put the shared setup in "passages" and make EACH part one item with
q "<N>-<part number 1,2,3>" (e.g. "18-2"); a question without parts is one item q "<N>" (no passage).  A choice or
fill-in-blank question is one item q "<N>"; a blank question with two blanks stays one item (answer "a; b").
""" + FORMULA.replace("{", "{{").replace("}", "}}") + """
Return JSON:
{{"paper": {{"minutes": <exam minutes from the header, usually 120>, "points": <total points, usually 150>}},
 "passages": [{{"pid": "p18", "title": "<question number>", "text": "<the shared setup>"}}],
 "items": [{{"q": "6" | "18-2",
   "section": "choice|blank|open",
   "type": "choice|blank|open",
   "stem": "<the question / part text; blanks as ____>",
   "choices": ["A. ...", "B. ...", "C. ...", "D. ..."],
   "passage": "<pid of the shared setup or null>",
   "answer": "<the official final answer copied from the key / solution in the document (choice: the letter; blank:
     the value(s); a proof part: 'proof' + its conclusion; a calculation: the final result); empty string when the
     document gives none>",
   "solution": "<the official worked solution of this item copied from the document, or empty>",
   "score": <points of this item: choice / blank from the section header; a part from the key's marks when given,
     else the question's points divided evenly over its parts>,
   "figure": <true when the item or its shared setup refers to a figure / graph / table>}}]}}
Every question of the paper must be present.  Do not invent answers or solutions: copy them only from the document.
{key_note}
=== PAPER ===
{md}
"""
C.SCOPE_COMBINED = "This is a mathematics paper (the science-track paper before 2020).  Extract every question."
C.SCOPE_CHEM = "This is a mathematics paper.  Extract every question."

_chem_ids = C.chem_ids


_write = S.write_items
SOLS = {}   # source -> {printed q: worked solution}; write_items keeps only the answer, so the split's "solution" rides here


def write_items(subject, source, out, md, cl, year, secs, ocr_dir):
    SOLS[source] = {str(it.get("q", "")).replace("-", "."): (it.get("solution") or "").strip() for it in out.get("items", [])}
    _write(subject, source, out, md, cl, year, secs, ocr_dir)
    m = re.match(r"^(hd|xc|cy|dc)-(ym|em|qm)-(\d{4})-(li|wen)$", source)   # the shared writer maps only <d>-<r>-<year>
    if m:
        f = S.KB / subject / "items" / f"{source}.jsonl"
        raw, new = f"{subject}.{source}.", f"{subject}.{m[1]}-{m[2]}.{m[3]}-{m[4]}."
        f.write_text(f.read_text().replace(raw, new))
        pf = S.KB / subject / "passages.jsonl"
        pf.write_text(pf.read_text().replace(raw, new))


S.write_items = write_items


def math_ids(source):
    """chem_ids, then: a worked solution the split copied ("solution") becomes the official solution next to the answer
    (solutions[0] = {"src": "official", "text": <solution or answer>}), as kb_split_math does for the real papers."""
    rows = _chem_ids(source)
    f = S.KB / C.SUBJ / "items" / f"{source}.jsonl"
    rows = [json.loads(l) for l in f.read_text().splitlines() if l.strip()]
    sols = SOLS.get(source, {})
    for r in rows:
        q = re.search(r"\.q(\d+(?:\.\d+)?)x*$", r["id"])
        sol = sols.get(q[1], "") if q else ""
        if r.get("answer") not in (None, "", "pending"):
            r["answer_src"] = "official"
            r["solutions"] = [{"src": "official", "method": "mock-key", "text": sol or r["answer"]}]
    f.write_text("".join(json.dumps(r, ensure_ascii=False) + "\n" for r in rows), encoding="utf-8")
    return rows


C.chem_ids = math_ids

if __name__ == "__main__":
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("cmd", choices=["papers"])
    ap.add_argument("--only", required=True)
    a = ap.parse_args()
    for s in a.only.split(","):
        try:
            C.split_paper(s)
        except SystemExit as e:
            print(f"{s}: FAILED {e}")
