#!/usr/bin/env python3
"""kb -- the question / knowledge-point bank shared by plans 06-11 (Beijing high school: math, physics, chemtry, biology,
chinese, english).  Code here (study, public); content in study/kb = a clone of github bartuer/hskb (git-lfs).
Plan 06 Phase A (owner 2026-11-30, translated from Chinese: "minimal item schema -- id, knowledge points, time, answer";
"hill-climb from weak points to the next practice set").

    python3 bin/kb.py check <subject> [--knowledge] [--sources] [--items] [--answers] [--render]   # default: all but --render
    python3 bin/kb.py new-id <subject> <source> <year> <q>      # a fresh, never used id (checks the whole kb)
    python3 bin/kb.py load                                       # all items + knowledge -> kb/kb.duckdb (gitignored)
    python3 bin/kb.py ocr <pdf> [--out DIR]                      # MinerU (A.4) -> kb/<subject>/ocr/<source>/ markdown + figures
    python3 bin/kb.py selftest                                   # the Phase A test tool (part 1)
    python3 bin/kb.py simulate [--points 40 --weak 3 --minutes 30 --probes 3 --seed 1]   # Phase A test tool (part 2)
    python3 bin/kb.py simulate --subject biology [--runs 20 --held 1 --slip 0]  # F.1: the same student over REAL items
    python3 bin/kb.py steps|embed|cluster <subject> [--check]    # plan 06 Phase K (bin/kb_steps.py, bin/kb_embed.py)
    python3 bin/kb.py simulate --subject math --gen              # plan 13 Z: + accepted generated items (serve rule)
    python3 bin/kb.py simulate --subject math --weak method      # K.5: a METHOD weakness, old per-point vs step clusters
    python3 bin/kb.py simulate --subject math --weak method|point --fill R,RV,RVS --runs 20   # plan 14 D.1 (kb_order.simulate_fill)

Files per subject (Context "Layout"): kb/<s>/knowledge.jsonl, sources.jsonl, items/<source>.jsonl, passages.jsonl,
raw/<source>/ (LFS), ocr/<source>/.  Schemas: kb/schema/{item,knowledge,source}.schema.json (JSON Schema 2020-12).
check:  every row validates; ids unique ACROSS the whole kb (all subjects); an item's knowledge ids exist in that
        subject's knowledge.jsonl; every source path under raw/ exists and is an LFS pointer in git (or a staged file);
        --answers: every item has a non-empty answer and >= 1 solution; --render: each stem renders in MathJax tex-svg
        (headless Chromium, lab/vendor/mathjax@3.2.2) without a TeX error.
"""
import argparse
import hashlib
import json
import os
import random
import re
import subprocess
import sys
import tempfile
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
KB = Path(os.environ.get("KB_DIR") or ROOT / "kb")
SUBJECTS = ("math", "physics", "chemtry", "biology", "chinese", "english")


def schema(name):
    return json.loads((KB / "schema" / f"{name}.schema.json").read_text())


def jsonl(path):
    rows = []
    if path.exists():
        for n, ln in enumerate(path.read_text(encoding="utf-8").splitlines(), 1):
            if ln.strip():
                rows.append((n, json.loads(ln)))
    return rows


def read_items(subject, kb=None):
    kb = kb or KB
    return [r for f in sorted((kb / subject / "items").glob("*.jsonl")) for _, r in jsonl(f)]


def read_knowledge(subject, kb=None):
    return [r for _, r in jsonl((kb or KB) / subject / "knowledge.jsonl")]


def validator(name):
    import jsonschema
    return jsonschema.Draft202012Validator(schema(name))


