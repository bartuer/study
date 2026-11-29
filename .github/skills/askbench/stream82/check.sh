#!/bin/bash
# 82 A.2 gate: build each case's case.prg.db with bin2md --corpus, then assert
# count(*) over the gold sql == rows_total.  Model-free.  Usage: check.sh [--rebuild]
set -u; H=$(cd "$(dirname "$0")" && pwd); W=${STREAM82_DIR:-/tmp/stream82}; fail=0
while read -r c; do
  id=$(jq -r .id <<<"$c"); src=$(jq -r '.xlsx // .csv' <<<"$c"); d=$W/$id
  if [ ! -f "$d/case.prg.db" ] || [ "${1:-}" = --rebuild ]; then
    rm -rf "$d"; mkdir -p "$d"; cp "$src" "$d/"; bin2md --corpus "$d" >/dev/null 2>&1
  fi
  want=$(jq -r .rows_total <<<"$c"); sql=$(jq -r .sql <<<"$c")
  got=$(bin2md --query "$d/case.prg.db" "SELECT count(*) FROM ($sql)" | jq -r 'select(.r==2).v')
  [ "$got" = "$want" ] && s=ok || { s=FAIL; fail=1; }
  printf '%s\t%s\trows_total=%s\tcount=%s\tstream=%s\n' "$s" "$id" "$want" "$got" "$(jq -r .stream <<<"$c")"
done < "$H/cases.jsonl"
exit $fail
