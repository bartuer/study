#!/usr/bin/env python3
"""repick-silent.py -- plan 73 L.1/L.2: one-shot repair of an already-mined eval ring.

A jgold entry whose `files` lists a file with 0 addr is unanswerable (grade-l2 per-file
recall on that file is 0 for every answer).  join_gold.py now drops such entries at
mining time (reason file_no_addr); this applies the same rule to an existing ring
without re-mining and without renumbering any case/qid (ledgers and sets key on it):

  1. every shard.*/jgold/<id>.json: drop entries with a silent file (others keep qid).
  2. every shard.*/questions.jsonl row whose fids hit a dropped entry is replaced IN
     PLACE (same case, same qid) by the best unused qualified jgold entry of that case
     (same qclass first, then join score), built by ask_pick's own row builder; no
     candidate -> the row is removed.
  3. every sets/*.jsonl line for a touched case/qid is replaced / removed the same way.

usage: repick-silent.py [--eval DIR] [--dry-run]
prints one line per touched row and `TOTAL silent_jgold=J rows=R replaced=P removed=X`.
"""
import argparse, glob, json, os, sys

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
import ask_pick as ap  # noqa: E402


def silent(g):
    return any(not any(a.get("file") == f for a in g.get("addr") or []) for f in g.get("files") or [])


def build(row, g, path, jl):
    """the row ask_pick.pick_challenge would emit for jgold entry g, keeping case/qid."""
    j = ap.join_info(g, jl)
    j["jgold"] = os.path.abspath(path)
    if g.get("negative"):
        j = dict(j, negative=True)
    if g.get("answer_sql"):
        j = dict(j, answer_sql=g["answer_sql"], kind=g.get("kind"))
    q = " ".join(str(g.get("query", "")).split())
    return {"id": row["id"], "case": row["case"], "qclass": ap.qclass(g, j), "workbook": row["workbook"],
            "qid": row["qid"], "query": q, "fids": [str(g.get("qid"))],
            "why": "join gold %s: %s" % (j["class"], " <-> ".join(j["files"])),
            "model": g.get("model") or "none", "cached": g.get("cached", "-"),
            "challenge": True, "join": j, "repicked_from": row["fids"]}


def main():
    p = argparse.ArgumentParser()
    p.add_argument("--eval", default=os.environ.get("ASKBENCH_EVAL", "/workspace/askbench-eval"))
    p.add_argument("--dry-run", action="store_true")
    a = p.parse_args()
    ev = os.path.join(a.eval, "e1224")
    new = {}  # case/qid -> replacement row or None
    nj = nrow = nrep = nrem = 0
    for sd in sorted(glob.glob(os.path.join(ev, "shard.*"))):
        for jp in sorted(glob.glob(os.path.join(sd, "jgold", "*.json"))):
            jg = json.load(open(jp))
            keep = [g for g in jg if not silent(g)]
            if len(keep) < len(jg):
                nj += len(jg) - len(keep)
                if not a.dry_run:
                    with open(jp, "w") as fh:
                        json.dump(keep, fh, indent=1, ensure_ascii=False)
        qpath = os.path.join(sd, "questions.jsonl")
        rows = [json.loads(l) for l in open(qpath) if l.strip()]
        bycase = {}
        for r in rows:
            bycase.setdefault(r["case"], []).append(r)
        out = []
        for case, rs in bycase.items():
            jp = rs[0]["join"]["jgold"]
            jp = jp if os.path.isabs(jp) else os.path.join(HERE, jp)
            jp = os.path.join(sd, "jgold", os.path.basename(jp))
            keep = json.load(open(jp))  # already scrubbed above (dry-run: scrub in memory)
            keep = [g for g in keep if not silent(g)]
            have = {str(g.get("qid")) for g in keep}
            hit = [r for r in rs if any(f not in have for f in r["fids"])]
            if not hit:
                out += rs
                continue
            used = {f for r in rs for f in r["fids"]}
            seenq = {ap.qkey(r["query"]) for r in rs if r not in hit}
            jlp = os.path.join(sd, "joins", os.path.basename(jp)[:-5] + ".jsonl")
            jl = [json.loads(l) for l in open(jlp) if l.strip()] if os.path.exists(jlp) else []
            for r in rs:
                if r not in hit:
                    out.append(r)
                    continue
                nrow += 1
                cand = []
                for g in keep:
                    q = " ".join(str(g.get("query", "")).split())
                    if str(g.get("qid")) in used or not q or not g.get("addr") or ap.qkey(q) in seenq:
                        continue
                    nr = build(r, g, jp, jl)
                    if len(nr["join"]["files"]) < 2:
                        continue
                    cand.append((nr["qclass"] != r["qclass"], -nr["join"]["score"], str(g.get("qid")), nr))
                cand.sort(key=lambda t: t[:3])
                k = r["case"] + "/" + r["qid"]
                if cand:
                    nr = cand[0][3]
                    used.add(nr["fids"][0])
                    seenq.add(ap.qkey(nr["query"]))
                    out.append(nr)
                    new[k] = nr
                    nrep += 1
                    print("%s %s %s -> %s %s" % (r["case"], r["qid"], ",".join(r["fids"]), nr["fids"][0], nr["qclass"]))
                else:
                    new[k] = None
                    nrem += 1
                    print("%s %s %s -> removed (no qualified jgold left)" % (r["case"], r["qid"], ",".join(r["fids"])))
        out.sort(key=lambda r: (r["id"], r["qid"]))
        if not a.dry_run:
            with open(qpath, "w") as fh:
                for r in out:
                    fh.write(json.dumps(r, ensure_ascii=False) + "\n")
    nset = 0
    for sp in sorted(glob.glob(os.path.join(a.eval, "sets", "*.jsonl"))):
        lines, ch = [], 0
        for l in open(sp):
            if not l.strip():
                continue
            r = json.loads(l)
            k = r["case"] + "/" + r["qid"]
            if k in new:
                ch += 1
                if new[k] is not None:
                    lines.append(json.dumps(new[k], ensure_ascii=False))
            else:
                lines.append(l.rstrip("\n"))
        if ch:
            nset += ch
            print("set %s touched=%d now=%d" % (os.path.basename(sp), ch, len(lines)))
            if not a.dry_run:
                with open(sp, "w") as fh:
                    fh.write("\n".join(lines) + "\n")
    print("TOTAL silent_jgold=%d rows=%d replaced=%d removed=%d set_lines=%d" % (nj, nrow, nrep, nrem, nset))


if __name__ == "__main__":
    main()