def check(subject, parts=("knowledge", "sources", "items", "answers"), kb=None, render=False, quiet=False):
    """-> list of error strings (empty = pass)"""
    kb = kb or KB; base = kb / subject; errs = []
    vk, vs, vi = validator("knowledge"), validator("source"), validator("item")
    know = {}
    for n, r in jsonl(base / "knowledge.jsonl"):
        for e in vk.iter_errors(r):
            errs.append(f"{subject}/knowledge.jsonl:{n}: {e.message[:120]}")
        if not r.get("id", "").startswith(subject + "."):
            errs.append(f"{subject}/knowledge.jsonl:{n}: id {r.get('id')!r} not in subject {subject}")
        if r.get("id") in know:
            errs.append(f"{subject}/knowledge.jsonl:{n}: duplicate id {r['id']}")
        know[r.get("id")] = r
    if "knowledge" in parts:
        errs += check_knowledge(subject, base, know, quiet)
    if "sources" in parts:
        seen = set()
        for n, r in jsonl(base / "sources.jsonl"):
            for e in vs.iter_errors(r):
                errs.append(f"{subject}/sources.jsonl:{n}: {e.message[:120]}")
            if r.get("id") in seen:
                errs.append(f"{subject}/sources.jsonl:{n}: duplicate source id {r['id']}")
            seen.add(r.get("id"))
            if not (r.get("sha256") and r.get("path")) and not (r.get("reason") or "").strip():
                errs.append(f"{subject}/sources.jsonl:{n}: {r.get('id')}: neither sha256 + lfs path nor a reason")
            p = base / r.get("path", "")
            if r.get("path") and not p.exists():
                errs.append(f"{subject}/sources.jsonl:{n}: missing file {r['path']}")
            elif r.get("path") and p.suffix.lower() in (".pdf", ".png", ".jpg", ".jpeg", ".webp", ".mp3", ".m4a"):
                attr = subprocess.run(["git", "-C", str(kb), "check-attr", "filter", "--", str(p.relative_to(kb))],
                                      capture_output=True, text=True).stdout
                # plan 22: an explicit .gitattributes opt-out (`-filter`, check-attr says "unset") is deliberate --
                # hskb's LFS budget ran out, so cy/dc mock raw files are plain git; only a missing rule is an error
                if "lfs" not in attr and not attr.rstrip().endswith(": unset"):
                    errs.append(f"{subject}/sources.jsonl:{n}: {r['path']} is not tracked by git-lfs")
    if "items" in parts or "answers" in parts:
        ids = all_item_ids(kb, skip=subject)
        for f in sorted((base / "items").glob("*.jsonl")):
            for n, r in jsonl(f):
                where = f"{subject}/items/{f.name}:{n}"
                for e in vi.iter_errors(r):
                    errs.append(f"{where}: {e.message[:120]}")
                i = r.get("id", "")
                if not i.startswith(subject + "."):
                    errs.append(f"{where}: id {i!r} not in subject {subject}")
                if i in ids:
                    errs.append(f"{where}: duplicate id {i}")
                ids.add(i)
                for k in r.get("knowledge", []):
                    if know and k not in know and "knowledge-pending" not in r.get("tags", []):
                        errs.append(f"{where}: unknown knowledge point {k}")
                if "answers" in parts and list(parts) != ["answers"] and (not str(r.get("answer", "")).strip() or not r.get("solutions")):
                    errs.append(f"{where}: no answer or no solution")
    if "items" in parts and (base / "generated").exists():
        # plan 13 G5: accepted generated items (kb/<subject>/generated/*.jsonl, gen.status == accepted) meet the item schema,
        # carry source_rank 5 + generated_from, use tree knowledge ids, and never reuse a bank id; rejected rows are not served
        ng = 0
        for f in sorted((base / "generated").glob("*.jsonl")):
            for n, r in jsonl(f):
                if (r.get("gen") or {}).get("status") != "accepted":
                    continue
                ng += 1; where = f"{subject}/generated/{f.name}:{n}"
                for e in vi.iter_errors({k: v for k, v in r.items() if k not in ("gen", "generated_from")}):
                    errs.append(f"{where}: {e.message[:120]}")
                i = r.get("id", "")
                if not i.startswith(subject + ".gen."):
                    errs.append(f"{where}: generated id {i!r} not under {subject}.gen.")
                if i in ids:
                    errs.append(f"{where}: duplicate id {i}")
                ids.add(i)
                if r.get("source_rank") != 5 or not r.get("generated_from"):
                    errs.append(f"{where}: accepted generated item without source_rank 5 / generated_from")
                for k in r.get("knowledge", []):
                    if know and k not in know:
                        errs.append(f"{where}: unknown knowledge point {k}")
                if not str(r.get("answer", "")).strip() or not r.get("solutions"):
                    errs.append(f"{where}: no answer or no solution")
        if not quiet and ng:
            print(f"generated: {ng} accepted items checked")
    if "items" in parts and (base / "items").exists():
        errs += blind_gate(subject, base, quiet)
    if list(parts) == ["answers"] and (base / "items").exists():
        errs += answers_gate(subject, base, quiet)
    if render or list(parts) == ["items"]:   # --items alone = the Phase D gate, which includes the render check
        gen = [r for f in sorted((kb / subject / "generated").glob("*.jsonl")) for _, r in jsonl(f)
               if (r.get("gen") or {}).get("status") == "accepted"] if (kb / subject / "generated").exists() else []
        rs = [r for r in read_items(subject, kb) + gen if r.get("stem") and "$" in r["stem"] + "".join(r.get("choices", []))]
        bad = render_check([{"id": r["id"], "stem": r["stem"] + " " + " ".join(r.get("choices", []))} for r in rs])
        if not quiet:
            print(f"render: {len(rs)} items with TeX, {len(bad)} errors")
        errs += bad
    if not quiet:
        print(f"kb check {subject}: {len(errs)} problem(s)" + "".join(f"\n  {e}" for e in errs[:30]))
    return errs


def coverage(subject, min_good=3, top=25):
    """E.4: items per knowledge point (all / quality >= 0.8); high-weight points (weight, else exam level) with fewer than
    min_good good items = the gap list that drives the next source search."""
    base = KB / subject
    know = {r["id"]: r for _, r in jsonl(base / "knowledge.jsonl")}
    parents = {r.get("parent") for r in know.values()}
    leaves = [k for k in know if k not in parents]
    allc, good = {k: 0 for k in leaves}, {k: 0 for k in leaves}
    for it in read_items(subject):
        if it.get("same_as"):
            continue
        for k in it.get("knowledge", []):
            if k in allc:
                allc[k] += 1
                good[k] += (it.get("quality") or 0) >= 0.8
    lv = {"master": 3, "apply": 3, "understand": 2, "know": 1}
    def w(k):
        r = know[k]
        return r.get("weight") if r.get("weight") is not None else lv.get(r.get("exam_level") or r.get("level"), 0) / 3
    gaps = sorted([k for k in leaves if good[k] < min_good], key=lambda k: (-w(k), good[k]))
    print(f"coverage {subject}: {len(leaves)} points, {sum(1 for k in leaves if good[k] >= min_good)} with >= {min_good} "
          f"items of quality >= 0.8, {len(gaps)} gaps (weight desc):")
    for k in gaps[:top]:
        print(f"  {k:22s} w {w(k):.2f}  good {good[k]:3d}  all {allc[k]:3d}  {know[k].get('name_en') or know[k].get('name')}")
    return gaps


AV_RE = re.compile(r"\b(listen\w*|audio|video|watch\w*|recording|hear\w*|viewing|tapescript|conversation \d|dialogue \d)\b", re.I)


def av_excluded(r):
    """orch ruling 2026-12-02T12:15Z (hitl 20261202T120646Z-1627e5, option a): an item is exempt from "has no answer"
    ONLY when verify.status is unanswerable, it carries needs_review, quality < 0.8 (never served) and it needs audio /
    video the bank does not hold (type listening, or the stem / id cites listening, audio, video, watching).  Any other
    unanswerable item still fails.  Its audio / tapescript is a C.4 follow-up."""
    return ((r.get("verify") or {}).get("status") == "unanswerable" and "needs_review" in r.get("tags", [])
            and (r.get("quality") or 0) < 0.8
            and (r.get("type") == "listening" or bool(AV_RE.search(r.get("stem") or ""))
                 or bool(re.search(r"\.(wb\.)?(listening|video|viewing)\b", r["id"]))))


