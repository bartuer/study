#!/usr/bin/env python3
"""kb_drift -- plan 15: how the real Beijing gaokao papers change along the timeline.

    python3 bin/kb_drift.py profile math    # A.1 -> kb/math/drift/profiles.jsonl (one row per real paper)
    python3 bin/kb_drift.py diff math       # A.2 -> kb/math/drift/diffs.jsonl (adjacent science-line pairs + li/wen
                                            #       pairs of the same year) + lab/drift.html (the year-pair table)
    python3 bin/kb_drift.py returns math [--judge gpt-6.1-sol] [--jobs 8]
                                            # B.1 -> kb/math/drift/returns.jsonl: cross-year (later, earlier) real
                                            #       question pairs by the match keys, one judge label per pair;
                                            #       B.2 side-by-side section on lab/drift.html + kb/math/drift/sample20.json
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
import json
import os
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


def line_of(src):
    p = src.split("-")
    return p[2] if len(p) > 2 else "unified"


def year_of(src):
    return int(src.split("-")[1])


def era_of(year):
    return "national-syllabus-old-curriculum" if year <= 2019 else "curriculum-standard-2017-2020"


def papers(subject):
    P = defaultdict(list)
    for f in sorted((KB / subject / "items").glob("bjgk-*.jsonl")):
        for x in jl(f):
            P[x["source"]].append(x)
    return dict(sorted(P.items(), key=lambda kv: (year_of(kv[0]), line_of(kv[0]))))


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
    P = papers(subject); S = _steps(subject)
    canon = {r["id"]: r.get("same_as", r["id"]) for r in jl(KB / subject / "methods.jsonl")}
    src_title = {r["id"]: r.get("title") for r in jl(KB / subject / "sources.jsonl")}
    out = []
    for src, its in P.items():
        kl, k3, mm = Counter(), Counter(), Counter()
        pos = defaultdict(list); tm = Counter(); ts = Counter(); nsteps = 0; with_steps = 0
        nq = max(_qnum(x["id"]) for x in its)
        for x in its:
            sc = float(x.get("score") or 0)
            tags = _list(x.get("knowledge"))
            for k in tags:
                kl[k] += sc / len(tags); k3[l3(k)] += sc / len(tags)
                pos[l3(k)].append(_qnum(x["id"]))
            tm[x.get("type")] += 1; ts[x.get("type")] += sc
            r = S.get(x["id"])
            st = (r or {}).get("solutions", [{}])[0].get("steps", []) if r else []
            if st:
                with_steps += 1; nsteps += len(st)
                for s in st:
                    mm[s["method"]] += sc / len(st)
        y = year_of(src)
        out.append({
            "paper": src, "subject": subject, "year": y, "line": line_of(src), "era": era_of(y),
            "era_src": "paper header (li/wen/unified) + syllabi.jsonl moe-dagang discontinued after 2019",
            "title": src_title.get(src), "items": len(its), "questions": nq, "score": round(sum(float(x.get("score") or 0) for x in its), 2),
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
    print(f"  {'paper':<16}{'line':<9}{'era':<6}{'items':>6}{'score':>8}{'L3':>5}{'leaf':>6}{'meth':>6}  types")
    for r in out:
        print(f"  {r['paper']:<16}{r['line']:<9}{r['year'] <= 2019 and 'old' or 'new':<6}{r['items']:>6}{r['score']:>8}"
              f"{len(r['knowledge_l3']):>5}{len(r['knowledge_leaf']):>6}{len(r['methods']):>6}  {r['type_count']}")
    return 0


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
        big = sorted(shift.items(), key=lambda kv: -abs(kv[1]))[:5]
        tA = {k: v / a["score"] for k, v in a["type_score"].items()}; tB = {k: v / b["score"] for k, v in b["type_score"].items()}
        out.append({
            "kind": kind, "a": a_, "b": b_, "year_a": a["year"], "year_b": b["year"], "line_a": a["line"], "line_b": b["line"],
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
              f"{r['method_jaccard']:>8.2f}{r['method_canon_jaccard']:>9.2f}{r['knowledge_l3_weighted']:>8.2f}{r['method_weighted']:>8.2f}"
              f"  {len(r['l3_enter']):>3} {len(r['l3_leave']):>3} {len(r['method_enter']):>5} {len(r['method_leave']):>5}")
    errs = check(subject, prof, out)
    page(subject, prof, out, K, M)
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
                if v is None or not (isinstance(v, t) or (t is float and isinstance(v, int) and not isinstance(v, bool))):
                    print(f"  schema: {r.get('paper') or r.get('a')}: {k} missing or not {t.__name__}"); n += 1
    for r in prof:
        for f in ("knowledge_l3_share", "knowledge_leaf_share", "method_share"):
            s = sum(r[f].values())
            if r[f] and abs(s - 1) > 0.01:
                print(f"  schema: {r['paper']}: {f} sums to {s:.3f}"); n += 1
    return n


def page(subject, prof, diffs, K, M):
    T = json.loads((ROOT / "data" / "drift.zh.json").read_text(encoding="utf-8"))   # user-facing strings live in data/

    def kn(k):
        return html.escape(K.get(k, {}).get("name") or k)

    def mn(m):
        return html.escape(M.get(m, {}).get("name") or m)

    def tag(ids, f, cls):
        return " ".join(f'<span class="{cls}">{f(i)}</span>' for i in ids) or "-"
    rows = ""
    for r in diffs:
        nm = f"{r['a'][5:]} → {r['b'][5:]}"
        rows += (f'<tr class="{r["kind"]}{" era" if r["era_boundary"] else ""}"><td>{html.escape(nm)}</td>'
                 f'<td>{r["knowledge_l3_jaccard"]:.2f}</td><td>{r["knowledge_leaf_jaccard"]:.2f}</td><td>{r["method_jaccard"]:.2f}</td>'
                 f'<td>{r["knowledge_l3_weighted"]:.2f}</td><td>{r["method_weighted"]:.2f}</td></tr>')
    det = ""
    for r in diffs:
        nm = f"{r['a'][5:]} → {r['b'][5:]}"
        det += (f'<details><summary>{html.escape(nm)}{T["boundary"] if r["era_boundary"] else ""}</summary>'
                f'<p><b>{T["l3_enter"]}</b> {tag(r["l3_enter"], kn, "in")}</p><p><b>{T["l3_leave"]}</b> {tag(r["l3_leave"], kn, "out")}</p>'
                f'<p><b>{T["m_enter"]}</b> {tag(r["method_enter"], mn, "in")}</p><p><b>{T["m_leave"]}</b> {tag(r["method_leave"], mn, "out")}</p></details>')
    prow = "".join(f'<tr><td>{p["paper"][5:]}</td><td>{T["line"][p["line"]]}</td><td>{p["items"]}</td><td>{p["score"]:g}</td>'
                   f'<td>{len(p["knowledge_l3"])}</td><td>{len(p["knowledge_leaf"])}</td><td>{len(p["methods"])}</td></tr>' for p in prof)
    (ROOT / "lab" / "drift.html").write_text(f"""<!doctype html><html lang="zh-CN"><head><meta charset="utf-8">
