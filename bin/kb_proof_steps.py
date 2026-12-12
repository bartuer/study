#!/usr/bin/env python3
"""Plan 17 focus 3/3 (owner 12-12 07:02Z, translated: "focus on answer-differs, writing and proofs"): step marks for the
proof items.  ca351707 settled 41 proofs by a holistic cross-mark (each of opus-5-5 / neon proves, the other says
full marks or not).  Here the official solution is cut into scoring steps and each pair proof is marked STEP BY STEP
against them by the OTHER model (the same cross pairing), so the item records which step earned what.

    python3 bin/kb_proof_steps.py run     [ID ...]   # -> $KD_WORK/proof_steps.jsonl (resumable)
    python3 bin/kb_proof_steps.py write              # rows -> item.verify.step_marks (+ review_reason line); table

Inputs: items with review_kind proof / proof-rubric, proofs from <kb>/review/proof-rubric-43.jsonl.
KB_DIR = kb checkout (default <repo>/kb); KD_WORK = scratch (default /workspace/tmp).
"""
import glob
import json
import os
import sys
from collections import Counter
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import kb_verify as kv  # noqa: E402

KB = Path(os.environ.get("KB_DIR") or Path(__file__).resolve().parents[1] / "kb")
W = Path(os.environ.get("KD_WORK", "/workspace/tmp"))
OUT = W / "proof_steps.jsonl"
PAIR = {kv.SOLVER_A: kv.SOLVER_B, kv.SOLVER_B: kv.SOLVER_A}   # the marker of each model's proof is the other model

PROMPT = """You are a Beijing gaokao mathematics marker.  Mark the candidate's proof STEP BY STEP against the official
solution, the way a marking scheme does.

1. Cut the OFFICIAL SOLUTION into its scoring steps (3-8 steps; each step one claim / deduction a marker would award
   points for).  Give each step its points so that they add up to {score} (the item's full score).
2. For each step decide what the candidate earned: "full" (the step is there and correct -- an equivalent route that
   establishes the same fact counts as full), "partial" (there but with a gap / missing justification / mislabelled),
   "missing" (not established).  Give the points earned and a one-line reason (in Chinese).
3. Note anything wrong that is not a step of the official solution (a false claim, a wrong label such as swapping
   sufficiency and necessity).

Return JSON only: {{"steps": [{{"k": 1, "step": "<the official step, short, Chinese>", "points": <n>, "got": <n>,
"status": "full|partial|missing", "why": "..."}}], "total": {score}, "earned": <sum of got>, "extra": "<errors outside
the steps or empty>"}}

=== QUESTION ===
{q}
=== OFFICIAL SOLUTION ===
{official}
=== CANDIDATE PROOF ===
{proof}
"""


def items():
    out = {}
    for f in glob.glob(f"{KB}/*/items/*.jsonl"):
        for l in open(f, encoding="utf-8"):
            if l.strip():
                d = json.loads(l)
                if d.get("review_kind") in ("proof", "proof-rubric"):
                    out[d["id"]] = (f, d)
    return out


def run(ids):
    proofs = {json.loads(l)["id"]: json.loads(l)["proofs"] for l in open(KB / "review" / "proof-rubric-43.jsonl", encoding="utf-8")}
    its = items()
    done = set()
    if OUT.exists():
        for l in open(OUT, encoding="utf-8"):
            r = json.loads(l)
            if not r.get("error"):
                done.add((r["id"], r["prover"]))
    pas = {}
    jobs = []
    for i, (f, it) in sorted(its.items()):
        if ids and i not in ids:
            continue
        for prover, pf in (proofs.get(i) or {}).items():
            if prover in PAIR and (i, prover) not in done and pf:
                jobs.append((i, it, prover, pf))
    print(f"{len(jobs)} proofs to mark ({len(its)} proof items)", flush=True)

    def one(a):
        i, it, prover, pf = a
        s = i.split(".")[0]
        if s not in pas:
            pas[s] = kv.passages(s)
        official = "\n".join(x.get("text") or "" for x in it.get("solutions") or [] if x.get("src") == "official") or str(it.get("answer") or "")
        score = it.get("score") or 10
        txt = PROMPT.format(score=score, q=kv.item_text(it, pas[s])[:6000], official=official[:6000], proof=pf[:6000])
        r = kv.chat(PAIR[prover], txt, timeout=900, tries=3)
        return {"id": i, "prover": prover, "marker": PAIR[prover], "score": score, "steps": r.get("steps"),
                "earned": r.get("earned"), "total": r.get("total"), "extra": r.get("extra"), "error": r.get("error")}

    with ThreadPoolExecutor(int(os.environ.get("KB_WORKERS", "6"))) as ex, open(OUT, "a", encoding="utf-8") as fh:
        for row in ex.map(one, jobs):
            fh.write(json.dumps(row, ensure_ascii=False) + "\n"); fh.flush()
            print(f"  {row['id']} {row['prover']} <- {row['marker']}: {row['earned']}/{row['total']} {row.get('error') or ''}", flush=True)
    return 0


def write():
    rows = {}
    for l in open(OUT, encoding="utf-8"):
        r = json.loads(l)
        if not r.get("error") and r.get("steps"):
            rows[(r["id"], r["prover"])] = r
    its = items()
    by_file, tab = {}, Counter()
    for i, (f, it) in its.items():
        got = {p: rows[(i, p)] for p in PAIR if (i, p) in rows}
        if not got:
            continue
        v = it.get("verify") or {}
        v = v if isinstance(v, dict) else {"status": v}
        v["step_marks"] = {p: {"marker": r["marker"], "earned": r["earned"], "total": r["total"],
                               "steps": [{k: s.get(k) for k in ("k", "step", "points", "got", "status", "why")} for s in r["steps"]],
                               "extra": r.get("extra") or ""} for p, r in got.items()}
        by_file.setdefault(f, {})[i] = v
        for p, r in got.items():
            full = all(s.get("status") == "full" for s in r["steps"])
            tab["proofs"] += 1; tab["all steps full" if full else "a step lost"] += 1
    for f, m in by_file.items():
        out = []
        for l in open(f, encoding="utf-8").read().splitlines():
            if l.strip():
                d = json.loads(l)
                if d["id"] in m:
                    d["verify"] = m[d["id"]]
                    line = "；逐步批改：" + "，".join(f"{p.split('-')[-1] if p.startswith('gemini') else p.split('-')[1]} {s['earned']}/{s['total']}"
                                                  for p, s in m[d["id"]]["step_marks"].items())
                    rr = (d.get("review_reason") or "").split("；逐步批改：")[0]
                    d["review_reason"] = rr + line
                l = json.dumps(d, ensure_ascii=False)
            out.append(l)
        Path(f).write_text("\n".join(out) + "\n", encoding="utf-8")
    print(dict(tab), f"items {sum(len(m) for m in by_file.values())}")
    return 0


if __name__ == "__main__":
    a = sys.argv[1:]
    if not a or a[0] not in ("run", "write"):
        sys.exit(__doc__)
    sys.exit(run(set(a[1:])) if a[0] == "run" else write())