def answers_gate(subject, base, quiet=False):
    """Phase E gate (--answers alone): every item has an answer; every SHOWN answer (quality >= 0.8, no needs_review) is
    cross-verified (official + >= 1 agreeing AI, or 2 agreeing AI); every item has >= 1 real knowledge id; prints the
    agreement rate, needs_review count, share with >= 2 solution methods, quality histogram and the re-tag agreement."""
    errs = []
    rows = read_items(subject, base.parent)
    n = len(rows)
    st = {}
    excl = 0
    for r in rows:
        st[(r.get("verify") or {}).get("status", "none")] = st.get((r.get("verify") or {}).get("status", "none"), 0) + 1
        if not str(r.get("answer", "")).strip() or r.get("answer") == "pending":
            if av_excluded(r):
                excl += 1
            else:
                errs.append(f"{subject}: {r['id']} has no answer")
        shown = "needs_review" not in r.get("tags", []) and (r.get("quality") or 0) >= 0.8
        if shown and (r.get("verify") or {}).get("status") != "verified":
            errs.append(f"{subject}: {r['id']} shown answer not cross-verified")
        if "knowledge-pending" in r.get("tags", []) or not r.get("knowledge") or any(k.endswith(".K.0") for k in r["knowledge"]):
            errs.append(f"{subject}: {r['id']} has no knowledge id")
    ver = st.get("verified", 0)
    two = sum(1 for r in rows if len({(s.get("method") or s.get("src")) for s in r.get("solutions", [])
                                      if s.get("src") == "official" or s.get("agrees")}) >= 2)
    nr = sum("needs_review" in r.get("tags", []) for r in rows)
    hist = [0] * 10
    for r in rows:
        hist[min(int((r.get("quality") or 0) * 10), 9)] += 1
    tc = base / "tag_check.json"
    tag = json.loads(tc.read_text()) if tc.exists() else None
    if tag is None:
        errs.append(f"{subject}: tag agreement not measured (tag_check.json missing)")
    if not quiet:
        print(f"answers: {n} items, verify {st}; agreement rate {100 * ver / max(1, n):.1f} % verified; "
              f"needs_review {nr}; >= 2 methods {two} ({100 * two / max(1, n):.1f} %); "
              f"excluded (unanswerable, needs audio / video, never served) {excl}")
        print("quality histogram: " + " ".join(f"{i / 10:.1f}:{h}" for i, h in enumerate(hist)) +
              f"; >= 0.8: {sum(hist[8:])}")
        print(f"knowledge: {sum(1 for r in rows if r.get('knowledge') and not any(k.endswith('.K.0') for k in r['knowledge']))}/{n} items "
              f">= 1 id" + (f"; tag agreement {tag['agree']}/{tag['n']} (mean Jaccard {tag['mean_jaccard']}, "
                             f"first id equal {tag['first_equal']}/{tag['n']}, {tag['tagger']} vs {tag['retagger']})" if tag else ""))
    return errs


def blind_gate(subject, base, quiet=False):
    """Phase D gate (D.2): blind.jsonl (bin/kb_split.py blind / fix) covers every pdf source that has items, >= 95 %
    of its checked items exact, and every remaining miss is tagged needs_review on the item."""
    errs = []
    items = {r["id"]: r for r in read_items(subject, base.parent)}
    srcs = {json.loads(l)["id"]: json.loads(l) for l in (base / "sources.jsonl").read_text().splitlines() if l.strip()} \
        if (base / "sources.jsonl").exists() else {}
    bf = base / "blind.jsonl"
    rows = [r for _, r in jsonl(bf)]
    have = {r["source"] for r in rows}
    need = {f.stem for f in (base / "items").glob("*.jsonl")
            if srcs.get(f.stem, {}).get("kind") != "db" and str(srcs.get(f.stem, {}).get("path", "")).endswith(".pdf")}
    for s in sorted(need - have):
        errs.append(f"{subject}: blind check missing for source {s}")
    for r in rows:
        if not r["exact"] and "needs_review" not in items.get(r["id"], {}).get("tags", []):
            errs.append(f"{subject}: blind miss {r['id']} neither fixed nor tagged needs_review")
    n = len(rows); ok = sum(r["exact"] for r in rows); first = sum(r.get("first_exact", r["exact"]) for r in rows)
    pct = 100 * ok / n if n else 0
    if n and pct < 95:
        errs.append(f"{subject}: blind check {pct:.1f} % < 95 %")
    if not quiet and n:
        print(f"blind check: {ok}/{n} exact = {pct:.1f} % (first pass {first}/{n} = {100 * first / n:.1f} %), "
              f"{len(have & need)}/{len(need)} sources, {sum('needs_review' in r.get('tags', []) for r in items.values())} "
              f"items needs_review")
    return errs


def check_knowledge(subject, base, know, quiet=False):
    """Phase B gate: the tree has no orphan ids (parent / prereq / textbook ids exist), every leaf point has a level,
    every textbook section (textbooks.jsonl) maps to >= 1 existing point; prints the counts."""
    errs = []
    if not know:
        return [f"{subject}/knowledge.jsonl: empty or missing"]
    kids = {r.get("parent") for r in know.values()}
    leaves = [i for i in know if i not in kids]
    for i, r in know.items():
        if r.get("parent") is not None and r["parent"] not in know:
            errs.append(f"{subject}: orphan {i}: parent {r['parent']} missing")
        for q in r.get("prereq") or []:
            if q not in know:
                errs.append(f"{subject}: orphan prereq {q} of {i}")
            elif q == i:
                errs.append(f"{subject}: {i} lists itself as prereq")
    for i in leaves:
        if not know[i].get("level"):
            errs.append(f"{subject}: point {i} has no level")
    secs = [r for _, r in jsonl(base / "textbooks.jsonl")]
    if not secs:
        errs.append(f"{subject}/textbooks.jsonl: no textbook sections")
    seen, mapped = set(), set()
    for s in secs:
        key = (s.get("edition"), s.get("book"), s.get("section"))
        name = "/".join(map(str, key))
        if key in seen:
            errs.append(f"{subject}: duplicate textbook section {name}")
        seen.add(key)
        ks = s.get("knowledge") or []
        if not ks:
            errs.append(f"{subject}: section {name} not mapped to any point")
        for k in ks:
            if k not in know:
                errs.append(f"{subject}: section {name} maps to unknown point {k}")
            elif k not in leaves:
                errs.append(f"{subject}: section {name} maps to {k}, not a leaf point")
            mapped.add(k)
    unmapped = [i for i in leaves if i not in mapped]
    if not quiet:
        eds = sorted({s.get("edition") for s in secs})
        per_ed = ", ".join("%s %d" % (e, sum(s.get("edition") == e for s in secs)) for e in eds)
        print(f"kb knowledge {subject}: {len(leaves)} points, {len(know) - len(leaves)} modules/units, {len(secs)} sections "
              f"({per_ed}), "
              f"{sum(1 for i in leaves if know[i].get('level'))}/{len(leaves)} with level, "
              f"{sum(1 for i in leaves if know[i].get('exam_level'))} examined, "
              f"{sum(1 for i in leaves if know[i].get('weight') is not None)} with weight, "
              f"{sum(len(know[i].get('prereq') or []) for i in leaves)} prereq edges, "
              f"{len(unmapped)} points with no section" + (f" ({', '.join(unmapped[:8])})" if unmapped else ""))
    return errs


