#!/usr/bin/env bash
# gold-bench.sh -- plan 75 G (R8 step 0): the gold250 bench as one command, fanned over boxes.
# usage: gold-bench.sh ITER [BOX..]  [-P J] [--base PREV]      launch, wait, merge, compare
#        gold-bench.sh ITER --merge [--base PREV]               merge + compare only
#   ITER  name under ${ASKBENCH_EVAL:-/workspace/askbench-eval}/ (convention gold.<label>)
#   BOX.. bench boxes (default: this box only); shard i/N = i-th box, round-robin by case id
#         (eval-run.sh EVAL_SRC=FILE split).  Each box first syncs cluster + askbench-eval to
#         origin (ff-only) and must land on THIS box's cluster HEAD, else refuse (one prg_sha
#         per iter: --merge refuses mixed shard metas).
#   -P J  cases in parallel per box (default 8; GHE ceiling ~146 calls/min fleet-wide ~ 34
#         concurrent questions, so boxes x J <= ~32 when nothing else is benching)
#   --base PREV  paired compare vs PREV (default iter3; any ledger holding the gold rows)
# env passed through: ASKBENCH_AGENT_MODEL (gpt-6.1-sol), EVAL_OWNER, EVAL_TOPIC (G),
#   EVAL_ORDER (default gold.master.r0 ledger: slowest-first), EVAL_TIMEOUT (default 150 s/q, G4 cap).
# Output: merged <ITER>/ledger.jsonl, loop-report line, `--flips` vs PREV, per-qclass table,
#   and LAST the plan 99 B gate line: bin/bench-verdict.py PREV ITER (paired sign test,
#   LAND/REVERT/NOISE) + its HOLD line.  Env GOLD_VERDICT_A / GOLD_VERDICT_B (comma run lists)
#   widen the arms to >= 2 runs; GOLD_HOLD="HA[,..] HB[,..]" prints hold - gold (rank 11).
# plan 99 A: launch = bin/bench-gate.sh gold ITER first (exit 3 refused: tag note, grade, model);
#   plan 100 A.2: the prefix abort is POOLED -- shards run EVAL_POOL=1 (no per-shard decision) and this
#   script runs `bin/bench-gate.sh pool ITER --base PREV --boxes .. --loop 60` beside them: once the fleet
#   graded EVAL_PREFIX (125) rows below the --base rate - 14/250 it writes <ITER>/STOP on every box.
# Gold baselines on the 250 rows: iter2 68.8, iter3 68.8, iter4 62.4 (full set 67.7/68.1/62.2).
# Resolution: changes < ~1pp are noise (fix.archive/75.iter4-regression-rootcause.md 4c).
set -uo pipefail
H="$(cd "$(dirname "$0")" && pwd)"; EV="${ASKBENCH_EVAL:-/workspace/askbench-eval}"
IT=${1:?usage: gold-bench.sh ITER [BOX..] [-P J] [--base PREV] | ITER --merge}; shift
P=8 BASE=iter3 MERGE=0 BOXES=()
while [ $# -gt 0 ]; do case $1 in
  -P) P=$2; shift 2;; --base) BASE=$2; shift 2;; --merge) MERGE=1; shift;;
  -*) echo "gold-bench: unknown $1" >&2; exit 2;; *) BOXES+=("$1"); shift;; esac; done
