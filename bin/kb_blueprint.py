#!/usr/bin/env python3
"""kb_blueprint -- plan 13 Phase B: one blueprint per real Beijing gaokao (bjgk) question + the novelty threshold.

    python3 bin/kb_blueprint.py build math      # B.1 -> kb/math/blueprints.jsonl (one row per bjgk question)
    python3 bin/kb_blueprint.py check math      # B.2 schema / sums / tree ids + per-type summary table (+ threshold)
    python3 bin/kb_blueprint.py novelty math    # B.3 bge-m3 stem similarity: same_as reprint pairs vs random pairs
                                                #     -> kb/math/generated/novelty.json (threshold + both distributions)

A blueprint is the setter's plan for one real question (plan 13 Context): the parts (sub-questions) grouped, the
knowledge combination, the method sequence and step count, score, time, rubric shape, position in the paper.
Sources, all read-only here (plan 13 writes only blueprints.jsonl and generated/):
  items/bjgk-*.jsonl  score, time_s (paper rule, per part -> summed), type, knowledge ids (E.2 tags), stem
  steps.jsonl         plan 06 Phase K split of solution 0 per part: step count, method ids, step kp weights
  methods.jsonl       method names (a merged method is read as its canonical id)
  knowledge.jsonl     the tree; every knowledge id must be in it
Rubric: no bjgk math solution in kb carries published point marks (MEASURED 12-07: 0 / 436 official solution texts
have per-step point marks of the form "(N points)" in Chinese), so the rubric is the score split by part (each part's own score) with the part's steps and
dominant method -- the shape a generated item must keep.  Difficulty = position rank in its paper (0 first, 1 last),
difficulty_src "paper-position": kb has no observed difficulty for bjgk items yet (plan 13 G5 fills it from attempts)."""
import json
import math
import os
import random
import re
import statistics
import sys
from collections import Counter, defaultdict
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import kb_steps as S  # noqa: E402

KB = S.KB
APPLIED = re.compile(r"调查|统计|抽取|样本|公司|工厂|产品|销售|成本|利润|居民|学生|班级|某市|某地|游客|比赛|实验|运动员|"
                     r"种植|产量|收入|价格|消费|用户|顾客|车|快递|天气|温度|频率分布|疫苗|手机|网络|APP|app")


def _num(x):
    try:
        return float(x)
    except (TypeError, ValueError):
        return None


def _qkey(iid):
    """math.bjgk.2016-li.q18.2 -> (bjgk-2016-li, 18, 2)"""
    p = iid.split(".")
    n = int(p[3][1:])
    return f"bjgk-{p[2]}", n, (int(p[4]) if len(p) > 4 else 0)


def _list(v):
    if isinstance(v, str):
        try:
            import ast
            v = ast.literal_eval(v)
        except Exception:  # noqa: BLE001
            v = [v]
    return list(v or [])


def build(subject):
    out = rows(subject)
    p = KB / subject / "blueprints.jsonl"
    p.write_text("".join(json.dumps(b, ensure_ascii=False) + "\n" for b in out), encoding="utf-8")
    print(f"B.1 {subject}: {len(out)} blueprints from {sum(len(b['from']) for b in out)} bjgk items -> {p.relative_to(KB.parent)}")
    return 0


def sol0(r):
    """the solution whose steps stand for the item: solution 0, unless it is an official answer of <= 1 step (chemtry's
    official solutions are mostly the bare option letter, MEASURED 12-08: 168/312 bjgk rows) -- then the first solution
    with more steps.  math solution 0 is never src=official, so math is unchanged."""
    sols = (r or {}).get("solutions") or [{}]
    s0 = sols[0]
    if s0.get("src") == "official" and len(s0.get("steps") or []) <= 1:
        for s in sols[1:]:
            if len(s.get("steps") or []) > 1:
                return s
    return s0


