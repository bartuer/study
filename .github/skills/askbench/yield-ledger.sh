#!/usr/bin/env bash
# yield-ledger.sh -- plan-74 B3 yield from the GIT ledger (askbench/out/e1224/74B.yield.*.json).
# Why: eval-progress.sh shows LIVE per-box state; these dated snapshots, committed by the
# bencher (first: cj01 fca2402), are the durable, central record. This prints the latest snapshot
# against the target and its delta from the previous one, so the monitor can tell real progress from polling.
# Usage: yield-ledger.sh     Exit: 0; 4 = no snapshot committed yet.
set -uo pipefail
cd "$(dirname "$0")" && git pull -q --rebase --autostash 2>/dev/null
mapfile -t f < <(ls out/e1224/74B.yield.*.json 2>/dev/null | sort | tail -2)
[ ${#f[@]} -gt 0 ] || { echo "yield-ledger: no out/e1224/74B.yield.*.json committed"; exit 4; }
cur=${f[-1]}; prev=${f[0]}
jq -r --slurpfile p "$prev" '
  "LEDGER \(.ts)  q=\(.total.questions)/\(.target.questions)  cases=\(.total.cases)/\(.target.cases) of \(.total.input_cases)"
  + (if $p[0].ts != .ts then "  delta q=\(.total.questions-$p[0].total.questions) since \($p[0].ts)" else "  (first snapshot)" end),
  "  live shards (q>=50): \([.shards|to_entries[]|select(.value!=null and .value[0]>=50)|.key]|join(","))   rerun: \(.rerun|map(tostring)|join(","))"' "$cur"
echo "  commit: $(git log -1 --format='%h %an %ar' -- "$cur")"
