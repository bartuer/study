#!/usr/bin/env python3
"""kb_drift -- plan 15: how the real Beijing gaokao papers change along the timeline.

    python3 bin/kb_drift.py profile math    # A.1 -> kb/math/drift/profiles.jsonl (one row per real paper)
    python3 bin/kb_drift.py diff math       # A.2 -> kb/math/drift/diffs.jsonl (adjacent science-line pairs + li/wen
                                            #       pairs of the same year) + lab/drift.html (the year-pair table)
    python3 bin/kb_drift.py returns math [--judge gpt-6.1-sol] [--jobs 8]
                                            # B.1 -> kb/math/drift/returns.jsonl: cross-year (later, earlier) real
                                            #       question pairs by the match keys, one judge label per pair;
                                            #       B.2 side-by-side section on lab/drift.html + kb/math/drift/sample20.json
    python3 bin/kb_drift.py report all      # Z.1 -> lab/drift.html (every subject: pairs, returns side by side,
                                            #       backtest, rank rule); PDF: node lab/print_pdf.cjs drift.html
    python3 bin/kb_drift.py rank math --point math.K.6.2.4 [--n 10]
                                            # D.1 the bank ranked for one point (relevance x recency x exam
                                            #       nature) with the score parts; rank_key() feeds mastery.probe_pick
                                            #       (tie-break) and kb_order fill --mode R

Reads kb/<subject>/items/bjgk-*.jsonl, steps.jsonl, knowledge.jsonl, methods.jsonl, sources.jsonl (read-only; plans
06-11 own them).  Writes only kb/<subject>/drift/ and lab/drift.html.

Definitions (the plan's MEASURED table is reproduced with them, to 2 decimals):
  knowledge L3   an item's E.2 knowledge tags cut to the tree's level 3 (math.K.a.b.c; a tag already at level 1/2 is
                 kept as is).  "leaf" = the tag itself.
  methods        the method ids of solution 0 of every item (steps.jsonl, latest row per item), as written by the
                 step split (not folded through methods.jsonl same_as -- the MEASURED table uses the raw ids; the
                 folded Jaccard is also stored as method_canon_jaccard).
  shares         score-weighted: each item's score split equally over its tags (knowledge) or over its solution-0
                 steps (methods); a paper's shares sum to 1.  "weighted overlap" = sum over keys of min(shareA, shareB)
                 (1 = identical mix, 0 = disjoint).
  line           li (science, 2016-2019), wen (liberal arts, 2016-2019), unified (2020+).  The science line is
                 li 2016-2019 then unified 2020-.
  era            2016-2019 "national exam syllabus (old curriculum)"; 2020+ "curriculum standard 2017/2020 rev." --
                 recorded from the paper header (li / wen / unified) and math/syllabi.jsonl (moe-dagang discontinued
                 after 2019); a pair that crosses the boundary carries era_boundary = true."""
import ast
import html
import re
import json
import os
import re
import sys
from collections import Counter, defaultdict
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
KB = Path(os.environ.get("KB_DIR") or ROOT / "kb")


def jl(p):
    p = Path(p)
    return [json.loads(l) for l in p.read_text(encoding="utf-8").splitlines() if l.strip()] if p.exists() else []


def _list(v):
    if isinstance(v, str):
        try:
            v = ast.literal_eval(v)
        except (ValueError, SyntaxError):
            v = [v]
    return list(v or [])


def l3(k):
    return ".".join(k.split(".")[:4])


def line_of(src, subject="math"):
    """math: li / wen 2016-2019 (two papers), unified 2020+.  physics / chemtry / biology: one paper per year; 2016-2019 it
    is the subject's part of the science-combined paper (lizong) -> "li", 2020+ the stand-alone paper -> "unified"."""
    p = src.split("-")
    if len(p) > 2:
        return p[2]
    return "li" if subject != "math" and year_of(src) <= 2019 else "unified"


def year_of(src):
    return int(src.split("-")[1])


def era_of(year):
    return "national-syllabus-old-curriculum" if year <= 2019 else "curriculum-standard-2017-2020"


def papers(subject):
    P = defaultdict(list)
    for f in sorted((KB / subject / "items").glob("bjgk-*.jsonl")):
        for x in jl(f):
            P[x["source"]].append(x)
    return dict(sorted(P.items(), key=lambda kv: (year_of(kv[0]), line_of(kv[0], subject))))


def _qkey(iid):
    return iid.split(".")[3]