def _imputed(subject, its):
    """plan 16 G (MEASURED 12-09): biology bjgk-2023 has no item score, 2024/2025 score only the 15 choice items, 2016 q29
    is blank -> 34 blueprints with score 0.  Use plan 15's imputation (kb_drift.scores: same-era median per question
    number, rescaled to the paper total) for the unscored items only; the blueprint carries score_src = "imputed"."""
    if all(_num(x.get("score")) is not None for x in its):
        return {}
    import kb_drift as D
    P = defaultdict(list)
    for x in its:
        P[x["source"]].append(x)
    return {i: v for i, (v, imputed) in D.scores(subject, dict(P)).items() if imputed}


def _iscore(x, imp):
    v = _num(x.get("score"))
    return v if v is not None else imp.get(x["id"], 0.0)


def rows(subject):
    """B.1 blueprint rows (one per bjgk question), not written -- build() writes them; plan 15 E reads them in memory"""
    its = [x for x in S.items(subject) if x["id"].startswith(f"{subject}.bjgk.")]
    imp = _imputed(subject, its)
    steps = {}
    for r in S.jl(KB / subject / "steps.jsonl"):
        steps[r["item"]] = r                                   # latest row wins (as kb_steps.flat_steps)
    mrows = S.jl(KB / subject / "methods.jsonl")
    canon = {r["id"]: r.get("same_as", r["id"]) for r in mrows}
    mname = {r["id"]: r["name"] for r in mrows}
    groups = defaultdict(list)
    for x in its:
        src, n, part = _qkey(x["id"])
        groups[(src, n)].append((part, x))
    npos = defaultdict(int)
    for src, n in groups:
        npos[src] = max(npos[src], n)
    out = []
    for (src, n), parts in sorted(groups.items(), key=lambda kv: (kv[0][0], kv[0][1])):
        parts.sort()
        kp = Counter(); meth = []; nsteps = 0; rubric = []; tagged = []
        for pi, x in parts:
            r = steps.get(x["id"])
            sol = sol0(r) if r else {}
            pm = []
            for st in sol.get("steps", []):
                m = canon.get(st.get("method"), st.get("method"))
                if m:
                    pm.append(m)
                for k, w in st.get("kp") or []:
                    kp[k] += float(w)
            nsteps += len(sol.get("steps", []))
            for m in pm:
                if not meth or meth[-1] != m:
                    meth.append(m)
            tagged += _list(x.get("knowledge"))
            dom = Counter(pm).most_common(1)[0][0] if pm else None
            rubric.append({"part": pi or 1, "points": round(_iscore(x, imp), 2), "steps": len(sol.get("steps", [])),
                           "method": dom, "step": mname.get(dom, dom)})
        if not kp:                                             # no Phase K row: fall back to the item tags, equal weight
            for k in tagged:
                kp[k] += 1.0
        tot = sum(kp.values()) or 1.0
        knowledge = [[k, round(w / tot, 3)] for k, w in kp.most_common()]
        score = round(sum(_iscore(x, imp) for _, x in parts), 2)
        rubric_sum = round(sum(r_["points"] for r_ in rubric), 2)
        if abs(rubric_sum - score) > 0.005 and rubric:          # rounding of shared scores: put the cent on the last part
            rubric[-1]["points"] = round(rubric[-1]["points"] + score - rubric_sum, 2)
        stem = "\n".join((x.get("stem") or "") for _, x in parts)
        first = parts[0][1]
        year = src.split("-")[1]
        out.append({
            "id": f"{subject}.bp.{src}.q{n}", "from": [x["id"] for _, x in parts], "source": src,
            "year": int(year), "paper": (src.split("-")[2] if src.count("-") > 1 else None),
            "type": first.get("type"), "types": sorted({x.get("type") for _, x in parts}),
            "position": n, "parts": len(parts) if parts[0][0] else 1,
            "score": score, "time_s": round(sum(_num(x.get("time_s")) or 0 for _, x in parts), 1),
            "knowledge": knowledge, "methods": meth, "method_names": [mname.get(m, m) for m in meth], "steps": nsteps,
            "rubric": rubric, "difficulty": round((n - 1) / max(1, npos[src] - 1), 2), "difficulty_src": "paper-position",
            "context": "applied" if APPLIED.search(stem) else "pure", "context_src": "keyword",
            "steps_src": "phase-K" if any(x["id"] in steps for _, x in parts) else "none",
            **({"score_src": "imputed"} if any(_num(x.get("score")) is None for _, x in parts) else {}),
        })
    return out