def all_item_ids(kb=None, skip=None):
    ids = set()
    for s in SUBJECTS:
        if s != skip:
            ids |= {r.get("id") for r in read_items(s, kb or KB)}
    return ids


def new_id(subject, source, year, q, kb=None):
    base = f"{subject}.{source}.{year}.{q}"
    ids = all_item_ids(kb) | {r.get("id") for r in read_items(subject, kb or KB)}
    i, cand = 1, base
    while cand in ids:
        i += 1; cand = f"{base}-{i}"
    return cand


RENDER_JS = r"""
const { chromium } = require(process.env.PLAYWRIGHT_CORE || 'playwright-core');
(async () => {
  const stems = JSON.parse(require('fs').readFileSync(process.argv[2], 'utf8')), mj = process.argv[3];
  const b = await chromium.launch(process.env.CHROMIUM ? { executablePath: process.env.CHROMIUM } : {});
  const p = await b.newPage(); await p.setContent('<html><body></body></html>');
  await p.addScriptTag({ content: 'window.MathJax = { svg: { fontCache: "none" }, startup: { typeset: false } };' });
  await p.addScriptTag({ path: mj }); await p.waitForFunction(() => window.MathJax && MathJax.tex2svgPromise);
  const out = await p.evaluate(async stems => { const bad = [];
    for (const [id, s] of stems) { const parts = [...s.matchAll(/(?<!\\)\$\$([\s\S]+?)(?<!\\)\$\$|(?<!\\)\$([^$]+?)(?<!\\)\$|\\\(([\s\S]+?)\\\)/g)].map(m => m[1] || m[2] || m[3]);
      for (const t of parts) { try { const n = await MathJax.tex2svgPromise(t, { display: false }); if (n.querySelector('[data-mjx-error], merror')) bad.push(id + ': ' + t.slice(0, 40)); } catch (e) { bad.push(id + ': ' + e.message); } } }
    return bad; }, stems);
  console.log(JSON.stringify(out)); await b.close();
})().catch(e => { console.log(JSON.stringify(['render: ' + e.message.slice(0, 100)])); });
"""


def render_check_node(items):
    """same TeX spans as RENDER_JS, typeset by node MathJax 3.2.2 without a browser (bin/lesson_tex.cjs).  MEASURED 12-07
    on c16: headless chromium hangs to the 300 s timeout even for one '$x^2$' (/tmp tmpfs near full), so --items could
    never finish there; KB_RENDER=node (or the browser timing out) uses this path."""
    pat = re.compile(r"(?<!\\)\$\$([\s\S]+?)(?<!\\)\$\$|(?<!\\)\$([^$]+?)(?<!\\)\$|\\\(([\s\S]+?)\\\)")
    lines = [[it["id"], m.group(1) or m.group(2) or m.group(3)] for it in items for m in pat.finditer(it["stem"])]
    env = dict(os.environ); env.setdefault("MATHJAX_FULL", "/tmp/node_modules/mathjax-full")
    p = subprocess.run(["node", str(ROOT / "bin/lesson_tex.cjs")], input=json.dumps(lines, ensure_ascii=False),
                       capture_output=True, text=True, env=env, timeout=1800)
    try:
        return [f"render {i}: {t[:40]} ({e[:60]})" for i, t, e in json.loads(p.stdout.strip().splitlines()[-1])]
    except Exception:
        return [f"render: no result ({p.stderr.strip()[-120:]})"]


def render_check(items):
    if not items:
        return []
    if os.environ.get("KB_RENDER") == "node":
        return render_check_node(items)
    env = dict(os.environ)
    env.setdefault("PLAYWRIGHT_CORE", "/tmp/node_modules/playwright-core")
    env.setdefault("CHROMIUM", "/root/.cache/ms-playwright/chromium_headless_shell-1228/chrome-headless-shell-linux64/chrome-headless-shell")
    d = Path(tempfile.mkdtemp(prefix="kbrender.")); (d / "r.cjs").write_text(RENDER_JS)
    (d / "s.json").write_text(json.dumps([[it["id"], it["stem"]] for it in items], ensure_ascii=False))
    try:
        p = subprocess.run(["node", str(d / "r.cjs"), str(d / "s.json"), str(ROOT / "lab/vendor/mathjax@3.2.2/tex-svg.js")],
                           capture_output=True, text=True, env=env, timeout=300)
    except subprocess.TimeoutExpired:
        print("render: headless chromium timed out after 300 s -> node MathJax (bin/lesson_tex.cjs)")
        return render_check_node(items)
    try:
        return [f"render {x}" for x in json.loads(p.stdout.strip().splitlines()[-1])]
    except Exception:
        return [f"render: no result ({p.stderr.strip()[-120:]})"]


def load(kb=None, db=None, quiet=False):
    import duckdb
    kb = kb or KB; db = db or str(kb / "kb.duckdb")
    con = duckdb.connect(db)
    con.execute("DROP TABLE IF EXISTS items"); con.execute("DROP TABLE IF EXISTS knowledge")
    con.execute("""CREATE TABLE items (subject VARCHAR, id VARCHAR PRIMARY KEY, knowledge VARCHAR[], time_s DOUBLE, answer VARCHAR,
                   type VARCHAR, score DOUBLE, difficulty DOUBLE, quality DOUBLE, source VARCHAR, year INT, region VARCHAR, raw JSON)""")
    con.execute("""CREATE TABLE knowledge (subject VARCHAR, id VARCHAR PRIMARY KEY, name VARCHAR, parent VARCHAR, level VARCHAR,
                   weight DOUBLE, raw JSON)""")
    ni = nk = 0
    for s in SUBJECTS:
        for r in read_knowledge(s, kb):
            con.execute("INSERT INTO knowledge VALUES (?,?,?,?,?,?,?)", [s, r["id"], r.get("name"), r.get("parent"), r.get("level"),
                        r.get("weight"), json.dumps(r, ensure_ascii=False)]); nk += 1
        for r in read_items(s, kb):
            con.execute("INSERT INTO items VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?)", [s, r["id"], r["knowledge"], r["time_s"], r["answer"],
                        r.get("type"), r.get("score"), r.get("difficulty"), r.get("quality"), r.get("source"), r.get("year"),
                        r.get("region"), json.dumps(r, ensure_ascii=False)]); ni += 1
    if not quiet:
        print(f"kb load: {ni} items, {nk} knowledge points -> {db}")
    return con


