#!/usr/bin/env python3
"""Owner 12-10 19:56Z (translated): "yes -- real and mock papers: find them on the web; textbooks: just use the strongest
model."  The no-key needs_review items of textbooks (review_kind no-key, 215 at hskb 0bb72b99: e-textbooks print no keys,
the two original solvers disagreed) are re-solved cold ROUNDS times by each of kb_verify's solver pair (default
claude-opus-5-5 + gemini-4-neon, fix.archive/47), the answers are grouped by kv.same, and

    run      [ROUNDS]   solve -> $KD_WORK/nk_rerun.jsonl (resumable; one row per item x round x model)
    settle   [--write]  majority -> the item: answer = the majority answer when >= 4 of 6 agree (strict majority of the
                        answered tries and >= 4), answer_src "model-majority", verify {status: "model-majority", agree,
                        tried, models}, needs_review dropped, review_reason kept as history ("no official key; ...");
                        else the item stays needs_review with the per-try answers in review_evidence.
                        Without --write: print the per-subject table only.

KB_DIR = the kb checkout to read / write (default <repo>/kb); KD_WORK = scratch (default /workspace/tmp).
"""
import glob
import json
import os
import random
import sys
import time
from collections import Counter, defaultdict
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import kb_verify as kv  # noqa: E402

KB = Path(os.environ.get("KB_DIR") or Path(__file__).resolve().parents[1] / "kb")
kv.KB = KB
W = Path(os.environ.get("KD_WORK", "/workspace/tmp"))
OUT = W / "nk_rerun.jsonl"
SUBJECTS = ["math", "physics", "chemtry", "biology", "chinese", "english"]
MIN_AGREE = 4


def targets():
    """(subject, file, item) for every textbook item tagged needs_review with review_kind no-key"""
    for s in SUBJECTS:
        for f in sorted(glob.glob(f"{KB}/{s}/items/tb-*.jsonl")):
            for l in open(f, encoding="utf-8"):
                if l.strip():
                    d = json.loads(l)
                    if d.get("review_kind") == "no-key" and "needs_review" in (d.get("tags") or []):
                        yield s, f, d


def run(rounds):
    items = [(s, d) for s, _, d in targets()]
    pas = {s: kv.passages(s) for s in {s for s, _ in items}}
    done = set()
    if OUT.exists():
        for l in open(OUT, encoding="utf-8"):
            r = json.loads(l)
            if not r.get("error"):
                done.add((r["id"], r["round"], r["model"]))
    jobs = [(s, it, r, m, meth) for s, it in items for r in range(rounds)
            for m, meth in ((kv.SOLVER_A, "A"), (kv.SOLVER_B, "B")) if (it["id"], r, m) not in done]
    random.Random(1).shuffle(jobs)
    print(f"{len(items)} items x {rounds} rounds x 2 -> {len(jobs)} calls ({kv.SOLVER_A}, {kv.SOLVER_B})", flush=True)

    def one(a):
        s, it, rnd, m, meth = a
        q = kv.item_text(it, pas[s]); figs = kv.figure_parts(s, it, pas[s])
        txt = kv.SOLVE_PROMPT.format(zh=kv.SUBJECT_ZH[s], subject=s, method=kv.METHOD[meth], q=q)
        r = kv.chat(m, figs + [{"type": "text", "text": txt}] if figs else txt, timeout=900, tries=3)
        return {"id": it["id"], "subject": s, "round": rnd, "model": m, "answer": r.get("answer"),
                "solution": (r.get("solution") or "")[:4000], "error": r.get("error")}

    t0, n = time.time(), 0
    with ThreadPoolExecutor(int(os.environ.get("KB_WORKERS", "8"))) as ex, open(OUT, "a", encoding="utf-8") as fh:
        for row in ex.map(one, jobs):
            fh.write(json.dumps(row, ensure_ascii=False) + "\n"); fh.flush(); n += 1
            if n % 50 == 0:
                print(f"  {n}/{len(jobs)} {n / (time.time() - t0) * 60:.0f}/min", flush=True)
    return 0


_SAME = {}
_SF = W / "nk_same.jsonl"
if _SF.exists():
    for _l in open(_SF, encoding="utf-8"):
        _r = json.loads(_l); _SAME[(_r["id"], _r["a"], _r["b"])] = _r["same"]


