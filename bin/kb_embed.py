"""kb_embed -- plan 06 K.2 embed + K.3 cluster.  Runs in the K venv (torch-cpu, transformers, evoc, datamapplot):
kb.py execs it there.  See bin/kb_steps.py for the file layout and the two views.

K.2: bge-m3 (CLS pooling, L2) over every step's text and every item stem, BATCHED on an ODSP box over ssh (orch 16:08Z:
not on c16; KB_EMBED_HOSTS, default c08; bin/kb_bge_worker.py there), content-addressed cache in emb/cache/ (resumable).
K.3: EVoC through EAEval NSA/clustering.py ClusterPipeline (the shared-kNN fit + datamapplot render), three views:
  text = bge-m3 step vectors, code = compact ids (M<n>K<n>, cp-encoder style) as TF-IDF vectors, stem = bge-m3 stems."""
import hashlib
import json
import math
import os
import sys
import time
from collections import Counter, defaultdict
from pathlib import Path

import numpy as np

sys.path.insert(0, str(Path(__file__).resolve().parent))
import kb_steps as S  # noqa: E402

KB = S.KB
THREADS = int(os.environ.get("KB_THREADS", "16"))
BATCH = int(os.environ.get("KB_BATCH", "32"))
CHUNK = 512


# orch ruling 17:29Z (hitl 164c9d): c06 + cj01 + cj03 + cj04, one shard per box, venv + bge-m3 under /workspace/kbk;
# NOT c16 (load ~110), c08 / c07 (OCR), cj02 (PFT lserver).  host[:threads]
HOSTS = [h for h in os.environ.get("KB_EMBED_HOSTS", "c06:30,cj01:15,cj03:15,cj04:15").split(",") if h]
REMOTE_PY = os.environ.get("KB_EMBED_PY", "/workspace/kbk/venv/bin/python")   # torch-cpu + transformers
REMOTE_W = "/workspace/kbk/kb_bge_worker.py"
JOB = int(os.environ.get("KB_EMBED_JOB", "1024"))


def _cache_dir(subject):
    d = KB / subject / "emb" / "cache"; d.mkdir(parents=True, exist_ok=True); return d


def _key(t):
    return hashlib.sha1(t.encode("utf-8")).hexdigest()


def _remote(host, texts):
    import subprocess
    host, _, th = host.partition(":")
    r = subprocess.run(["ssh", "-o", "BatchMode=yes", "-o", "ConnectTimeout=60", "-o", "ServerAliveInterval=30", host, f"KB_THREADS={th or THREADS} {REMOTE_PY} {REMOTE_W}"],
                       input=json.dumps(texts, ensure_ascii=False).encode(), capture_output=True, timeout=7200)
    if r.returncode:
        raise RuntimeError(f"{host}: {r.stderr.decode()[-300:]}")
    import io
    return np.load(io.BytesIO(r.stdout))