def ocr(pdf, out=None):
    """A.4: MinerU (2.7.6, pipeline backend, CPU) -> <out>/<name>/auto/<name>.md + images/ (figure crops) + JSON.
    Install: uv venv -p 3.12 /workspace/mineru-venv; uv pip install "mineru[core]>=2.5,<3" --extra-index-url
    https://download.pytorch.org/whl/cpu --index-strategy unsafe-best-match.  First run downloads ~2 GB of models."""
    out = Path(out or (Path(pdf).parent.parent.parent / "ocr" / Path(pdf).parent.name))
    out.mkdir(parents=True, exist_ok=True)
    exe = os.environ.get("MINERU") or ("/workspace/mineru-venv/bin/mineru" if Path("/workspace/mineru-venv/bin/mineru").exists() else "mineru")
    env = dict(os.environ); env.setdefault("MINERU_MODEL_SOURCE", "modelscope")   # huggingface is slow/blocked from some boxes
    r = subprocess.run([exe, "-p", str(pdf), "-o", str(out), "-b", "pipeline", "-d", "cpu"], text=True, env=env)
    return r.returncode


# ---- selftest: synthetic sample items per subject, in a throwaway kb (never touches kb/) -------------------------------
def sample_kb(tmp):
    import shutil
    (tmp / "schema").mkdir(parents=True)
    for f in (KB / "schema").glob("*.json"):
        shutil.copy(f, tmp / "schema" / f.name)
    subprocess.run(["git", "init", "-q", str(tmp)], check=True)
    for s in SUBJECTS:
        (tmp / s / "items").mkdir(parents=True)
        (tmp / s / "knowledge.jsonl").write_text("".join(json.dumps(k, ensure_ascii=False) + "\n" for k in [
            {"id": f"{s}.K.1", "name": "module 1", "parent": None, "level": "understand"},
            {"id": f"{s}.K.1.1", "name": "point 1.1", "parent": f"{s}.K.1", "level": "master", "weight": .2}]))
        (tmp / s / "textbooks.jsonl").write_text(json.dumps({"edition": "pep-a", "book": "bx1", "chapter": "1", "section": "1.1",
                                                             "title": "section 1.1", "knowledge": [f"{s}.K.1.1"]}) + "\n")
        items = [{"id": f"{s}.bjgk.2024.q1", "knowledge": [f"{s}.K.1.1"], "time_s": 240, "answer": "A",
                  "stem": "Let $f(x)=x^2+\\frac{1}{x}$, find $f'(1)$.", "type": "choice", "choices": ["A 1", "B 2"],
                  "solutions": [{"src": "official", "text": "f'(x)=2x-1/x^2, f'(1)=1"}], "difficulty": .4, "quality": .9},
                 {"id": f"{s}.bjgk.2024.q2", "knowledge": [f"{s}.K.1.1"], "time_s": 300, "answer": "\\sqrt{2}",
                  "stem": "$\\int_0^1 2x\\,dx = $ ?", "solutions": [{"src": "llm-checked", "model": "qwen4-max", "method": "direct", "text": "1"}]}]
        (tmp / s / "items" / "bjgk-2024.jsonl").write_text("".join(json.dumps(i, ensure_ascii=False) + "\n" for i in items))


def selftest():
    tmp = Path(tempfile.mkdtemp(prefix="kbself.")) / "kb"
    sample_kb(tmp)
    res = {}
    errs = sum((check(s, kb=tmp, quiet=True) for s in SUBJECTS), [])
    res["2 sample items per subject validate (6 subjects)"] = not errs and sum(len(read_items(s, tmp)) for s in SUBJECTS) == 12
    # one bad item: missing time_s, unknown knowledge point, id outside its subject
    with (tmp / "math" / "items" / "bad.jsonl").open("w") as f:
        f.write(json.dumps({"id": "physics.bad.2024.q9", "knowledge": ["math.K.9.9"], "answer": "x"}) + "\n")
    bad = check("math", kb=tmp, quiet=True)
    res["bad item rejected (schema, foreign id, unknown point)"] = (any("time_s" in e for e in bad) and any("not in subject" in e for e in bad)
                                                                    and any("unknown knowledge" in e for e in bad))
    (tmp / "math" / "items" / "bad.jsonl").unlink()
    # duplicate id across files of one subject and across subjects
    with (tmp / "math" / "items" / "dup.jsonl").open("w") as f:
        f.write(json.dumps({"id": "math.bjgk.2024.q1", "knowledge": ["math.K.1.1"], "time_s": 60, "answer": "B",
                            "solutions": [{"src": "book", "text": "B"}]}) + "\n")
    dup = check("math", kb=tmp, quiet=True)
    res["duplicate id rejected"] = any("duplicate id math.bjgk.2024.q1" in e for e in dup)
    (tmp / "math" / "items" / "dup.jsonl").unlink()
    # knowledge gate: an orphan parent, a point without level, an unmapped section are all reported
    kpath, tpath = tmp / "math" / "knowledge.jsonl", tmp / "math" / "textbooks.jsonl"
    k0, t0 = kpath.read_text(), tpath.read_text()
    kpath.write_text(k0 + json.dumps({"id": "math.K.2.1", "name": "x", "parent": "math.K.2"}) + "\n")
    tpath.write_text(t0 + json.dumps({"edition": "pep-a", "book": "bx1", "section": "1.2", "knowledge": []}) + "\n")
    kb_bad = check("math", ("knowledge",), kb=tmp, quiet=True)
    res["knowledge gate: orphan, no level, unmapped section"] = (any("orphan math.K.2.1" in e for e in kb_bad)
        and any("no level" in e for e in kb_bad) and any("not mapped" in e for e in kb_bad))
    kpath.write_text(k0); tpath.write_text(t0)
    res["new-id never reuses an id"] = new_id("math", "bjgk", 2024, "q1", tmp) == "math.bjgk.2024.q1-2"
    # LFS check: a source pointing at an untracked pdf is reported
    (tmp / "math" / "raw" / "bjgk-2024").mkdir(parents=True)
    (tmp / "math" / "raw" / "bjgk-2024" / "p.pdf").write_bytes(b"%PDF-1.4\n")
    with (tmp / "math" / "sources.jsonl").open("w") as f:
        f.write(json.dumps({"id": "bjgk-2024", "kind": "pdf-digital", "rank": 1, "path": "raw/bjgk-2024/p.pdf",
                            "sha256": hashlib.sha256(b"%PDF-1.4\n").hexdigest(), "status": "fetched"}) + "\n")
    lfs_bad = check("math", ("sources",), kb=tmp, quiet=True)
    (tmp / ".gitattributes").write_text("*.pdf filter=lfs diff=lfs merge=lfs -text\n")
    lfs_ok = check("math", ("sources",), kb=tmp, quiet=True)
    res["source file must be LFS-tracked"] = any("git-lfs" in e for e in lfs_bad) and not lfs_ok
    # Phase C gate: a row needs (sha256 + path) or, when not in hand, status unavailable|awaiting-owner + a reason
    s0 = (tmp / "math" / "sources.jsonl").read_text()
    with (tmp / "math" / "sources.jsonl").open("a") as f:
        f.write(json.dumps({"id": "bjgk-2016-key", "kind": "pdf-digital", "rank": 1, "status": "fetched"}) + "\n")
    no_sha = check("math", ("sources",), kb=tmp, quiet=True)
    (tmp / "math" / "sources.jsonl").write_text(s0 + json.dumps({"id": "bjgk-2016-key", "kind": "pdf-digital", "rank": 1,
                                                 "status": "unavailable", "reason": "no key PDF found"}) + "\n")
    with_reason = check("math", ("sources",), kb=tmp, quiet=True)
    (tmp / "math" / "sources.jsonl").write_text(s0)
    res["source row without (sha256 + path) or reason rejected"] = bool(no_sha) and not with_reason
    res["stems render in MathJax"] = not render_check([i for i in read_items("math", tmp) if i.get("stem")])
    # a TeX error is caught
    res["a TeX error is caught"] = bool(render_check([{"id": "x", "stem": "$\\frac{1}{$"}]))
    con = load(tmp, str(tmp / "kb.duckdb"), quiet=True)
    n = con.execute("SELECT count(*), count(DISTINCT subject) FROM items").fetchone()
    k = con.execute("SELECT count(*) FROM knowledge").fetchone()[0]
    res["kb.duckdb loads (12 items, 6 subjects, 12 points)"] = n == (12, 6) and k == 12
    for name, ok in res.items():
        print(f"  {'ok ' if ok else 'BAD'} {name}")
    ok = all(res.values())
    print("SELFTEST PASS" if ok else "SELFTEST FAIL")
    return 0 if ok else 1