def same_cached(it, a, b, pas):
    """kv.same with a disk cache (settle is re-run with --write after a dry run: judge calls are not repeated)"""
    k = (it["id"], a, b)
    if k not in _SAME:
        _SAME[k] = bool(kv.same(it, a, b, pas))
        with open(_SF, "a", encoding="utf-8") as fh:
            fh.write(json.dumps({"id": it["id"], "a": a, "b": b, "same": _SAME[k]}, ensure_ascii=False) + "\n")
    return _SAME[k]


def groups(it, answers, pas):
    """answers -> [[i, ...], ...] clusters of equivalent answers (judge against each cluster's first member)"""
    cl = []
    for i, a in enumerate(answers):
        for c in cl:
            if same_cached(it, str(a), str(answers[c[0]]), pas):
                c.append(i); break
        else:
            cl.append([i])
    return sorted(cl, key=len, reverse=True)


def settle(write):
    rows = defaultdict(list)
    for l in open(OUT, encoding="utf-8"):
        r = json.loads(l)
        if not r.get("error") and str(r.get("answer") or "").strip():
            rows[r["id"]].append(r)
    T = list(targets())
    pas = {s: kv.passages(s) for s in {s for s, _, _ in T}}

    def decide(a):
        s, f, it = a
        rs = rows.get(it["id"], [])
        if not rs:
            return s, f, it, None, rs, []
        cl = groups(it, [r["answer"] for r in rs], pas[s])
        return s, f, it, cl, rs, cl[0]

    tab, upd = defaultdict(Counter), defaultdict(dict)
    with ThreadPoolExecutor(8) as ex:
        for s, f, it, cl, rs, top in ex.map(decide, T):
            n, k = len(rs), len(top)
            ok = cl is not None and k >= MIN_AGREE and k * 2 > n
            tab[s]["items"] += 1; tab[s]["settled" if ok else "open"] += 1
            if cl:
                tab[s]["unanimous"] += k == n
            ev = [{"model": r["model"], "round": r["round"], "answer": str(r["answer"])[:200]} for r in rs]
            if ok:
                best = rs[top[0]]
                upd[f][it["id"]] = dict(answer=str(best["answer"]), answer_src="model-majority",
                                        solutions=[{"src": "model-majority", "model": best["model"],
                                                    "text": best["solution"]}] + (it.get("solutions") or []),
                                        verify={"status": "model-majority", "agree": k, "tried": n,
                                                "models": sorted({r["model"] for r in rs})},
                                        tags=[t for t in it.get("tags") or [] if t != "needs_review"],
                                        review_kind="no-key-settled",
                                        review_reason=f"无官方答案；{n}次重做中{k}次一致，采用多数答案（模型多数，非官方）",
                                        review_evidence=ev)
            else:
                upd[f][it["id"]] = dict(review_evidence=ev,
                                        review_reason=(it.get("review_reason") or "") + f"；Opus+Neon重做{n}次，最多{k}次一致，仍未定")
    print("subject  items  settled  open  unanimous")
    for s, c in tab.items():
        print(f"{s:8} {c['items']:5} {c['settled']:8} {c['open']:5} {c['unanimous']:9}")
    tot = sum(tab.values(), Counter()); print(f"ALL      {tot['items']:5} {tot['settled']:8} {tot['open']:5} {tot['unanimous']:9}")
    if write:
        for f, m in upd.items():
            lines = open(f, encoding="utf-8").read().splitlines()
            out = []
            for l in lines:
                if l.strip():
                    d = json.loads(l)
                    if d["id"] in m:
                        d.update(m[d["id"]])
                    l = json.dumps(d, ensure_ascii=False)
                out.append(l)
            Path(f).write_text("\n".join(out) + "\n", encoding="utf-8")
        print(f"wrote {sum(len(m) for m in upd.values())} items in {len(upd)} files")
    return 0


if __name__ == "__main__":
    a = sys.argv[1:]
    if not a or a[0] not in ("run", "settle"):
        sys.exit(__doc__)
    sys.exit(run(int(a[1]) if len(a) > 1 else 3) if a[0] == "run" else settle("--write" in a))
