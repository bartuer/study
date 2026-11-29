# lib.sh -- plan 73 shared helpers (sourced).  Model-free.
AB_HOME="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
AB_CASES="${ASKBENCH_CASES:-/workspace/datasets/microcosmo/crossapp-cases-1224/cases}"
AB_OUT="${ASKBENCH_OUT:-$AB_HOME/out}"
AB_RUN="${ASKBENCH_RUN:-${XDG_CACHE_HOME:-$HOME/.cache}/askbench/run}"
# case dir name -> short id t<task><ver>  (soc-11-1011.00_task-8830_v2 -> t8830v2;
# ..._task-8830_cv-522e8bcd -> t8830cv522e8bcd)
ab_id() { sed -E 's/.*_task-([0-9]+)_(.*)$/t\1\2/; s/[^A-Za-z0-9]//g' <<<"$1"; }
# id -> absolute case dir.  Phase A's out/cases.by-id wins; else scan by task number.
ab_case() {
  local id=$1 d t
  if [ -e "$AB_OUT/cases.by-id/$id" ]; then readlink -f "$AB_OUT/cases.by-id/$id"; return; fi
  [ -d "$id" ] && { readlink -f "$id"; return; }
  [ -d "$AB_CASES/$id" ] && { echo "$AB_CASES/$id"; return; }
  t=$(sed -E 's/^t([0-9]+).*/\1/' <<<"$id")
  for d in "$AB_CASES"/*_task-"$t"_*; do
    [ "$(ab_id "$(basename "$d")")" = "$id" ] && { echo "$d"; return; }
  done
  return 1
}
# plan 53 M.2b: answer.json may carry compact `groups` (prg-ask M.2) instead of flat `cells`.
# ab_flat ANSWER DIR -> path of a flat-cells copy in DIR (ANSWER itself when already flat).
# Every jq `.cells` reader below calls this first; ../prg/answer-cells.py = ctxcore-officejs --expand.
ab_flat() {
  if jq -e 'type=="object" and (.groups|type)=="array" and (.cells|type)!="array"' "$1" >/dev/null 2>&1; then
    local o="$2/answer.flat.$$.$RANDOM.json"
    python3 "$AB_HOME/../prg/answer-cells.py" "$1" > "$o" && { echo "$o"; return; }
  fi
  echo "$1"
}
