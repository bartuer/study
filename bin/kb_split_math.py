#!/usr/bin/env python3
"""kb_split_math -- plan 06 Phase D (Mathematics) on top of the shared splitters (bin/kb_split.py, bin/kb_split_chem.py).

    python3 bin/kb_split_math.py papers [--only bjgk-2024,...]   # Beijing papers 2016-2026 from the DxAThing LaTeX (no model)
    python3 bin/kb_split_math.py books  [--only tb-pepa-bx1,...] [-j 3]   # 12 PEP A/B e-textbooks, vision split
    python3 bin/kb_split_math.py db                              # GAOKAO-Bench (+ -Updates 2023/2024) + GAOKAO-MM (no OCR)
    then: python3 bin/kb_split.py blind math; python3 bin/kb_split.py fix math; python3 bin/kb.py check math --items

Mathematics specifics (what differs from chemistry / physics):
- Every Beijing paper 2016-2026 has a LaTeX transcription in Phase C (dx-bjgk-<y>: DxAThing, CC BY-SA 4.0, upstream
  deekur CC BY 4.0) with \\begin{problem} / answer / solution per question and TikZ-repainted figures as PNG.  The
  paper split is therefore DETERMINISTIC: parse the LaTeX, no OCR, no model.  The item's source stays the paper PDF
  (bjgk-<y>, rank 1) so the D.2 blind check compares the record with the printed page; page = the PDF page whose
  text layer holds the stem's tokens.  The LaTeX source is recorded on the item (latex_src).
- Sub-questions: a problem with a top-level enumerate -> shared stem in passages.jsonl + one item per \\item,
  id math.bjgk.<y>.q<N>.<k> (plan Context "Item schema" example q18.2).  Circled lists stay inside their item.
- Answers: the transcription's \\begin{answer} (choice / blank) and \\begin{solution} (worked solution, per part
  when the solution has the same enumerate) -> answer + solutions[{src: book, method: dx-latex}]; answer_src
  "book" (a published compilation, not the official key -- E.1 cross-verifies against bjgk-2023..2025-key).
  An open sub-question's answer is its solution part (E.1 extracts the final value).
- Scores: 2016-2019 choice 8 x 5, blank 6 x 5, open 80; 2020+ choice 10 x 4, blank 5 x 5, open 85 (header of the
  papers; MEASURED pdftotext 2026 header "4 points per item ... 5 points per item ... 85 points in total" (translated from Chinese)).  Open questions: the printed
  "(this item N points)" when the text layer has it, else the section total / question count; a sub-question gets an even
  share (tag score-split).  time_s = 120 min x score / 150.
- 2025 numbering: the transcription files q15 (a multi-choice) under its open section; numbering is by order (1..21)
  and the type by \\choices, so it lands as a choice item q15 (MEASURED: pdftotext 2025 "15. ... the four conclusions below" (translated from Chinese)).
- Textbooks: the chemistry/physics vision splitter (thumbnail page pick + runs of <= 3 pages + box crops) with a
  mathematics prompt; ids math.tb-pep<a|b>-<book>.<chapter>.<section>.<n>.
"""
import argparse
import json
import re
import subprocess
import sys
import time
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import kb_split as S  # noqa: E402
import kb_split_chem as C  # noqa: E402

SUBJ = "math"
_chat0 = S.chat
_gate = __import__("threading").Semaphore(int(__import__("os").environ.get("KB_CALLS", "2")))


def _chat(content, *a, **k):
    """at most KB_CALLS model calls in flight per process (the shared book splitter fans out 6; the fleet lserver
    answers 429 at 4 books x 6 -- MEASURED 2026-12-02), 3 more rounds after chat()'s own 5 tries, one log line per
    call, and a disk cache (kb/math/ocr/.calls/<sha>.json, keyed by the request) so a restarted run re-uses every
    answered call"""
    import hashlib
    h = hashlib.sha256(json.dumps(content, sort_keys=True).encode()).hexdigest()[:24]
    cf = BASE / "ocr" / ".calls" / f"{h}.json"
    if cf.exists() and k.get("js", True):
        return json.loads(cf.read_text())
    for i in range(4):
        with _gate:
            t0 = time.time()
            try:
                r = _chat0(content, *a, **k)
                print(f"  call {h[:8]} ok {time.time() - t0:.0f} s", flush=True)
                if k.get("js", True):
                    cf.parent.mkdir(parents=True, exist_ok=True)
                    cf.write_text(json.dumps(r, ensure_ascii=False))
                return r
            except SystemExit as e:
                print(f"  call {h[:8]} FAILED round {i + 1}: {str(e)[:120]}", flush=True)
                if i == 3:
                    raise
        time.sleep(60 * (i + 1))


S.chat = _chat
C.SUBJ = SUBJ
C.SUBJ_EN = "mathematics"
BASE = S.KB / SUBJ
PAPERS = [f"bjgk-{y}-{t}" for y in range(2016, 2020) for t in ("li", "wen")] + [f"bjgk-{y}" for y in range(2020, 2027)]
BOOKS = [f"tb-pepa-{b}" for b in ("bx1", "bx2", "xb1", "xb2", "xb3")] + [f"tb-pepb-{b}" for b in ("bx1", "bx2", "bx3", "bx4", "xb1", "xb2", "xb3")]