# ---- simulate: a synthetic student with hidden weak points (Context "Probe selection") ---------------------------------
def simulate_real(subject, weak_n=3, minutes=30, probes=3, seed=1, runs=20, held=1.0, slip=0.0, min_good=3, verbose=True,
                  gen=False):
    """Plan 09 F.1 (and 06-11 F.1): the same synthetic student, over a subject's REAL kb items -- the probe pool is what
    mastery.py probe serves (quality >= 0.8, >= 1 knowledge id, time_s set), the points are the subject's knowledge.jsonl,
    the weight is each point's `weight` (1.0 when unset).  The hidden weak points are drawn from the points with
    >= `min_good` good items (a point the bank cannot test cannot be found by any probe -- that is a coverage gap, listed
    by kb.py coverage).  Records, per seed, the probe at which the top-`weak_n` by P(weak) == the hidden set, the items
    asked and the minutes used."""
    sys.path.insert(0, str(ROOT / "bin")); import mastery as M  # noqa: E402
    know = read_knowledge(subject)
    P = [k["id"] for k in know]; weight = M.rel_weight(know)
    items = [it for it in read_items(subject) if (it.get("quality") or 0) >= .8 and it.get("knowledge") and it.get("time_s")
             and all(x in weight for x in it["knowledge"])]
    good = {}
    for it in items:
        for x in it["knowledge"]:
            good[x] = good.get(x, 0) + 1
    testable = sorted(x for x in P if good.get(x, 0) >= min_good)
    # plan 13 Z (--gen): accepted generated items join the pool under mastery's serve rule (open only after the real
    # items of their points); testable / hidden weak points stay defined by REAL items so both runs draw the same students
    g = [r for r in M.kb_generated(subject)[0] if all(x in weight for x in r["knowledge"]) and r.get("time_s")] if gen else []
    res, gens = [], []
    for s in range(seed, seed + runs):
        rnd = random.Random(s)
        weak = set(rnd.sample(testable, weak_n))
        m = M.PointModel(P); seen = set(); found = None; asked = 0; used = 0.0; ngen = 0
        for k in range(1, probes + 1):
            left = minutes * 60
            while True:
                pick = M.probe_pick(m, items + M.gen_open(items, g, seen) if g else items, weight, left / 60, seen)
                if not pick:
                    break
                it = pick[0]; left -= it["time_s"]; used += it["time_s"]; ngen += bool(it.get("generated_from"))
                ok = all(rnd.random() < (slip if x in weak else held) for x in it["knowledge"])
                m.update(it["knowledge"], it.get("difficulty"), ok); seen.add(it["id"]); asked += 1
            if found is None and set(sorted(P, key=lambda x: -m.p[x])[:weak_n]) == weak:
                found = k
        res.append((found, asked, used)); gens.append(ngen)
    ok = all(f is not None and f <= probes for f, _, _ in res)
    if verbose:
        print(f"simulate {subject}: {len(P)} points ({len(testable)} with >= {min_good} good items), {len(items)} probe-able "
              f"items (quality >= 0.8), {weak_n} hidden weak, student held {held} / weak {slip}, {probes} probes x "
              f"{minutes:g} min, {runs} seeds")
        print(f"  weak points found at probe: {[f for f, _, _ in res]}")
        print(f"  found {sum(f is not None for f, _, _ in res)}/{runs}; items asked per run: min {min(a for _, a, _ in res)} "
              f"max {max(a for _, a, _ in res)}; minutes used per run: max {max(u for _, _, u in res) / 60:.1f}")
        if gen:
            print(f"  generated: {len(g)} accepted in the pool (serve rule: after real items of their points); "
                  f"served per run: {gens}")
        print(f"  FOUND {sum(f is not None for f, _, _ in res)}/{runs}")
        print("SIMULATE PASS" if ok else "SIMULATE FAIL")
    return 0 if ok else 1