REQ = {"id": str, "from": list, "source": str, "year": int, "type": str, "position": int, "parts": int, "score": float,
       "time_s": float, "knowledge": list, "methods": list, "steps": int, "rubric": list, "difficulty": float, "context": str}


def _stat(v):
    v = sorted(v)
    return f"{v[0]:g} / {statistics.median(v):g} / {v[-1]:g}" if v else "-"


def check(subject):
    bps = S.jl(KB / subject / "blueprints.jsonl")
    its = {x["id"]: x for x in S.items(subject)}
    tree = {x["id"] for x in S.jl(KB / subject / "knowledge.jsonl")}
    meths = {x["id"] for x in S.jl(KB / subject / "methods.jsonl")}
    imp = _imputed(subject, [x for x in its.values() if x["id"].startswith(f"{subject}.bjgk.")])
    bj = {x for x in its if x.startswith(f"{subject}.bjgk.")}
    qs = {_qkey(x)[:2] for x in bj}
    probs = []
    seen = Counter(b.get("id") for b in bps)
    probs += [f"duplicate blueprint id {k}" for k, c in seen.items() if c > 1]
    covered = set()
    for b in bps:
        bid = b.get("id", "?")
        for k, t in REQ.items():
            v = b.get(k)
            if v is None or not (isinstance(v, t) or (t is float and isinstance(v, int) and not isinstance(v, bool))):
                probs.append(f"{bid}: field {k} missing or not {t.__name__}")
        for i in b.get("from") or []:
            if i not in its:
                probs.append(f"{bid}: from {i} not an item")
            covered.add(i)
        if not b.get("knowledge"):
            probs.append(f"{bid}: no knowledge id")
        for k, w in b.get("knowledge") or []:
            if k not in tree:
                probs.append(f"{bid}: knowledge {k} not in the tree")
        if b.get("knowledge") and abs(sum(w for _, w in b["knowledge"]) - 1) > 0.01:
            probs.append(f"{bid}: knowledge weights sum {sum(w for _, w in b['knowledge']):.3f} != 1")
        for m in b.get("methods") or []:
            if m not in meths:
                probs.append(f"{bid}: method {m} not in methods.jsonl")
        if not (_num(b.get("score")) or 0) > 0:
            probs.append(f"{bid}: score not > 0")
        if not (_num(b.get("time_s")) or 0) > 0:
            probs.append(f"{bid}: time_s not > 0")
        rs = round(sum(_num(r.get("points")) or 0 for r in b.get("rubric") or []), 2)
        if not b.get("rubric") or abs(rs - (_num(b.get("score")) or 0)) > 0.011:
            probs.append(f"{bid}: rubric points {rs} != score {b.get('score')}")
        isc = round(sum(_iscore(its[i], imp) for i in b.get("from") or [] if i in its), 2)
        if abs(isc - (_num(b.get("score")) or 0)) > 0.011:
            probs.append(f"{bid}: score {b.get('score')} != sum of its items {isc}")
    miss = sorted(bj - covered)
    probs += [f"bjgk item {i} has no blueprint" for i in miss]
    if len(bps) != len(qs):
        probs.append(f"{len(bps)} blueprints for {len(qs)} bjgk questions")
    # per-type summary table
    print(f"B.2 {subject}: {len(bps)} blueprints, {len(bj)} bjgk items ({len(qs)} questions)\n")
    hdr = f"{'type':<8}{'count':>6}  {'knowledge (min/med/max)':<24}{'steps':<16}{'time_s':<22}{'score':<22}{'parts':<12}"
    print(hdr); print("-" * len(hdr))
    by = defaultdict(list)
    for b in bps:
        by[b.get("type")].append(b)
    for t in sorted(by, key=lambda t: -len(by[t])) + ["all"]:
        g = bps if t == "all" else by[t]
        print(f"{t:<8}{len(g):>6}  {_stat([len(b['knowledge']) for b in g]):<24}{_stat([b['steps'] for b in g]):<16}"
              f"{_stat([b['time_s'] for b in g]):<22}{_stat([b['score'] for b in g]):<22}{_stat([b['parts'] for b in g]):<12}")
    ctx = Counter(b.get("context") for b in bps); src = Counter(b.get("steps_src") for b in bps)
    print(f"\ncontext {dict(ctx)}; steps from {dict(src)}")
    nv = KB / subject / "generated" / "novelty.json"
    if nv.exists():
        j = json.loads(nv.read_text())
        print(f"novelty threshold {j['threshold']} ({j['rule']}); reprint {j['reprint']['n']} pairs median "
              f"{j['reprint']['median']}, random {j['random']['n']} pairs p99.9 {j['random']['p99.9']}")
    else:
        probs.append("generated/novelty.json missing (run: kb_blueprint.py novelty)")
    print(f"\nkb_blueprint check {subject}: {len(probs)} problem(s)")
    for p in probs[:40]:
        print("  " + p)
    return 1 if probs else 0


