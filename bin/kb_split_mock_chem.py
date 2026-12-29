#!/usr/bin/env python3
"""kb_split_mock_chem -- plan 08 Phase M.2: Chemistry district papers (Haidian / Xicheng yimo, ermo, first-semester
final) through the chemistry vision splitter (bin/kb_split_chem.py, plan 08 D), with three mock-paper differences:
    python3 bin/kb.py ocr kb/chemtry/raw/<id>/paper.pdf --out kb/chemtry/ocr/<id>     # MinerU first (A.4)
    python3 bin/kb_split_mock_chem.py [--only hd-em-2024,...]                           # default: every fetched mock
    then: python3 bin/kb_split.py blind chemtry --sources <ids>; python3 bin/kb.py check chemtry --items
1. Final exams (qm) are chemistry-only papers in every year (100 pts, questions 1-N), so the <= 2019 science-combined
   rule of kb_split_chem (only questions 6-12 / 25-28, page filter by those numbers) must not apply to them.
2. bj.xdf.cn copies (New Oriental item-by-item solutions, the only free source for several 2019/2020 papers) hold the
   chemistry part only and interleave each question with its answer and analysis: all pages are chemistry, the stem is
   the question text only, the answer is the printed answer, the analysis is the solution.
3. hd-em-2023 has its key as a separate source (hd-em-2023-key).
Item ids: chemtry.<hd|xc|cy|dc>-<ym|em|qm>.<year>.q<N>[.<sub>] (kb_split.write_items maps the source id).
"""
import argparse
import json
import re
import subprocess
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import kb_split as S  # noqa: E402
import kb_split_chem as C  # noqa: E402

MOCK = re.compile(r"^(hd|xc|cy|dc)-(ym|em|qm)-(\d{4})$")
C.KEYS["hd-em-2023"] = "hd-em-2023-key"
# any mock source with a registered "<id>-key" row uses it as its separate key (hd-qm-2022: answers salvaged from a
# truncated analysis edition (jie xi ban), 2026-12-03)
for _l in (S.KB / "chemtry" / "sources.jsonl").read_text().splitlines():
    _id = json.loads(_l)["id"] if _l.strip() else ""
    if _id.endswith("-key") and MOCK.match(_id[:-4]):
        C.KEYS.setdefault(_id[:-4], _id)

XDF_SCOPE = ("This PDF is a Beijing New Oriental item-by-item solution of the CHEMISTRY part of the paper: every page "
             "is chemistry.  Each question is printed with its answer (marked like 'da an') and analysis (marked like "
             "'jie xi') right after it.  Extract every question as printed (numbering as printed): the stem and choices "
             "are the question text only -- never copy the answer or analysis into the stem; the answer field is the "
             "printed answer.")
QM_SCOPE = "This is a chemistry-only paper (a district first-semester final exam).  Extract every question."
_scope_combined = C.SCOPE_COMBINED
_chem_pages = C.chem_pages


def all_pages(pdf):
    out = subprocess.run(["pdfinfo", str(pdf)], capture_output=True, text=True).stdout
    return list(range(1, int(re.search(r"Pages:\s+(\d+)", out)[1]) + 1))


def sources():
    rows = [json.loads(l) for l in (S.KB / C.SUBJ / "sources.jsonl").read_text().splitlines() if l.strip()]
    return {r["id"]: r for r in rows}


def split(source):
    row = sources()[source]
    xdf = "xdf.cn" in (row.get("url") or "")
    m = MOCK.match(source)
    # the combined-paper rules key on year <= 2019; swap scope and page pick for this source only
    if xdf or (m and m[2] == "qm"):
        C.SCOPE_COMBINED = XDF_SCOPE if xdf else QM_SCOPE
        C.chem_pages = lambda pdf, y: all_pages(pdf)
    else:
        C.SCOPE_COMBINED = _scope_combined
        C.chem_pages = _chem_pages
    return C.split_paper(source)


if __name__ == "__main__":
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--only")
    a = ap.parse_args()
    todo = a.only.split(",") if a.only else sorted(i for i, r in sources().items()
                                                   if MOCK.match(i) and r.get("status") == "fetched")
    for s in todo:   # one at a time: the module-level scope / page pick are swapped per source
        try:
            rows = split(s)
            print(f"{s}: {len(rows)} items")
        except (SystemExit, Exception) as e:   # noqa: BLE001 -- one paper failing must not stop the rest
            print(f"{s}: FAILED {e}")