def simulate_method(subject, minutes=30, probes=2, seed=1, runs=20, held=1.0, slip=0.0, min_items=20, min_kp=5, max_share=.25,
                    verbose=True):
    """Plan 06 K.5: a student whose weakness is a METHOD (e.g. a case split on a parameter) spread over several knowledge
    points -- it fails an item iff solution 0 of the item uses that method in some step (K.1 steps.jsonl), with prob
    `slip` of getting it right anyway, and gets every other item right with prob `held`.  The planted method per seed is
    drawn from the methods used in >= `min_items` probe-able items across >= `min_kp` knowledge points and in <= `max_share`
    of all items (a SPECIFIC move like "case split on a parameter", not "substitute into a formula", which every item uses).
    Three models probe the SAME student, each choosing its own items (mastery.probe_pick, 30-min sittings):
      point      the old per-knowledge-point PointModel (mastery.py weak) -- found = its top weak points name the method:
                 their items hold >= 50 % of the method's items AND >= 50 % of their items use the method
      text, code the step-cluster PointModel of K.5 (mastery.py weak-clusters) on the bge-m3 view / the compact-id view
                 -- found = the cluster it ranks first has the planted method as its most frequent method (method_mix[0])."""
    sys.path.insert(0, str(ROOT / "bin")); import mastery as M  # noqa: E402
    base = KB / subject
    know = read_knowledge(subject); weight = M.rel_weight(know); P = [k["id"] for k in know]
    sc = [json.loads(l) for l in (base / "step_clusters.jsonl").read_text().splitlines()]
    cls = [json.loads(l) for l in (base / "clusters.jsonl").read_text().splitlines()]
    meth, cview = {}, {"text": {}, "code": {}}
    for r in sc:
        if "#s0." not in r["step"]:
            continue
        meth.setdefault(r["item"], set()).add(r["method"])
        for v, key in (("text", "text"), ("code", "code_cluster")):
            c = r.get(key + "_near") or r[key]   # noise steps count for their nearest cluster (kb_embed.assign_near)
            if c:
                cview[v].setdefault(r["item"], set()).add(c)
    items = [it for it in read_items(subject) if (it.get("quality") or 0) >= .8 and it.get("knowledge") and it.get("time_s")
             and all(x in weight for x in it["knowledge"]) and it["id"] in meth]
    names = {m["id"]: m["name"] for m in (json.loads(l) for l in (base / "methods.jsonl").read_text().splitlines())}
    span = {}
    for it in items:
        for m in meth[it["id"]]:
            span.setdefault(m, [0, set()]); span[m][0] += 1; span[m][1].update(it["knowledge"])
    eligible = sorted(m for m, (n, ks) in span.items() if m and min_items <= n <= max_share * len(items) and len(ks) >= min_kp)
    dominant = {r["id"]: r["method_mix"][0][0] for r in cls if r["view"] in cview and r["best"] and r["method_mix"]}
    pools = {"point": [dict(it) for it in items]}
    for v in cview:
        pools[v] = [dict(it, knowledge=sorted(cview[v][it["id"]])) for it in items if cview[v].get(it["id"])]
    # upper bound: units = the methods themselves (a perfectly method-pure clustering); found = top-1 unit is the method
    pools["oracle"] = [dict(it, knowledge=sorted(x for x in meth[it["id"]] if x)) for it in items]
    res = {k: [] for k in pools}; planted = []; wrong = {k: [] for k in pools}; asked = {k: [] for k in pools}
    share = {}
    for s in range(seed, seed + runs):
        rnd = random.Random(s); m = rnd.choice(eligible); planted.append(m)
        bad = {it["id"] for it in items if m in meth[it["id"]]}; share[m] = len(bad) / len(items)
        for view, pool in pools.items():
            pts = P if view == "point" else sorted({c for it in pool for c in it["knowledge"]})
            w = weight if view == "point" else {}
            mod = M.PointModel(pts); seen = set(); found = None; r2 = random.Random(s * 7919 + 1); nw = 0
            for k in range(1, probes + 1):
                left = minutes * 60
                while True:
                    pick = M.probe_pick(mod, pool, w, left / 60, seen)
                    if not pick:
                        break
                    it = pick[0]; left -= it["time_s"]
                    ok = r2.random() < (slip if it["id"] in bad else held)
                    mod.update(it["knowledge"], None, ok); seen.add(it["id"]); nw += not ok
                top = sorted(pts, key=lambda x: -mod.p[x])
                if view == "point":
                    tk = set(top[:3]); cover = [it for it in items if set(it["knowledge"]) & tk]
                    hit = len([it for it in cover if it["id"] in bad]) / max(1, len(bad)) >= .5 and \
                        len([it for it in cover if it["id"] in bad]) / max(1, len(cover)) >= .5
                elif view == "oracle":
                    hit = top[0] == m
                else:   # the cluster ranked first has the planted method as its most frequent method
                    hit = dominant.get(top[0]) == m
                if found is None and hit:
                    found = k
            res[view].append(found); wrong[view].append(nw); asked[view].append(len(seen))
    ok = {v: all(f is not None and f <= probes for f in res[v]) for v in res}
    if verbose:
        print(f"simulate {subject} --weak method: {len(items)} probe-able items with steps, {len(eligible)} eligible methods "
              f"(>= {min_items} items, <= {max_share:.0%} of items, >= {min_kp} points), student held {held} / weak {slip}, {probes} probes x {minutes:g} min, {runs} seeds")
        print(f"  planted: {[f'{names.get(m, m)} {share[m]:.1%}' for m in planted]}  (share = items using it)")
        for v, lab in (("point", "old per-point weak"), ("text", "weak-clusters view text (bge-m3)"), ("code", "weak-clusters view code (compact ids)"),
                       ("oracle", "upper bound: units = methods (diagnostic)")):
            f = res[v]
            print(f"  {lab:40s} found {sum(x is not None for x in f)}/{runs} at probe {f}  {'PASS' if ok[v] else 'FAIL'}")
            print(f"  {'':40s} items asked {asked[v]}; wrong answers seen {wrong[v]}")
        print("SIMULATE METHOD PASS" if ok["text"] or ok["code"] else "SIMULATE METHOD FAIL")   # the oracle never passes the gate
    return 0 if ok["text"] or ok["code"] else 1