# ---------------------------------------------------------------- LaTeX -> MathJax-ready text (stem / choices / answers)
MACROS = [(r"\\bs\b", r"\\mathbf"), (r"\\i\b", r"\\mathrm{i}"), (r"\\e\b", r"\\mathrm{e}"),
          (r"\\R\b", r"\\mathbf{R}"), (r"\\Z\b", r"\\mathbf{Z}"), (r"\\N\b", r"\\mathbf{N}"),
          (r"\\myarc\{([^}]*)\}", r"\\overset{\\frown}{\1}"), (r"\\lg\b", r"\\operatorname{lg}")]
CIRC = "①②③④⑤⑥⑦⑧⑨⑩"


def env_blocks(s, name):
    """top-level \\begin{name}..\\end{name} spans (nesting-aware)"""
    out, i, pat = [], 0, re.compile(r"\\(begin|end)\{" + name + r"\}")
    depth, start = 0, None
    for m in pat.finditer(s):
        if m.group(1) == "begin":
            if depth == 0:
                start = m
            depth += 1
        else:
            depth -= 1
            if depth == 0 and start is not None:
                out.append((start.start(), m.end(), s[start.end():m.start()]))
    return out


def top_items(body):
    """split an enumerate body at its top-level \\item (nested enumerate / circlelist items are kept inside)"""
    parts, depth, cur, i = [], 0, None, 0
    tok = re.compile(r"\\begin\{(?:enumerate|circlelist|itemize)\}|\\end\{(?:enumerate|circlelist|itemize)\}|\\item\b")
    last = 0
    for m in tok.finditer(body):
        t = m.group(0)
        if t.startswith("\\begin"):
            depth += 1
        elif t.startswith("\\end"):
            depth -= 1
        elif depth == 0:
            if cur is not None:
                parts.append(body[cur:m.start()])
            cur = m.end()
    if cur is not None:
        parts.append(body[cur:])
    return [p.strip() for p in parts]


def lists_to_text(s):
    """remaining (nested) enumerate -> (i)(ii).., circlelist -> ①②.. inline lines"""
    def circ(m):
        return "\n" + "\n".join(f"{CIRC[k] if k < len(CIRC) else k + 1} {x}" for k, x in enumerate(top_items(m.group(1)))) + "\n"

    def enum(m):
        return "\n" + "\n".join(f"({'i' * (k + 1) if k < 3 else k + 1}) {x}" for k, x in enumerate(top_items(m.group(1)))) + "\n"
    for _ in range(4):
        s2 = re.sub(r"\\begin\{circlelist\}((?:(?!\\begin\{circlelist\}).)*?)\\end\{circlelist\}", circ, s, flags=re.S)
        s2 = re.sub(r"\\begin\{(?:enumerate|itemize)\}(?:\[[^\]]*\])?((?:(?!\\begin\{(?:enumerate|itemize)\}).)*?)\\end\{(?:enumerate|itemize)\}", enum, s2, flags=re.S)
        if s2 == s:
            break
        s = s2
    return s


def figures_of(s, src_dir):
    """\\texfigure / \\texinclude / \\examfiguregroup refs -> the repainted PNGs Phase C stored next to paper.tex"""
    names = re.findall(r"img(?:_repaint)?/\d{4}/[^/}]+/(q\d+(?:_solution)?_fig\d+)\.(?:tex|png)", s)
    out = []
    for n in dict.fromkeys(names):
        p = src_dir / f"{n}.png"
        if p.exists():
            out.append(str(p.relative_to(BASE)))
    return out


def clean(s):
    s = re.sub(r"\\FigureLayoutDeclare\{[^}]*\}\{[^}]*\}\{[^}]*\}", "", s)
    s = re.sub(r"\\examfiguregroup(\[[^\]]*\])?\{[^}]*\}\{%?.*?\\end\{tabular\}%?\s*\}", "", s, flags=re.S)
    s = re.sub(r"\\solutionfigure\{\\texfigure(\[[^\]]*\])?\{[^}]*\}\}", "", s)
    s = re.sub(r"\\tex(?:figure|include)(\[[^\]]*\])?\{[^}]*\}", "", s)
    s = re.sub(r"\\(FloatBarrier|begingroup|endgroup|centering)\b", "", s)
    s = re.sub(r"\\renewcommand\{\\arraystretch\}\{[^}]*\}", "", s)
    s = re.sub(r"\\begin\{center\}|\\end\{center\}", "", s)
    s = re.sub(r"\\resizebox\{[^}]*\}\{[^}]*\}\{", "{", s)
    s = s.replace("\\fillinblank{}", "\x00").replace("\\fillinblank", "\x00")
    s = re.sub(r"\\circled\{(\d+)\}", lambda m: CIRC[int(m[1]) - 1], s)
    s = lists_to_text(s)
    s = C.tabular_html(re.sub(r"\\begin\{tabular\}\[[a-z]\]", r"\\begin{tabular}", s))
    s = re.sub(r"\\multicolumn\{\d+\}\{[^}]*\}\{([^}]*)\}", r"\1", s)
    for a, b in MACROS:
        s = re.sub(a, b, s)
    s = re.sub(r"\\\((.*?)\\\)", lambda m: "$" + m[1].strip() + "$", s, flags=re.S)
    s = re.sub(r"\\\[(.*?)\\\]", lambda m: "$$" + m[1].strip() + "$$", s, flags=re.S)
    s = re.sub(r"\\quad\b", " ", s) if "$" not in s else s.replace("（\\quad）", "（ ）")
    # a blank inside math must stay TeX (MathJax rejects ____ there): \underline{\qquad}; outside math: ____
    s = re.sub(r"(?<!\\)\$[^$]*\$", lambda m: m[0].replace("\x00", "\\underline{\\qquad}"), s)
    s = s.replace("\x00", "____")
    s = re.sub(r"[ \t]+", " ", s)
    s = re.sub(r"\n\s*\n+", "\n", s)
    return s.strip()