def scores(subject, P):
    """{item id: (score, imputed?)}.  Plan 15 E (MEASURED 12-08): biology bjgk-2023 has no item score at all, 2024/2025
    score only the 15 choice items, 2016 q29 is blank; physics / chemtry are complete.  A missing score is imputed:
    the paper total = the median total of the complete papers of the same era (2016-2019 vs 2020+); each unscored
    question gets the median score of the same question number in the complete papers of that era, then all unscored
    questions are rescaled so the paper sums to its total; a question's score is split equally over its parts."""
    def qtot(its):
        q = defaultdict(float)
        for x in its:
            q[_qkey(x["id"])] += float(x.get("score") or 0)
        return q
    full = {src: its for src, its in P.items() if all(x.get("score") is not None for x in its)}
    out = {}
    for src, its in P.items():
        if src in full:
            out.update({x["id"]: (float(x["score"]), False) for x in its}); continue
        era = era_of(year_of(src))
        peers = [s for s in full if era_of(year_of(s)) == era and line_of(s, subject) == line_of(src, subject)]
        total = sorted(sum(qtot(full[s]).values()) for s in peers)[len(peers) // 2] if peers else None
        known = {x["id"]: float(x["score"]) for x in its if x.get("score") is not None}
        parts = defaultdict(list)
        for x in its:
            if x["id"] not in known:
                parts[_qkey(x["id"])].append(x["id"])
        guess = {}
        for q in parts:
            v = sorted(qtot(full[s])[q] for s in peers if q in qtot(full[s]))
            guess[q] = v[len(v) // 2] if v else None
        dflt = [g for g in guess.values() if g]
        for q in guess:
            guess[q] = guess[q] or (sum(dflt) / len(dflt) if dflt else 1.0)
        f = ((total - sum(known.values())) / sum(guess.values())) if total and sum(guess.values()) else 1.0
        out.update({i: (v, False) for i, v in known.items()})
        for q, ids in parts.items():
            for i in ids:
                out[i] = (round(guess[q] * f / len(ids), 4), True)
    return out


def _steps(subject):
    S = {}
    for r in jl(KB / subject / "steps.jsonl"):
        S[r["item"]] = r
    return S


def _qnum(iid):
    return int(iid.split(".")[3][1:])


def _shares(c):
    t = sum(c.values()) or 1.0
    return {k: round(v / t, 5) for k, v in sorted(c.items(), key=lambda kv: -kv[1])}


def profile(subject):
    import kb_blueprint as BP
    P = papers(subject); S = _steps(subject); SC = scores(subject, P)
    canon = {r["id"]: r.get("same_as", r["id"]) for r in jl(KB / subject / "methods.jsonl")}
    src_title = {r["id"]: r.get("title") for r in jl(KB / subject / "sources.jsonl")}
    out = []
    for src, its in P.items():
        kl, k3, mm = Counter(), Counter(), Counter()
        pos = defaultdict(list); tm = Counter(); ts = Counter(); nsteps = 0; with_steps = 0
        nq = max(_qnum(x["id"]) for x in its); nimp = 0
        for x in its:
            sc, imp = SC[x["id"]]; nimp += imp
            tags = _list(x.get("knowledge"))
            for k in tags:
                kl[k] += sc / len(tags); k3[l3(k)] += sc / len(tags)
                pos[l3(k)].append(_qnum(x["id"]))
            tm[x.get("type")] += 1; ts[x.get("type")] += sc
            r = S.get(x["id"])
            st = BP.sol0(r).get("steps", []) if r else []
            if st:
                with_steps += 1; nsteps += len(st)
                for s in st:
                    mm[s["method"]] += sc / len(st)
        y = year_of(src)
        out.append({
            "paper": src, "subject": subject, "year": y, "line": line_of(src, subject), "era": era_of(y),
            "era_src": "paper header (li/wen/unified) + syllabi.jsonl moe-dagang discontinued after 2019",
            "title": src_title.get(src), "items": len(its), "questions": len({_qkey(x["id"]) for x in its}),
            "q_first": min(_qnum(x["id"]) for x in its), "q_last": nq,
            "score": round(sum(SC[x["id"]][0] for x in its), 2), "score_given": round(sum(float(x.get("score") or 0) for x in its), 2),
            "items_score_imputed": nimp, "methods_src": "steps.jsonl solution 0" if with_steps else "none (no steps.jsonl rows)",
            "items_with_steps": with_steps, "steps": nsteps,
            "type_count": dict(tm), "type_score": {k: round(v, 2) for k, v in ts.items()},
            "knowledge_l3": sorted(k3), "knowledge_leaf": sorted(kl), "methods": sorted(mm),
            "methods_canon": sorted({canon.get(m, m) for m in mm}),
            "knowledge_l3_share": _shares(k3), "knowledge_leaf_share": _shares(kl), "method_share": _shares(mm),
            "position_l3": {k: sorted(set(v)) for k, v in sorted(pos.items())},
            "position_l3_mean": {k: round(sum(v) / len(v) / nq, 3) for k, v in sorted(pos.items())},
        })
    d = KB / subject / "drift"; d.mkdir(exist_ok=True)
    (d / "profiles.jsonl").write_text("".join(json.dumps(r, ensure_ascii=False) + "\n" for r in out), encoding="utf-8")
    print(f"A.1 {subject}: {len(out)} profiles -> {(d / 'profiles.jsonl').relative_to(KB.parent)}")
    print(f"  {'paper':<16}{'line':<9}{'era':<6}{'items':>6}{'q#':>8}{'score':>8}{'given':>7}{'imp':>4}{'L3':>5}{'leaf':>6}{'meth':>6}  types")
    for r in out:
        print(f"  {r['paper']:<16}{r['line']:<9}{r['year'] <= 2019 and 'old' or 'new':<6}{r['items']:>6}{str(r['q_first']) + '-' + str(r['q_last']):>8}"
              f"{r['score']:>8}{r['score_given']:>7}{r['items_score_imputed']:>4}"
              f"{len(r['knowledge_l3']):>5}{len(r['knowledge_leaf']):>6}{len(r['methods']):>6}  {r['type_count']}")
    return 0


def _f(v):
    return "-" if v is None else f"{v:.2f}"


def _j(a, b):
    a, b = set(a), set(b)
    return round(len(a & b) / len(a | b), 4) if a | b else None


def _w(a, b):
    return round(sum(min(a.get(k, 0), b.get(k, 0)) for k in set(a) | set(b)), 4)


def _pairs(prof):
    by = {r["paper"]: r for r in prof}
    sci = sorted([r for r in prof if r["line"] in ("li", "unified")], key=lambda r: r["year"])
    out = [("science", a["paper"], b["paper"]) for a, b in zip(sci, sci[1:])]
    for y in sorted({r["year"] for r in prof}):
        li, wen = f"bjgk-{y}-li", f"bjgk-{y}-wen"
        if li in by and wen in by:
            out.append(("li-wen", li, wen))
    return out, by


def diff(subject):
    prof = jl(KB / subject / "drift" / "profiles.jsonl")
    if not prof:
        profile(subject); prof = jl(KB / subject / "drift" / "profiles.jsonl")
    K = {r["id"]: r for r in jl(KB / subject / "knowledge.jsonl")}
    M = {r["id"]: r for r in jl(KB / subject / "methods.jsonl")}
    pairs, by = _pairs(prof)
    out = []
    for kind, a_, b_ in pairs:
        a, b = by[a_], by[b_]
        shift = {k: round(b["position_l3_mean"][k] - a["position_l3_mean"][k], 3)
                 for k in set(a["position_l3_mean"]) & set(b["position_l3_mean"])}
        big = sorted(shift.items(), key=lambda kv: (-abs(kv[1]), kv[0]))[:5]   # ties by id: stable across runs (set order is hash-seeded)
        tA = {k: v / a["score"] for k, v in a["type_score"].items()}; tB = {k: v / b["score"] for k, v in b["type_score"].items()}
        out.append({
            "kind": kind, "a": a_, "b": b_, "year_a": a["year"], "year_b": b["year"], "line_a": a["line"], "line_b": b["line"],
            "methods_src": "steps" if a["methods"] or b["methods"] else "none",
            "era_boundary": a["era"] != b["era"],
            "knowledge_l3_jaccard": _j(a["knowledge_l3"], b["knowledge_l3"]),
            "knowledge_leaf_jaccard": _j(a["knowledge_leaf"], b["knowledge_leaf"]),
            "method_jaccard": _j(a["methods"], b["methods"]),
            "method_canon_jaccard": _j(a["methods_canon"], b["methods_canon"]),
            "knowledge_l3_weighted": _w(a["knowledge_l3_share"], b["knowledge_l3_share"]),
            "knowledge_leaf_weighted": _w(a["knowledge_leaf_share"], b["knowledge_leaf_share"]),
            "method_weighted": _w(a["method_share"], b["method_share"]),
            "l3_enter": sorted(set(b["knowledge_l3"]) - set(a["knowledge_l3"])),
            "l3_leave": sorted(set(a["knowledge_l3"]) - set(b["knowledge_l3"])),
            "leaf_enter": sorted(set(b["knowledge_leaf"]) - set(a["knowledge_leaf"])),
            "leaf_leave": sorted(set(a["knowledge_leaf"]) - set(b["knowledge_leaf"])),
            "method_enter": sorted(set(b["methods"]) - set(a["methods"])),
            "method_leave": sorted(set(a["methods"]) - set(b["methods"])),
            "type_score_share_delta": {k: round(tB.get(k, 0) - tA.get(k, 0), 4) for k in sorted(set(tA) | set(tB))},
            "position_shift_top": [{"l3": k, "delta": v} for k, v in big],
        })
    d = KB / subject / "drift"
    (d / "diffs.jsonl").write_text("".join(json.dumps(r, ensure_ascii=False) + "\n" for r in out), encoding="utf-8")
    nsci = sum(r["kind"] == "science" for r in out); nlw = sum(r["kind"] == "li-wen" for r in out)
    print(f"A.2 {subject}: {nsci} science-line pairs + {nlw} li/wen pairs -> {(d / 'diffs.jsonl').relative_to(KB.parent)}")
    print(f"  {'pair':<22}{'era':<5}{'K L3':>6}{'K leaf':>8}{'method':>8}{'m canon':>9}{'K L3 w':>8}{'meth w':>8}  +L3 -L3 +meth -meth")
    for r in out:
        nm = f"{r['a'][5:]}-{r['b'][5:]}"
        print(f"  {nm:<22}{'|' if r['era_boundary'] else '':<5}{r['knowledge_l3_jaccard']:>6.2f}{r['knowledge_leaf_jaccard']:>8.2f}"
              f"{_f(r['method_jaccard']):>8}{_f(r['method_canon_jaccard']):>9}{r['knowledge_l3_weighted']:>8.2f}{_f(r['method_weighted'] if r['method_jaccard'] is not None else None):>8}"
              f"  {len(r['l3_enter']):>3} {len(r['l3_leave']):>3} {len(r['method_enter']):>5} {len(r['method_leave']):>5}")
    errs = check(subject, prof, out)
    report()   # Z.1: the page shows every subject; rebuilt from the drift files after each diff / returns
    print(f"  schema: {errs} error(s); page lab/drift.html")
    return 1 if errs else 0


PROF_REQ = {"paper": str, "year": int, "line": str, "era": str, "items": int, "score": float, "knowledge_l3": list,
            "knowledge_leaf": list, "methods": list, "knowledge_l3_share": dict, "method_share": dict, "type_count": dict}
DIFF_REQ = {"kind": str, "a": str, "b": str, "era_boundary": bool, "knowledge_l3_jaccard": float, "method_jaccard": float,
            "knowledge_l3_weighted": float, "method_weighted": float, "l3_enter": list, "l3_leave": list,
            "method_enter": list, "method_leave": list}


def check(subject, prof, diffs):
    n = 0
    for rows, req in ((prof, PROF_REQ), (diffs, DIFF_REQ)):
        for r in rows:
            for k, t in req.items():
                v = r.get(k)
                if v is None and k.startswith("method_") and k.endswith(("jaccard", "weighted")) and not r.get("method_enter") \
                        and not r.get("method_leave") and r.get("methods_src") == "none":
                    continue                              # no steps.jsonl for the subject: methods are not measured
                if v is None or not (isinstance(v, t) or (t is float and isinstance(v, int) and not isinstance(v, bool))):
                    print(f"  schema: {r.get('paper') or r.get('a')}: {k} missing or not {t.__name__}"); n += 1
    for r in prof:
        for f in ("knowledge_l3_share", "knowledge_leaf_share", "method_share"):
            s = sum(r[f].values())
            if r[f] and abs(s - 1) > 0.01:
                print(f"  schema: {r['paper']}: {f} sums to {s:.3f}"); n += 1
    return n


# ---- B: returning questions across years ------------------------------------------------------------------------
# Match keys (plan 15 Context), cheapest first, over blueprint pairs (one blueprint = one real question, its parts
# grouped) of DIFFERENT years, all lines (li, wen, unified):
#   bp     blueprint equality: same type, same level-3 knowledge set, step count within max(1, 20 %), method Jaccard
#          >= 0.5 (MEASURED 12-08: exact method-sequence equality matched 0 cross-year pairs -- the step split names
#          methods per solution, so "same sequence" is too strict; 109 pairs pass this looser key)
#   sim    max part-stem cosine (bge-m3, full_stem) >= the plan 13 novelty threshold (generated/novelty.json, 0.892)
#   chain  solution-chain text step-cluster Jaccard >= 0.5 (64 pairs; 0.4 adds 3)
# A judge model labels each candidate: reprint / varied / same-blueprint / false-match + a one-line reason.
LABELS = ("reprint", "varied", "same-blueprint", "false-match")
SUBJ_EN = {"math": "mathematics", "physics": "physics", "chemtry": "chemistry", "biology": "biology"}
JUDGE = """You compare two questions from the Beijing gaokao ({subj}), from different years. Decide how the later one
relates to the earlier one.  Labels:
  reprint         the same question up to wording (same numbers / functions / figure, maybe reordered options)
  varied          the same knowledge combination AND the same solution method sequence, with different numbers, context,
                  function family or condition -- "the same question came back, varied"
  same-blueprint  same item type, position band and knowledge area, but the solution method chain differs (a different
                  question in the same slot of the paper)
  false-match     the two are not related beyond the broad topic
Look at what a student must DO to solve each, not at shared words.  Answer JSON only:
{{"label": "reprint|varied|same-blueprint|false-match", "reason": "<one sentence, Chinese>"}}
(When "methods" is empty, the solution chain was not split for this subject: judge the method from the question itself.)

=== EARLIER ({ya}, {pa}) ===
{sa}
methods: {ma}
=== LATER ({yb}, {pb}) ===
{sb}
methods: {mb}"""


def _qtext(bp, items, pas, limit=1400):
    xs = [items[i] for i in bp["from"] if i in items]
    if not xs:
        return ""
    pre = pas.get(xs[0].get("passage") or "", "")
    t = ([pre] if pre else []) + [(x.get("stem") or "") + ("\n" + " ".join(_list(x.get("choices"))) if x.get("choices") else "") for x in xs]
    return "\n".join(t)[:limit]


def _qhtml(bp, items, pas, subject, limit=2400):
    """Z.1 fix (owner 12-08 15:28Z / 15:31Z, translated: "much LaTeX is not rendered; some tables run off the screen;
    the images do not show"): the question as HTML -- text escaped, $..$ left for MathJax, the item's own <table>/<tr>/
    <td>/<br> markup kept (wrapped so it scrolls), markdown images ![](images/X.jpg) -> <img> at the item's figure path
    under /kb/<subject>/ (OCR images live in kb/<subject>/ocr/<source>/[paper/]auto/images/, figures[] holds the path)."""
    xs = [items[i] for i in bp["from"] if i in items]
    if not xs:
        return ""
    fig = {}
    for x in xs:
        for f in x.get("figures") or []:
            fig[f.rsplit("/", 1)[-1]] = f
    pre = pas.get(xs[0].get("passage") or "", "")
    parts = ([pre] if pre else []) + [(x.get("stem") or "") + ("\n" + "\n".join(_list(x.get("choices"))) if x.get("choices") else "") for x in xs]
    t = "\n".join(parts)[:limit]
    h = html.escape(t)
    h = re.sub(r"&lt;(/?(?:table|tr|td|th|thead|tbody|br)\b[^&]*)&gt;", r"<\1>", h)
    h = re.sub(r"(<table\b)", r'<div class="tw">\1', h)
    h = h.replace("</table>", "</table></div>")

    def img(m):
        name = m.group(1).rsplit("/", 1)[-1]
        src = fig.get(name)
        if not src:   # not in figures[]: the OCR images dir of the item's source
            src = f"ocr/{xs[0].get('source')}/paper/auto/images/{name}"
        return f'<img loading="lazy" alt="" src="../kb/{subject}/{html.escape(src)}">'
    h = re.sub(r"!\[[^\]]*\]\(([^)\s]+)\)", img, h)
    # math items keep their figure in figures[] only (raw/dx-*/qN_fig1.png), no markdown image in the stem
    shown = set(re.findall(r'src="\.\./kb/[^"]*/([^/"]+)"', h))
    for name, f in fig.items():
        if name not in shown:
            h += f'\n<img loading="lazy" alt="" src="../kb/{subject}/{html.escape(f)}">'
    return h.replace("\n", "<br>")


def _ans(bp, items):
    return " | ".join(str(items[i].get("answer") or "")[:120] for i in bp["from"] if i in items)


def returns(subject, judge="gpt-6.1-sol", jobs=8, sample=20, seed=15):
    import itertools
    import random
    from concurrent.futures import ThreadPoolExecutor
    import numpy as np
    import kb_blueprint as BP
    import kb_embed as E
    import kb_verify as kv
    B = jl(KB / subject / "blueprints.jsonl") or BP.rows(subject)   # plan 15 E: no blueprints.jsonl outside math -> in memory
    items = {}
    for f in (KB / subject / "items").glob("bjgk-*.jsonl"):
        for x in jl(f):
            items[x["id"]] = x
    pas = BP._passages(subject)
    M = {r["id"]: r.get("name") or r["id"] for r in jl(KB / subject / "methods.jsonl")}
    nv = KB / subject / "generated" / "novelty.json"   # plan 15 E: only math has one -> math's bge-m3 threshold
    thr = json.loads((nv if nv.exists() else KB / "math" / "generated" / "novelty.json").read_text())["threshold"]
    has_steps = any(b["methods"] for b in B)
    ids = [i for b in B for i in b["from"]]
    V = E._embed_texts(subject, [BP.full_stem(items[i], pas) for i in ids]).astype(np.float32)
    V /= np.linalg.norm(V, axis=1, keepdims=True) + 1e-9
    ix = {i: k for k, i in enumerate(ids)}
    chain = defaultdict(set)
    # the solution blueprints use (BP.sol0: chemtry official 1-step answers skipped); a chain of < 2 clusters is no chain
    # (plan 15 E, MEASURED: chemtry 173/310 bjgk solution-0 chains are one "state the answer" step -> 901 chain pairs).
    # math keeps Phase B's key (cmin 1) so B's 185 pairs stay reproducible; cmin 2 on math would give 150 pairs
    # (varied 41 -> 41, same-blueprint 95 -> 91, false-match 49 -> 18) -- a Phase B decision, not E's.
    cmin = 1 if subject == "math" else 2
    si = {r["item"]: BP.sol0(r).get("i", 0) for r in jl(KB / subject / "steps.jsonl")}
    for r in jl(KB / subject / "step_clusters.jsonl"):
        if f"#s{si.get(r['item'], 0)}." in r["step"] and r["item"] in ix:
            c = r.get("text_near") or r.get("text")
            if c:
                chain[r["item"]].add(c)
    l3s = lambda b: {l3(k) for k, _ in b["knowledge"]}   # noqa: E731
    leafs = lambda b: {k for k, _ in b["knowledge"]}   # noqa: E731
    jac = lambda a, b: len(a & b) / len(a | b) if a | b else 0.0   # noqa: E731
    cand = []
    for a, b in itertools.combinations(B, 2):
        if a["year"] == b["year"]:
            continue
        if a["year"] > b["year"]:
            a, b = b, a
        sim = max(float(V[ix[i]] @ V[ix[j]]) for i in a["from"] for j in b["from"])
        kj, mj = jac(l3s(a), l3s(b)), jac(set(a["methods"]), set(b["methods"]))
        ca, cb = set().union(*[chain[i] for i in a["from"]]), set().union(*[chain[i] for i in b["from"]])
        cj = jac(ca, cb) if min(len(ca), len(cb)) >= cmin else 0.0
        # no steps.jsonl (physics, biology): bp = same type + same L3 set + leaf Jaccard >= .5 (fix.archive/64's
        # pre-filter: varied recall 38/41, 0 false-match on math) instead of the method / step-band test
        bp = (a["type"] == b["type"] and l3s(a) == l3s(b)
              and (mj >= 0.5 and abs(a["steps"] - b["steps"]) <= max(1, 0.2 * max(a["steps"], b["steps"])) if has_steps
                   else jac(leafs(a), leafs(b)) >= 0.5))
        keys = [k for k, v in (("bp", bp),
                               ("sim", sim >= thr), ("chain", cj >= 0.5)) if v]
        if keys:
            cand.append({"earlier": a["id"], "later": b["id"], "year_a": a["year"], "year_b": b["year"], "gap": b["year"] - a["year"],
                         "paper_a": a["source"], "paper_b": b["source"], "type": b["type"], "keys": keys, "stem_sim": round(sim, 4),
                         "knowledge_l3_jaccard": round(kj, 3), "method_jaccard": round(mj, 3), "chain_jaccard": round(cj, 3)})
    print(f"B.1 {subject}: {len(B)} real questions, {len(cand)} cross-year candidate pairs "
          f"(bp {sum('bp' in c['keys'] for c in cand)}, sim>={thr} {sum('sim' in c['keys'] for c in cand)}, "
          f"chain {sum('chain' in c['keys'] for c in cand)}); judge {judge}", flush=True)
    by = {b["id"]: b for b in B}
    old = {(r["earlier"], r["later"]): r for r in jl(KB / subject / "drift" / "returns.jsonl") if r.get("judge") == judge and r.get("label")}

    def lab(c):
        k = (c["earlier"], c["later"])
        if k in old:
            return dict(c, label=old[k]["label"], reason=old[k]["reason"], judge=judge)
        a, b = by[c["earlier"]], by[c["later"]]
        pr = JUDGE.format(subj=SUBJ_EN.get(subject, subject), ya=a["year"], pa=a["source"], sa=_qtext(a, items, pas), ma=" -> ".join(M.get(m, m) for m in a["methods"]),
                          yb=b["year"], pb=b["source"], sb=_qtext(b, items, pas), mb=" -> ".join(M.get(m, m) for m in b["methods"]))
        r = kv.chat(judge, pr, timeout=600, tries=3)
        r = r if isinstance(r, dict) else {}
        lb = (r.get("label") or "").strip()
        return dict(c, label=lb if lb in LABELS else None, reason=r.get("reason") or r.get("error"), judge=judge)
    with ThreadPoolExecutor(jobs) as ex:
        out = list(ex.map(lab, cand))
    out.sort(key=lambda r: (r["year_b"], r["later"], r["year_a"], r["earlier"]))
    d = KB / subject / "drift"; d.mkdir(exist_ok=True)
    (d / "returns.jsonl").write_text("".join(json.dumps(r, ensure_ascii=False) + "\n" for r in out), encoding="utf-8")
    lc = Counter(r["label"] for r in out)
    print("  labels: " + ", ".join(f"{k} {lc.get(k, 0)}" for k in LABELS) + f", unlabelled {lc.get(None, 0)}")
    print(f"  {'gap':>4} " + "".join(f"{k:>15}" for k in LABELS))
    for g in sorted({r["gap"] for r in out}):
        cg = Counter(r["label"] for r in out if r["gap"] == g)
        print(f"  {g:>4} " + "".join(f"{cg.get(k, 0):>15}" for k in LABELS))
    yc = defaultdict(Counter)
    for r in out:
        yc[r["paper_b"]][r["label"]] += 1
    print("  per later paper (reprint+varied / candidates): " + ", ".join(f"{p[5:]} {c['reprint'] + c['varied']}/{sum(c.values())}" for p, c in sorted(yc.items())))
    lab_ok = [r for r in out if r["label"]]
    sm = random.Random(seed).sample(lab_ok, min(sample, len(lab_ok)))
    smp = [dict(r, earlier_text=_qtext(by[r["earlier"]], items, pas), later_text=_qtext(by[r["later"]], items, pas),
                earlier_answer=_ans(by[r["earlier"]], items), later_answer=_ans(by[r["later"]], items),
                earlier_methods=[M.get(m, m) for m in by[r["earlier"]]["methods"]], later_methods=[M.get(m, m) for m in by[r["later"]]["methods"]],
                hand=None, hand_note=None) for r in sm]
    hp = d / "sample20.json"
    if hp.exists():                                   # keep hand labels already recorded for the same pairs
        prev = {(r["earlier"], r["later"]): r for r in json.loads(hp.read_text())}
        for r in smp:
            p_ = prev.get((r["earlier"], r["later"])) or {}
            r["hand"], r["hand_note"] = p_.get("hand"), p_.get("hand_note")
    hp.write_text(json.dumps(smp, ensure_ascii=False, indent=1) + "\n", encoding="utf-8")
    done = [r for r in smp if r["hand"]]
    if done:
        ok = sum(r["hand"] == r["label"] for r in done)
        print(f"  hand sample: {ok}/{len(done)} judge labels agree = precision {ok / len(done):.2f} "
              f"({'PASS' if ok / len(done) >= 0.8 else 'FAIL'} >= 0.8)")
    else:
        print(f"  hand sample: {len(smp)} pairs written to {hp.relative_to(KB.parent)} (hand labels not yet recorded)")
    report()   # Z.1: lab/drift.html (all subjects, returns side by side) from the drift files
    return 0


# ---- D.1 rank the bank: relevance x recency x exam nature ----------------------------------------------------------
# exam nature on the source_rank scale of the item schema (1 = real gaokao ... 6): the owner's order is real gaokao >
# district mock > textbook (12-08 07:48Z).  The national banks (gkb/gkbu/gkmm, rank 5) are real papers of OTHER
# provinces: below the Beijing mocks, as their source_rank says.
NATURE = {1: 1.0, 2: .9, 3: .6, 4: .85, 5: .5, 6: .4}
HALF_LIFE_Y = 8          # recency halves every 8 years (2016 -> .42 of 2026); the bank spans 2010-2026
UNDATED = .6             # textbook exercises carry no year: a curriculum-standard item, as current as a 2020 paper
GENERIC_SHARE = .25      # a method used by > 25 % of all items says nothing about a point (as kb_order.generic_methods)
TOP_METHODS = 3          # a point's signature = its 3 most frequent specific methods in the real (bjgk) items
_RANK = {}


def _rank_index(subject):
    """per subject, once: knowledge tree, item -> solution-0 method Counter, generic methods, per point signature"""
    if subject in _RANK:
        return _RANK[subject]
    sys.path.insert(0, str(ROOT / "bin")); import kb  # noqa: E402
    items = kb.read_items(subject, KB)
    par = {k["id"]: k.get("parent") for k in jl(KB / subject / "knowledge.jsonl")}
    meth = {}
    for i, r in _steps(subject).items():
        sols = r.get("solutions") or []
        if sols:
            meth[i] = Counter(x.get("method") for x in sols[0].get("steps", []) if x.get("method"))
    use = Counter(m for c in meth.values() for m in c)
    generic = {m for m, n in use.items() if n > GENERIC_SHARE * len(items)}
    sig = defaultdict(Counter)
    for it in items:
        if it.get("source_rank") == 1:
            for x in it.get("knowledge") or []:
                for m, n in meth.get(it["id"], {}).items():
                    if m not in generic:
                        sig[x][m] += n
    ix = {"items": items, "par": par, "meth": meth, "generic": generic,
          "sig": {x: [m for m, _ in c.most_common(TOP_METHODS)] for x, c in sig.items()}}
    _RANK[subject] = ix
    return ix


def _related(x, p, par):
    """1.0 = the tag is P; .5 = the tag is P's ancestor-free relative (a child of P, or P's parent / sibling)"""
    if x == p:
        return 1.0
    if par.get(x) == p or par.get(p) == x or (par.get(x) and par.get(x) == par.get(p)):
        return .5
    return 0.0


def rank_score(it, point, ix, now=2026):
    """score parts of one item for one point; score = relevance x recency x nature (0 when relevance is 0)"""
    ks = it.get("knowledge") or []
    rel_k = max((_related(x, point, ix["par"]) for x in ks), default=0.0) / max(1, len(ks))
    sig = ix["sig"].get(point) or []
    mc = ix["meth"].get(it["id"]) or Counter()
    spec = sum(n for m, n in mc.items() if m not in ix["generic"])
    m_match = (sum(mc[m] for m in sig) / spec) if (sig and spec) else 0.0
    rel = rel_k * (.5 + .5 * m_match)
    y = it.get("year")
    rec = .5 ** ((now - y) / HALF_LIFE_Y) if isinstance(y, int) else UNDATED
    nat = NATURE.get(it.get("source_rank") or 6, .4)
    return {"score": round(rel * rec * nat, 5), "relevance": round(rel, 4), "knowledge_share": round(rel_k, 4),
            "method_match": round(m_match, 4), "recency": round(rec, 4), "year": y, "nature": nat,
            "source_rank": it.get("source_rank")}


def rank(subject, point, n=10, min_quality=.8, quiet=False):
    ix = _rank_index(subject)
    if point not in ix["par"]:
        print(f"rank: unknown point {point}"); return []
    rows = []
    for it in ix["items"]:
        if (it.get("quality") or 0) < min_quality or it.get("same_as"):
            continue
        sc = rank_score(it, point, ix)
        if sc["score"] > 0:
            rows.append(dict(sc, id=it["id"], type=it.get("type"), time_s=it.get("time_s")))
    rows.sort(key=lambda r: (-r["score"], -r["relevance"], r["id"]))
    if not quiet:
        K = {k["id"]: k for k in jl(KB / subject / "knowledge.jsonl")}
        M = {m["id"]: m for m in jl(KB / subject / "methods.jsonl")}
        sig = ix["sig"].get(point) or []
        sg = ", ".join(f"{m} {M.get(m, {}).get('name_en', '')}" for m in sig)
        print(f"rank {subject} {point} ({K[point].get('name_en') or K[point].get('name')}): {len(rows)} relevant items "
              f"(quality >= {min_quality}); signature methods: {sg}")
        print(f"  score = relevance x recency x nature;  relevance = knowledge_share x (0.5 + 0.5 x method_match);  "
              f"recency = 0.5^((2026-year)/{HALF_LIFE_Y}) (undated {UNDATED});  nature by source_rank {NATURE}")
        print(f"  {'#':>2} {'score':>7} {'relev':>6} {'k_shr':>6} {'m_mat':>6} {'recen':>6} {'year':>5} {'natur':>6}  item")
        for i, r in enumerate(rows[:n], 1):
            print(f"  {i:>2} {r['score']:7.4f} {r['relevance']:6.3f} {r['knowledge_share']:6.3f} {r['method_match']:6.3f} "
                  f"{r['recency']:6.3f} {str(r['year'] or '-'):>5} {r['nature']:6.2f}  {r['id']} ({r['type']}, {r['time_s']:g} s)")
    return rows


def rank_key(subject, points):
    """item id -> best rank score over `points` (for mastery.probe_pick's tie-break and kb_order fill --mode R)"""
    ix = _rank_index(subject)
    out = {}
    for it in ix["items"]:
        b = max((rank_score(it, p, ix)["score"] for p in points), default=0.0)
        if b:
            out[it["id"]] = b
    return out


# ---- C.1 backtest: is the year-to-year drift predictable? ----------------------------------------------------------
def _ewma(series, lam):
    """series: [(year, {key: share})] oldest first -> {key: share}, weight lam**(age in years), renormalised"""
    last = series[-1][0]; acc = Counter(); tot = 0.0
    for y, sh in series:
        w = lam ** (last - y); tot += w
        for k, v in sh.items():
            acc[k] += w * v
    return {k: v / tot for k, v in acc.items()}


def _l1(a, b):
    return round(sum(abs(a.get(k, 0) - b.get(k, 0)) for k in set(a) | set(b)), 4)


def _topk(sh, k):
    return set(sorted(sh, key=lambda x: (-sh[x], x))[:k])


def backtest(subject, start=2023, lams=(0.3, 0.5, 0.7, 0.85, 1.0), val=(2020, 2021, 2022)):
    """C.1.  Science line only (li 2016-2019, unified 2020+; wen excluded -- plan 15 priority).  For each held-out year
    Y >= start, forecast Y from the papers of years < Y and compare with the naive forecast "Y = Y-1":
      knowledge  L1 distance of score-weighted shares, level 3 (primary) and leaf
      methods    recall of Y's methods by a set of the same size as Y-1's method set (forecast: top-k by share)
      returns    recall of Y's returning questions (Phase B labels varied / reprint, later year == Y): the earlier
                 question of the pair must be in the predicted set -- naive = Y-1's questions; forecast = the same number
                 of earlier questions ranked by how often their leaf-knowledge set recurred in the years before Y
                 (count of later years sharing >= 50 % of the leaf set, fix.archive/64's free pre-filter), decayed by age
    Forecast = exponentially weighted average of all earlier years' shares, weight lam**age.  lam is chosen on the
    validation years `val` (all < start) by the same L1 on level 3, never on a held-out year; lam = 0 would be naive.
    PASS when the forecast beats naive on the primary metric (L1 level 3) in >= 3 of the held-out years."""
    prof = {r["paper"]: r for r in jl(KB / subject / "drift" / "profiles.jsonl")}
    sci = sorted([r for r in prof.values() if r["line"] in ("li", "unified")], key=lambda r: r["year"])
    by_year = {r["year"]: r for r in sci}
    years = sorted(by_year)
    ret = [r for r in jl(KB / subject / "drift" / "returns.jsonl") if r.get("label") in ("varied", "reprint")]
    B = {b["id"]: b for b in jl(KB / subject / "blueprints.jsonl")}
    items = {}
    for f in (KB / subject / "items").glob("bjgk-*.jsonl"):
        for x in jl(f):
            items[x["id"]] = x

    def leafset(bid):
        return frozenset(k for i in B.get(bid, {}).get("from", []) for k in _list(items.get(i, {}).get("knowledge")))

    def l3err(Y, lam):
        past = [(y, by_year[y]["knowledge_l3_share"]) for y in years if y < Y]
        return _l1(_ewma(past, lam), by_year[Y]["knowledge_l3_share"])

    # choose lam on the validation years (each forecast from its own past), never on held-out years
    vscore = {lam: sum(l3err(Y, lam) for Y in val if Y in by_year) for lam in lams}
    lam = min(vscore, key=lambda x: (vscore[x], x))
    print(f"C.1 backtest {subject}: science line {years[0]}-{years[-1]} ({len(years)} papers), held out {start}-{years[-1]}; "
          f"lam chosen on validation {list(val)}: " + ", ".join(f"{k} -> {v:.3f}" for k, v in vscore.items()) + f"  => lam {lam}")
    rows = []
    for Y in [y for y in years if y >= start]:
        P = by_year[Y]; prev = by_year[max(y for y in years if y < Y)]
        past = [(y, by_year[y]) for y in years if y < Y]
        r = {"year": Y, "prev": prev["paper"]}
        for key, name in (("knowledge_l3_share", "l3"), ("knowledge_leaf_share", "leaf")):
            fc = _ewma([(y, p[key]) for y, p in past], lam)
            r[f"{name}_forecast"] = _l1(fc, P[key]); r[f"{name}_naive"] = _l1(prev[key], P[key])
        act = set(P["method_share"]); k = len(prev["method_share"])
        fc = _ewma([(y, p["method_share"]) for y, p in past], lam)
        r["meth_k"] = k
        r["meth_forecast"] = round(len(_topk(fc, k) & act) / len(act), 3)
        r["meth_naive"] = round(len(set(prev["method_share"]) & act) / len(act), 3)
        # returning questions of Y (pairs whose later question is in Y's paper); earlier must be in the predicted set
        tgt = [x for x in ret if x["paper_b"] == P["paper"]]
        later_q = {x["later"] for x in tgt}
        earlier_bp = [b for b in B.values() if b["year"] < Y and b.get("source") in prof]
        prev_bp = [b["id"] for b in earlier_bp if b["source"] == prev["paper"]]
        n = len(prev_bp)
        rec = Counter()
        for b in earlier_bp:
            ls = leafset(b["id"])
            if not ls:
                continue
            for c in earlier_bp:
                if c["year"] > b["year"] and c["year"] < Y:
                    lc = leafset(c["id"])
                    if lc and len(ls & lc) / len(ls | lc) >= .5:
                        rec[b["id"]] += lam ** (Y - 1 - c["year"])
        fc_set = set(sorted(rec, key=lambda i: (-rec[i], -B[i]["year"], i))[:n])
        hit = lambda S: sum(1 for q in later_q if any(x["earlier"] in S for x in tgt if x["later"] == q))
        r["ret_n"] = len(later_q); r["ret_set"] = n
        r["ret_forecast"] = hit(fc_set); r["ret_naive"] = hit(set(prev_bp))
        r["beats_l3"] = r["l3_forecast"] < r["l3_naive"]
        rows.append(r)
    print(f"  {'year':<6}{'L1 L3 fc':>10}{'naive':>8}{'L1 leaf fc':>12}{'naive':>8}{'meth rec fc':>13}{'naive':>8}"
          f"{'returns fc':>12}{'naive':>7}  beats (L3)")
    for r in rows:
        print(f"  {r['year']:<6}{r['l3_forecast']:>10.3f}{r['l3_naive']:>8.3f}{r['leaf_forecast']:>12.3f}{r['leaf_naive']:>8.3f}"
              f"{r['meth_forecast']:>13.3f}{r['meth_naive']:>8.3f}{str(r['ret_forecast']) + '/' + str(r['ret_n']):>12}"
              f"{str(r['ret_naive']) + '/' + str(r['ret_n']):>7}  {'yes' if r['beats_l3'] else 'no'}")
    w = sum(r["beats_l3"] for r in rows)
    sec = {m: sum(r[f"{m}_forecast"] < r[f"{m}_naive"] for r in rows) for m in ("leaf",)}
    sec.update({m: sum(r[f"{m}_forecast"] > r[f"{m}_naive"] for r in rows) for m in ("meth", "ret")})
    print(f"  forecast beats naive on L1 level 3 in {w}/{len(rows)} held-out years -> " + ("PASS (>= 3)" if w >= 3 else "FAIL (< 3)"))
    print(f"  secondary, years the forecast is strictly better: leaf L1 {sec['leaf']}/{len(rows)}, method recall {sec['meth']}/{len(rows)}, "
          f"returns recall {sec['ret']}/{len(rows)}")
    d = KB / subject / "drift"
    (d / "backtest.json").write_text(json.dumps({"subject": subject, "line": "science (li 2016-2019 + unified)", "lam": lam,
                                                 "validation": {str(k): v for k, v in vscore.items()}, "rows": rows,
                                                 "beats_l3": w, "pass": w >= 3}, ensure_ascii=False, indent=1) + "\n", encoding="utf-8")
    return 0 if w >= 3 else 1


# ---- Z.1 the owner's report: every subject on one page (reads the drift/*.jsonl outputs, no model calls) -----------
Z_SUBJECTS = ("math", "physics", "chemtry", "biology")


def report(subjects=Z_SUBJECTS, rank_point="math.K.6.2.4", out=None):
    """Z.1: lab/drift.html = summary over subjects, then per subject the year-pair table, entering / leaving points and
    methods, the returning questions side by side (reprint / varied / same-blueprint), the math backtest and the bank
    rank rule with one example.  Strings in data/drift.zh.json.  Print to PDF with lab/print_pdf.cjs (A4)."""
    import kb_blueprint as BP
    T = json.loads((ROOT / "data" / "drift.zh.json").read_text(encoding="utf-8"))
    esc = html.escape
    summ, secs = [], []
    for s in subjects:
        d = KB / s / "drift"
        prof, diffs, ret = jl(d / "profiles.jsonl"), jl(d / "diffs.jsonl"), jl(d / "returns.jsonl")
        if not prof:
            continue
        K = {r["id"]: r for r in jl(KB / s / "knowledge.jsonl")}
        M = {r["id"]: r for r in jl(KB / s / "methods.jsonl")}
        kn = lambda k: esc(K.get(k, {}).get("name") or k)   # noqa: E731
        mn = lambda m: esc(M.get(m, {}).get("name") or m)   # noqa: E731
        tag = lambda ids, f, c: " ".join(f'<span class="{c}">{f(i)}</span>' for i in ids) or "-"   # noqa: E731
        has_m = any(r.get("method_jaccard") is not None for r in diffs)
        sci = [r for r in diffs if r["kind"] == "science"]
        mean = lambda xs: sum(xs) / len(xs) if xs else None   # noqa: E731
        lc = Counter(r.get("label") for r in ret)
        hs = json.loads((d / "sample20.json").read_text()) if (d / "sample20.json").exists() else []
        hd = [r for r in hs if r.get("hand")]
        summ.append((s, len(prof), len(sci), mean([r["knowledge_l3_jaccard"] for r in sci]),
                     mean([r["method_jaccard"] for r in sci if r.get("method_jaccard") is not None]), lc.get("varied", 0) + lc.get("reprint", 0),
                     lc.get("same-blueprint", 0)))
        rows = ""
        for r in diffs:
            nm = f"{r['a'][5:]} → {r['b'][5:]}"
            f2 = lambda v: "-" if v is None else f"{v:.2f}"   # noqa: E731
            rows += (f'<tr class="{r["kind"]}{" era" if r["era_boundary"] else ""}"><td>{esc(nm)}</td><td>{f2(r["knowledge_l3_jaccard"])}</td>'
                     f'<td>{f2(r["knowledge_leaf_jaccard"])}</td><td>{f2(r.get("method_jaccard"))}</td><td>{f2(r["knowledge_l3_weighted"])}</td>'
                     f'<td>{f2(r.get("method_weighted") if r.get("method_jaccard") is not None else None)}</td></tr>')
        det = ""
        for r in diffs:
            nm = f"{r['a'][5:]} → {r['b'][5:]}"
            det += (f'<details><summary>{esc(nm)}{T["boundary"] if r["era_boundary"] else ""}</summary>'
                    f'<p><b>{T["l3_enter"]}</b> {tag(r["l3_enter"], kn, "in")}</p><p><b>{T["l3_leave"]}</b> {tag(r["l3_leave"], kn, "out")}</p>'
                    + (f'<p><b>{T["m_enter"]}</b> {tag(r["method_enter"], mn, "in")}</p><p><b>{T["m_leave"]}</b> {tag(r["method_leave"], mn, "out")}</p>' if has_m else "")
                    + "</details>")
        # returning questions, both stems side by side
        B = jl(KB / s / "blueprints.jsonl") or BP.rows(s)
        by = {b["id"]: b for b in B}
        items = {}
        for f in (KB / s / "items").glob("bjgk-*.jsonl"):
            for x in jl(f):
                items[x["id"]] = x
        pas = BP._passages(s)
        order = {"reprint": 0, "varied": 1, "same-blueprint": 2}
        show = sorted([r for r in ret if r.get("label") in order], key=lambda r: (order[r["label"]], -r["year_b"], -r["stem_sim"]))
        rb = ""
        for r in show:
            a, b = by.get(r["earlier"]), by.get(r["later"])
            if not a or not b:
                continue
            cls = "in" if r["label"] in ("reprint", "varied") else "out"
            ma = " → ".join(M.get(m, {}).get("name") or m for m in a.get("methods") or [])
            mb = " → ".join(M.get(m, {}).get("name") or m for m in b.get("methods") or [])
            rb += (f'<details class="ret {r["label"]}"><summary>{esc(r["paper_b"][5:])} {T["q"].format(b["position"])} ← {esc(r["paper_a"][5:])} '
                   f'{T["q"].format(a["position"])} <span class="{cls}">{T["lab"][r["label"]]}</span></summary><div class="sbs">'
                   f'<div><b>{a["year"]}</b><div class="stem">{_qhtml(a, items, pas, s)}</div>' + (f'<p class="hint">{esc(ma)}</p>' if ma else "") + '</div>'
                   f'<div><b>{b["year"]}</b><div class="stem">{_qhtml(b, items, pas, s)}</div>' + (f'<p class="hint">{esc(mb)}</p>' if mb else "") + '</div></div>'
                   f'<p class="hint">{esc(r.get("reason") or "")} ({T["sim"]} {r["stem_sim"]:.2f})</p></details>')
        hand = (T["hand_ok"].format(ok=sum(r["hand"] == r["label"] for r in hd), n=len(hd)) if hd else T["hand_none"])
        sec = (f'<section id="{s}"><h2>{T["subj"][s]}</h2>'
               + (f'<p class="hint">{T["no_method"]}</p>' if not has_m else "")
               + f'<h3>{T["h_pairs"]}</h3><div class="tw"><table><tr><th>{T["c_pair"]}</th><th>{T["c_k3"]}</th><th>{T["c_kleaf"]}</th><th>{T["c_m"]}</th>'
               f'<th>{T["c_k3w"]}</th><th>{T["c_mw"]}</th></tr>{rows}</table></div>'
               f'<h3>{T["h_detail"]}</h3>{det}'
               f'<h3>{T["h_returns"]}</h3><p>' + " · ".join(f'{T["lab"][k]} {lc.get(k, 0)}' for k in LABELS) + f'。{hand}</p>{rb}</section>')
        secs.append(sec)
    # summary table
    f2 = lambda v: "-" if v is None else f"{v:.2f}"   # noqa: E731
    st = "".join(f'<tr><td><a href="#{s}">{T["subj"][s]}</a></td><td>{n}</td><td>{np_}</td><td>{f2(k)}</td><td>{f2(m)}</td><td>{v}</td><td>{sb}</td></tr>'
                 for s, n, np_, k, m, v, sb in summ)
    # backtest (math)
    bt = KB / "math" / "drift" / "backtest.json"
    btx = ""
    if bt.exists():
        b = json.loads(bt.read_text())
        tr = "".join(f'<tr><td>{r["year"]}</td><td>{r["l3_forecast"]:.3f}</td><td>{r["l3_naive"]:.3f}</td><td>{r["leaf_forecast"]:.3f}</td>'
                     f'<td>{r["leaf_naive"]:.3f}</td><td>{r["meth_forecast"]:.2f}</td><td>{r["meth_naive"]:.2f}</td>'
                     f'<td>{r["ret_forecast"]}/{r["ret_n"]}</td><td>{r["ret_naive"]}/{r["ret_n"]}</td><td>{T["yes"] if r["beats_l3"] else T["no"]}</td></tr>'
                     for r in b["rows"])
        btx = (f'<section id="backtest"><h2>{T["h_backtest"]}</h2><p class="hint">{T["backtest_intro"]}</p><div class="tw"><table><tr>'
               + "".join(f"<th>{T[c]}</th>" for c in ("c_year", "c_fc", "c_naive", "c_leaf_fc", "c_leaf_naive", "c_mrec", "c_mrec_naive", "c_ret", "c_ret_naive", "c_beats"))
               + f'</tr>{tr}</table></div><p>{T["backtest_verdict"].format(w=b["beats_l3"], n=len(b["rows"]), v=T["pass"] if b["pass"] else T["fail"])}</p></section>')
    # rank rule + example
    rk = rank("math", rank_point, 3, quiet=True)
    Km = {r["id"]: r for r in jl(KB / "math" / "knowledge.jsonl")}
    rrows = "".join(f'<tr><td>{i}</td><td>{esc(r["id"].split(".", 1)[1])}</td><td>{r["score"]:.3f}</td><td>{r["relevance"]:.2f}</td>'
                    f'<td>{r["recency"]:.2f}</td><td>{r["nature"]:.2f}</td></tr>' for i, r in enumerate(rk[:3], 1))
    rkx = (f'<section id="rank"><h2>{T["h_rank"]}</h2><p class="hint">{T["rank_intro"]}</p><p><b>{esc(Km.get(rank_point, {}).get("name") or rank_point)}</b></p>'
           f'<div class="tw"><table><tr>' + "".join(f"<th>{T[c]}</th>" for c in ("c_rank", "c_item", "c_score_r", "c_rel", "c_rec", "c_nat"))
           + f'</tr>{rrows}</table></div></section>')
    css = """body{font:15px/1.6 system-ui,"PingFang SC",sans-serif;max-width:900px;margin:auto;padding:10px;color:#111}h1{font-size:20px}h2{font-size:18px;margin-top:26px;border-bottom:1px solid #ccc}
h3{font-size:16px;margin-top:16px}.tw{overflow-x:auto}table{border-collapse:collapse;font-size:14px}td,th{border:1px solid #ccc;padding:4px 7px;text-align:center;white-space:nowrap}
th{background:#f4f4f4}tr.li-wen td{background:#fafaf0}tr.era td{border-top:3px solid #c33}.hint{color:#555;font-size:14px}
span.in,span.out{display:inline-block;margin:2px;padding:1px 6px;border-radius:10px;font-size:13px}span.in{background:#e6f4ea}span.out{background:#fdecea}
details{margin:6px 0;border-bottom:1px solid #eee;padding:4px 0}summary{cursor:pointer;padding:4px 0}
.sbs{display:grid;grid-template-columns:minmax(0,1fr) minmax(0,1fr);gap:8px}@media(max-width:600px){.sbs{grid-template-columns:minmax(0,1fr)}}
.sbs .stem{word-break:break-word;font:13px/1.6 system-ui,sans-serif;background:#fafafa;padding:6px;margin:4px 0;overflow-x:auto}
.stem table{font-size:12px;margin:4px 0}.stem img{max-width:100%;height:auto;display:block;margin:4px 0}.stem td,.stem th{white-space:normal;padding:2px 4px}mjx-container{max-width:100%;overflow-x:auto;overflow-y:hidden}
mjx-container[display="true"]{margin:4px 0!important}
nav{display:flex;flex-wrap:wrap;gap:6px 14px;margin:8px 0}nav a{padding:3px 0}button.pr{font:inherit;padding:6px 14px;border-radius:999px;border:1px solid #ccc;background:#fff;cursor:pointer}
@media print{@page{size:A4;margin:14mm}button.pr,nav{display:none}details{border:0;margin:2px 0;padding:0}details>summary{list-style:none;font-weight:600}body{max-width:none;font-size:12.5px}
details.ret.same-blueprint>:not(summary){display:none}details.ret.same-blueprint>summary{font-weight:400}
.tw{overflow:visible}table{width:100%;table-layout:auto;font-size:11px}td,th{white-space:normal;word-break:break-word;padding:2px 4px}
.sbs{grid-template-columns:minmax(0,1fr) minmax(0,1fr)}mjx-container{overflow:visible}svg{max-width:100%}.stem img{max-height:60mm;break-inside:avoid}}
@media(max-width:600px){td,th{white-space:normal;word-break:break-word}}"""
    nav = " ".join(f'<a href="#{s}">{T["subj"][s]}</a>' for s, *_ in summ) + f' <a href="#backtest">{T["h_backtest"].split("（")[0]}</a> <a href="#rank">{T["h_rank"].split("（")[0]}</a>'
    page_ = f"""<!doctype html><html lang="zh-CN"><head><meta charset="utf-8"><meta name="viewport" content="width=device-width,initial-scale=1">
<script src="boot.js"></script><title>{T["z_title"]}</title>
<script>window.MathJax={{tex:{{inlineMath:[['$','$'],['\\\\(','\\\\)']],displayMath:[['$$','$$'],['\\\\[','\\\\]']]}},svg:{{fontCache:'global'}},
startup:{{pageReady:()=>MathJax.startup.defaultPageReady().then(()=>{{window.__mathReady=true}})}}}};</script>
<script src="vendor/mathjax@3.2.2/tex-svg.js" async></script>
<!-- share:begin -->
<!-- share:end -->
<!-- plan 15 Z.1 (bin/kb_drift.py report): every subject's year-pair diffs, returning questions side by side, the math backtest and
     the bank rank rule, from kb/<subject>/drift/*.jsonl; lab/drift.pdf is printed from this page (lab/print_pdf.cjs, A4). -->
<style>{css}</style></head><body>
<h1>{T["z_h1"]}</h1><p class="hint">{T["z_intro"]}</p><p class="hint">{T["z_line_note"]} {T["legend"]}</p>
<nav>{nav}</nav> <button class="pr" onclick="print()">{T["print"]}</button>
<h2>{T["z_summary"]}</h2><div class="tw"><table><tr>""" + "".join(f"<th>{T[c]}</th>" for c in ("c_subject", "c_papers", "c_pairs_n", "c_k3_mean", "c_m_mean", "c_varied", "c_sameb")) + f"""</tr>{st}</table></div>
{btx}{rkx}{"".join(secs)}
<script>addEventListener("beforeprint",()=>document.querySelectorAll("details").forEach(d=>d.open=true))</script>
<!-- print: reprint / varied pairs in full (both stems); same-blueprint pairs as one line each (their stems on the page) --></body></html>"""
    p = Path(out or ROOT / "lab" / "drift.html")
    if p.exists():   # keep the share tags bin/pageicons.py wrote between the markers (a rerun must not drop them)
        m = re.search(r"<!-- share:begin.*?<!-- share:end -->", p.read_text(encoding="utf-8"), re.S)
        if m:
            page_ = re.sub(r"<!-- share:begin.*?<!-- share:end -->", lambda _: m.group(0), page_, count=1, flags=re.S)
    p.write_text(page_, encoding="utf-8")
    print(f"Z.1 report: {len(summ)} subjects -> {p} ({len(page_) // 1024} KB); " + ", ".join(
        f"{s} {n} papers / {np_} pairs / returns varied {v} same-blueprint {sb}" for s, n, np_, k, m, v, sb in summ))
    return 0


MOCK_RE = re.compile(r"^(hd|xc|cy|dc)-(qm|em|ym)-(\d{4})(-li)?$")   # Haidian / Xicheng end-of-term, first and second mock, science line (wen / mn excluded)


def mocks(subject, start=2019, end=2026):
    """owner 12-08 15:14/15:22: do 3 years of district mocks (6 a year) break the real-paper ceiling -- on leaf knowledge
    AND on methods (item 3; needs the mocks split into steps, plan 06 K.1).  For each target year Y of the science line:
    source A = the 3 prior real papers, B = the 18 Haidian/Xicheng mocks of years Y-3..Y-1, A+B pooled (score-weighted);
    coverage = share of Y's score on ids the source has seen; overlap = sum min of the two score-share vectors (1 - TV).
    Methods are canonical (same_as) ids of the item's sol0 steps; generic 'answer/check' math.M.47 is reported both ways."""
    import kb_blueprint as BP
    S = _steps(subject); canon = {r["id"]: r.get("same_as", r["id"]) for r in jl(KB / subject / "methods.jsonl")}
    GEN = {"math.M.47"}

    def prof(its, drop):
        kl, mm = Counter(), Counter(); n = ns = 0
        for x in its:
            sc = float(x.get("score") or 0) or 1.0; n += 1
            tags = _list(x.get("knowledge"))
            for k in tags:
                kl[k] += sc / len(tags)
            st = [t for t in BP.sol0(S.get(x["id"])).get("steps", []) if t.get("method")] if x["id"] in S else []
            st = [t for t in st if canon.get(t["method"], t["method"]) not in drop] or st
            if st:
                ns += 1
                for t in st:
                    mm[canon.get(t["method"], t["method"])] += sc / len(st)
        return {"leaf": _shares(kl), "method": _shares(mm), "items": n, "with_steps": ns}

    real = papers(subject)
    sci = {year_of(p): its for p, its in real.items() if line_of(p, subject) in ("li", "unified")}
    mk = defaultdict(list)
    for f in sorted((KB / subject / "items").glob("*.jsonl")):
        m = MOCK_RE.match(f.stem)
        if m:
            mk[int(m.group(3))].append(f.stem)

    def pool(ps):   # equal weight per paper: average of share vectors
        acc = {"leaf": Counter(), "method": Counter()}
        for d in acc:
            qs = [q for q in ps if q[d]]   # a paper with no steps yet has no method vector: it does not dilute the pool
            for q in qs:
                for k, v in q[d].items():
                    acc[d][k] += v / len(qs)
        return {d: dict(c) for d, c in acc.items()}

    def cov(src, tgt):
        return round(sum(v for k, v in tgt.items() if k in src), 4)

    out = []
    for drop, tag in ((set(), "all"), (GEN, "no-M47")):
        for Y in range(start, end + 1):
            if Y not in sci or not all(y in sci for y in range(Y - 3, Y)):
                continue
            T = prof(sci[Y], drop)
            A = [prof(sci[y], drop) for y in range(Y - 3, Y)]
            mp = [p for y in range(Y - 3, Y) for p in mk.get(y, [])]
            B = [prof(jl(KB / subject / "items" / f"{p}.jsonl"), drop) for p in mp]
            same = [prof(jl(KB / subject / "items" / f"{p}.jsonl"), drop) for p in mk.get(Y, [])]
            row = {"target": Y, "methods": tag, "real_papers": 3, "mock_papers": len(mp), "same_year_mocks": len(same),
                   "mock_items": sum(b["items"] for b in B), "mock_items_with_steps": sum(b["with_steps"] for b in B)}
            for d in ("leaf", "method"):
                a, b, ab = pool(A)[d], pool(B)[d] if B else {}, pool(A + B)[d]
                row[d] = {"cov_real3": cov(a, T[d]), "cov_real3_mocks": cov(ab, T[d]), "cov_mocks": cov(b, T[d]),
                          "ovl_real3": _w(a, T[d]), "ovl_real3_mocks": _w(ab, T[d]), "ovl_mocks": _w(b, T[d]),
                          "ovl_mocks_vs_real3": _w(a, b),
                          "ovl_same_year_mocks": _w(pool(same)[d], T[d]) if same else None,
                          "only_in_mocks": sorted(k for k in T[d] if k in b and k not in a)}
            out.append(row)
    d_ = KB / subject / "drift"; d_.mkdir(exist_ok=True)
    (d_ / "mocks.jsonl").write_text("".join(json.dumps(r, ensure_ascii=False) + "\n" for r in out), encoding="utf-8")
    import statistics as st_
    for tag in ("all", "no-M47"):
        rows = [r for r in out if r["methods"] == tag]
        print(f"mocks {subject} (methods: {tag}) -- {len(rows)} target years, steps on "
              f"{sum(r['mock_items_with_steps'] for r in rows)}/{sum(r['mock_items'] for r in rows)} mock items (with repeats)")
        print(f"  {'Y':<6}{'dim':<8}{'cov R3':>8}{'cov R3+M':>9}{'ovl R3':>8}{'ovl R3+M':>9}{'ovl M':>7}{'M~R3':>7}{'sameY M':>8}")
        for r in rows:
            for d in ("leaf", "method"):
                x = r[d]
                print(f"  {r['target']:<6}{d:<8}{x['cov_real3']:>8.2f}{x['cov_real3_mocks']:>9.2f}{x['ovl_real3']:>8.2f}"
                      f"{x['ovl_real3_mocks']:>9.2f}{x['ovl_mocks']:>7.2f}{x['ovl_mocks_vs_real3']:>7.2f}{_f(x['ovl_same_year_mocks']):>8}")
        for d in ("leaf", "method"):
            def ms(k):
                v = [r[d][k] for r in rows if r[d][k] is not None]
                return f"{st_.mean(v):.3f}+-{st_.pstdev(v):.3f}" if v else "-"
            print(f"  mean {d:<7} cov R3 {ms('cov_real3')}  R3+M {ms('cov_real3_mocks')}  | ovl R3 {ms('ovl_real3')}  R3+M {ms('ovl_real3_mocks')}"
                  f"  M {ms('ovl_mocks')}  M~R3 {ms('ovl_mocks_vs_real3')}  sameY-M {ms('ovl_same_year_mocks')}")
    return 0


if __name__ == "__main__":
    import argparse
    ap = argparse.ArgumentParser()
    ap.add_argument("cmd", choices=["profile", "diff", "returns", "rank", "backtest", "report", "mocks"])
    ap.add_argument("--from", dest="start", type=int, default=2023)
    ap.add_argument("subject")
    ap.add_argument("--judge", default="gpt-6.1-sol")
    ap.add_argument("--jobs", type=int, default=8)
    ap.add_argument("--point")
    ap.add_argument("--n", type=int, default=10)
    a = ap.parse_args()
    if a.cmd == "rank":
        if not a.point:
            ap.error("rank needs --point")
        sys.exit(0 if rank(a.subject, a.point, a.n) else 1)
    if a.cmd == "returns":
        sys.exit(returns(a.subject, a.judge, a.jobs))
    if a.cmd == "backtest":
        sys.exit(backtest(a.subject, a.start))
    if a.cmd == "mocks":
        sys.exit(mocks(a.subject))
    if a.cmd == "report":   # subject "all" = math physics chemtry biology
        sys.exit(report(Z_SUBJECTS if a.subject == "all" else tuple(a.subject.split(","))))
    sys.exit(profile(a.subject) if a.cmd == "profile" else diff(a.subject))