def _embed_texts(subject, texts):
    """content-addressed: one .npy per JOB of new unique texts in emb/cache/ (+ keys.jsonl); only unseen texts are sent;
    sharded by text hash over KB_EMBED_HOSTS (weighted by threads), one job in flight per host"""
    from concurrent.futures import ThreadPoolExecutor
    cache = _cache_dir(subject); have = {}
    for f in sorted(cache.glob("*.keys.json")):
        keys = json.loads(f.read_text()); arr = np.load(f.with_name(f.name.replace(".keys.json", ".npy")))
        have.update({k: (f.name, i) for i, k in enumerate(keys)}); have.setdefault("__arr__" + f.name, arr)
    uniq = sorted({t for t in texts if _key(t) not in have}, key=_key)
    import subprocess
    for h in HOSTS:   # ship the worker (same file as this checkout's bin/kb_bge_worker.py)
        for attempt in range(5):   # MEASURED 17:4xZ: cj01 ssh drops a connection now and then
            if subprocess.run(["scp", "-q", "-o", "ConnectTimeout=30", str(Path(__file__).with_name("kb_bge_worker.py")),
                               f"{h.partition(':')[0]}:{REMOTE_W}"], timeout=120).returncode == 0:
                break
            time.sleep(10)
        else:
            raise SystemExit(f"cannot reach {h}")
    # shard by step-text hash: text t -> host int(sha1(t)) % len(HOSTS), weighted by threads (each text embedded once);
    # each shard goes as JOB-sized jobs, one job in flight per host
    wts = [int(h.partition(":")[2] or THREADS) for h in HOSTS]; cum = np.cumsum(wts) / sum(wts)
    shard = {h: [] for h in HOSTS}
    for t in uniq:
        shard[HOSTS[int(np.searchsorted(cum, (int(_key(t)[:8], 16) / 0xFFFFFFFF), side="right").clip(0, len(HOSTS) - 1))]].append(t)
    print(f"  {len(texts)} texts, {len(set(texts))} unique, {len(uniq)} new; shards " +
          ", ".join(f"{h}={len(v)}" for h, v in shard.items()), flush=True)
    t0 = time.time(); done = {h: 0 for h in HOSTS}; lock = __import__("threading").Lock()

    def run(host):
        part_all = shard[host]
        for j in range(0, len(part_all), JOB):
            part = part_all[j:j + JOB]; t1 = time.time()
            for attempt in range(12):   # MEASURED 17:5xZ: "banner exchange" timeouts from c16 (load ~110) every few jobs
                try:
                    arr = _remote(host, part); break
                except Exception as e:  # noqa: BLE001
                    print(f"  {host} job {j // JOB} failed ({str(e)[:200]}); retry", flush=True); time.sleep(10 + 10 * attempt)
            else:
                raise SystemExit(f"{host} job {j // JOB} failed 12x")
            assert arr.shape == (len(part), 1024), (host, arr.shape)
            name = f"{_key(''.join(part))[:16]}"
            np.save(cache / f"{name}.npy", arr); (cache / f"{name}.keys.json").write_text(json.dumps([_key(t) for t in part]))
            with lock:
                done[host] += len(part)
                print(f"  {host}: {done[host]}/{len(part_all)}  job {len(part) / (time.time() - t1):.1f}/s;  all "
                      f"{sum(done.values())}/{len(uniq)} {sum(done.values()) / (time.time() - t0):.1f}/s", flush=True)

    from concurrent.futures import ThreadPoolExecutor as _TP
    with _TP(len(HOSTS)) as ex:
        list(ex.map(run, HOSTS))
    # assemble
    arrs, have = {}, {}
    for f in sorted(cache.glob("*.keys.json")):
        n = f.name.replace(".keys.json", ".npy"); arrs[n] = np.load(cache / n)
        have.update({k: (n, i) for i, k in enumerate(json.loads(f.read_text()))})
    miss = {_key(t) for t in texts} - set(have)
    assert not miss, f"{len(miss)} texts without a vector after merge"
    print(f"  merged: {len({_key(t) for t in texts})} unique texts = {len({_key(t) for t in texts} & set(have))} vectors (row count verified)", flush=True)
    return np.vstack([arrs[have[_key(t)][0]][have[_key(t)][1]] for t in texts]) if texts else np.zeros((0, 1024), np.float16)


def embed(subject):
    flat, rows, its = S.flat_steps(subject)
    emb = KB / subject / "emb"; emb.mkdir(exist_ok=True)
    gi = KB / subject / ".gitignore"
    if "emb/" not in (gi.read_text() if gi.exists() else ""):
        gi.write_text((gi.read_text() if gi.exists() else "") + "emb/\n")
    stems = sorted(rows)
    stxt = [x["text"] for x in flat]
    qtxt = ["\n".join([its[i].get("stem") or ""] + list(its[i].get("choices") or []))[:1200] for i in stems]
    print(f"K.2 {subject}: {len(stxt)} steps, {len(qtxt)} stems, bge-m3 on {HOSTS} (threads {THREADS})", flush=True)
    t0 = time.time()
    a = _embed_texts(subject, stxt); b = _embed_texts(subject, qtxt)
    np.save(emb / "steps.npy", a); np.save(emb / "stems.npy", b)
    with open(emb / "index.jsonl", "w", encoding="utf-8") as fh:
        for x in flat:
            fh.write(json.dumps({"kind": "step", "id": x["step"]}, ensure_ascii=False) + "\n")
        for i in stems:
            fh.write(json.dumps({"kind": "stem", "id": i}, ensure_ascii=False) + "\n")
    print(f"K.2 {subject}: steps {a.shape} stems {b.shape} in {(time.time() - t0) / 60:.1f} min -> {emb}", flush=True)
    return 0