def simulate(points=40, weak_n=3, minutes=30, probes=3, seed=1, runs=20, held=1.0, slip=0.0, kmix=(2, 3, 4),
             times=(240, 300, 360), pool=4, verbose=True):
    """A synthetic subject: `points` knowledge points, points*pool items; like gaokao questions an item tests several
    points (`kmix`) and takes 4-6 min.  A synthetic student holds every point except `weak_n` hidden weak ones; it
    answers an item right iff it gets every tested point right (held: prob `held`, weak: prob `slip`).  Each probe =
    mastery.probe_pick(minutes) -> answers -> model refit.  Found = the model's top-`weak_n` points by P(weak) are
    exactly the hidden ones.  Pass = found within `probes` probes on EVERY one of `runs` seeds.
    MEASURED (40 seeds; 3 probes of 30 min = ~21 items for 40 points; naming 3 of 40 needs log2 C(40,3) = 13.3 bits,
    ~0.6 bit per item): deterministic student 40/40; held .98 / weak .02 -> 31/40; held .95 / weak .15 -> 7/40 -- that
    much noise needs more probes (plan 06 F.1 measures on the real items).  Earlier models MEASURED here and dropped:
    sequential Elo 0/20, MAP Elo refit 1/20, fixed (non-adaptive) 30-min lists 29/40."""
    sys.path.insert(0, str(ROOT / "bin")); import mastery as M  # noqa: E402
    res = []
    for s in range(seed, seed + runs):
        rnd = random.Random(s)
        P = [f"math.K.{i // 8 + 1}.{i % 8 + 1}" for i in range(points)]
        weak = set(rnd.sample(P, weak_n))
        items = [{"id": f"math.sim.{s}.{j}", "knowledge": rnd.sample(P, rnd.choice(kmix)), "time_s": rnd.choice(times),
                  "answer": "x", "quality": 1.0} for j in range(points * pool)]
        m = M.PointModel(P); seen = set(); found = None; asked = 0
        for k in range(1, probes + 1):
            left = minutes * 60
            while True:   # one probe = one sitting: the page asks probe_pick for the next item after each answer
                pick = M.probe_pick(m, items, {}, left / 60, seen)
                assert sum(it["time_s"] for it in pick) <= left
                if not pick:
                    break
                it = pick[0]; left -= it["time_s"]
                ok = all(rnd.random() < (slip if x in weak else held) for x in it["knowledge"])
                m.update(it["knowledge"], None, ok); seen.add(it["id"]); asked += 1
            if found is None and set(sorted(P, key=lambda x: -m.p[x])[:weak_n]) == weak:
                found = k
        res.append((found, asked))
    ok = all(f is not None for f, _ in res)
    if verbose:
        print(f"simulate: {points} points, {points * pool} items of {min(kmix)}-{max(kmix)} points, {weak_n} hidden weak, "
              f"student held {held} / weak {slip}, {probes} probes x {minutes:g} min, {runs} seeds")
        print(f"  weak points found at probe: {[f for f, _ in res]}")
        print(f"  found {sum(f is not None for f, _ in res)}/{runs}; items asked per run: {sorted({a for _, a in res})}")
        print("SIMULATE PASS" if ok else "SIMULATE FAIL")
    return 0 if ok else 1


if __name__ == "__main__":
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("cmd", choices=["check", "new-id", "load", "ocr", "selftest", "simulate", "coverage", "steps", "embed", "cluster"])
    ap.add_argument("--limit", type=int); ap.add_argument("--check", action="store_true")
    ap.add_argument("args", nargs="*")
    for k in ("knowledge", "items", "answers", "render"):
        ap.add_argument(f"--{k}", action="store_true")
    # check: --sources = the sources part (a bare flag); steps: --sources a,b = source-id prefixes to split (plan 16 A.0)
    ap.add_argument("--sources", nargs="?", const=True, default=False)
    ap.add_argument("--out"); ap.add_argument("--points", type=int, default=40); ap.add_argument("--weak", default="3", help="N hidden weak points, or \"method\" (K.5)")
    ap.add_argument("--minutes", type=float, default=30); ap.add_argument("--probes", type=int, default=3); ap.add_argument("--seed", type=int, default=1)
    ap.add_argument("--runs", type=int, default=20); ap.add_argument("--held", type=float, default=1.0); ap.add_argument("--slip", type=float, default=0.0)
    ap.add_argument("--subject", choices=SUBJECTS)
    ap.add_argument("--gen", action="store_true", help="plan 13 Z: accepted generated items join the probe pool (serve rule)")
    ap.add_argument("--fill", help="plan 14 D.1: comma list of arms R, RV, RVS (or one arm) -- bin/kb_order.py simulate_fill")
    ap.add_argument("--top", type=int, default=3, help="--fill: suspected units ordered per sitting")
    a = ap.parse_args()
    if a.cmd == "check":
        parts = [k for k in ("knowledge", "sources", "items", "answers") if getattr(a, k)] or ["knowledge", "sources", "items", "answers"]
        subs = a.args or list(SUBJECTS)
        sys.exit(1 if sum((check(s, parts, render=a.render) for s in subs), []) else 0)
    elif a.cmd == "coverage":
        coverage(a.args[0])
    elif a.cmd == "new-id":
        print(new_id(*a.args))
    elif a.cmd == "load":
        load()
    elif a.cmd == "ocr":
        sys.exit(ocr(a.args[0], a.out))
    elif a.cmd == "selftest":
        sys.exit(selftest())
    elif a.cmd in ("steps", "embed", "cluster"):
        import kb_steps
        if a.cmd == "steps":
            sys.exit(kb_steps.steps(a.args[0], a.limit, sources=a.sources.split(",") if isinstance(a.sources, str) else None))
        sys.exit(kb_steps.main_venv(a.cmd, a.args[0], ["--check"] if a.check else []))
    elif a.subject and a.fill:
        import kb_order
        arms = [x for x in re.split(r"[,|]", a.fill) if x]
        _, d = kb_order.simulate_fill(a.subject, "method" if a.weak == "method" else "point", arms, a.runs, a.seed,
                                      a.probes if a.probes != 3 else 8, a.minutes, a.top)
        sys.exit(0 if a.weak != "method" or d >= 4 else 1)
    elif a.subject and a.weak == "method":
        sys.exit(simulate_method(a.subject, a.minutes, a.probes if a.probes != 3 else 2, a.seed, a.runs, a.held, a.slip))
    elif a.subject:
        sys.exit(simulate_real(a.subject, int(a.weak), a.minutes, a.probes, a.seed, a.runs, a.held, a.slip, gen=a.gen))
    else:
        sys.exit(simulate(a.points, int(a.weak), a.minutes, a.probes, a.seed, a.runs, a.held, a.slip))
