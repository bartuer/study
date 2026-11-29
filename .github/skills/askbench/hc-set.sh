#!/usr/bin/env bash
# hc-set.sh -- plan 75 C1: a small, stratified, deterministic question set for a hill-climb topic.
# usage: hc-set.sh NAME 'JQ_FILTER' N [SEED]
#   rows of $HC_LEDGER (default <eval>/iter1/ledger.jsonl) where JQ_FILTER is true, that still have
#   a question line in <eval>/e1224/shard.*/questions.jsonl (key case/qid), stratified by .class
#   (largest-remainder share of N), order = sha1(SEED:case/q) -> the matching question lines
#   -> <eval>/sets/NAME.jsonl (sorted by case,qid).  Same ledger+filter+N+SEED = same file.
#   guard: hc-set.sh guard 'true' 300 1
# prints one line: set=NAME qs=<k> of=<matched> classes=<c:n,..> out=<path>
# Exit 0 written; 2 usage / no rows.  Model-free.
set -uo pipefail
EV="${ASKBENCH_EVAL:-/workspace/askbench-eval}"
[ $# -ge 3 ] || { sed -n '2,10p' "$0" >&2; exit 2; }
NAME=$1 F=$2 N=$3 SEED=${4:-1}
L="${HC_LEDGER:-$EV/iter1/ledger.jsonl}"; [ -s "$L" ] || { echo "hc-set: no ledger $L" >&2; exit 2; }
OUT="$EV/sets/$NAME.jsonl"; mkdir -p "$EV/sets"
T=$(mktemp -d); trap 'rm -rf "$T"' EXIT
jq -c "select($F) | {k: (.case + \"/\" + .q), class}" "$L" > "$T/rows" || { echo "hc-set: bad filter" >&2; exit 2; }
cat "$EV"/e1224/shard.*/questions.jsonl > "$T/qs"
python3 - "$T/rows" "$T/qs" "$N" "$SEED" "$OUT" "$NAME" <<'PY'
import hashlib, json, sys
rows, qsf, n, seed, out, name = sys.argv[1], sys.argv[2], int(sys.argv[3]), sys.argv[4], sys.argv[5], sys.argv[6]
q = {}
for line in open(qsf):
    line = line.strip()
    if line:
        d = json.loads(line); q.setdefault(d["case"] + "/" + d["qid"], line)
by = {}
for line in open(rows):
    r = json.loads(line)
    if r["k"] in q: by.setdefault(r["class"], []).append(r["k"])
tot = sum(len(v) for v in by.values())
if tot == 0: sys.exit("hc-set: no matching rows with a question line")
take = min(n, tot)
share = {c: take * len(v) / tot for c, v in by.items()}
alloc = {c: int(s) for c, s in share.items()}
for c in sorted(by, key=lambda c: (-(share[c] - alloc[c]), c))[: take - sum(alloc.values())]:
    alloc[c] += 1
h = lambda k: hashlib.sha1(f"{seed}:{k}".encode()).hexdigest()
pick = sorted(k for c, v in by.items() for k in sorted(set(v), key=h)[: alloc[c]])
with open(out, "w") as f:
    for k in pick: f.write(q[k] + "\n")
print(f"set={name} qs={len(pick)} of={tot} classes=" + ",".join(f"{c}:{alloc[c]}" for c in sorted(alloc)) + f" out={out}")
PY