def choices_of(body):
    m = re.search(r"\\choices\s*((?:\s*\{(?:[^{}]|\{(?:[^{}]|\{[^{}]*\})*\})*\})+)", body, re.S)
    if not m:
        return body, []
    ch, depth, cur = [], 0, ""
    for c in m.group(1):
        if c == "{":
            depth += 1
            if depth == 1:
                cur = ""
                continue
        elif c == "}":
            depth -= 1
            if depth == 0:
                ch.append(cur)
                continue
        if depth >= 1:
            cur += c
    return body[:m.start()] + body[m.end():], [f"{'ABCDEFG'[k]}. {clean(x)}" for k, x in enumerate(ch)]


# ---------------------------------------------------------------- page of an item in the paper PDF
def pdf_pages(pdf):
    n = int(re.search(r"Pages:\s+(\d+)", subprocess.run(["pdfinfo", str(pdf)], capture_output=True, text=True).stdout)[1])
    return {p: set(fold_cjk(subprocess.run(["pdftotext", "-f", str(p), "-l", str(p), str(pdf), "-"],
                                              capture_output=True, text=True).stdout)) for p in range(1, n + 1)}


def fold_cjk(s):
    s = re.sub(r"\\[A-Za-z]+|<[^>]+>", " ", s)
    c = [x for x in s if "\u4e00" <= x <= "\u9fff"]
    return ["".join(c[i:i + 3]) for i in range(len(c) - 2)]