# ---- the compact-id view (cp-encoder style) ---------------------------------------------------------------------------
def codes(flat):
    """Huffman-style ids: the most frequent method is M1, the most frequent kp K1 (cp-encoder.ts: frequent entities get
    short ids).  A step's tokens: its method, method+each kp, and the transition from the previous step's method."""
    mc = Counter(x["method"] for x in flat if x["method"]); kc = Counter(a for x in flat for a, _ in x["kp"])
    mid = {m: f"M{i + 1}" for i, (m, _) in enumerate(mc.most_common())}
    kid = {k: f"K{i + 1}" for i, (k, _) in enumerate(kc.most_common())}
    seqs, toks = [], []
    for x in flat:
        m = mid.get(x["method"], "M0"); p = mid.get(x["prev_method"], "^")
        ks = [kid[a] for a, _ in sorted(x["kp"], key=lambda t: -t[1])]
        seqs.append(m + "".join(ks))
        toks.append([m, f"{p}>{m}"] + [m + k for k in ks] + ks)
    vocab = {t: i for i, t in enumerate(sorted({t for ts in toks for t in ts}))}
    df = Counter(t for ts in toks for t in set(ts)); n = len(toks)
    X = np.zeros((n, len(vocab)), np.float32)
    w = {"M": 2.0}   # the method token weighs double: this view is about HOW, the text view also sees WHAT
    for r, ts in enumerate(toks):
        for t in ts:
            X[r, vocab[t]] += math.log(1 + n / df[t]) * (w["M"] if t.startswith("M") and ">" not in t and "K" not in t else 1.0)
    X /= np.linalg.norm(X, axis=1, keepdims=True) + 1e-9
    return X, seqs, {"method": mid, "kp": kid}


# ---- K.3 cluster ------------------------------------------------------------------------------------------------------
def _fit(vecs, df, cache, seed=42):
    sys.path.insert(0, S.EAEVAL)
    from NSA.clustering import ClusterPipeline   # the EAEval pipeline (plan 12 there): shared kNN -> EVoC layers + 2D layout
    p = ClusterPipeline(cache_dir=str(cache))
    p = p._next("embedded"); p._df = df.reset_index(drop=True); p._embeddings = vecs.astype(np.float32); p._embedding_col = "text"
    f = p.fit(n_neighbors=15, min_samples=5, base_min_cluster_size=8, random_state=seed)
    layers = sorted(c for c in f._df.columns if c.startswith("cat_"))
    return f, layers


def _persistence(labels, vecs):
    """per cluster: mean cosine to the centroid (tightness) -- EVoC returns persistence per LAYER, not per cluster"""
    out = {}
    for c in set(labels) - {-1}:
        v = vecs[labels == c].astype(np.float32); cen = v.mean(0); cen /= np.linalg.norm(cen) + 1e-9
        out[c] = float((v @ cen).mean())
    return out


def _name(view, members, vocab_m, leafname, subject="math"):
    sys.path.insert(0, str(S.ROOT / "bin")); import kb_verify as V  # noqa: E402
    if view == "stem":
        ex = "\n".join(f"- {x['text'][:150]}" for x in members[:10])
        q = (f"These are high-school {subject} question stems from ONE cluster.  Name the question type / tested content they share "
             "in a Chinese phrase of <= 12 characters (specific to the knowledge module, no concrete numbers).  "
             "Output JSON only: {\"name\":\"...\"}\n" + ex)
    else:
        ex = "\n".join(f"- [{vocab_m.get(x['method'], {}).get('name', '?')}] {x['text'][:120]}" for x in members[:10])
        q = (f"These are high-school {subject} solution steps from ONE cluster ([...] = the step's method).  Name the reasoning "
             "move or knowledge they share in a Chinese phrase of <= 12 characters (no concrete numbers).  "
             "Output JSON only: {\"name\":\"...\"}\n" + ex)
    r = V.chat(S.NAMER, q, tries=3)
    return (r.get("name") or "").strip()[:24]


