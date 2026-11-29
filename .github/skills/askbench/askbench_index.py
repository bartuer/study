#!/usr/bin/env python3
"""askbench Phase A.1 -- microcosmo case index (model-free).

meta.json + case_matrix.tsv -> out/cases.tsv (plan 73 contract columns:
id case form action band soc wave n_files starting refs unrelated),
out/traps.txt (ids whose transcript says "traps captured"),
out/cases.by-id/<id> -> <corpus>/cases/<case> symlinks.
"""
import argparse, json, os, re, sys

CORPUS = os.environ.get("ASKBENCH_CORPUS",
                        "/workspace/datasets/microcosmo/crossapp-cases-1224")
HERE = os.path.dirname(os.path.abspath(__file__))
COLS = "id case form action band soc wave n_files starting refs unrelated".split()
ID_RE = re.compile(r"_task-(\d+)_(v\d+|cv-[0-9a-f]+)$")
TRAPS_RE = re.compile(r"traps? captured", re.I)


def short_id(case):
    m = ID_RE.search(case)
    if not m:
        raise SystemExit(f"index: case name has no _task-<n>_<ver>: {case}")
    return "t" + m.group(1) + m.group(2).replace("-", "")


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--corpus", default=CORPUS)
    ap.add_argument("--out", default=os.path.join(HERE, "out"))
    a = ap.parse_args()
    cdir = os.path.join(a.corpus, "cases")
    matrix = {}
    with open(os.path.join(a.corpus, "case_matrix.tsv")) as f:
        hdr = f.readline().rstrip("\n").split("\t")
        for line in f:
            r = dict(zip(hdr, line.rstrip("\n").split("\t")))
            matrix[r["case"]] = r
    rows, traps, seen = [], [], {}
    for case in sorted(os.listdir(cdir)):
        mp = os.path.join(cdir, case, "meta.json")
        if not os.path.isfile(mp):
            continue
        m = json.load(open(mp))
        i = short_id(case)
        if i in seen:
            raise SystemExit(f"index: id collision {i}: {seen[i]} vs {case}")
        seen[i] = case
        roles = [x.get("role") for x in m.get("files", [])]
        mx = matrix.get(case, {})
        rows.append({
            "id": i, "case": case,
            "form": m.get("starting_material_form") or "none",
            "action": m.get("action") or "none",
            "band": mx.get("hard_band") or "none",
            "soc": m.get("soc_code") or mx.get("soc_code") or "none",
            "wave": m.get("wave") or "none",
            "n_files": len(roles),
            "starting": roles.count("starting material"),
            "refs": roles.count("reference"),
            "unrelated": roles.count("unrelated"),
        })
        tp = os.path.join(cdir, case, "transcript.json")
        if os.path.isfile(tp) and TRAPS_RE.search(open(tp, errors="replace").read()):
            traps.append(i)
    os.makedirs(a.out, exist_ok=True)
    with open(os.path.join(a.out, "cases.tsv"), "w") as f:
        f.write("\t".join(COLS) + "\n")
        for r in rows:
            f.write("\t".join(str(r[c]) for c in COLS) + "\n")
    with open(os.path.join(a.out, "traps.txt"), "w") as f:
        f.write("".join(t + "\n" for t in traps))
    ld = os.path.join(a.out, "cases.by-id")
    os.makedirs(ld, exist_ok=True)
    for r in rows:
        p = os.path.join(ld, r["id"])
        tgt = os.path.join(cdir, r["case"])
        if os.path.islink(p) and os.readlink(p) == tgt:
            continue
        if os.path.lexists(p):
            os.unlink(p)
        os.symlink(tgt, p)
    miss = len(rows) - sum(1 for r in rows if r["case"] in matrix)
    print(f"index: {len(rows)} cases, {len(seen)} ids, 0 collisions, "
          f"{len(traps)} traps, {miss} not in case_matrix -> {a.out}/cases.tsv",
          file=sys.stderr)


if __name__ == "__main__":
    main()