def page_in(text, pages):
    g = fold_cjk(text)
    if not g:
        return None
    best = max(pages, key=lambda p: sum(x in pages[p] for x in g))
    return best if sum(x in pages[best] for x in g) >= max(1, len(g) // 3) else None


# ---------------------------------------------------------------- papers
def paper_scores(pdf, nsec):
    """per-question points: the header pattern per era + "(this item N points)" when printed (2026)"""
    txt = subprocess.run(["pdftotext", str(pdf), "-"], capture_output=True, text=True).stdout
    printed = {int(a): float(b) for a, b in re.findall(r"\(\s*(\d{2})\s*\)\s*\uff08\u672c\u5c0f\u9898\s*(\d+)\s*\u5206\uff09", txt)}
    return printed


def split_paper(source):
    srows = {json.loads(l)["id"]: json.loads(l) for l in (BASE / "sources.jsonl").read_text().splitlines() if l.strip()}
    srow, dx = srows[source], srows["dx-" + source]
    pdf, tex = BASE / srow["path"], BASE / dx["path"]
    t = tex.read_text(encoding="utf-8")
    year = int(source.split("-")[1])
    pages = pdf_pages(pdf)
    printed = paper_scores(pdf, 3)
    secs = re.split(r"\\section\{([^}]*)\}", t)
    probs = []   # (section, problem body, answer, solution)
    for i in range(1, len(secs), 2):
        body = secs[i + 1]
        blocks = []
        for name in ("problem", "answer", "solution"):
            blocks += [(a, name, x) for a, _, x in env_blocks(body, name)]
        blocks.sort()
        for a, name, x in blocks:
            if name == "problem":
                probs.append({"sec": secs[i], "p": x, "ans": "", "sol": ""})
            elif probs:
                probs[-1]["ans" if name == "answer" else "sol"] = x
    old = year <= 2019
    n_open = sum("\u89e3\u7b54" in p["sec"] and "\\choices" not in p["p"] for p in probs)
    short = source.replace("bjgk-", "bjgk.")
    items, passages = [], []
    for q, p in enumerate(probs, 1):
        body, choices = choices_of(p["p"])
        figs = figures_of(p["p"], tex.parent)
        typ = "choice" if choices else ("blank" if "\\fillinblank" in body else "open")
        if typ == "choice":
            score = 5.0 if old else 4.0
        elif typ == "blank":
            score = 5.0
        else:
            score = printed.get(q) or round((80.0 if old else 85.0) / max(1, n_open), 2)
        ans = clean(p["ans"]) if p["ans"].strip() else ""
        sol = p["sol"]
        if not ans and typ == "choice":   # no answer block (2025 q15): the solution ends "so the answer is: BC" / "so choose B" (translated from Chinese)
            m = re.findall(r"(?:\u7b54\u6848\u4e3a|\u6545\u9009)\s*[:\uff1a]?\s*([A-G]{1,4})\b", sol)
            ans = m[-1] if m else ""
        missing = [n for n in dict.fromkeys(re.findall(r"img(?:_repaint)?/\d{4}/[^/}]+/(q\d+_fig\d+)\.", p["p"]))
                   if not (tex.parent / f"{n}.png").exists()]
        en = env_blocks(body, "enumerate")
        base = {"knowledge": [f"{SUBJ}.K.0"], "source": source, "source_kind": srow.get("kind"), "source_rank": srow.get("rank") or 1,
                "year": year, "region": "beijing", "latex_src": dx["id"]}
        if typ == "open" and en:
            a, b, inner = en[0]
            shared = clean(body[:a] + body[b:])
            parts = top_items(re.sub(r"^\s*\[[^\]]*\]", "", inner))
            sol_en = env_blocks(sol, "enumerate")
            sparts = top_items(sol_en[0][2]) if sol_en else []
            pid = f"{SUBJ}.{short}.p{q}"
            passages.append({"id": pid, "source": source, "title": str(q), "text": shared, "fidelity": 1.0,
                             **({"figures": figs} if figs else {})})
            whole = clean(sol) if sol.strip() else ""
            for k, part in enumerate(parts, 1):
                stext = clean(sparts[k - 1]) if len(sparts) == len(parts) else whole
                tags = ["knowledge-pending", "score-split"] + ([] if stext else ["answer-pending"]) + \
                       (["solution-shared"] if stext and len(sparts) != len(parts) else [])
                row = {"id": f"{SUBJ}.{short}.q{q}.{k}", **base, "time_s": round(120 * 60 * score / len(parts) / 150, 1),
                       "answer": stext or "pending", "stem": clean(part), "type": "open", "score": round(score / len(parts), 2),
                       "passage": pid, "section": "open", "tags": tags}
                if stext:
                    row["answer_src"] = "book"
                    row["solutions"] = [{"src": "book", "method": "dx-latex", "text": stext}]
                if figs:
                    row["figures"] = figs
                if missing:
                    row["tags"].append("figure-missing")
                row["page"] = page_in(shared + row["stem"], pages)
                items.append(row)
        else:
            stext = clean(sol) if sol.strip() else ""
            final = ans or (stext if typ == "open" else "")
            tags = ["knowledge-pending"] + ([] if final else ["answer-pending"])
            row = {"id": f"{SUBJ}.{short}.q{q}", **base, "time_s": round(120 * 60 * score / 150, 1), "answer": final or "pending",
                   "stem": clean(body), "type": typ, "choices": choices, "score": score,
                   "section": {"choice": "choice", "blank": "blank"}.get(typ, "open"), "tags": tags}
            if final:
                row["answer_src"] = "book"
                row["solutions"] = [{"src": "book", "method": "dx-latex", "text": stext or final}]
            if figs:
                row["figures"] = figs
            if missing:
                tags.append("figure-missing")
            row["page"] = page_in(row["stem"] + " ".join(choices), pages)
            items.append(row)
    last = 1
    for r in items:   # a formula-only stem has no CJK tokens: inherit the previous item's page (paper order)
        r["page"] = r.get("page") or last
        last = r["page"]
    items = [{k: v for k, v in r.items() if v not in (None, [])} for r in items]
    (BASE / "items").mkdir(exist_ok=True)
    (BASE / "items" / f"{source}.jsonl").write_text("".join(json.dumps(r, ensure_ascii=False) + "\n" for r in items), encoding="utf-8")
    pf = BASE / "passages.jsonl"
    keep = [json.loads(l) for l in pf.read_text().splitlines() if l.strip()] if pf.exists() else []
    keep = [x for x in keep if x.get("source") != source] + passages
    pf.write_text("".join(json.dumps(x, ensure_ascii=False) + "\n" for x in keep), encoding="utf-8")
    print(f"{source}: {len(probs)} questions -> {len(items)} items, {len(passages)} passages, "
          f"{sum(r['answer'] != 'pending' for r in items)} answered, {sum(bool(r.get('figures')) for r in items)} with figures, "
          f"pages {sorted({r['page'] for r in items})}")


# ---------------------------------------------------------------- textbooks (vision, shared chemistry splitter)
C.FORMULA = """Formulas: write every symbol, expression, equation, set, interval, vector and number in LaTeX inside
$...$ (e.g. $f(x)=\\frac{1}{x}$, $\\{x\\mid x>0\\}$, $\\overrightarrow{AB}$, $\\sqrt{2}$, $\\angle A$); only core
MathJax (no packages).  Keep the OCR's LaTeX when it is already valid; repair only obvious OCR garbage."""
C.BOOK_VISION = """The images are consecutive pages {pages} of a Chinese high-school mathematics textbook ({title}).  Extract
every student EXERCISE on them: the numbered questions of a practice block after a section ("lianxi", practice), of the section
exercise set ("xiti X.Y", exercises; groups fuxi gonggu / zonghe yunyong / tuoguang tansuo (review, synthesis, extension) numbered continuously), or of the chapter review
("fuxi cankao ti X", chapter review).  COPY the Chinese text exactly as printed; never paraphrase.  Skip body text, worked examples ("li")
with printed solutions, "sikao" / "tanjiu" / "guancha" (think / explore / observe) prompts, reading material.  An exercise cut off at the last page is
still extracted with what is visible; one that starts before the first page is skipped.
""" + C.FORMULA.replace("{", "{{").replace("}", "}}") + """
Return JSON {{"items": [{{"chapter": <chapter number as printed in the heading / running header, integer>,
  "section": <section number of the practice block (lianxi after 5.2 / xiti 5.2 -> 2), 0 for the chapter review block>,
  "n": <exercise number; a lianxi block and the xiti block of the same section both start at 1: add 100 to the
     numbers of a lianxi block>,
  "page": <the page number (from {pages}) where the exercise starts>, "type": "choice|blank|open",
  "stem": "<the exercise text incl. its sub-questions (1)(2)...; blanks as ____; a table as an HTML table>",
  "choices": ["A. ..."], "answer": "<only when the book prints it, else empty>",
  "figures": [{{"page": <page>, "box": [x0, y0, x1, y1]}}]  -- every graph / geometric figure / chart / table image
     the exercise uses, box in 0..1000 of that page image, origin top-left}}]}}
"""


def split_book(source):
    C.split_book(source)
    db_tex(source)   # model JSON decoded before loads_lenient (cached calls): \\frac -> FORMFEED + rac etc.
    f = BASE / "items" / f"{source}.jsonl"
    rows = [json.loads(l) for l in f.read_text().splitlines() if l.strip()]
    for r in rows:
        r["time_s"] = 240.0   # textbook exercise: no score; 4 min, editable (Context "Item schema")
    f.write_text("".join(json.dumps(r, ensure_ascii=False) + "\n" for r in rows), encoding="utf-8")


# ---------------------------------------------------------------- db
def split_db():
    C.split_db()   # gkb-math, gkmm-math (shared mapper + raw question text + tabular -> HTML + gkmm pictures)
    for src in ("h-2023-math-mcqs-2023", "h-2024-math-mcqs-2024"):
        S.split_gkb(SUBJ, src)
        f = BASE / "items" / f"{src}.jsonl"
        rows = [json.loads(l) for l in f.read_text().splitlines() if l.strip()]
        for r in rows:   # GAOKAO-Bench-Updates rows reuse the gkb id scheme: keep them apart from gkb-math 2010-2022
            r["id"] = r["id"].replace(f"{SUBJ}.gkb.", f"{SUBJ}.gkbu.", 1)
        f.write_text("".join(json.dumps(r, ensure_ascii=False) + "\n" for r in rows), encoding="utf-8")
    for src in ("gkb-math", "gkmm-math", "h-2023-math-mcqs-2023", "h-2024-math-mcqs-2024"):
        db_tex(src)


CTRL = {"\b": "\\b", "\f": "\\f", "\t": "\\t", "\v": "\\v", "\a": "\\a", "\x1b": "\\e"}


def db_tex(src):
    """two TeX breakages of the upstream JSON (render check 2026-12-02): an unescaped backslash decoded as a control
    character ('\\bar' -> BACKSPACE + 'ar'), and \\boldsymbol (MathJax extension not loaded) -> \\mathbf"""
    f = BASE / "items" / f"{src}.jsonl"
    rows = [json.loads(l) for l in f.read_text().splitlines() if l.strip()]

    def fx(t):
        if not isinstance(t, str):
            return t
        t = "".join(CTRL.get(c, c) for c in t)
        return re.sub(r"\\(?:boldsymbol|bm)\b", r"\\mathbf", t)
    for r in rows:
        r["stem"] = fx(r.get("stem", ""))
        r["answer"] = fx(r["answer"])
        if r.get("choices"):
            r["choices"] = [fx(c) for c in r["choices"]]
        for x in r.get("solutions") or []:
            x["text"] = fx(x["text"])
    f.write_text("".join(json.dumps(r, ensure_ascii=False) + "\n" for r in rows), encoding="utf-8")


# ---------------------------------------------------------------- D.1 vision re-read of the papers (page image = truth)
REREAD = """The images are page {p} (and the next page) of the official Beijing gaokao mathematics paper ({year}).  The
records below were transcribed by a third party and are a DRAFT: some are paraphrased, some have other numbers, a few
are from a different version of the question.  For each record find the printed question / sub-question (or, for an
id ending in .p<N>, the shared stem of question N before its numbered sub-questions) and return it COPIED EXACTLY as
printed: same Chinese wording, same numbers, symbols and letters, same choices.  Keep the draft's LaTeX style inside
$...$ (\\frac, \\sqrt, \\overrightarrow, \\mathbf for a bold vector, \\mathbf{{R}}), only core MathJax (no packages);
a blank as ____ outside math and \\underline{{\\qquad}} inside math; a table as an HTML <table>; lists of conclusions
as ① ② ③ on their own lines.  A sub-question record holds only its own text (without "(1)").  Do not solve anything.
Return JSON {{"items": [{{"id": "...", "found": true|false, "stem": "...", "choices": ["A. ...", ...]}}]}} with the same
ids in the same order; found=false when the record is not on these pages.
=== RECORDS ===
{recs}
"""
MATH_TOK = re.compile(r"\\[A-Za-z]+|[0-9]+|[A-Za-z]")


def math_sig(t):
    """multiset of the numbers, brackets, relations and signs of a text (TeX commands dropped, \\le/\\leq/\\leqslant ->
    one symbol): a different number or interval end = a different question.  Wording, names and notation outside
    these do not change an answer.  MEASURED blind 2026-12-02: 2026 q2 z2 -5+4i vs -1+4i, q6 a=(-3,0) vs (2,0),
    q15 [-1,1] vs (-1,1]."""
    from collections import Counter
    t = t or ""
    for a, b in ((r"\\(?:leqslant|leq|le)\b|≤|⩽", " ≤ "), (r"\\(?:geqslant|geq|ge)\b|≥|⩾", " ≥ "), (r"\\(?:neq|ne)\b|≠", " ≠ "),
                 (r"\\[{}]", " "), (r"\\[A-Za-z]+", " "), (r"[（]", "("), (r"[）]", ")"), (r"[，、]", ","), (r"＝", "="), (r"[−–]", "-")):
        t = re.sub(a, b, t)
    t = re.sub(r"<[^>]+>", " ", t)   # HTML tables
    # single digits (\\frac12 = \\frac{1}{2}) + square brackets (closed interval ends); round brackets, relations and
    # signs are too notation-dependent (\\left( / f(x), MEASURED 2026 remap: 20 flags, 7 of them notation only)
    return Counter(re.findall(r"\d|[\[\]]", t))


def reread(sources, per_call=8, workers=4):
    import base64
    from concurrent.futures import ThreadPoolExecutor
    srows = {json.loads(l)["id"]: json.loads(l) for l in (BASE / "sources.jsonl").read_text().splitlines() if l.strip()}
    pf = BASE / "passages.jsonl"
    allp = [json.loads(l) for l in pf.read_text().splitlines() if l.strip()]
    for src in sources:
        pdf = BASE / srows[src]["path"]
        npages = int(re.search(r"Pages:\s+(\d+)", subprocess.run(["pdfinfo", str(pdf)], capture_output=True, text=True).stdout)[1])
        f = BASE / "items" / f"{src}.jsonl"
        items = [json.loads(l) for l in f.read_text().splitlines() if l.strip()]
        pas = {x["id"]: x for x in allp if x.get("source") == src}
        first = {}
        for it in items:
            if it.get("passage") in pas and it["passage"] not in first:
                first[it["passage"]] = it.get("page") or 1
        recs = [(it.get("page") or 1, {"id": it["id"], "stem": it.get("stem", ""), "choices": it.get("choices", [])}) for it in items] + \
               [(first.get(k, 1), {"id": k, "stem": v["text"]}) for k, v in pas.items()]
        groups = {}
        for p, r in recs:
            groups.setdefault(p, []).append(r)
        # a question can start at the foot of a page: show the page before as well (pages are A3 spreads, 2-4 per paper)
        jobs = [(p, g[i:i + per_call]) for p, g in sorted(groups.items()) for i in range(0, len(g), per_call)]
        png = {x: base64.b64encode(S.page_png(pdf, x, 150)).decode() for x in range(1, npages + 1)}

        def one(job):
            p, g = job
            pages = [x for x in (p - 1, p, p + 1) if 1 <= x <= npages]
            content = [{"type": "image_url", "image_url": {"url": "data:image/png;base64," + png[x]}} for x in pages]
            content.append({"type": "text", "text": REREAD.format(p=p, year=srows[src].get("year"),
                                                                  recs=json.dumps(g, ensure_ascii=False))})
            try:
                return S.chat(content, timeout=1200).get("items", [])
            except SystemExit as e:
                print(f"  {src} p{p}: re-read failed ({e})")
                return []
        with ThreadPoolExecutor(workers) as ex:
            by = {o.get("id"): o for r in ex.map(one, jobs) for o in r if isinstance(o, dict) and o.get("found") and o.get("stem")}
        changed = mism = 0
        for k, v in pas.items():
            if k in by:
                v["text_dx"] = v["text_dx"] if "text_dx" in v else v["text"]
                v["text"] = clean_vision(by[k]["stem"])
        for it in items:
            o = by.get(it["id"])
            if not o:
                it["tags"] = sorted(set(it["tags"]) | {"needs_review"})
                continue
            new_stem = clean_vision(o["stem"])
            new_ch = [clean_vision(c) for c in o.get("choices") or [] if str(c).strip()] if it.get("choices") else []
            old = it.get("stem_dx", it["stem"]) + " ".join(it.get("choices_dx", it.get("choices", [])))
            ptxt_old = pas.get(it.get("passage"), {}).get("text_dx", "")
            ptxt_new = pas.get(it.get("passage"), {}).get("text", "")
            if new_stem != it["stem"] or new_ch != it.get("choices", []):
                changed += 1
            it.setdefault("stem_dx", it["stem"])
            it["stem"] = new_stem
            if it.get("choices"):
                it.setdefault("choices_dx", it["choices"])
                it["choices"] = new_ch
                if not new_ch:   # printed as a blank (MEASURED blind: 2025 q14 has no A-D on the page)
                    it.pop("choices")
                    it["type"] = it["section"] = "blank"
            it["tags"] = sorted((set(it["tags"]) - {"needs_review"}) | {"vision-read"})
        for it in items:   # the draft copies are E.1 input, not item fields: keep them, drop the unchanged ones
            if it.get("stem_dx") == it["stem"]:
                it.pop("stem_dx")
            if it.get("choices_dx") == it.get("choices"):
                it.pop("choices_dx", None)
        f.write_text("".join(json.dumps(r, ensure_ascii=False) + "\n" for r in items), encoding="utf-8")
        mism = remap(src, allp)
        pf.write_text("".join(json.dumps(x, ensure_ascii=False) + "\n" for x in allp), encoding="utf-8")
        print(f"{src}: {len(jobs)} calls, {sum(1 for it in items if it['id'] in by)}/{len(items)} items + "
              f"{sum(1 for k in pas if k in by)}/{len(pas)} shared stems re-read, {changed} changed, {mism} dx-mismatch -> answer-pending", flush=True)
    for x in allp:
        if x.get("text_dx") == x.get("text"):
            x.pop("text_dx")
    pf.write_text("".join(json.dumps(x, ensure_ascii=False) + "\n" for x in allp), encoding="utf-8")


def remap(src, allp=None):
    """idempotent: an item whose printed text (vision) carries other numbers than the transcription (stem_dx /
    choices_dx / passage text_dx) gets answer pending (tags dx-mismatch, answer-pending); its transcription answer and
    solution stay as answer_dx / solutions_dx -- E.1 input, never the item's answer.  Same numbers -> answer restored."""
    if allp is None:
        allp = [json.loads(l) for l in (BASE / "passages.jsonl").read_text().splitlines() if l.strip()]
    pas = {x["id"]: x for x in allp}
    for x in allp:   # a shared stem whose re-read only LOST numbers (MEASURED: 2024 p20 reference data, 2020 p17 the
        # condition list printed after the sub-questions) keeps the transcription: vision scope, not a different question
        if x.get("source") == src and "text_dx" in x:
            o, v = math_sig(x["text_dx"]), math_sig(x.get("text_vision", x["text"]))
            x.setdefault("text_vision", x["text"])
            x["text"] = x["text_dx"] if (o - v and not v - o) else x["text_vision"]
    f = BASE / "items" / f"{src}.jsonl"
    items = [json.loads(l) for l in f.read_text().splitlines() if l.strip()]
    n = 0
    for it in items:
        if "vision-read" not in it["tags"]:
            continue
        p = pas.get(it.get("passage"), {})
        old = " ".join([it.get("stem_dx", it["stem"]), *it.get("choices_dx", it.get("choices", [])), p.get("text_dx", p.get("text", ""))])
        new = " ".join([it["stem"], *it.get("choices", []), p.get("text", "")])
        if "answer_dx" in it:   # undo a previous decision, then decide again
            it["answer"] = it.pop("answer_dx")
            if it.get("solutions_dx"):
                it["solutions"] = it.pop("solutions_dx"); it["answer_src"] = "book"
            it["tags"] = [t for t in it["tags"] if t not in ("dx-mismatch", "answer-pending")]
        if it["answer"] != "pending" and math_sig(old) != math_sig(new):
            n += 1
            it["answer_dx"] = it["answer"]
            it["solutions_dx"] = it.pop("solutions", [])
            it["answer"] = "pending"
            it.pop("answer_src", None)
            it["tags"] = sorted(set(it["tags"]) | {"answer-pending", "dx-mismatch"})
    f.write_text("".join(json.dumps(r, ensure_ascii=False) + "\n" for r in items), encoding="utf-8")
    return n


def clean_vision(s):
    """model output -> the same conventions as the LaTeX path (\\( \\) -> $, blanks inside math, no bold extension)"""
    s = re.sub(r"\\\((.*?)\\\)", lambda m: "$" + m[1].strip() + "$", s or "", flags=re.S)
    s = re.sub(r"\\(?:boldsymbol|bm)\b", r"\\mathbf", s)
    s = re.sub(r"(?<!\\)\$[^$]*\$", lambda m: re.sub(r"_{3,}|\\_\\_+", r"\\underline{\\qquad}", m[0]), s)
    return s.strip()


# ---------------------------------------------------------------- D.2 fix with the shared stem in view
FIX = """The question-bank record below has errors (listed) compared with the printed Beijing gaokao mathematics paper
(page images above).  It is ONE item of the paper: {scope}.  Re-read exactly that from the images and return it
corrected: copy the printed text exactly (same wording, numbers, symbols); LaTeX inside $...$ in the record's style
(only core MathJax; a blank as ____ outside math, \\underline{{\\qquad}} inside math).  {figure_rule}
Return JSON {{"found": true|false, "page_offset": <0-based index of the image that holds it>, "stem": "...",
"choices": ["A. ...", ...] (empty when the question has no choices), "has_figure": true|false (does THIS item, or its
shared stem, show a figure on the page)}}.
=== PROBLEMS ===
{problems}
=== SHARED STEM (stored separately, do NOT copy it into the stem) ===
{shared}
=== RECORD ===
{rec}
"""
BLIND_SUB = """You check a question-bank record against the original page image(s) of a Beijing gaokao mathematics paper.
The record is ONE item: {scope}.  Compare ONLY what the record claims: the text (spacing, line breaks, full/half-width
punctuation and equivalent LaTeX notation such as \\dfrac vs \\frac do not matter), the choices, and, when "figures"
is non-empty, that the page shows a figure belonging to this question.  A sub-question record holds only its own
part; its shared stem is given separately below and is not missing.  A real problem is: a word or number that differs
from the page, a missing or extra phrase, a wrong or missing choice, a figure that belongs to another question.
Reply JSON {{"exact": true|false, "problems": ["..."]}}.
=== SHARED STEM (context) ===
{shared}
=== RECORD ===
{rec}
"""


def scope_of(it):
    q = it["id"].split(".q", 1)[1]
    if "." in q:
        n, k = q.split(".", 1)
        return f"sub-question ({k}) of question {n}, only the text of that sub-question, without the shared stem and without '({k})'"
    return f"question {q} (the whole question with its choices)"


def fix(sources=None):
    """blind MISS -> one vision re-read that sees the shared stem (kb_split.fix does not, and pasted whole questions
    into sub-question records -- MEASURED 2026-12-02: 2020 q17.2, 2021 q16.2, 2023 q17.2) -> re-check with the same
    context; still wrong -> needs_review.  A figure the checker says belongs to another question is dropped."""
    import base64
    from concurrent.futures import ThreadPoolExecutor
    srows = {json.loads(l)["id"]: json.loads(l) for l in (BASE / "sources.jsonl").read_text().splitlines() if l.strip()}
    pas = {json.loads(l)["id"]: json.loads(l) for l in (BASE / "passages.jsonl").read_text().splitlines() if l.strip()}
    bf = BASE / "blind.jsonl"
    rows = [json.loads(l) for l in bf.read_text().splitlines() if l.strip()]
    miss = [r for r in rows if not r["exact"] and (not sources or r["source"] in sources)]

    def pngs(pdf, pages):
        return [{"type": "image_url", "image_url": {"url": "data:image/png;base64," + base64.b64encode(S.page_png(pdf, p, 150)).decode()}} for p in pages]

    def one(b):
        f = BASE / "items" / f"{b['source']}.jsonl"
        it = {json.loads(l)["id"]: json.loads(l) for l in f.read_text().splitlines() if l.strip()}[b["id"]]
        pdf = BASE / srows[b["source"]]["path"]
        npages = int(re.search(r"Pages:\s+(\d+)", subprocess.run(["pdfinfo", str(pdf)], capture_output=True, text=True).stdout)[1])
        pages = [p for p in (b["page"] - 1, b["page"], b["page"] + 1) if 1 <= p <= npages]
        shared = pas.get(it.get("passage"), {}).get("text", "(none)")
        rec = {k: it.get(k) for k in ("stem", "choices") if it.get(k)}
        fig_problem = any(("\u56fe" in x or "figure" in x.lower()) and ("\u4e0d\u5c5e\u4e8e" in x or "\u6ca1\u6709" in x or "belong" in x) for x in b["problems"])
        r = S.chat(pngs(pdf, pages) + [{"type": "text", "text": FIX.format(
            scope=scope_of(it), problems="; ".join(b["problems"]), shared=shared, rec=json.dumps(rec, ensure_ascii=False),
            figure_rule="")}], timeout=1200)
        new = dict(it)
        if r.get("found") and r.get("stem"):
            new["stem"] = clean_vision(r["stem"])
            ch = [clean_vision(c) for c in r.get("choices") or [] if str(c).strip()]
            if it.get("choices") and ch:
                new["choices"] = ch
            new["page"] = pages[min(max(int(r.get("page_offset") or 0), 0), len(pages) - 1)]
            if fig_problem and r.get("has_figure") is False:
                new.pop("figures", None)
            new["tags"] = sorted((set(it["tags"]) - {"needs_review"}) | {"vision-fixed"})
        rc = {k: new.get(k) for k in ("stem", "choices", "figures") if new.get(k)}
        chk = [p for p in (new["page"], new["page"] + 1) if p <= npages]
        v = S.chat(pngs(pdf, chk) + [{"type": "text", "text": BLIND_SUB.format(scope=scope_of(new), shared=shared,
                                                                                rec=json.dumps(rc, ensure_ascii=False))}])
        if not v.get("exact"):
            new["tags"] = sorted(set(new["tags"]) | {"needs_review"})
        return b, new, bool(v.get("exact")), v.get("problems", [])
    with ThreadPoolExecutor(3) as ex:
        res = list(ex.map(one, miss))
    for b, new, ok, probs in res:
        f = BASE / "items" / f"{b['source']}.jsonl"
        lines = [json.loads(l) for l in f.read_text().splitlines() if l.strip()]
        f.write_text("".join(json.dumps(new if x["id"] == new["id"] else x, ensure_ascii=False) + "\n" for x in lines), encoding="utf-8")
        b.update({"first_exact": b.get("first_exact", False), "first_problems": b.get("first_problems", b["problems"]),
                  "exact": ok, "problems": probs, "fixed_tried": True, "page": new["page"]})
        print(("FIXED " if ok else "REVIEW") + f" {b['id']} {'; '.join(probs)[:140]}")
    bf.write_text("".join(json.dumps(r, ensure_ascii=False) + "\n" for r in rows), encoding="utf-8")
    n = sum(r["exact"] for r in rows)
    print(f"after fix math: {n}/{len(rows)} exact = {100 * n / max(1, len(rows)):.1f} % "
          f"(first pass {sum(r.get('first_exact', r['exact']) for r in rows)}/{len(rows)})")


if __name__ == "__main__":
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("cmd", choices=["papers", "books", "db", "reread", "remap", "fix", "tex"])
    ap.add_argument("--only")
    ap.add_argument("-j", type=int, default=1)
    a = ap.parse_args()
    if a.cmd == "db":
        split_db()
    elif a.cmd == "tex":
        for s in (a.only.split(",") if a.only else BOOKS):
            db_tex(s)
    elif a.cmd == "fix":
        fix(a.only.split(",") if a.only else None)
        for s in PAPERS:
            remap(s)
    elif a.cmd == "remap":
        for s in (a.only.split(",") if a.only else PAPERS):
            allp = [json.loads(l) for l in (BASE / "passages.jsonl").read_text().splitlines() if l.strip()]
            print(s, remap(s, allp), "dx-mismatch")
            (BASE / "passages.jsonl").write_text("".join(json.dumps(x, ensure_ascii=False) + "\n" for x in allp), encoding="utf-8")
    elif a.cmd == "reread":
        reread(a.only.split(",") if a.only else PAPERS, workers=a.j or 4)
    elif a.cmd == "papers":
        for s in (a.only.split(",") if a.only else PAPERS):
            split_paper(s)
    else:
        from concurrent.futures import ThreadPoolExecutor

        def run(s):
            t0 = time.time()
            try:
                split_book(s)
            except SystemExit as e:
                print(f"{s}: FAILED {e}")
            print(f"{s}: done {time.time() - t0:.0f} s", flush=True)
        with ThreadPoolExecutor(a.j) as tp:
            list(tp.map(run, a.only.split(",") if a.only else BOOKS))