def cluster(subject, check=False):
    import pandas as pd
    flat, rows, its = S.flat_steps(subject)
    emb = KB / subject / "emb"
    out_c = KB / subject / "clusters.jsonl"; out_s = KB / subject / "step_clusters.jsonl"
    if check:
        return check_clusters(subject, flat)
    idx = [json.loads(l) for l in (emb / "index.jsonl").read_text().splitlines()]
    sid = [r["id"] for r in idx if r["kind"] == "step"]; qid = [r["id"] for r in idx if r["kind"] == "stem"]
    assert sid == [x["step"] for x in flat], "emb/index.jsonl is stale: run kb.py embed first"
    A = np.load(emb / "steps.npy"); B = np.load(emb / "stems.npy")
    X, seqs, ids = codes(flat)
    vocab_m = {m["id"]: m for m in S.methods(subject)}
    leafname = {x["id"]: x["name"] for x in S.leaves(subject)}
    df = pd.DataFrame({"step": [x["step"] for x in flat], "item": [x["item"] for x in flat], "text": [x["text"] for x in flat],
                       "method": [vocab_m.get(x["method"], {}).get("name", "") for x in flat],
                       "kp": [" ".join(leafname.get(a, a) for a, _ in x["kp"]) for x in flat], "code": seqs,
                       "question": [(its[x["item"]].get("stem") or "")[:160] for x in flat]})
    cache = KB / subject / "emb" / "cluster_cache"
    views = {}
    for view, vecs, frame in (("text", A, df), ("code", X, df),
                              ("stem", B, pd.DataFrame({"item": qid, "text": [(its[i].get("stem") or "")[:200] for i in qid]}))):
        t0 = time.time()
        f, layers = _fit(vecs, frame, cache)
        L = np.vstack([f._df[c].replace("Unlabelled", "-1").astype(int).values for c in layers])
        # best layer = cluster count closest to sqrt(n/2) (the usual k rule of thumb).  MEASURED 18:5xZ on math: "most
        # points labelled" picked the coarsest layer (steps 4 clusters, useless for a weakness); layers were steps
        # 3021/688/271/83/26/11/4 clusters, stems 103/33/14 -> this rule picks 271 (median 150 steps) and 33.
        k0 = math.sqrt(len(vecs) / 2)
        best = int(np.argmin([abs(math.log(max(1, len(set(l)) - (1 if -1 in l else 0)) / k0)) for l in L]))
        views[view] = (f, L, best, vecs)
        print(f"K.3 {view}: {vecs.shape} -> {len(layers)} layers, best layer {best}: "
              f"{len(set(L[best])) - (1 if -1 in L[best] else 0)} clusters, noise {(L[best] == -1).mean():.1%} ({time.time() - t0:.0f}s)", flush=True)
    rows_c = []
    from concurrent.futures import ThreadPoolExecutor
    jobs = []
    for view, (f, L, best, vecs) in views.items():
        members_of = flat if view != "stem" else [{"step": i, "text": (its[i].get("stem") or "")[:160], "method": None, "kp": [[a, 1.0] for a in its[i].get("knowledge") or []]} for i in qid]
        for li, lab in enumerate(L):
            pers = _persistence(lab, vecs)
            for c in sorted(set(lab) - {-1}):
                mem = [members_of[j] for j in np.where(lab == c)[0]]
                kpm = Counter(a for x in mem for a, _ in x["kp"]); mm = Counter(x["method"] for x in mem if x["method"])
                rows_c.append({"id": f"{subject}.C.{view}.{li}.{c}", "view": view, "layer": li, "best": li == best,
                               "size": len(mem), "persistence": round(pers[c], 4), "name": None,
                               "kp_mix": [[k, round(v / len(mem), 3)] for k, v in kpm.most_common(5)],
                               "method_mix": [[k, round(v / len(mem), 3)] for k, v in mm.most_common(5)],
                               "sample": [x["step"] for x in mem[:5]], "_mem": mem})
    # names: the best layer of each view (and every cluster of size >= 30 on the other layers)
    todo = [r for r in rows_c if r["best"] or r["size"] >= 30]
    with ThreadPoolExecutor(8) as ex:
        for r, nm in zip(todo, ex.map(lambda r: _name(r["view"], r["_mem"], vocab_m, leafname, subject), todo)):
            r["name"] = nm
    for r in rows_c:
        if not r["name"]:   # small non-best clusters: the method+kp label (deterministic, no LLM)
            m = vocab_m.get((r["method_mix"] or [[None]])[0][0], {}).get("name", ""); k = leafname.get((r["kp_mix"] or [[None]])[0][0], "")
            r["name"] = f"{m}·{k}".strip("·") or "未命名"
    with open(out_c, "w", encoding="utf-8") as fh:
        for r in rows_c:
            fh.write(json.dumps({k: v for k, v in r.items() if k != "_mem"}, ensure_ascii=False) + "\n")
    # write the cluster back onto steps (best layer per view; stem view via the step's item)
    lab = {v: views[v][1][views[v][2]] for v in views}
    best_layer = {v: views[v][2] for v in views}
    stem_of = dict(zip(qid, lab["stem"]))
    with open(out_s, "w", encoding="utf-8") as fh:
        for j, x in enumerate(flat):
            fh.write(json.dumps({"step": x["step"], "item": x["item"], "method": x["method"], "kp": [a for a, _ in x["kp"]],
                                 "code": seqs[j],
                                 "text": f"{subject}.C.text.{best_layer['text']}.{lab['text'][j]}" if lab["text"][j] != -1 else None,
                                 "code_cluster": f"{subject}.C.code.{best_layer['code']}.{lab['code'][j]}" if lab["code"][j] != -1 else None,
                                 "stem": f"{subject}.C.stem.{best_layer['stem']}.{stem_of[x['item']]}" if stem_of.get(x["item"], -1) != -1 else None},
                                ensure_ascii=False) + "\n")
    (emb / "codes.json").write_text(json.dumps(ids, ensure_ascii=False))
    assign_near(subject)
    render(subject, views["text"][0], flat, lab["text"], rows_c)
    side_by_side(subject)
    return check_clusters(subject, flat)