<meta name="viewport" content="width=device-width,initial-scale=1"><title>{T["title"]}</title>
<meta property="og:title" content="{T["title"]}"><meta property="og:description" content="{T["og"]}">
<style>body{{font:15px/1.6 system-ui,sans-serif;max-width:900px;margin:auto;padding:10px}}h1{{font-size:20px}}h2{{font-size:17px;margin-top:22px}}
.tw{{overflow-x:auto}}table{{border-collapse:collapse;font-size:14px}}td,th{{border:1px solid #ccc;padding:4px 8px;text-align:center;white-space:nowrap}}
th{{background:#f4f4f4}}tr.li-wen td{{background:#fafaf0}}tr.era td{{border-top:3px solid #c33}}.hint{{color:#555;font-size:14px}}
span.in,span.out{{display:inline-block;margin:2px;padding:1px 6px;border-radius:10px;font-size:13px}}span.in{{background:#e6f4ea}}span.out{{background:#fdecea}}
details{{margin:6px 0;border-bottom:1px solid #eee;padding:4px 0}}summary{{cursor:pointer;padding:4px 0}}</style></head><body>
<h1>{T["h1"]}</h1><p class="hint">{T["intro"]}</p>
<h2>{T["h_pairs"]}</h2><div class="tw"><table><tr><th>{T["c_pair"]}</th><th>{T["c_k3"]}</th><th>{T["c_kleaf"]}</th><th>{T["c_m"]}</th><th>{T["c_k3w"]}</th><th>{T["c_mw"]}</th></tr>
{rows}</table></div><p class="hint">{T["legend"]}</p>
<h2>{T["h_detail"]}</h2>{det}
<h2>{T["h_papers"]}</h2><div class="tw"><table><tr><th>{T["c_paper"]}</th><th>{T["c_line"]}</th><th>{T["c_items"]}</th><th>{T["c_score"]}</th><th>{T["c_nk3"]}</th><th>{T["c_nleaf"]}</th><th>{T["c_nm"]}</th></tr>
{prow}</table></div></body></html>""", encoding="utf-8")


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
JUDGE = """You compare two questions from the Beijing gaokao (mathematics), from different years. Decide how the later one
relates to the earlier one.  Labels:
  reprint         the same question up to wording (same numbers / functions / figure, maybe reordered options)
  varied          the same knowledge combination AND the same solution method sequence, with different numbers, context,
                  function family or condition -- "the same question came back, varied"
  same-blueprint  same item type, position band and knowledge area, but the solution method chain differs (a different
                  question in the same slot of the paper)
  false-match     the two are not related beyond the broad topic
Look at what a student must DO to solve each, not at shared words.  Answer JSON only:
{{"label": "reprint|varied|same-blueprint|false-match", "reason": "<one sentence, Chinese>"}}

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
    B = jl(KB / subject / "blueprints.jsonl")
    items = {}
    for f in (KB / subject / "items").glob("bjgk-*.jsonl"):
        for x in jl(f):
            items[x["id"]] = x
    pas = BP._passages(subject)
    M = {r["id"]: r.get("name") or r["id"] for r in jl(KB / subject / "methods.jsonl")}
    thr = json.loads((KB / subject / "generated" / "novelty.json").read_text())["threshold"]
    ids = [i for b in B for i in b["from"]]
    V = E._embed_texts(subject, [BP.full_stem(items[i], pas) for i in ids]).astype(np.float32)
    V /= np.linalg.norm(V, axis=1, keepdims=True) + 1e-9
    ix = {i: k for k, i in enumerate(ids)}
    chain = defaultdict(set)
    for r in jl(KB / subject / "step_clusters.jsonl"):
        if "#s0." in r["step"] and r["item"] in ix:
            c = r.get("text_near") or r.get("text")
            if c:
                chain[r["item"]].add(c)
    l3s = lambda b: {l3(k) for k, _ in b["knowledge"]}   # noqa: E731
    jac = lambda a, b: len(a & b) / len(a | b) if a | b else 0.0   # noqa: E731
    cand = []
    for a, b in itertools.combinations(B, 2):
        if a["year"] == b["year"]:
            continue
        if a["year"] > b["year"]:
            a, b = b, a
        sim = max(float(V[ix[i]] @ V[ix[j]]) for i in a["from"] for j in b["from"])
        kj, mj = jac(l3s(a), l3s(b)), jac(set(a["methods"]), set(b["methods"]))
        cj = jac(set().union(*[chain[i] for i in a["from"]]), set().union(*[chain[i] for i in b["from"]]))
        keys = [k for k, v in (("bp", a["type"] == b["type"] and l3s(a) == l3s(b) and mj >= 0.5
                                and abs(a["steps"] - b["steps"]) <= max(1, 0.2 * max(a["steps"], b["steps"]))),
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
        pr = JUDGE.format(ya=a["year"], pa=a["source"], sa=_qtext(a, items, pas), ma=" -> ".join(M.get(m, m) for m in a["methods"]),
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
    returns_page(subject, out, by, items, pas, M)
    return 0


def returns_page(subject, out, by, items, pas, M):
    """B.2: replace / append the side-by-side block (<!-- returns:begin -->) on lab/drift.html; diff rewrites the rest"""
    T = json.loads((ROOT / "data" / "drift.zh.json").read_text(encoding="utf-8"))
    p = ROOT / "lab" / "drift.html"
    h = p.read_text(encoding="utf-8") if p.exists() else "<html><body></body></html>"
    h = h.split("<!-- returns:begin -->")[0].replace("</body></html>", "")
    order = {"reprint": 0, "varied": 1, "same-blueprint": 2, "false-match": 3, None: 4}
    rows = sorted(out, key=lambda r: (order[r["label"]], -r["year_b"], -r["stem_sim"]))
    cnt = Counter(r["label"] for r in out)
    blk = (f'<!-- returns:begin --><h2>{T["h_returns"]}</h2><p class="hint">{T["returns_intro"]}</p><p>'
           + " · ".join(f'{T["lab"][k]} {cnt.get(k, 0)}' for k in LABELS) + "</p>")
    for r in rows:
        if r["label"] not in ("reprint", "varied", "same-blueprint"):
            continue
        a, b = by[r["earlier"]], by[r["later"]]
        cls = "in" if r["label"] in ("reprint", "varied") else "out"
        blk += (f'<details><summary>{html.escape(r["paper_b"][5:])} {T["q"].format(b["position"])} ← {html.escape(r["paper_a"][5:])} '
                f'{T["q"].format(a["position"])} <span class="{cls}">{T["lab"][r["label"]]}</span></summary><div class="sbs">'
                f'<div><b>{a["year"]}</b><pre>{html.escape(_qtext(a, items, pas))}</pre><p class="hint">{html.escape(" → ".join(M.get(m, m) for m in a["methods"]))}</p></div>'
                f'<div><b>{b["year"]}</b><pre>{html.escape(_qtext(b, items, pas))}</pre><p class="hint">{html.escape(" → ".join(M.get(m, m) for m in b["methods"]))}</p></div></div>'
                f'<p class="hint">{html.escape(r["reason"] or "")} ({T["sim"]} {r["stem_sim"]:.2f})</p></details>')
    css = ("<style>.sbs{display:grid;grid-template-columns:minmax(0,1fr) minmax(0,1fr);gap:8px}@media(max-width:600px){.sbs{grid-template-columns:minmax(0,1fr)}}"
           ".sbs pre{white-space:pre-wrap;word-break:break-word;font:13px/1.5 system-ui,sans-serif;background:#fafafa;padding:6px;margin:4px 0}</style>")
    p.write_text(h + css + blk + "</body></html>", encoding="utf-8")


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


if __name__ == "__main__":
    import argparse
    ap = argparse.ArgumentParser()
    ap.add_argument("cmd", choices=["profile", "diff", "returns", "rank"])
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
    sys.exit(profile(a.subject) if a.cmd == "profile" else diff(a.subject))