_PASS = {}


def _passages(subject):
    if subject not in _PASS:
        _PASS[subject] = {p["id"]: p.get("text") or "" for p in S.jl(KB / subject / "passages.jsonl")}
    return _PASS[subject]


def full_stem(x, passages):
    """the text a reader sees: the shared stem (passage) of a multi-part question + the part stem + choices, 1200 chars.
    MEASURED 12-07: bare part stems (e.g. "find the tangent line of y=f(x) at (0,f(0))") are identical across unrelated papers
    and scored cos 1.0 -- 68 of 137 bjgk items over the threshold were such bare sub-question stems."""
    pre = passages.get(x.get("passage") or "", "")
    return "\n".join(([pre] if pre else []) + [x.get("stem") or ""] + list(_list(x.get("choices"))))[:1200]


def _pct(v, q):
    v = sorted(v)
    if not v:
        return None
    i = (len(v) - 1) * q
    lo, hi = math.floor(i), math.ceil(i)
    return round(v[lo] + (v[hi] - v[lo]) * (i - lo), 4)


def _dist(v):
    return {"n": len(v), "min": _pct(v, 0), "p1": _pct(v, 0.01), "p5": _pct(v, 0.05), "p25": _pct(v, 0.25),
            "median": _pct(v, 0.5), "p75": _pct(v, 0.75), "p95": _pct(v, 0.95), "p99": _pct(v, 0.99),
            "p99.9": _pct(v, 0.999), "max": _pct(v, 1)}


def _hist(v, lo=0.2, hi=1.0, n=16):
    w = (hi - lo) / n; h = [0] * n
    for x in v:
        h[min(n - 1, max(0, int((x - lo) / w)))] += 1
    return [[round(lo + i * w, 2), c] for i, c in enumerate(h)]