def assign_near(subject):
    """noise steps -> the nearest best-layer cluster centroid (cosine), per view, as `<view>_near` on step_clusters.jsonl
    (the strict label and the noise share stay; HDBSCAN-style approximate assignment).  MEASURED 19:4xZ: 56 % (text) /
    40 % (code) of the steps were noise -- e.g. 62 % of the "case split on a parameter" steps in the text view -- so a
    weakness in that method was invisible to weak-clusters."""
    flat, rows, its = S.flat_steps(subject)
    f = KB / subject / "step_clusters.jsonl"
    sc = [json.loads(l) for l in f.read_text().splitlines()]
    assert [r["step"] for r in sc] == [x["step"] for x in flat], "step_clusters.jsonl is stale: rerun cluster"
    A = np.load(KB / subject / "emb" / "steps.npy").astype(np.float32)
    X, _, _ = codes(flat)
    for key, V in (("text", A), ("code_cluster", X)):
        lab = [r[key] for r in sc]; ids = sorted({c for c in lab if c}); pos = {c: i for i, c in enumerate(ids)}
        C = np.zeros((len(ids), V.shape[1]), np.float32)
        for j, c in enumerate(lab):
            if c:
                C[pos[c]] += V[j]
        C /= np.linalg.norm(C, axis=1, keepdims=True) + 1e-9
        noise = [j for j, c in enumerate(lab) if not c]
        for a in range(0, len(noise), 4096):
            blk = noise[a:a + 4096]; best = (V[blk] @ C.T).argmax(1)
            for j, b in zip(blk, best):
                sc[j][key + "_near"] = ids[b]
        for j, c in enumerate(lab):
            if c:
                sc[j][key + "_near"] = c
        print(f"assign_near {subject} {key}: {len(noise)} noise steps -> nearest of {len(ids)} clusters", flush=True)
    f.write_text("".join(json.dumps(r, ensure_ascii=False) + "\n" for r in sc), encoding="utf-8")
    return 0


