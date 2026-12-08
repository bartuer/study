#!/usr/bin/env python3
"""kb_order -- plan 14 (question setting, targeted and dynamic): the QUESTION ORDER says WHAT to ask before HOW.

    python3 bin/kb_order.py exam    <subject>                         # A.1 exam orders -> kb/<subject>/orders.jsonl
    python3 bin/kb_order.py student --user U --subject S [--repo R]   # A.2 student orders -> <repo>/orders/<U>/<S>.jsonl
    python3 bin/kb_order.py check   <subject>                         # A test tool (schema, exam coverage, selftest student)
    python3 bin/kb_order.py fill    <subject> --mode R [--n 30]       # B.1 fill orders by retrieval (the zujuan baseline)
    python3 bin/kb_order.py fill    <subject> --mode V|S [--n 30] [--jobs 6]   # C.1 / C.2 generate + plan 13 gates

An order (schema kb/schema/order.schema.json) = target knowledge points, target method / step cluster, item type,
difficulty band, time band, and WHY (exam weight, or the student's weak evidence).  Phase A only writes orders; filling
them (R retrieve / V variant / S step transform) is Phases B-C.

Exam side (A.1): the real Beijing gaokao papers (sources bjgk-*, not -key, not same_as) and the point weights
kb_weight.py wrote into knowledge.jsonl (score share, sum 1).  Every point with weight > 0 that real items test
directly gets max(1, round(N_EXAM * weight)) orders (N_EXAM = 200, ~ 6.5 papers of items), split over item types in
proportion to the score that type carries on that point in the real papers (largest remainder).  A weighted parent
point (weight = sum of its children) is covered through the orders of its descendants.  Difficulty: the bank has no
measured difficulty for real items yet (difficulty is null on all of them, MEASURED 2026-12-07), so the band is a
PROXY: the item's position in its paper (Beijing papers run easy -> hard), hardness = (rank - 0.5) / questions, band =
the 0.2-wide bucket it falls in; recorded as difficulty_src "position-proxy".  Time band = min..max time_s of the real
items of that point and type.  method = the point's most frequent SPECIFIC solution method (methods used by > 25 % of
the subject's items, e.g. "check and state the conclusion", are generic and skipped).

Student side (A.2): mastery.py's per-point model (weak_points: attempted, P(weak) >= .5) and weak-clusters (failed
steps of one step cluster across >= 2 questions).  One order per weak point and per weak cluster; evidence = the user's
failed items; avoid_stem_clusters = the stem clusters of those items (plan 14 E: retest in a different context).

check: no real user has math attempts yet, so the selftest student is SIMULATED in a scratch events dir (never in
lab/attempts or yqe): seeded, weak at one knowledge point and one specific method; it answers two 30-min probe sittings
picked by mastery.probe_pick, plus the four fastest items that use the method (so the method shows up in >= 2
questions); then student orders are built from its events and validated with the exam orders.
"""
import argparse
import contextlib
import io
import json
import os
import math
import random
import re
import sys
import tempfile
import time
from collections import Counter, defaultdict
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "bin"))
import kb  # noqa: E402
import mastery as M  # noqa: E402

N_EXAM = 200
GENERIC_SHARE = .25


def band(h, width=.2):
    lo = min(max(math.floor(h / width) * width, 0), 1 - width)
    return [round(lo, 2), round(lo + width, 2)]


def real_items(subject):
    return [it for it in kb.read_items(subject) if it.get("source", "").startswith("bjgk-") and not it["source"].endswith("-key")
            and not it.get("same_as")]


def qnum(it):
    m = re.search(r"\.q(\d+)", it["id"])
    return int(m.group(1)) if m else 0


def item_methods(subject):
    """item id -> Counter of methods over its first solution's steps (steps.jsonl, plan 06 K.1)"""
    p = kb.KB / subject / "steps.jsonl"
    out = {}
    if not p.exists():
        return out
    for ln in p.read_text().splitlines():
        r = json.loads(ln)
        sols = r.get("solutions") or []
        if sols:
            out[r["item"]] = Counter(s.get("method") for s in sols[0].get("steps", []) if s.get("method"))
    return out


def generic_methods(meth, n_items):
    use = Counter(m for c in meth.values() for m in c)
    return {m for m, n in use.items() if n > GENERIC_SHARE * n_items}


def stem_clusters(subject):
    p = kb.KB / subject / "step_clusters.jsonl"
    out = {}
    if p.exists():
        for ln in p.read_text().splitlines():
            r = json.loads(ln)
            out.setdefault(r["item"], r.get("stem"))
    return out