def novelty(subject, n_random=50000, seed=13):
    import numpy as np
    import kb_embed as E
    its = S.items(subject)
    ids = [x["id"] for x in its]
    txt = [full_stem(x, _passages(subject)) for x in its]
    V = E._embed_texts(subject, txt).astype(np.float32)
    V /= np.linalg.norm(V, axis=1, keepdims=True) + 1e-9
    ix = {i: k for k, i in enumerate(ids)}
    rep = set()
    for x in its:
        for o in _list(x.get("same_as")):
            if o in ix and o != x["id"]:
                rep.add(tuple(sorted((x["id"], o))))
    rsim = [float(V[ix[a]] @ V[ix[b]]) for a, b in sorted(rep)]
    rng = random.Random(seed); rnd = []
    while len(rnd) < n_random:
        a, b = rng.randrange(len(ids)), rng.randrange(len(ids))
        if a == b or tuple(sorted((ids[a], ids[b]))) in rep or ids[a].rsplit(".", 1)[0] == ids[b].rsplit(".", 1)[0]:
            continue                                            # skip sub-questions of one question (shared stem)
        rnd.append(float(V[a] @ V[b]))
    # nearest non-reprint neighbour of every bjgk item (what the novelty gate compares a candidate against)
    bj = [k for k, i in enumerate(ids) if i.startswith(f"{subject}.bjgk.")]
    excl = defaultdict(set)
    for a, b in rep:
        excl[a].add(b); excl[b].add(a)
    S_ = V[bj] @ V.T
    nn = []
    for r, k in enumerate(bj):
        row = S_[r]
        bad = [k] + [ix[o] for o in excl[ids[k]]] + [j for j, i in enumerate(ids) if i.rsplit(".", 1)[0] == ids[k].rsplit(".", 1)[0]]
        row[bad] = -1
        nn.append(float(row.max()))
    R, D = _dist(rsim), _dist(rnd)
    # threshold rule: halfway between the reprint p5 (95 % of known reprints sit above) and the random p99.9.
    # plan 16 G (MEASURED 12-09): physics / chemtry carry no same_as pairs and biology only a handful, so there is no
    # reprint distribution of their own -> borrow math's reprint p5 (same model, same full_stem text) and keep this
    # subject's random p99.9; the rule string says so.
    rule = "midpoint of reprint p5 and random p99.9"
    if len(rsim) < 20:
        mp = KB / "math" / "generated" / "novelty.json"
        R = dict(R, p5=json.loads(mp.read_text())["reprint"]["p5"], borrowed="math") if mp.exists() else R
        rule += f" (only {len(rsim)} reprint pairs here: reprint p5 borrowed from math)"
    thr = round((R["p5"] + D["p99.9"]) / 2, 3)
    caught = sum(1 for s in rsim if s >= thr) / max(1, len(rsim)); fp = sum(1 for s in rnd if s >= thr) / len(rnd)
    nnf = sum(1 for s in nn if s >= thr) / max(1, len(nn))
    j = {"subject": subject, "model": "BAAI/bge-m3 (CLS, L2) over full_stem() = shared passage + part stem + choices, first 1200 chars",
         "items": len(ids), "threshold": thr, "rule": rule,
         "reprint": R, "random": D, "bjgk_nearest_non_reprint": _dist(nn),
         "at_threshold": {"reprints_caught": round(caught, 4), "random_flagged": round(fp, 5),
                          "bjgk_items_flagged_vs_nearest": round(nnf, 4)},
         "hist": {"reprint": _hist(rsim), "random": _hist(rnd), "bjgk_nearest": _hist(nn)}, "seed": seed}
    out = KB / subject / "generated"; out.mkdir(exist_ok=True)
    (out / "novelty.json").write_text(json.dumps(j, ensure_ascii=False, indent=1) + "\n", encoding="utf-8")
    print(f"B.3 {subject}: {len(ids)} stems; reprint pairs {R['n']} (p5 {R['p5']}, median {R['median']}); random {D['n']} "
          f"(median {D['median']}, p99.9 {D['p99.9']}); threshold {thr}: reprints caught {caught:.1%}, random flagged "
          f"{fp:.3%}, bjgk nearest-neighbour flagged {nnf:.1%} -> {out / 'novelty.json'}")
    return 0


if __name__ == "__main__":
    import argparse
    ap = argparse.ArgumentParser()
    ap.add_argument("cmd", choices=["build", "check", "novelty"])
    ap.add_argument("subject")
    a = ap.parse_args()
    sys.exit({"build": build, "check": check, "novelty": novelty}[a.cmd](a.subject))