def assign_new(subject):
    """plan 16 H: steps that are not in step_clusters.jsonl yet (a later split, or a re-split after the item's solutions
    changed) -> the nearest EXISTING best-layer cluster per view, no re-cluster: text = bge-m3 of the step text vs the
    text-cluster centroids, code = the compact-id vector vs the code-cluster centroids, stem = bge-m3 of the item stem
    vs the stem-cluster centroids.  Rows of steps that no longer exist are dropped, every other row is kept as is; new
    rows carry "assigned": "near" (their label is a nearest-centroid assignment, not an HDBSCAN member), and the same
    value in <view>_near.  Only the new texts are embedded (emb/cache)."""
    flat, rows, its = S.flat_steps(subject)
    f = KB / subject / "step_clusters.jsonl"
    old = [json.loads(l) for l in f.read_text().splitlines()] if f.exists() else []
    have = {r["step"]: r for r in old}
    live = {x["step"] for x in flat}
    # a re-split item keeps its step ids (#s<i>.<k>) but the text changed: treat every step of an item whose step text
    # differs from what step_clusters recorded as new (step_clusters has no text, so: any item with a step id missing
    # from step_clusters, or with a different step count, is re-assigned whole)
    by_item_old = defaultdict(set)
    for r in old:
        by_item_old[r["item"]].add(r["step"])
    by_item_new = defaultdict(set)
    for x in flat:
        by_item_new[x["item"]].add(x["step"])
    redo = {i for i, st in by_item_new.items() if st != by_item_old.get(i)}
    new = [x for x in flat if x["item"] in redo]
    print(f"assign_new {subject}: {len(flat)} steps, {len(old)} rows; {len(new)} new/changed steps in {len(redo)} items", flush=True)
    if not new:
        return 0
    rows_c = [json.loads(l) for l in (KB / subject / "clusters.jsonl").read_text().splitlines()]
    best = {v: next(r["layer"] for r in rows_c if r["view"] == v and r["best"]) for v in ("text", "code", "stem")}
    # centroids from the kept members (old rows, live steps only), per view
    textmap = {x["step"]: x["text"] for x in flat}
    kept = [r for r in old if r["step"] in live and r["item"] not in redo]
    ixf = {x["step"]: j for j, x in enumerate(flat)}

    def cents(key, vec_of):
        lab = defaultdict(list)
        for r in kept:
            c = r.get(key)
            if c:
                lab[c].append(r["step"])
        ids = sorted(lab)
        C = np.vstack([vec_of(lab[c]).mean(0) for c in ids]).astype(np.float32)
        C /= np.linalg.norm(C, axis=1, keepdims=True) + 1e-9
        return ids, C
    # text view: embed the needed step texts (cache keeps the old ones)
    need = sorted({textmap[r["step"]] for r in kept if r.get("text")} | {x["text"] for x in new})
    V = _embed_texts(subject, need).astype(np.float32)
    V /= np.linalg.norm(V, axis=1, keepdims=True) + 1e-9
    vt = {t: V[i] for i, t in enumerate(need)}
    tid, TC = cents("text", lambda st: np.vstack([vt[textmap[s]] for s in st]))
    # code view: the compact-id vectors of the whole current flat list
    X, seqs, _ = codes(flat)
    cid, CC = cents("code_cluster", lambda st: X[[ixf[s] for s in st]])
    # stem view: item stems
    stems_need = sorted({i for i in redo} | {r["item"] for r in kept if r.get("stem")})
    stxt = {i: "\n".join([its[i].get("stem") or ""] + list(its[i].get("choices") or []))[:1200] for i in stems_need}
    SV = _embed_texts(subject, [stxt[i] for i in stems_need]).astype(np.float32)
    SV /= np.linalg.norm(SV, axis=1, keepdims=True) + 1e-9
    sv = {i: SV[k] for k, i in enumerate(stems_need)}
    slab = defaultdict(set)
    for r in kept:
        if r.get("stem"):
            slab[r["stem"]].add(r["item"])
    sid = sorted(slab); SC = np.vstack([np.vstack([sv[i] for i in slab[c]]).mean(0) for c in sid]).astype(np.float32)
    SC /= np.linalg.norm(SC, axis=1, keepdims=True) + 1e-9
    stem_of = {i: sid[int((sv[i] @ SC.T).argmax())] for i in redo}
    out = []
    for x in flat:
        if x["item"] not in redo:
            out.append(have[x["step"]]); continue
        t = tid[int((vt[x["text"]] @ TC.T).argmax())]
        c = cid[int((X[ixf[x["step"]]] @ CC.T).argmax())]
        out.append({"step": x["step"], "item": x["item"], "method": x["method"], "kp": [a for a, _ in x["kp"]],
                    "code": seqs[ixf[x["step"]]], "text": t, "code_cluster": c, "stem": stem_of[x["item"]],
                    "text_near": t, "code_cluster_near": c, "assigned": "near"})
    f.write_text("".join(json.dumps(r, ensure_ascii=False) + "\n" for r in out), encoding="utf-8")
    print(f"assign_new {subject}: wrote {len(out)} rows ({len(new)} assigned near; dropped {len(old) - (len(out) - len(new))} "
          f"old rows of re-split / removed steps; items {len(redo)})", flush=True)
    return 0