SRC="${GOLD_SET:-$EV/sets/gold250.jsonl}"; [ -s "$SRC" ] || { echo "gold-bench: no $SRC" >&2; exit 2; }
me=$(hostname -s); [ ${#BOXES[@]} -gt 0 ] || BOXES=("${FLEET_BOX:-local}")
N=${#BOXES[@]}; TREES=".github/skills/prg .github/skills/askbench"   # pin the code under test, not the repo HEAD:
HEAD=$(cd "$H/../../.." && for t in $TREES; do git rev-parse --short=12 HEAD:$t; done | tr '\n' .)   # unrelated pushes (other plans) no longer void a run
ORD="${EVAL_ORDER:-$EV/gold.master.r0/shard.1/ledger.jsonl}"   # 75 G4: slowest-first (LPT) by this ledger's wall_s
OWN=$( [ -n "${TMUX:-}" ] && tmux display-message -p '#S' 2>/dev/null); OWN=${OWN:-gold-bench}@$me   # cli eval names the SESSION, not just the host
ENVS="EVAL_ORDER=$ORD EVAL_TIMEOUT=${EVAL_TIMEOUT:-150} EVAL_STALL=${EVAL_STALL:-60} EVAL_SRC=$SRC ASKBENCH_ARM=agent ASKBENCH_AGENT_MODEL=${ASKBENCH_AGENT_MODEL:-gpt-6.1-sol} EVAL_OWNER=${EVAL_OWNER:-$OWN} EVAL_TOPIC=${EVAL_TOPIC:-G}"
RUN=".github/skills/askbench/eval-run.sh $IT --shard"
if [ $MERGE = 0 ]; then
  # plan 99 A.2: the spend gate once for the whole fan-out (the shards skip it: BENCH_GATE_DONE)
  BENCH_GATE_MODEL=${ASKBENCH_AGENT_MODEL:-gpt-6.1-sol} bash "$H/../../../bin/bench-gate.sh" gold "$IT" || exit 3
  # plan 99 A.3 -> 100 A.2: abort when the POOLED first half (EVAL_PREFIX 125 of the 250 rows) is below base - noise
  ENVS="$ENVS BENCH_GATE_DONE=$IT EVAL_BASE=${EVAL_BASE:-$BASE} EVAL_PREFIX=${EVAL_PREFIX:-125} EVAL_POOL=1"
  rm -rf "$EV/$IT/STOP" "$EV/$IT/PREFIX.ok" "$EV/$IT/.pool"; mkdir -p "$EV/$IT"
  pids=(); i=0
  for b in "${BOXES[@]}"; do i=$((i+1)); log=/tmp/gold-bench.$IT.$i.log
    if [ "$b" = local ] || [ "$b" = "${FLEET_BOX:-}" ]; then
      ( cd "$H/../../.." && env $ENVS bash $RUN $i/$N -P $P ) > "$log" 2>&1 & pids+=($!)
    else
      ssh -o BatchMode=yes -o ConnectTimeout=10 "${b}wsl" "cd /workspace/cluster && git pull -q --ff-only >/dev/null 2>&1;
        git -C $EV pull -q --ff-only >/dev/null 2>&1; s=\$(for t in $TREES; do git rev-parse --short=12 HEAD:\$t; done | tr '\\n' .)
        [ \"\$s\" = $HEAD ] || { echo \"gold-bench: $b prg/askbench trees \$s, want $HEAD\"; exit 3; }
        [ -s $SRC ] || { echo 'gold-bench: $b has no gold250'; exit 3; }
        env $ENVS bash $RUN $i/$N -P $P" > "$log" 2>&1 & pids+=($!)
    fi; echo "gold-bench: shard $i/$N on $b (log $log)"; done
  RB=(); for b in "${BOXES[@]}"; do [ "$b" = local ] || [ "$b" = "${FLEET_BOX:-}" ] || RB+=("$b"); done
  EVAL_PREFIX=${EVAL_PREFIX:-125} bash "$H/../../../bin/bench-gate.sh" pool "$EV/$IT" --base "${EVAL_BASE:-$BASE}" \
    ${RB[0]:+--boxes "$(IFS=,; echo "${RB[*]}")"} --loop 60 > "/tmp/gold-bench.$IT.pool.log" 2>&1 & ppid=$!
  rc=0; for p in "${pids[@]}"; do wait "$p" || rc=1; done
  kill "$ppid" 2>/dev/null; [ -s "$EV/$IT/STOP" ] && echo "gold-bench: STOPPED: $(cat "$EV/$IT/STOP")" >&2
  [ $rc = 0 ] || { echo "gold-bench: a shard failed; tail /tmp/gold-bench.$IT.*.log" >&2; exit 1; }
fi
bash "$H/eval-run.sh" "$IT" --merge | head -1
L="$EV/$IT/ledger.jsonl"; n=$(wc -l < "$L")
[ "$n" = 250 ] || echo "gold-bench: WARN merged $n rows, want 250" >&2
bash "$H/loop-report.sh" "$EV/$IT" "$BASE" --flips | head -1
# 75 G4: wall (first->last run stamp) and GHE 429s (arm.json e429, eval-run agent arm)
ls -d "$EV/$IT"/shard.*/*/*/run.* 2>/dev/null | sed -E 's/.*run\.//' | sort | sed -n '1p;$p' | paste -sd' ' | sed 's/^/gold-bench: first->last run /'
echo "gold-bench: 429 session.errors=$(cat "$EV/$IT"/shard.*/*/*/run.*/arm.json 2>/dev/null | jq -s 'map(.e429 // 0)|add // 0')"
python3 - "$L" "$EV/$BASE/ledger.jsonl" "$BASE" <<'PY'
import json, sys, collections
g = [json.loads(l) for l in open(sys.argv[1])]
B = {(r['case'], r['q']): r['verdict'] == 'PASS' for r in map(json.loads, open(sys.argv[2]))}
c = collections.defaultdict(lambda: [0, 0, 0])
for r in g:
    x = c[r['class']]; x[0] += 1; x[1] += r['verdict'] == 'PASS'; x[2] += B.get((r['case'], r['q']), 0)
c['ALL'] = [sum(v[i] for v in c.values()) for i in range(3)]
print(f"{'qclass':11} {'n':>4} {'gold%':>6} {sys.argv[3]+'%':>7} {'d_pp':>6}")
for k, (n, p, b) in sorted(c.items(), key=lambda kv: kv[0] == 'ALL'):
    print(f"{k:11} {n:4} {100*p/n:6.1f} {100*b/n:7.1f} {100*(p-b)/n:+6.1f}")
w = sorted(r.get('wall_s') or 0 for r in g)
print(f"errors={sum(r['verdict']=='ERROR' for r in g)} calls={sum(r.get('calls') or 0 for r in g)} "
      f"wall_s p50={w[len(w)//2]} max={w[-1]}")
PY
# plan 99 B.2: end with the paired verdict line (0 calls; hold line always printed for gold).
python3 "$H/../../../bin/bench-verdict.py" "${GOLD_VERDICT_A:-$BASE}" "${GOLD_VERDICT_B:-$IT}" ${GOLD_HOLD:+--hold $GOLD_HOLD}
