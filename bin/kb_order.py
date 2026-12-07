#!/usr/bin/env python3
"""kb_order -- plan 14 (question setting, targeted and dynamic): the QUESTION ORDER says WHAT to ask before HOW.

    python3 bin/kb_order.py exam    <subject>                         # A.1 exam orders -> kb/<subject>/orders.jsonl
    python3 bin/kb_order.py student --user U --subject S [--repo R]   # A.2 student orders -> <repo>/orders/<U>/<S>.jsonl
    python3 bin/kb_order.py check   <subject>                         # A test tool (schema, exam coverage, selftest student)
    python3 bin/kb_order.py fill    <subject> --mode R [--n 30]       # B.1 fill orders by retrieval (the zujuan baseline)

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
import math
import random
import re
import sys
import tempfile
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


def fill(subject, mode="R", n=30, out=None, quiet=False):
    """B.1: fill n orders by retrieval.  Orders = the simulated selftest student's orders (weak-cluster, weak-point:
    the targeted side) first, then exam orders, in file order.  R = what an assembly site does: candidates are unseen
    bank items (quality >= .8, not the student's seen items, not the order's evidence, not filled earlier in this run)
    that share a knowledge point with the order and avoid its stem clusters; type, then time band, are relaxed only when
    nothing fits; the pick among them is mastery.probe_pick's head (information per minute on the student's model; a
    fresh model for exam orders).  Per fill we record the item's deciding step (see `deciding`) and whether it lies in
    the order's target cluster -- the share is the baseline S mode must beat."""
    if mode != "R":
        raise SystemExit(f"fill --mode {mode}: Phase C (V / S) is not built yet")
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
        for relax, cand in tiers:
            got = M.probe_pick(model, cand, weight, 10 ** 6, (), shortlist=12) if cand else []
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
