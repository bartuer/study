#!/usr/bin/env bash
# plan 101 K.1: lay judged j24 cases (case.json+gold.json from `jbuild.py CID`) into the h4 layout the
# bench reads: $H20/S4/<cid>/{case.json,gold.json} (cihc-bench.py S4 loader: query, files, case_dir/files,
# gold list addr -> value recall).  CD case_dir = the j24 dir itself (files/ shipped with it); MC = microcosmo.
# usage: h20lay.sh [CID ...]   (default: every j24/<cid> that has gold.json)
#        h20lay.sh --ship BOX..  rsync j24 + h20 to each bench box (CD case_dir lives in j24; MC is fleet-wide)
set -euo pipefail
if [ "${1:-}" = --ship ]; then shift
    for b in "$@"; do rsync -a --delete -e "ssh -o BatchMode=yes" /workspace/.h4/j24 /workspace/.h4/h20 "${b}wsl:/workspace/.h4/" < /dev/null \
        && echo "SHIP $b ok" || echo "SHIP $b FAIL"; done; exit 0
fi
J=${J_OUT:-/workspace/.h4/j24}; H20=${H20_CASES:-/workspace/.h4/h20/cases}
mkdir -p "$H20/S4"
[ $# -gt 0 ] || set -- $(cd "$J" && ls -d */gold.json 2>/dev/null | cut -d/ -f1)
for c in "$@"; do
    d=$J/$c; [ -f "$d/gold.json" ] || { echo "SKIP $c (no gold.json: run jbuild.py $c)"; continue; }
    o=$H20/S4/$c; mkdir -p "$o"
    jq '. + {phase: "101/K"}' "$d/case.json" > "$o/case.json"; cp "$d/gold.json" "$o/gold.json"
    echo "LAY $c"
done
echo "h20: $(ls "$H20/S4" | wc -l) cases under $H20/S4"