# ---- A.1 exam orders ----------------------------------------------------------------------------------------------
def exam(subject, write=True, quiet=False):
    know = kb.read_knowledge(subject)
    weight = {k["id"]: k.get("weight") or 0 for k in know}
    items = real_items(subject)
    paper = defaultdict(list)
    for it in items:
        paper[it["source"]].append(it)
    hard = {}
    for src, rows in paper.items():
        qs = sorted({qnum(it) for it in rows})
        rank = {q: i for i, q in enumerate(qs)}
        for it in rows:
            hard[it["id"]] = (rank[qnum(it)] + .5) / len(qs)
    by_point = defaultdict(list)
    for it in items:
        for x in it.get("knowledge") or []:
            by_point[x].append(it)
    meth = item_methods(subject)
    generic = generic_methods(meth, len(kb.read_items(subject)))
    orders = []
    for x in sorted(by_point, key=lambda x: (-weight.get(x, 0), x)):
        w = weight.get(x, 0)
        if w <= 0:
            continue
        rows = by_point[x]
        n = max(1, round(N_EXAM * w))
        sc = Counter()
        for it in rows:
            sc[it.get("type") or "open"] += (it.get("score") or 1) / len(it["knowledge"])
        tot = sum(sc.values())
        quota = {t: n * v / tot for t, v in sc.items()}
        alloc = {t: int(q) for t, q in quota.items()}
        for t in sorted(quota, key=lambda t: -(quota[t] - alloc[t]))[:n - sum(alloc.values())]:
            alloc[t] += 1
        mc = Counter()
        for it in rows:
            for m, c in meth.get(it["id"], {}).items():
                if m not in generic:
                    mc[m] += c
        method = mc.most_common(1)[0][0] if mc else None
        for t, k in sorted(alloc.items(), key=lambda kv: -kv[1]):
            if not k:
                continue
            tr = [it for it in rows if (it.get("type") or "open") == t]
            bands = sorted(band(hard[it["id"]]) for it in tr)
            ts = [it["time_s"] for it in tr if it.get("time_s")]
            ev = [it["id"] for it in sorted(tr, key=lambda it: it["source"], reverse=True)][:5]
            for j in range(k):
                orders.append({
                    "id": "", "subject": subject,
                    "why": {"kind": "exam", "point": x, "weight": round(w, 5), "items": len(rows),
                            "papers": len({it["source"] for it in rows}), "evidence": ev},
                    "knowledge": [x], "method": method, "cluster": None, "type": t,
                    "difficulty": bands[(j * len(bands)) // k] if k <= len(bands) else bands[j % len(bands)],
                    "difficulty_src": "position-proxy", "time_s": [min(ts), max(ts)], "avoid_stem_clusters": [], "fill": None})
    for i, o in enumerate(orders):
        o["id"] = f"{subject}.ord.ex.{i:04d}"
    if write:
        p = kb.KB / subject / "orders.jsonl"
        p.write_text("".join(json.dumps(o, ensure_ascii=False) + "\n" for o in orders))
        if not quiet:
            print(f"exam {subject}: {len(orders)} orders for {len({o['knowledge'][0] for o in orders})} points -> {p}")
    return orders


# ---- A.2 student orders -------------------------------------------------------------------------------------------
def student(user, subject, repo=M.REPO, db=None, write=True, quiet=False):
    m, items, byid, weight, seen = M.kb_model(user, subject, repo, db)
    con = M.load(repo, db or ":memory:", quiet=True)
    att = M.kb_attempts(con, user, byid)
    failed = [c for c, o in att if o != "right"]
    stem = stem_clusters(subject)
    cl = {r["id"]: r for r in map(json.loads, (kb.KB / subject / "clusters.jsonl").read_text().splitlines())} \
        if (kb.KB / subject / "clusters.jsonl").exists() else {}
    _, ic, _ = M.kb_clusters(subject) if cl else ({}, {}, {})
    safe = re.sub(r"[^A-Za-z0-9_-]", "_", user)
    orders = []

    def shape(ev_items):
        ty = Counter(byid[i].get("type") or "open" for i in ev_items).most_common(1)[0][0]
        ts = [byid[i]["time_s"] for i in ev_items if byid[i].get("time_s")] or [240]
        d = [byid[i].get("difficulty") for i in ev_items if byid[i].get("difficulty") is not None]
        return ty, (band(sum(d) / len(d)) if d else [.3, .7]), [min(ts), max(ts)]

    for x in M.weak_points(m):
        ev = [c for c in dict.fromkeys(failed) if x in byid[c]["knowledge"]]
        if not ev:
            continue
        ty, dif, ts = shape(ev)
        orders.append({"id": "", "subject": subject,
                       "why": {"kind": "weak-point", "point": x, "p_weak": round(m.p[x], 3), "evidence": ev[:8]},
                       "knowledge": [x], "method": None, "cluster": None, "type": ty, "difficulty": dif,
                       "difficulty_src": "evidence", "time_s": ts,
                       "avoid_stem_clusters": sorted({stem[c] for c in ev if stem.get(c)}), "fill": None})
    with contextlib.redirect_stdout(io.StringIO()):
        wc = M.weak_clusters(user, subject, "text", repo, db) if cl else []
    for r in wc:
        c = r["cluster"]
        ev = [q for q in dict.fromkeys(failed) if c in ic.get(q, [])]
        if not ev:
            continue
        ty, dif, ts = shape(ev)
        kp = [k for k, _ in cl[c].get("kp_mix", [])[:2]] or sorted({k for q in ev for k in byid[q]["knowledge"]})[:2]
        mm = cl[c].get("method_mix") or []
        orders.append({"id": "", "subject": subject,
                       "why": {"kind": "weak-cluster", "cluster": c, "name": r["name"], "p_weak": r["p_weak"],
                               "persistence": r["persistence"], "evidence": ev[:8]},
                       "knowledge": kp, "method": mm[0][0] if mm else None, "cluster": c, "type": ty, "difficulty": dif,
                       "difficulty_src": "evidence", "time_s": ts,
                       "avoid_stem_clusters": sorted({stem[q] for q in ev if stem.get(q)}), "fill": None})
    for i, o in enumerate(orders):
        o["id"] = f"{subject}.ord.wk.{safe}.{i:04d}"
    if write:
        p = Path(repo) / "orders" / user / f"{subject}.jsonl"
        p.parent.mkdir(parents=True, exist_ok=True)
        p.write_text("".join(json.dumps(o, ensure_ascii=False) + "\n" for o in orders))
        if not quiet:
            print(f"student {user} {subject}: {len(orders)} orders "
                  f"({sum(o['why']['kind'] == 'weak-point' for o in orders)} weak-point, "
                  f"{sum(o['why']['kind'] == 'weak-cluster' for o in orders)} weak-cluster) -> {p}")
    return orders, M.weak_points(m), wc


# ---- B.1 fill by retrieval (R) -------------------------------------------------------------------------------------
def step_index(subject):
    """(item -> [(k, method, text cluster)] of solution 0, method -> bank frequency) from steps.jsonl + step_clusters.jsonl"""
    cl = {}
    for ln in (kb.KB / subject / "step_clusters.jsonl").read_text().splitlines():
        r = json.loads(ln)
        if "#s0." in r["step"]:
            cl[r["step"]] = r.get("text_near") or r.get("text")
    steps, freq = {}, Counter()
    for ln in (kb.KB / subject / "steps.jsonl").read_text().splitlines():
        r = json.loads(ln)
        sols = r.get("solutions") or []
        if not sols:
            continue
        st = [(s["k"], s.get("method"), cl.get(f"{r['item']}#s0.{s['k']}")) for s in sols[0].get("steps", [])]
        steps[r["item"]] = st
        freq.update({m for _, m, _ in st if m})
    return steps, freq


def deciding(st, freq, generic):
    """The DECIDING step of a solution: the step whose method is the most specific one (lowest bank frequency, generic
    methods skipped); a tie goes to the later step (nearer the answer).  None when every step is generic."""
    cand = [(freq[m], -k, k, m, c) for k, m, c in st if m and m not in generic]
    if not cand:
        return None
    _, _, k, m, c = min(cand)
    return {"k": k, "method": m, "cluster": c}


def target_cluster(o, steps, freq, generic):
    """weak-cluster order: its cluster.  Exam order (cluster null): the text cluster most of its real evidence items'
    steps with the order's method fall in (else their deciding steps' clusters) -- target_src says which."""
    if o.get("cluster"):
        return o["cluster"], "order"
    c = Counter(cc for i in o["why"].get("evidence", []) for _, m, cc in steps.get(i, []) if cc and m == o.get("method"))
    if c:
        return c.most_common(1)[0][0], "evidence-method"
    c = Counter((deciding(steps.get(i, []), freq, generic) or {}).get("cluster") for i in o["why"].get("evidence", []))
    c.pop(None, None)
    return (c.most_common(1)[0][0], "evidence-deciding") if c else (None, "none")



_RK = {}


def _rank_for(subject, points):
    """plan 15 D.1: {item id: rank score} for an order's knowledge points (kb_drift.rank_key), cached per point set"""
    key = (subject, tuple(sorted(points or [])))
    if key not in _RK:
        import kb_drift
        _RK[key] = kb_drift.rank_key(subject, key[1]) if key[1] else {}
    return _RK[key]


def fill(subject, mode="R", n=30, out=None, quiet=False):
    """B.1: fill n orders by retrieval.  Orders = the simulated selftest student's orders (weak-cluster, weak-point:
    the targeted side) first, then exam orders, in file order.  R = what an assembly site does: candidates are unseen
    bank items (quality >= .8, not the student's seen items, not the order's evidence, not filled earlier in this run)
    that share a knowledge point with the order and avoid its stem clusters; type, then time band, are relaxed only when
    nothing fits; the pick among them is mastery.probe_pick's head (information per minute on the student's model; a
    fresh model for exam orders).  Per fill we record the item's deciding step (see `deciding`) and whether it lies in
    the order's target cluster -- the share is the baseline S mode must beat."""
    if mode in ("V", "S"):
        return fill_gen(subject, mode, n, out, quiet)
    with tempfile.TemporaryDirectory(prefix="kborder.") as tmp:
        simulate_selftest(subject, tmp)
        so, _, _ = student("_selftest", subject, tmp, ":memory:", write=False, quiet=True)
        m, items, byid, weight, seen = M.kb_model("_selftest", subject, tmp, ":memory:")
    p = kb.KB / subject / "orders.jsonl"
    ex = [json.loads(l) for l in p.read_text().splitlines()] if p.exists() else []
    orders = (so + ex)[:n]
    steps, freq = step_index(subject)
    generic = generic_methods({i: Counter(m_ for _, m_, _ in st) for i, st in steps.items()}, len(items))
    stem = stem_clusters(subject)
    know = kb.read_knowledge(subject)
    pool = [it for it in items if (it.get("quality") or 0) >= .8 and it.get("knowledge") and it.get("time_s")
            and all(x in m.p for x in it["knowledge"])]
    used, rows = set(), []
    for o in orders:
        model = m if o["why"]["kind"] != "exam" else M.PointModel([k["id"] for k in know])
        skip = (seen if o["why"]["kind"] != "exam" else set()) | used | set(o["why"].get("evidence", []))
        base = [it for it in pool if it["id"] not in skip and set(it["knowledge"]) & set(o["knowledge"])
                and stem.get(it["id"]) not in set(o.get("avoid_stem_clusters") or [])]
        lo, hi = o["time_s"]
        tiers = [("type+time", [it for it in base if it.get("type") == o["type"] and lo - 30 <= it["time_s"] <= hi + 30]),
                 ("type", [it for it in base if it.get("type") == o["type"]]), ("knowledge", base)]
        relax, pick = "none", None
        rk = _rank_for(subject, o["knowledge"])   # plan 15 D: relevance x recency x exam nature, tie-break
        for relax, cand in tiers:
            got = M.probe_pick(model, cand, weight, 10 ** 6, (), shortlist=12, rank=rk) if cand else []
            if got:
                pick = got[0]
                break
        tc, tsrc = target_cluster(o, steps, freq, generic)
        f = {"mode": "R", "item": None, "relaxed": None, "target_cluster": tc, "target_src": tsrc}
        if pick:
            used.add(pick["id"])
            d = deciding(steps.get(pick["id"], []), freq, generic)
            f.update(item=pick["id"], relaxed=relax if relax != "type+time" else None, deciding=d, has_steps=pick["id"] in steps,
                     in_target=bool(d and tc and d["cluster"] == tc),
                     target_any_step=bool(tc and any(c == tc for _, _, c in steps.get(pick["id"], []))))
        rows.append(dict(o, fill=f))
    import jsonschema
    v = jsonschema.Draft202012Validator(json.loads((kb.KB / "schema" / "order.schema.json").read_text()))
    errs = [f"{o['id']}: {e.message[:120]}" for o in rows for e in v.iter_errors(o)]
    out = Path(out or ROOT / "run" / "orders" / f"{subject}.fill-{mode}.jsonl")
    out.parent.mkdir(parents=True, exist_ok=True)
    out.write_text("".join(json.dumps(o, ensure_ascii=False) + "\n" for o in rows))
    filled = [o for o in rows if o["fill"]["item"]]
    hit = [o for o in filled if o["fill"]["in_target"]]
    dec = {i: deciding(st, freq, generic) for i, st in steps.items()}
    reach = Counter(d["cluster"] for i, d in dec.items() if d and (byid.get(i, {}).get("quality") or 0) >= .8)
    anyc = [o for o in filled if o["fill"]["target_any_step"]]
    if not quiet:
        for kind in ("weak-cluster", "weak-point", "exam"):
            k = [o for o in rows if o["why"]["kind"] == kind]
            if k:
                kf = [o for o in k if o["fill"]["item"]]
                print(f"  {kind:12s} orders {len(k):3d} filled {len(kf):3d}  deciding step in target cluster "
                      f"{sum(o['fill']['in_target'] for o in kf):3d}  target cluster anywhere in solution "
                      f"{sum(o['fill']['target_any_step'] for o in kf):3d}")
        print(f"  relaxed: {dict(Counter(o['fill']['relaxed'] for o in filled))}; target_src: "
              f"{dict(Counter(o['fill']['target_src'] for o in rows))}; schema errors {len(errs)}")
        for e in errs[:10]:
            print("  ERR", e)
        print(f"  fills with solution steps {sum(o['fill']['has_steps'] for o in filled)}/{len(filled)}; orders whose target "
              f"cluster is the deciding step of >= 1 bank item (R could have hit it) "
              f"{sum(1 for o in rows if reach.get(o['fill']['target_cluster']))}/{len(rows)}")
        sh = len(hit) / len(filled) if filled else 0
        print(f"fill {subject} --mode {mode}: {len(filled)}/{len(rows)} filled; deciding step in target cluster "
              f"{len(hit)}/{len(filled)} = {sh:.1%} (target cluster anywhere in the solution {len(anyc)}/{len(filled)}) -> {out}")
    return rows, errs


# ---- C: fill by variant (V) and by step transform (S), through plan 13's gates ------------------------------------------
S_PROMPT = """You are a senior setter of the Beijing gaokao {zh} ({subject}) paper.  Write ONE new question by STEP
TRANSFORM: take the real question below and its solution's chain of steps, keep that chain, and rewrite the stem (new
numbers, a new context or a changed condition) so that the TARGET STEP is the one that decides the answer -- a student
who cannot do that step cannot get the answer, and the other steps are routine.

=== TARGET STEP (step cluster "{cname}") ===
In the real solution: step {tk}: {ttext}
Other steps in the same cluster, for its meaning: {examples}

=== THE REAL QUESTION (source) ===
{real}

=== ITS SOLUTION, STEP BY STEP ===
{chain}

=== RULES ===
- Keep the knowledge points ({kps}), the question type ({type}), about the same number of steps ({steps}, +-1), the
  same score per part ({scores}) and the difficulty.  The solution must contain the target step's move.
- Change the stem: new numbers AND at least one of context / function family / condition.  A copy with only the numbers
  changed is rejected -- this holds for EVERY part, part (1) included: do not reuse the real question's opener or
  first-part wording.  No figure may be required: describe everything needed in the text.
- Already written from this source (do NOT repeat these; choose a different context / condition):
{avoid}
- The answer must be exact and unique.  For a choice question give 4 options A-D with exactly one correct.
- Write in Chinese, math in LaTeX inside $...$ like a printed paper.
Return JSON only:
{{"stem": "<shared stem (for one part: the whole question without the options)>",
 "parts": [{{"stem": "<this part's own question; empty string when the question has one part>",
            "choices": ["A. ...", "B. ...", "C. ...", "D. ..."] (choice only, else []),
            "answer": "<final answer only>", "score": <points>,
            "solution_steps": ["<step 1>", "<step 2>", ...]}}],
 "target_step": {{"part": <part number>, "step": <1-based index of the target move in THAT part's solution_steps>}},
 "rubric": [{{"part": 1, "points": <points>, "step": <1-based index into THAT part's own solution_steps (numbering restarts at 1 in every part)>, "what": "<the scoring point>"}}],
 "knowledge": ["<knowledge id from the list above>", ...],
 "context": "pure|applied", "varied": "<what was changed relative to the real question>"}}
"""

SPLIT_PROMPT = """Split the solution below into steps: one step = one reasoning move (one transformation, one judgement, one
computation or one conclusion).  Keep the solution's own wording and formulas, <= 120 characters per step.
Return JSON only: {{"steps": ["<step 1>", "<step 2>", ...]}}
=== QUESTION ===
{q}
=== SOLUTION ===
{sol}"""


class Centroids:
    """text-view step clusters as bge-m3 centroids, built from the cached step vectors (kb/<subject>/emb/cache, plan 06
    K.2); assign(texts) embeds new step texts on the K.2 hosts and returns the nearest best-layer cluster per text --
    the same nearest-centroid rule kb_embed.assign_near gave the bank's noise steps."""
    def __init__(self, subject):
        import glob
        import hashlib
        import numpy as np
        self.np, self.subject = np, subject
        cache = {}
        for d in [kb.KB / subject / "emb" / "cache", Path("/workspace/study/kb") / subject / "emb" / "cache"]:
            for f in glob.glob(str(d / "*.keys.json")):
                arr = None
                for i, k in enumerate(json.loads(Path(f).read_text())):
                    if k not in cache:
                        if arr is None:
                            arr = np.load(f.replace(".keys.json", ".npy"))
                        cache[k] = arr[i]
            if len(cache) > 100000:   # a full K.2 cache (a fresh clone's cache holds only this run's new texts)
                break
        text = {}
        for ln in (kb.KB / subject / "steps.jsonl").read_text().splitlines():
            r = json.loads(ln)
            for so in r.get("solutions") or []:
                for x in so.get("steps") or []:
                    text[f"{r['item']}#s{so['i']}.{x['k']}"] = x["text"]
        sums, cnt = {}, Counter()
        for ln in (kb.KB / subject / "step_clusters.jsonl").read_text().splitlines():
            r = json.loads(ln)
            c, t = r.get("text"), text.get(r["step"])
            if not c or t is None:
                continue
            v = cache.get(hashlib.sha1(t.encode("utf-8")).hexdigest())
            if v is None:
                continue
            sums[c] = sums.get(c, 0) + v.astype(np.float32); cnt[c] += 1
        self.ids = sorted(sums)
        if not self.ids:
            raise SystemExit(f"Centroids: no cached step vectors for {subject} (run kb.py embed {subject})")
        C = np.stack([sums[c] for c in self.ids]); C /= np.linalg.norm(C, axis=1, keepdims=True) + 1e-9
        self.C = C
        self.names = {r["id"]: r["name"] for r in map(json.loads, (kb.KB / subject / "clusters.jsonl").read_text().splitlines())
                      if r["view"] == "text"}

    def assign(self, texts):
        if not texts:
            return []
        import kb_embed as E
        V = E._embed_texts(self.subject, list(texts)).astype(self.np.float32)
        V /= self.np.linalg.norm(V, axis=1, keepdims=True) + 1e-9
        return [self.ids[j] for j in (V @ self.C.T).argmax(1)]


def _gen_rows(subject, oid, mode, k, g, model, dt, bp, src_item, tc, tstep):
    """setter reply -> item rows under <subject>.gen.ord.<order>-<mode><k> (plan 13 row shape + fill provenance)"""
    import kb_generate as G
    rows = G.to_rows(subject, bp, k, g, model, dt) if bp else []
    if not bp:   # no blueprint for the source (not a bjgk item): same row shape, built here
        parts = g.get("parts") or []
        for n, p in enumerate(parts, 1):
            stem = (g.get("stem") or "").strip(); ps = (p.get("stem") or "").strip()
            stem = (ps or stem) if len(parts) > 1 else (stem + "\n" + ps).strip()
            steps = [str(x) for x in p.get("solution_steps") or []]
            rows.append({"id": "", "knowledge": [x for x in (g.get("knowledge") or []) if isinstance(x, str)],
                         "time_s": float(src_item.get("time_s") or 120), "answer": str(p.get("answer") or ""), "stem": stem,
                         "type": src_item.get("type") or "open", "choices": [str(c) for c in p.get("choices") or []],
                         "score": float(p.get("score") or 0),
                         "solutions": [{"src": "llm-checked", "model": model, "method": "setter", "text": "\n".join(steps)}],
                         "source": "generated", "year": src_item.get("year"), "region": "beijing", "tags": ["generated"],
                         "gen": {"blueprint": None, "k": k, "part": n, "parts": len(parts), "setter": model, "steps": len(steps),
                                 "rubric": [r for r in g.get("rubric") or [] if r.get("part") == n],
                                 "shared_stem": (g.get("stem") or "").strip() if len(parts) > 1 else "", "context": g.get("context"),
                                 "varied": g.get("varied"), "gen_s": round(dt, 1), "status": "generated"}})
    base = f"{subject}.gen.ord.{re.sub(r'[^A-Za-z0-9-]', '', oid.split('.ord.', 1)[1].replace('.', '-'))}-{mode.lower()}{k}"
    for n, r in enumerate(rows, 1):
        r["id"] = base if len(rows) == 1 else f"{base}.{n}"
        r["gen"].update(order_id=oid, fill_mode=mode, target_cluster=tc, status="generated")
        if mode == "S":
            r["gen"].update(transformed_from=src_item["id"], target_step=tstep)
    return rows


def _g_target(rows, sols, tc, cent, subject):
    """the S-mode extra gate: BOTH cold solvers' solutions, split into steps, must have a step in the target cluster"""
    import kb_generate as G
    import kb_verify as kv
    out, info = [], {}
    q = "\n".join(([rows[0]["gen"].get("shared_stem")] if rows[0]["gen"].get("shared_stem") else []) + [r["stem"] for r in rows])
    for m in (G.SOLVER_A, G.SOLVER_B):
        sol = "\n\n".join(str(((sols.get(r["id"]) or {}).get(m) or {}).get("solution") or "") for r in rows).strip()
        if not sol:
            out.append(f"target: {m} wrote no solution"); continue
        sp = kv.chat(kb_steps_model(), SPLIT_PROMPT.format(q=q[:3000], sol=sol[:5000]), timeout=600, tries=3)
        st = [str(x) for x in (sp.get("steps") or []) if str(x).strip()]
        cl = cent.assign(st) if st else []
        info[m] = {"steps": len(st), "hits": [i + 1 for i, c in enumerate(cl) if c == tc]}
        if tc not in cl:
            out.append(f"target: {m}'s solution ({len(st)} steps) has no step in {tc}")
    return out, info


def kb_steps_model():
    import kb_steps as KS
    return KS.STEPPER


def fill_gen(subject, mode, n=30, out=None, quiet=False, jobs=6, orders=None, fout=None):
    """C.1 (V) / C.2 (S): the same n orders as fill R (selftest student orders first, then exam orders).
    V: the plan 13 blueprint whose knowledge covers the order's point best (same type when one exists) -> one candidate
       from plan 13's setter prompt.
    S: the source = a real item (quality >= .8, verified steps) with a step in the order's target cluster, preferring
       one whose knowledge meets the order's and the order's type; the setter keeps its step chain and makes that step
       decide the answer.
    Gates, in plan 13's order, first failure ends the candidate: 1 schema, 2 dist (blueprint of the source; skipped and
    recorded when the source has none), 3 novelty, 4 cold two-solver solve; S adds 5 target: both solvers' steps hit
    the target cluster.  All rows go to kb/<subject>/generated/ord.<mode>.jsonl with status accepted / rejected:<gate>;
    accepted rows get source_rank 5, quality 0.8, generated_from = the blueprint (V) or the source item (S)."""
    import numpy as np
    import kb_blueprint as BP
    import kb_embed as E
    import kb_generate as G
    import kb_verify as kv
    from concurrent.futures import ThreadPoolExecutor
    from kb import validator
    t0 = time.time()
    if orders is None:   # Phase C: the selftest student's orders, then exam orders; Phase D passes its own (simulate_fill)
        with tempfile.TemporaryDirectory(prefix="kborder.") as tmp:
            simulate_selftest(subject, tmp)
            so, _, _ = student("_selftest", subject, tmp, ":memory:", write=False, quiet=True)
        p = kb.KB / subject / "orders.jsonl"
        ex = [json.loads(l) for l in p.read_text().splitlines()] if p.exists() else []
        orders = (so + ex)[:n]
    items = G.real_items(subject); pas = kv.passages(subject); K = G.knowledge(subject)
    bps = G.jl(kb.KB / subject / "blueprints.jsonl"); bp_of = {i: b for b in bps for i in b["from"]}
    TR = G.type_ranges(subject); V = validator("item")
    steps, freq = step_index(subject)
    generic = generic_methods({i: Counter(m_ for _, m_, _ in st) for i, st in steps.items()}, len(items))
    raw = {}
    for ln in (kb.KB / subject / "steps.jsonl").read_text().splitlines():
        r = json.loads(ln)
        if r.get("solutions"):
            raw[r["item"]] = r["solutions"][0]["steps"]
    cnames = {r["id"]: r["name"] for r in map(json.loads, (kb.KB / subject / "clusters.jsonl").read_text().splitlines()) if r["view"] == "text"}
    by_cluster = defaultdict(list)
    for iid, st in steps.items():
        for k_, _, c in st:
            if c:
                by_cluster[c].append((iid, k_))
    fout = Path(fout) if fout else G.gen_dir(subject) / f"ord.{mode}.jsonl"
    old = {r["id"] for r in G.jl(fout)}

    def plan_one(o):
        tc, tsrc = target_cluster(o, steps, freq, generic)
        oset = set(o["knowledge"])
        if mode == "V":
            cand = [b for b in bps if oset & {k for k, _ in b["knowledge"]}]
            if not cand:
                return o, None, None, tc, None, "no blueprint shares a knowledge point"
            b = max(cand, key=lambda b: (b["type"] == o["type"], sum(w for k, w in b["knowledge"] if k in oset), -abs(b["position"])))
            return o, b, None, tc, None, None
        if not tc:
            return o, None, None, tc, None, "order has no target cluster"
        cand = [(i, k_) for i, k_ in by_cluster.get(tc, []) if i in items and (items[i].get("quality") or 0) >= .8
                and i not in set(o["why"].get("evidence", [])) and i in raw]
        if not cand:
            return o, None, None, tc, None, f"no bank item has a step in {tc}"
        def rank(x):
            it = items[x[0]]; d = deciding(steps.get(x[0], []), freq, generic) or {}
            return (bool(oset & set(it.get("knowledge") or [])), it.get("type") == o["type"], d.get("cluster") == tc,
                    x[0] in bp_of, -len(raw[x[0]]))
        src, k_ = max(cand, key=rank)
        return o, bp_of.get(src), items[src], tc, k_, None

    planned = [plan_one(o) for o in orders]

    def gen_one(pl):
        o, bp, src, tc, tk, why = pl
        if why:
            return o, [], why, tc
        t1 = time.time()
        if mode == "V":   # avoid what plan 13's candidates of this blueprint already did; part (1) must differ too
            prev = [r["gen"].get("varied") or "" for r in G.jl(G.bp_file(subject, bp)) if r["gen"].get("part") == 1]
            prev.append("part (1) is not the real question's opener with new numbers (MEASURED 12-07: 3/3 first V candidates "
                        "failed novelty at 0.96-0.98 on part (1) alone) -- give part (1) its own condition or quantity")
            prompt = G.gen_prompt(subject, bp, items, pas, K, prev)
        else:
            chain = "\n".join(f"{x['k'] + 1}. {x['text']}" for x in raw[src["id"]])
            ex_ = [steps_text for steps_text in (next((y["text"] for y in raw.get(i, []) if y["k"] == kk), None)
                                                for i, kk in by_cluster[tc][:40]) if steps_text][:4]
            # MEASURED 12-07 S run: 21/28 rejected:novelty (12 vs bank, 9 vs plan 13 candidates, sim 0.915+) -> same avoid
            # list as V: plan 13's candidates of this blueprint
            prev_s = [r["gen"].get("varied") or "" for r in G.jl(G.bp_file(subject, bp)) if r["gen"].get("part") == 1] if bp else []
            # the blueprint is whole-question (all parts); g_dist counts its knowledge range, so the setter gets those
            # points, not only the source part's (MEASURED 12-07: 22/28 S rejected:dist with 1-3 points vs range (4, 17))
            kps = ", ".join(f"{k} {K.get(k, {}).get('name', '')}" for k in ([x[0] for x in (bp or {}).get("knowledge") or []] or src.get("knowledge") or []))
            bpx = bp or {"parts": 1, "steps": len(raw[src["id"]]), "rubric": [{"part": 1, "points": src.get("score") or 0}]}
            prompt = S_PROMPT.format(zh=kv.SUBJECT_ZH[subject], subject=subject, cname=cnames.get(tc, tc), tk=tk + 1,
                                     ttext=next((y["text"] for y in raw[src["id"]] if y["k"] == tk), ""), examples=" | ".join(ex_),
                                     real=G.real_text({"from": [src["id"]]}, items, pas) or (src.get("stem") or ""), chain=chain,
                                     kps=kps, type=src.get("type"), steps=bpx["steps"],
                                     avoid="\n".join(f"  * {v[:200]}" for v in prev_s) or "  (none)",
                                     scores=", ".join(f"part {r['part']}: {r.get('points')}" for r in bpx["rubric"]))
        g = kv.chat(G.SETTER, prompt, timeout=900, tries=3)
        if not g.get("parts") and not g.get("error"):   # one retry: MEASURED 12-07 smoke, the setter answered without "parts" once
            g = kv.chat(G.SETTER, prompt, timeout=900, tries=3)
        if g.get("error") or not g.get("parts"):
            return o, [], f"setter failed: {str(g.get('error') or 'no parts')[:100]}", tc
        rows = _gen_rows(subject, o["id"], mode, 1, g, G.SETTER, time.time() - t1, bp, src or {}, tc, g.get("target_step"))
        for r in rows:
            r["gen"]["blueprint"] = bp["id"] if bp else None
        return o, rows, None, tc

    with ThreadPoolExecutor(max(1, jobs)) as exr:
        made = list(exr.map(gen_one, [pl for pl in planned]))
    # gates 1 + 2
    stage = {}
    for o, rows, why, tc in made:
        if why:
            stage[o["id"]] = ("not-generated", [why]); continue
        bp = next((b for b in bps if b["id"] == rows[0]["gen"].get("blueprint")), None)
        f = G.g_schema(rows, bp, V) if bp else [x for r in rows for x in
                                                 [f"{r['id']}: schema {e.message[:100]}" for e in V.iter_errors({k: v for k, v in r.items() if k != "gen"})]
                                                 + ([f"{r['id']}: empty stem or answer"] if not r["stem"] or not r["answer"] else [])
                                                 + ([f"{r['id']}: choice needs >= 4 options and a letter answer"]
                                                    if r["type"] == "choice" and (len(r["choices"]) < 4 or not kv.norm_choice(r["answer"])) else [])]
        bad_k = [k for r in rows for k in r["knowledge"] if k not in K]
        if bad_k:
            f.append(f"knowledge not in tree: {bad_k[:3]}")
        if f:
            stage[o["id"]] = ("rejected:schema", f); continue
        if bp:
            f = G.g_dist(rows, bp, TR, K)
            if f:
                stage[o["id"]] = ("rejected:dist", f); continue
            stage[o["id"]] = ("pass2", [])
        else:
            stage[o["id"]] = ("pass2", ["dist: skipped (source has no blueprint)"])
    rows_of = {o["id"]: rows for o, rows, _, _ in made}
    # gate 3 novelty (bank + plan 13's accepted candidates + earlier accepted in this run)
    thr = json.loads((G.gen_dir(subject) / "novelty.json").read_text())["threshold"]
    todo = [i for i, v in stage.items() if v[0] == "pass2"]
    if todo:
        bank = BP.S.items(subject); bpas = BP._passages(subject)
        acc13 = [r for rows in G.candidates(subject).values() for r in rows if r["gen"].get("status") == "accepted"
                 and not r["gen"].get("order_id")]
        btxt = [BP.full_stem(x, bpas) for x in bank] + [G.full_stem(r) for r in acc13]
        ctxt = [G.full_stem(r) for i in todo for r in rows_of[i]]
        Mx = E._embed_texts(subject, btxt + ctxt).astype(np.float32)
        Mx /= np.linalg.norm(Mx, axis=1, keepdims=True) + 1e-9
        Bm, Cm = Mx[:len(btxt)], Mx[len(btxt):]
        names = [x["id"] for x in bank] + [r["id"] for r in acc13]
        sims = Cm @ Bm.T; j = 0; acc = []
        for i in todo:
            nr = len(rows_of[i]); s = sims[j:j + nr]; cv = Cm[j:j + nr]; j += nr
            best = float(s.max()); near = names[int(s.max(axis=0).argmax())]
            for r, row in zip(rows_of[i], s):
                r["gen"]["novelty"] = {"max_sim": round(float(row.max()), 4), "nearest": names[int(row.argmax())]}
            if best >= thr:
                stage[i] = ("rejected:novelty", [f"max sim {best:.3f} >= {thr} to {near}"]); continue
            if acc and float((cv @ np.array(acc).T).max()) >= thr:
                stage[i] = ("rejected:novelty", ["too close to an earlier candidate of this run"]); continue
            stage[i] = ("pass3", stage[i][1]); acc += list(cv)
    # gate 4 solve, gate 5 target (S)
    t4 = [i for i, v in stage.items() if v[0] == "pass3"]
    cent = Centroids(subject) if mode == "S" and t4 else None
    tc_of = {o["id"]: tc for o, _, _, tc in made}

    def solve(i):
        f, sols = G.g_solve(rows_of[i])
        if f:
            errs = [x for x in f if "gave no answer" in x]
            return i, ("rejected:solve-error" if errs and len(errs) == len(f) else "rejected:solve", f), sols, None
        if mode == "S":
            ft, info = _g_target(rows_of[i], sols, tc_of[i], cent, subject)
            if ft:
                return i, ("rejected:target", ft), sols, info
            return i, ("accepted", []), sols, info
        return i, ("accepted", []), sols, None
    with ThreadPoolExecutor(max(1, jobs)) as exr:
        for i, st, sols, info in exr.map(solve, t4):
            stage[i] = st
            for r in rows_of[i]:
                for m_, a in (sols.get(r["id"]) or {}).items():
                    r["gen"].setdefault("solves", {})[m_] = {"answer": a.get("answer"), "error": a.get("error")}
                if info:
                    r["gen"]["target_hits"] = info
                if st[0] == "accepted":
                    r["solutions"] = r["solutions"][:1] + [{"src": "llm-checked", "model": m_, "method": "cold solve",
                                                            "text": str((sols[r["id"]][m_] or {}).get("solution") or "")[:4000]}
                                                           for m_ in (G.SOLVER_A, G.SOLVER_B) if r["id"] in sols]
    # write
    gates = ["schema", "dist", "novelty", "solve"] + (["target"] if mode == "S" else [])
    out_rows = []
    for o, rows, why, tc in made:
        st, reasons = stage[o["id"]]
        if st in ("pass2", "pass3"):
            st = "rejected:solve-error"
        failed = st.split(":", 1)[1] if st.startswith("rejected:") else None
        if failed == "solve-error":
            failed = "solve"
        gs = {}
        for g_ in gates:
            if st == "accepted":
                gs[g_] = "pass"
            elif failed in gates:
                gs[g_] = "pass" if gates.index(g_) < gates.index(failed) else "fail" if g_ == failed else "not-run"
        if "dist: skipped (source has no blueprint)" in reasons or (st == "accepted" and not rows[0]["gen"].get("blueprint") if rows else False):
            gs["dist"] = "skipped"
        for r in rows:
            r["gen"]["status"] = st
            r["gen"]["why"] = reasons[:8]
            r["gen"]["gates"] = gs
            if st == "accepted":
                r.update(source_rank=5, answer_src="llm-checked", quality=0.8,
                         generated_from=(rows[0]["gen"].get("blueprint") if mode == "V" else rows[0]["gen"]["transformed_from"]))
                r["tags"] = sorted(set(r.get("tags", [])) | {"generated", f"fill-{mode}"})
            else:
                r["tags"] = sorted(set(r.get("tags", [])) | {"generated-rejected"})
            if r["id"] not in old:
                out_rows.append(r)
    with open(fout, "a", encoding="utf-8") as fh:
        for r in out_rows:
            fh.write(json.dumps(r, ensure_ascii=False) + "\n")
    # report
    stc = Counter(stage[o["id"]][0] for o in orders)
    gen = sum(1 for o, rows, _, _ in made if rows)
    acc = [o for o in orders if stage[o["id"]][0] == "accepted"]
    passed = {g_: 0 for g_ in gates}
    for o, rows, _, _ in made:
        if not rows:
            continue
        gs = rows[0]["gen"].get("gates") or {}
        for g_ in gates:
            passed[g_] += gs.get(g_) in ("pass", "skipped")
    bad_acc = sum(1 for o, rows, _, _ in made for r in rows if r["gen"]["status"] == "accepted"
                  and any(v not in ("pass", "skipped") for v in (r["gen"].get("gates") or {}).values()))
    if not quiet:
        for o, rows, why, tc in made:
            st, rs = stage[o["id"]]
            print(f"  {o['id']:28s} {o['why']['kind']:12s} {st:22s} " + (rows[0]['id'] if rows else "") + (f"  {rs[0][:110]}" if rs and st != 'accepted' else ""))
        print(f"fill {subject} --mode {mode}: orders {len(orders)}, generated {gen}, accepted {len(acc)}/{gen} "
              f"(not generated {stc['not-generated']}); per gate pass: " + ", ".join(f"{g_} {passed[g_]}/{gen}" for g_ in gates)
              + f"; accepted items failing a gate: {bad_acc}; {time.time() - t0:.0f} s -> {fout.relative_to(ROOT) if str(fout).startswith(str(ROOT)) else fout}")
    return made, bad_acc


# ---- D.1 the experiment: targeted (V / S fills) vs retrieved (R) probes ---------------------------------------------
def simulate_fill(subject, weak="method", fills=("R", "RV", "RVS"), runs=20, seed=1, probes=8, minutes=30, top=3,
                  jobs=8, held=1.0, slip=0.0, marks=(2, 4, 8), out=None, trace=None, use_rank=None):
    """Plan 14 D.1.  trace: a list -> one dict per asked item (arm, seed, sitting, unit, src, id, ok, top1 after) for the
    owner report (fix.archive/63); a re-run with the cached fills makes 0 model calls.  One simulated student per seed with a planted weakness, probed in 30-min sittings on the K.5
    text-view step-cluster PointModel.  Every arm runs the SAME protocol; the arms differ only in how an order is filled:
      sitting 1      the adaptive picker (mastery.probe_pick) over the bank, as kb.py simulate
      sitting k >= 2 first the orders: one per top-`top` suspected unit (P(weak) above the prior = it has wrong-answer
                     evidence) not ordered before, each filled and asked; then the picker fills the rest of the sitting
      R    order filled by retrieval: the best unseen bank item with a step in the ordered cluster (probe_pick head)
      RV   a plan 13 blueprint variant of the order (fill_gen mode V, plan 13 gates); R when no V fill was accepted
      RVS  the step transform of the order (fill_gen mode S, plan 13 gates + target-step gate); then V; then R  The model update for a probe item uses its units:
      bank / V item  the text clusters of its (source) solution-0 steps -- a variant keeps the blueprint's chain
      S item         {target cluster} only: the claim under test is that the target step DECIDES the item
    The student's answer never uses the claim: an item is wrong iff the planted method (weak=method) is among the methods
    of its solution chain (S: the source item's chain, which the setter keeps; V: the blueprint's real items) -- or, for
    weak=point, the planted knowledge point is among its knowledge ids -- with `slip` / `held` as in kb.py simulate.
    So an S item whose kept chain fails on a non-target step pins the blame on the wrong cluster: the arm pays for it.
    found(k) = after sitting k the top-ranked unit names the weakness (method: its dominant method_mix[0] is the planted
    method, as K.5; point: it is the planted point, units = knowledge points then).  Fills are cached per (mode, cluster)
    in run/orders/sim/ord.<mode>.jsonl and shared by all seeds (a re-run generates nothing new)."""
    import kb_generate as G
    if use_rank is None:   # plan 15 D: the R fill ranks its candidates by kb_drift.rank (KB_ORDER_RANK=0 -> the 14/D baseline)
        use_rank = os.environ.get("KB_ORDER_RANK", "1") != "0"
    base = kb.KB / subject
    know = kb.read_knowledge(subject); weight = M.rel_weight(know)
    sc = [json.loads(l) for l in (base / "step_clusters.jsonl").read_text().splitlines()]
    cls = {r["id"]: r for r in map(json.loads, (base / "clusters.jsonl").read_text().splitlines())}
    meth, cv = {}, {}
    for r in sc:
        if "#s0." not in r["step"]:
            continue
        meth.setdefault(r["item"], set()).add(r["method"])
        c = r.get("text_near") or r["text"]
        if c:
            cv.setdefault(r["item"], set()).add(c)
    items = [it for it in kb.read_items(subject) if (it.get("quality") or 0) >= .8 and it.get("knowledge") and it.get("time_s")
             and all(x in weight for x in it["knowledge"]) and it["id"] in meth and cv.get(it["id"])]
    byid = {it["id"]: it for it in items}
    allitems = {it["id"]: it for it in kb.read_items(subject)}
    names = {m["id"]: m["name"] for m in map(json.loads, (base / "methods.jsonl").read_text().splitlines())}
    span = {}
    for it in items:
        for m_ in meth[it["id"]]:
            span.setdefault(m_, [0, set()]); span[m_][0] += 1; span[m_][1].update(it["knowledge"])
    eligible = sorted(m_ for m_, (n_, ks) in span.items() if m_ and 20 <= n_ <= .25 * len(items) and len(ks) >= 5)
    cnt = Counter(x for it in items for x in it["knowledge"])
    points_ok = sorted(x for x, n_ in cnt.items() if n_ >= 10)
    dominant = {c: r["method_mix"][0][0] for c, r in cls.items() if r["view"] == "text" and r["best"] and r["method_mix"]}
    bps = {b["id"]: b for b in G.jl(base / "blueprints.jsonl")}
    unit = (lambda it: sorted(cv[it["id"]])) if weak == "method" else (lambda it: sorted(it["knowledge"]))
    # probe_pick and PointModel read "knowledge" as the units of an item: set it to the arm's units (kps keeps the points)
    bank = [dict(it, knowledge=unit(it), units=unit(it), meths=meth[it["id"]], kps=set(it["knowledge"]), src="bank") for it in items]
    units_all = sorted({u for it in bank for u in it["units"]})

    sim_dir = Path(out or ROOT / "run" / "orders" / "sim"); sim_dir.mkdir(parents=True, exist_ok=True)
    cache = {"V": defaultdict(list), "S": defaultdict(list)}
    status = {"V": {}, "S": {}}
    calls = Counter()

    def load(mode):
        for r in G.jl(sim_dir / f"ord.{mode}.jsonl"):
            c = r["gen"].get("target_cluster") or r["gen"]["order_id"].split(".sim.", 1)[-1]
            key = r["gen"]["order_id"]
            status[mode][key] = r["gen"]["status"]
            if r["gen"]["status"] == "accepted":
                cache[mode][key].append(r)
    for mode in ("V", "S"):
        load(mode)

    def order_for(u):
        """one order per suspected unit (a text cluster, or a knowledge point for weak=point)"""
        ev = [it for it in items if u in (cv[it["id"]] if weak == "method" else it["knowledge"])]
        ty = Counter(it.get("type") or "open" for it in ev).most_common(1)[0][0] if ev else "open"
        ts = sorted(it["time_s"] for it in ev) or [240]
        if weak == "method":
            r = cls.get(u, {})
            kp = [k for k, _ in (r.get("kp_mix") or [])[:2]]
            mm = r.get("method_mix") or []
            return {"id": f"{subject}.ord.sim.{u}", "subject": subject,
                    "why": {"kind": "weak-cluster", "cluster": u, "name": r.get("name"), "evidence": []},
                    "knowledge": kp, "method": mm[0][0] if mm else None, "cluster": u, "type": ty, "difficulty": [.3, .7],
                    "difficulty_src": "simulate", "time_s": [ts[len(ts) // 4], ts[3 * len(ts) // 4]], "avoid_stem_clusters": [], "fill": None}
        return {"id": f"{subject}.ord.sim.{u}", "subject": subject, "why": {"kind": "weak-point", "point": u, "evidence": []},
                "knowledge": [u], "method": None, "cluster": None, "type": ty, "difficulty": [.3, .7], "difficulty_src": "simulate",
                "time_s": [ts[len(ts) // 4], ts[3 * len(ts) // 4]], "avoid_stem_clusters": [], "fill": None}

    def ensure(modes, us):
        for mode in modes:
            new = [order_for(u) for u in sorted(us) if f"{subject}.ord.sim.{u}" not in status[mode]]
            if not new:
                continue
            with contextlib.redirect_stdout(io.StringIO()):
                made, bad = fill_gen(subject, mode, len(new), quiet=True, jobs=jobs, orders=new, fout=sim_dir / f"ord.{mode}.jsonl")
            for o, rows, why, tc in made:
                status[mode][o["id"]] = rows[0]["gen"]["status"] if rows else "not-generated"
                if rows:
                    calls["setter"] += 1
                    if rows[0]["gen"].get("gates", {}).get("novelty") == "pass":
                        calls["solve"] += 2 * len(rows)
                        if mode == "S" and rows[0]["gen"].get("gates", {}).get("solve") == "pass":
                            calls["split"] += 2
                if rows and rows[0]["gen"]["status"] == "accepted":
                    cache[mode][o["id"]] = rows
            print(f"    fill {mode}: {len(new)} new orders -> accepted "
                  f"{sum(1 for o, rows, _, _ in made if rows and rows[0]['gen']['status'] == 'accepted')}", flush=True)

    def gen_item(mode, rows):
        """a whole accepted candidate (all its parts) as one probe item"""
        g = rows[0]["gen"]
        if mode == "S":
            src = g.get("transformed_from")
            ms = meth.get(src) or set()
            kps = set(allitems.get(src, {}).get("knowledge") or []) | {k for r in rows for k in r["knowledge"]}
            u = [g["target_cluster"]] if weak == "method" else sorted({k for r in rows for k in r["knowledge"]})
        else:
            b = bps.get(g.get("blueprint")) or {}
            ms = set().union(*[meth.get(i, set()) for i in b.get("from", [])]) if b.get("from") else set()
            kps = {k for r in rows for k in r["knowledge"]}
            u = sorted(set().union(*[cv.get(i, set()) for i in b.get("from", [])])) if weak == "method" else sorted(kps)
        u = [x for x in u if x in set(units_all)]
        if not u or not ms:
            return None
        return {"id": rows[0]["id"].rsplit(".", 1)[0] if len(rows) > 1 else rows[0]["id"], "time_s": sum(r["time_s"] for r in rows),
                "knowledge": u, "units": u, "meths": ms, "kps": kps, "quality": 0.8, "src": mode, "type": rows[0]["type"]}

    plan = []
    for s in range(seed, seed + runs):
        rnd = random.Random(s)
        plan.append(rnd.choice(eligible) if weak == "method" else rnd.choice(points_ok))
    arms = {}
    k_i = lambda x: x["k_i"]   # noqa: E731 -- seed index of a student state, for the trace
    for arm in fills:
        modes = [m_ for m_ in ("V", "S") if m_ in arm]
        st = []
        for k_, target in enumerate(plan):
            st.append({"k_i": k_, "model": M.PointModel(units_all), "seen": set(), "rnd": random.Random((seed + k_) * 7919 + 1),
                       "found": None, "asked": 0, "wrong": 0, "gen_asked": 0, "ordered": set(), "target": target})
        for k in range(1, probes + 1):
            # orders: from sitting 2 on, each seed's top-`top` suspected units (P(weak) above the prior, i.e. with wrong-answer
            # evidence) not ordered before; every arm orders the same way, the arms differ only in how an order is filled
            want = set()
            for x in st:
                x["new"] = []
                if k == 1:
                    continue
                sus = [u for u in sorted(units_all, key=lambda u: (-x["model"].p[u], u))
                       if x["model"].p[u] > M.PointModel.PRIOR + 1e-6 and u not in x["ordered"]][:top]
                x["ordered"].update(sus); x["new"] = sus; want.update(sus)
            if modes and want:
                print(f"  {arm} sitting {k}: {len(want)} suspected units to order", flush=True)
                ensure(modes, want)
            for x in st:
                if x["found"] is not None and k > max(marks):
                    continue
                left = minutes * 60
                # 1) the orders of this sitting: RVS -> S fill, else V fill, else R; RV -> V, else R; R -> R.  R = the best
                #    unseen bank item whose solution has a step in the ordered cluster (probe_pick head among those)
                for u in x["new"]:
                    it = None
                    for m_ in [m for m in ("S", "V") if m in modes]:   # RVS: S first, V when S has no accepted fill
                        if it is None:
                            rows = cache[m_].get(f"{subject}.ord.sim.{u}")
                            gi = gen_item(m_, rows) if rows else None
                            if gi and gi["id"] not in x["seen"] and gi["time_s"] <= left:
                                it = gi
                    if it is None:
                        cand = [b for b in bank if u in b["units"] and b["id"] not in x["seen"] and b["time_s"] <= left]
                        rk = _rank_for(subject, order_for(u)["knowledge"]) if use_rank else None
                        got = M.probe_pick(x["model"], cand, {}, left / 60, x["seen"], rank=rk) if cand else []
                        it = got[0] if got else None
                    if it is None:
                        continue
                    left -= it["time_s"]
                    bad = (x["target"] in it["meths"]) if weak == "method" else (x["target"] in it["kps"])
                    ok = x["rnd"].random() < (slip if bad else held)
                    x["model"].update(it["units"], None, ok); x["seen"].add(it["id"])
                    x["asked"] += 1; x["wrong"] += not ok; x["gen_asked"] += it["src"] != "bank"; x["order_asked"] = x.get("order_asked", 0) + 1
                    if trace is not None:
                        trace.append({"arm": arm, "seed": seed + k_i(x), "sitting": k, "order": u, "src": it["src"], "id": it["id"],
                                      "units": list(it["units"]), "bad": bad, "ok": ok, "target": x["target"]})
                # 2) the rest of the sitting: the adaptive picker over the bank, as in kb.py simulate
                pool = bank
                while True:
                    pick = M.probe_pick(x["model"], pool, {}, left / 60, x["seen"])
                    if not pick:
                        break
                    it = pick[0]; left -= it["time_s"]
                    bad = (x["target"] in it["meths"]) if weak == "method" else (x["target"] in it["kps"])
                    ok = x["rnd"].random() < (slip if bad else held)
                    x["model"].update(it["units"], None, ok); x["seen"].add(it["id"])
                    x["asked"] += 1; x["wrong"] += not ok; x["gen_asked"] += it["src"] != "bank"
                top1 = max(units_all, key=lambda u: (x["model"].p[u], u))
                hit = dominant.get(top1) == x["target"] if weak == "method" else top1 == x["target"]
                if trace is not None:
                    trace.append({"arm": arm, "seed": seed + k_i(x), "sitting": k, "top1": top1, "p": round(x["model"].p[top1], 3),
                                  "dominant": dominant.get(top1), "hit": hit, "asked": x["asked"], "wrong": x["wrong"]})
                if x["found"] is None and hit:
                    x["found"] = k
        arms[arm] = st
    # table
    print(f"\nD.1 simulate {subject} --weak {weak}: {len(items)} bank items, units = "
          f"{'text step clusters' if weak == 'method' else 'knowledge points'} ({len(units_all)}), {runs} seeds, "
          f"{minutes:g}-min sittings, top-{top} suspected units ordered per sitting, student held {held} / weak {slip}")
    print("  planted: " + ", ".join((names.get(t_, t_) if weak == "method" else t_) for t_ in plan))
    gen_acc = {m_: sum(1 for v in status[m_].values() if v == "accepted") for m_ in ("V", "S")}
    gen_all = {m_: len(status[m_]) for m_ in ("V", "S")}
    hdr = "  arm   " + "".join(f"found<={m_:<3d}" for m_ in marks) + " items asked  order items  generated asked  wrong seen"
    print(hdr)
    res = {}
    for arm, st in arms.items():
        f = [x["found"] for x in st]
        res[arm] = {m_: sum(1 for v in f if v is not None and v <= m_) for m_ in marks}
        print(f"  {arm:5s} " + "".join(f"{res[arm][m_]:>2d}/{runs:<8d}" for m_ in marks) +
              f" {sum(x['asked'] for x in st):>11d} {sum(x.get('order_asked', 0) for x in st):>12d} {sum(x['gen_asked'] for x in st):>16d} {sum(x['wrong'] for x in st):>11d}")
        print(f"        found at sitting: {f}")
    print(f"  fills (orders over all arms/seeds): V accepted {gen_acc['V']}/{gen_all['V']}, S accepted {gen_acc['S']}/{gen_all['S']}; "
          f"model calls this run ~ setter {calls['setter']}, solve {calls['solve']}, split {calls['split']} (+ judge on non-letter answers)")
    for arm in fills:
        if arm != "R":
            found = res[arm][max(marks)]
            n_gen = sum(gen_acc[m_] for m_ in ("V", "S") if m_ in arm)
            print(f"  {arm}: accepted generated items per weakness found (<= {max(marks)}): "
                  f"{n_gen / found:.1f}" if found else f"  {arm}: no weakness found")
    d = res.get("RVS", {}).get(2, 0) - res.get("R", {}).get(2, 0)
    if weak == "method" and "RVS" in res and "R" in res:
        print(f"  RVS - R at 2 sittings: {d:+d}/{runs} -> " + ("PASS (>= 4)" if d >= 4 else "FAIL (< 4)"))
    return res, d


# ---- check: schema + exam coverage + simulated selftest student -----------------------------------------------------
def simulate_selftest(subject, repo, seed=14):
    """write a seeded weak student's answers as event rows under <repo>/events/_selftest/ (a scratch dir)."""
    know = kb.read_knowledge(subject)
    weight = M.rel_weight(know)
    items = [it for it in kb.read_items(subject) if (it.get("quality") or 0) >= .8 and it.get("knowledge") and it.get("time_s")
             and all(x in weight for x in it["knowledge"])]
    meth = item_methods(subject)
    generic = generic_methods(meth, len(kb.read_items(subject)))
    span = defaultdict(lambda: [0, set()])
    for it in items:
        for mth in meth.get(it["id"], {}):
            if mth not in generic:
                span[mth][0] += 1
                span[mth][1].update(it["knowledge"])
    rnd = random.Random(seed)
    meths = sorted(mm for mm, (n, ks) in span.items() if n >= 20 and len(ks) >= 5)
    pts = sorted({x for it in items for x in it["knowledge"]})
    cnt = Counter(x for it in items for x in it["knowledge"])
    weak_m = rnd.choice(meths)
    weak_p = rnd.choice([x for x in pts if cnt[x] >= 10])
    bad = lambda it: weak_p in it["knowledge"] or weak_m in meth.get(it["id"], {})   # noqa: E731
    model = M.PointModel([k["id"] for k in know])
    seen, rows, t = set(), [], 0
    def ans(it, sess):
        nonlocal t
        ok = not bad(it)
        model.update(it["knowledge"], it.get("difficulty"), ok)
        seen.add(it["id"])
        t += 1
        rows.append({"id": f"sim-{seed}-{t:04d}", "ts": f"2026-12-07T10:{t // 60:02d}:{t % 60:02d}.000Z", "user": "_selftest",
                     "device": "DSIMKBORDER", "session": sess, "page": "kb_order.py", "seq": t, "deck": f"kb_{subject}",
                     "form": "card", "card": it["id"], "mode": "quiz", "event": "answer", "outcome": "right" if ok else "wrong"})
    for s in range(2):
        left = 30 * 60
        while True:
            pick = M.probe_pick(model, items, weight, left / 60, seen)
            if not pick:
                break
            left -= pick[0]["time_s"]
            ans(pick[0], f"SSIMPROBE{s}")
    for it in sorted((it for it in items if weak_m in meth.get(it["id"], {}) and it["id"] not in seen), key=lambda it: it["time_s"])[:4]:
        ans(it, "SSIMMETHOD")
    d = Path(repo) / "events" / "_selftest"
    d.mkdir(parents=True, exist_ok=True)
    (d / "kb_order-sim.jsonl").write_text("".join(json.dumps(r) + "\n" for r in rows))
    return weak_p, weak_m, rows


def check(subject, quiet=False):
    import jsonschema
    v = jsonschema.Draft202012Validator(json.loads((kb.KB / "schema" / "order.schema.json").read_text()))
    errs = []
    p = kb.KB / subject / "orders.jsonl"
    ex = [json.loads(l) for l in p.read_text().splitlines()] if p.exists() else []
    if not ex:
        errs.append(f"no exam orders in {p} (run: kb_order.py exam {subject})")
    know = kb.read_knowledge(subject)
    par = {k["id"]: k.get("parent") for k in know}
    weighted = [k["id"] for k in know if (k.get("weight") or 0) > 0]
    have = {o["knowledge"][0] for o in ex if o["why"]["kind"] == "exam"}

    def anc(x):
        while x:
            yield x
            x = par.get(x)
    covered = {a for x in have for a in anc(x)}
    direct = [x for x in weighted if x in have]
    via = [x for x in weighted if x not in have and x in covered]
    miss = [x for x in weighted if x not in covered]
    for x in miss:
        errs.append(f"exam weight {x} > 0 has no exam order (nor any descendant)")
    with tempfile.TemporaryDirectory(prefix="kborder.") as tmp:
        weak_p, weak_m, rows = simulate_selftest(subject, tmp)
        so, wp, wc = student("_selftest", subject, tmp, ":memory:", write=True, quiet=True)
    for o in ex + so:
        for e in v.iter_errors(o):
            errs.append(f"{o.get('id')}: {e.message[:140]}")
    ids = [o["id"] for o in ex + so]
    for i, n in Counter(ids).items():
        if n > 1:
            errs.append(f"duplicate order id {i}")
    kids = {o["why"].get("point") for o in so if o["why"]["kind"] == "weak-point"}
    cids = {o["why"].get("cluster") for o in so if o["why"]["kind"] == "weak-cluster"}
    no_p = [x for x in wp if x not in kids]
    no_c = [r["cluster"] for r in wc if r["cluster"] not in cids]
    if not wp:
        errs.append("selftest student has no weak point (simulation did not expose one)")
    if not wc:
        errs.append("selftest student has no weak cluster (simulation did not expose one)")
    errs += [f"selftest weak point {x} has no order" for x in no_p] + [f"selftest weak cluster {c} has no order" for c in no_c]
    names = {m["id"]: m["name_en"] for m in map(json.loads, (kb.KB / subject / "methods.jsonl").read_text().splitlines())}
    if not quiet:
        tc = Counter(o["type"] for o in ex)
        print(f"check {subject}: exam orders {len(ex)} over {len(have)} points; points with exam weight > 0: {len(weighted)} "
              f"= {len(direct)} with own orders + {len(via)} parents covered by descendants + {len(miss)} missing")
        print(f"  exam type mix {dict(tc)}; difficulty bands {dict(Counter(tuple(o['difficulty']) for o in ex))}")
        print(f"  selftest (simulated, scratch events): planted weak point {weak_p}, weak method {weak_m} "
              f"({names.get(weak_m, '?')}); {len(rows)} answers, {sum(r['outcome'] == 'wrong' for r in rows)} wrong")
        print(f"  weak points {len(wp)}: {wp[:6]} -> orders {len(kids)}; planted point named: {weak_p in wp}")
        print(f"  weak clusters {len(wc)}: {[(r['cluster'], r['name']) for r in wc][:4]} -> orders {len(cids)}")
        print(f"  student orders {len(so)}; schema errors {sum(1 for e in errs if e.split(':')[0] in set(ids))}")
        for e in errs[:20]:
            print("  ERR", e)
        print(f"kb_order check {subject}: {len(errs)} problem(s)")
    return errs


if __name__ == "__main__":
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("cmd", choices=["exam", "student", "check", "fill"])
    ap.add_argument("--mode", default="R", choices=["R", "V", "S"])
    ap.add_argument("--n", type=int, default=30)
    ap.add_argument("--out")
    ap.add_argument("subject_pos", nargs="?")
    ap.add_argument("--subject")
    ap.add_argument("--user")
    ap.add_argument("--repo", default=M.REPO)
    ap.add_argument("--db")
    a = ap.parse_args()
    subj = a.subject or a.subject_pos
    if not subj:
        ap.error("subject is required")
    if a.cmd == "exam":
        exam(subj)
    elif a.cmd == "student":
        if not a.user:
            ap.error("--user is required")
        student(a.user, subj, a.repo, a.db)
    elif a.cmd == "fill":
        _, e = fill(subj, a.mode, a.n, a.out)
        sys.exit(1 if e else 0)
    else:
        sys.exit(1 if check(subj) else 0)