def render(subject, fitted, flat, labels, rows_c):
    """lab/kb/<subject>-steps.html -- EAEval's datamapplot render, one card per step (question excerpt + step + method)"""
    import datamapplot
    df = fitted._df
    name = {int(r["id"].rsplit(".", 1)[1]): r["name"] for r in rows_c if r["view"] == "text" and r["best"]}
    lab = [name.get(int(c), "Unlabelled") if int(c) != -1 else "Unlabelled" for c in labels]
    hover = [f"{m} | {t[:80]}" for m, t in zip(df["method"], df["text"])]
    tpl = ("<div style='font:13px system-ui;max-width:420px;background:#1e1e2e;color:#cdd6f4;padding:8px;border-radius:6px'>"
           "<div style='color:#a6adc8'>{question}</div><hr style='border-color:#45475a'>"
           "<div><b style='color:#f9e2af'>{method}</b> · <span style='color:#94e2d5'>{kp}</span></div><div>{text}</div>"
           "<div style='color:#6c7086'>{item} · {code}</div></div>")
    extra = df[["question", "method", "kp", "text", "item", "code"]].astype(str)
    out = S.ROOT / "lab" / "kb"; out.mkdir(parents=True, exist_ok=True)
    plot = datamapplot.create_interactive_plot(
        np.c_[df["coord_x"].values, df["coord_y"].values], np.array(lab), hover_text=hover, extra_point_data=extra,
        hover_text_html_template=tpl, title=f"{subject} 解题步骤聚类 (bge-m3 + EVoC)", sub_title=f"{len(flat)} steps",
        enable_search=True, inline_data=True, darkmode=True)
    plot.save(str(out / f"{subject}-steps.html"))
    print(f"K.3 render -> lab/kb/{subject}-steps.html ({(out / f'{subject}-steps.html').stat().st_size // 1024} KB)", flush=True)


def side_by_side(subject, top=15):
    rows = [json.loads(l) for l in (KB / subject / "clusters.jsonl").read_text().splitlines()]
    vm = {m["id"]: m["name"] for m in S.methods(subject)}
    for view in ("text", "code", "stem"):
        b = sorted((r for r in rows if r["view"] == view and r["best"]), key=lambda r: -r["size"])
        print(f"\n== view {view}: {len(b)} clusters (best layer) -- top {top} by size")
        for r in b[:top]:
            mm = ", ".join(f"{vm.get(k, k)} {v:.0%}" for k, v in r["method_mix"][:2])
            print(f"  {r['id']:22s} n={r['size']:5d} pers={r['persistence']:.2f} {r['name'][:14]:14s} | {mm}")


def check_clusters(subject, flat=None):
    """:test_tool: every step has >= 1 cluster or is listed as noise (noise share printed), clusters named, 0 clusters
    without kp"""
    flat = flat or S.flat_steps(subject)[0]
    rows = [json.loads(l) for l in (KB / subject / "clusters.jsonl").read_text().splitlines()]
    sc = {json.loads(l)["step"]: json.loads(l) for l in (KB / subject / "step_clusters.jsonl").read_text().splitlines()}
    prob = []
    miss = [x["step"] for x in flat if x["step"] not in sc]
    if miss:
        prob.append(f"{len(miss)} steps not in step_clusters.jsonl (stale: rerun cluster), e.g. {miss[:3]}")
    for view, key in (("text", "text"), ("code", "code_cluster"), ("stem", "stem")):
        noise = sum(1 for r in sc.values() if not r[key])
        print(f"check {subject} view {view}: {len(sc) - noise}/{len(sc)} steps clustered, noise {noise} ({noise / max(1, len(sc)):.1%})")
    unnamed = [r["id"] for r in rows if not r.get("name") or r["name"] == "未命名"]
    nokp = [r["id"] for r in rows if not r.get("kp_mix")]
    print(f"check {subject}: {len(rows)} clusters ({Counter(r['view'] for r in rows)}), unnamed {len(unnamed)}, without kp {len(nokp)}")
    prob += [f"unnamed: {unnamed[:5]}"] * bool(unnamed) + [f"without kp: {nokp[:5]}"] * bool(nokp)
    for p in prob:
        print("  PROBLEM", p)
    print("CLUSTER CHECK PASS" if not prob else "CLUSTER CHECK FAIL")
    return 0 if not prob else 1
