#!/usr/bin/env bash
# ae-sync.test.sh -- plan 96 J.3 pin: 28 concurrent fake shards push to one askbench-eval origin.
# Each shard (its own clone, like one bench box) writes the SHARED <iter>/meta.json the way pair_bench
# write_meta/mark_status do (same iter keys, own run appended to `runs`, n_rows/status rewritten) plus its own
# shard.<i>/ledger.jsonl, and pushes per case (2 cases) with ae-sync.sh push.
# PASS = 0 "PUSH FAILED" / "could not apply" lines, all 28 ledgers on origin main, meta.json valid JSON with
# all 28 runs, no clone left mid-rebase.  Also unit-tests ae-meta-merge.sh.
# Run: bash .github/skills/askbench/ae-sync.test.sh   [AE_TEST_N=28]
set -uo pipefail
H=$(cd "$(dirname "$0")" && pwd); N=${AE_TEST_N:-28}; IT=h4.test.onx.r1
T=$(mktemp -d); trap 'rm -rf "$T"' EXIT; fail=0
ok()  { echo "ok   $*"; }
bad() { echo "FAIL $*"; fail=1; }
export AE_FANOUT=0 AE_ALIVE=0 GIT_AUTHOR_NAME=t GIT_AUTHOR_EMAIL=t@t GIT_COMMITTER_NAME=t GIT_COMMITTER_EMAIL=t@t

# 0. merge driver unit: add/add (empty base), union of runs/model, max n_rows, status rank
echo '{"iter":"x","owner":"A","runs":["r1"],"status":"partial","n_rows":3,"model":"m1"}' >$T/a
echo '{"iter":"x","owner":"B","runs":["r2","r1"],"status":"complete","n_rows":5,"model":"m2","extra":1}' >$T/b
: >$T/o; bash "$H/ae-meta-merge.sh" $T/o $T/a $T/b \
  && jq -e '.owner=="A" and .runs==["r1","r2"] and .status=="complete" and .n_rows==5 and .model=="m1,m2" and .extra==1' $T/a >/dev/null \
  && ok "meta merge: first-wins scalars, union runs/model, max n_rows, best status" || bad "meta merge: $(cat $T/a)"
echo 'nope{' >$T/c; bash "$H/ae-meta-merge.sh" $T/o $T/a $T/c && bad "bad JSON must exit !=0" || ok "meta merge: bad JSON -> conflict kept"

# 1. origin + N clones
git init -q --bare -b main $T/origin.git
git clone -q $T/origin.git $T/seed 2>/dev/null; echo seed >$T/seed/README.md
git -C $T/seed add README.md; git -C $T/seed commit -qm seed; git -C $T/seed push -q origin HEAD:main
for i in $(seq 1 "$N"); do git clone -q $T/origin.git $T/c$i; done

shard() {  # $1 = shard index: 2 cases, push after each (pair_bench R.6 cadence)
  local i=$1 ev=$T/c$i k
  for k in 1 2; do
    python3 - "$ev" "$IT" "$i" "$k" "$N" <<'PY'
import json, sys, pathlib
ev, it, i, k, n = pathlib.Path(sys.argv[1]), sys.argv[2], sys.argv[3], int(sys.argv[4]), int(sys.argv[5])
p = ev / it / "meta.json"; p.parent.mkdir(parents=True, exist_ok=True)
m = json.loads(p.read_text()) if p.exists() else {"schema": 1, "iter": it, "owner": f"box{i}", "n_expected": n, "status": "partial"}
run = f"/workspace/ssg-sim/pair_{i}@box{i}"
m.setdefault("runs", []).append(run) if run not in m.get("runs", []) else None
led = ev / it / f"shard.box{i}" / "ledger.jsonl"; led.parent.mkdir(parents=True, exist_ok=True)
with led.open("a") as f: f.write(json.dumps({"case": f"c{i}.{k}", "verdict": "PASS"}) + "\n")
m["n_rows"] = sum(1 for _ in (ev / it).glob("shard.*/ledger.jsonl"))
p.write_text(json.dumps(m, indent=1) + "\n")
PY
    ASKBENCH_EVAL=$ev bash "$H/ae-sync.sh" push "shard $i case $k" "$IT/meta.json" "$IT/shard.box$i" >>$T/z$i.log 2>&1
    echo "rc=$?" >>$T/z$i.log
  done
}
t0=$(date +%s)
for i in $(seq 1 "$N"); do shard $i & done; wait
echo "     $N shards x 2 pushes in $(( $(date +%s) - t0 ))s"

pf=$(cat $T/z*.log | grep -c 'PUSH FAILED\|could not apply')
[ "$pf" = 0 ] && ok "0 PUSH FAILED / could not apply over $N z*.log" || { bad "$pf PUSH FAILED/could not apply"; grep -h 'PUSH FAILED\|could not apply\|CONFLICT' $T/z*.log | sort | uniq -c | head; }
nrc=$(cat $T/z*.log | grep -c '^rc=0$'); [ "$nrc" = $((2 * N)) ] && ok "$nrc/$((2 * N)) pushes rc=0" || bad "only $nrc/$((2 * N)) rc=0"
git clone -q $T/origin.git $T/check
nl=$(ls -d $T/check/$IT/shard.*/ 2>/dev/null | wc -l); rows=$(cat $T/check/$IT/shard.*/ledger.jsonl | wc -l)
[ "$nl" = "$N" ] && [ "$rows" = $((2 * N)) ] && ok "$nl/$N shard ledgers, $rows rows on origin main" || bad "origin has $nl ledgers, $rows rows"
jq -e --argjson n "$N" '(.runs|length)==$n and .n_expected==$n' $T/check/$IT/meta.json >/dev/null \
  && ok "meta.json valid, runs=$N (no shard's run lost)" || bad "meta.json: $(head -c 300 $T/check/$IT/meta.json)"
mid=$(ls -d $T/c*/.git/rebase-merge $T/c*/.git/rebase-apply 2>/dev/null | wc -l)
[ "$mid" = 0 ] && ok "no clone left mid-rebase" || bad "$mid clones mid-rebase"
[ $fail = 0 ] && echo "PASS ae-sync.test" || echo "FAIL ae-sync.test"; exit $fail
