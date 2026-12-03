#!/usr/bin/env python3
"""kb_textlayer -- plans 06-11 Phase M: a digital PDF (good text layer) -> the same OCR layout bin/kb.py ocr (MinerU)
writes, without the CPU model run: kb/<subject>/ocr/<source>/<name>/auto/<name>.md + <name>_content_list.json
(one text block per page, page_idx 0-based) + images/ (empty).  kb_split.py paper then reads it unchanged.

    python3 bin/kb_textlayer.py <subject> <source>... [--min 400]     # chars of text per page on average, else skip

MEASURED 2026-12-02 c16 (load ~50): MinerU pipeline ~25-45 s/page for English mock papers; pdftotext < 1 s per paper.
A source whose text layer averages < --min non-space chars per page is reported 'scan' and left for MinerU.
"""
import json
import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]


def run(subject, source, minc=400):
    raw = ROOT / "kb" / subject / "raw" / source
    pdf = raw / "paper.pdf" if (raw / "paper.pdf").exists() else next(raw.glob("*.pdf"))
    n = int(next(l.split()[-1] for l in subprocess.run(["pdfinfo", str(pdf)], capture_output=True, text=True).stdout.splitlines()
                 if l.startswith("Pages:")))
    pages = [subprocess.run(["pdftotext", "-layout", "-f", str(p), "-l", str(p), str(pdf), "-"], capture_output=True,
                            text=True).stdout for p in range(1, n + 1)]
    chars = sum(len("".join(t.split())) for t in pages)
    if chars < minc * n:
        return f"{source}: scan ({chars} chars / {n} pages) -- use MinerU"
    out = ROOT / "kb" / subject / "ocr" / source / pdf.stem / "auto"
    (out / "images").mkdir(parents=True, exist_ok=True)
    (out / f"{pdf.stem}.md").write_text("\n\n".join(f"<!-- page {i} -->\n{t.strip()}" for i, t in enumerate(pages, 1)))
    cl = [{"type": "text", "text": t.strip(), "page_idx": i} for i, t in enumerate(pages) if t.strip()]
    (out / f"{pdf.stem}_content_list.json").write_text(json.dumps(cl, ensure_ascii=False))
    return f"{source}: text layer, {n} pages, {chars} chars -> {out.relative_to(ROOT)}"


if __name__ == "__main__":
    a = sys.argv[1:]
    if len(a) < 2:
        sys.exit(__doc__)
    minc = int(a[a.index("--min") + 1]) if "--min" in a else 400
    a = [x for i, x in enumerate(a) if x != "--min" and (i == 0 or a[i - 1] != "--min")]
    for s in a[1:]:
        print(run(a[0], s, minc))
