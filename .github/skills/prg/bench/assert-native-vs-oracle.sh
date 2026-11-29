#!/usr/bin/env bash
# assert-native-vs-oracle.sh -- prg SQL leg gate (arm: host, direct bash).
# For each case folder: bin2md --corpus, then for every table in schema.prg.json
# one schema-driven `SELECT rowid AS _row, <all cols>` via bin2md --query;
# every addressed native cell (ord,a,v) must equal (v compared as a number
# when numeric: SQLite prints REAL 0.941 where the sidecar has 0.9409999999999999;
# a t:date cell is epoch v in the sidecar and ISO text in SQL, so ISO is mapped
# back to epoch) the jq oracle prg-addr.sh rows --tbl (same region rule as query.c).
# usage: assert-native-vs-oracle.sh [CASE_DIR...]   (each holds files/ or is the folder;
#        default: every .corpus_dir in bench/sim-cases/*.json)
set -uo pipefail
export LC_ALL=C
HERE="$(cd "$(dirname "$0")/.." && pwd)"
B="${BIN2MD:-bin2md}"
fail=0; tot=0; ok=0; tn=0; to=0; noaddr=0
# No args (run-gates.sh): the case folders named by this skill's own
# bench/sim-cases/*.json (.corpus_dir), so the gate never runs vacuous.
if [ $# -eq 0 ]; then
  mapfile -t _dirs < <(jq -r .corpus_dir "$HERE"/bench/sim-cases/*.json | sort -u)
  set -- "${_dirs[@]}"
fi
for C in "$@"; do
  src="$C"; [ -d "$C/files" ] && src="$C/files"
  W=$(mktemp -d); cp -r "$src"/. "$W"/; rm -f "$W"/*.prg.* "$W"/*/*.prg.* 2>/dev/null
  "$B" --corpus "$W" >/dev/null 2>&1 || { echo "FAIL corpus $C"; fail=$((fail+1)); continue; }
  while IFS=$'\t' read -r t file sheet hdr tbl; do
    # A table whose sidecar cells carry no "a" (csv, pptx, docx, pdf) can
    # never be addressed; a rowid there only buys the O(rows^2) sidecar scan
    # in query.c sidecar_addr (measured: 2274-row csv, 1 col, 21.7 s, 0 "a").
    # first(): stops at the first hit, no pipe -- a `| head | grep -q` probe
    # under pipefail races SIGPIPE and skipped a random 0-6 tables per run.
    if ! jq -n -e --arg s "$sheet" 'first(inputs|select(.k=="cell" and .a and ((.s//"")==$s)))|true' "$W/$file.prg.jsonl" >/dev/null 2>&1; then
      noaddr=$((noaddr+1)); continue
    fi
    cols=$(jq -r --arg t "$t" '.tables[]|select(.sqlname==$t)|[.columns[].sqlname|"\"\(.)\""]|join(",")' "$W/schema.prg.json")
    s=$(date +%s%N)
    "$B" --query "$W/case.prg.db" "SELECT rowid AS _row, $cols FROM \"$t\"" </dev/null > "$W/q.jsonl"
    m=$(date +%s%N); tn=$((tn+m-s))
    jq -c 'select(.r>1)' "$W/q.jsonl" | jq -sc 'group_by(.r)|map((.[]|select(.c==1)|.v) as $o|.[]|select(.a)|[($o|tonumber),.a,(.v|tonumber? // (if type=="string" and test("^[0-9]{4}-[0-9]{2}-[0-9]{2}( [0-9]{2}:[0-9]{2}:[0-9]{2})?$") then (sub(" ";"T")|if test("T") then . else .+"T00:00:00" end|.+"Z"|fromdateiso8601) else . end)|if type=="number" then ((.*1e9|round)/1e9)+0 else . end)])|.[]' | sort > "$W/n.txt"
    m=$(date +%s%N)
    bash "$HERE/prg-addr.sh" rows "$W" --sheet "$sheet" --file "$file" --hdr "$hdr" --tbl "$tbl" 2>/dev/null \
      | jq -c '.ord as $o|.cells[]|[$o,.a,(.v|tonumber? // (if type=="string" and test("^[0-9]{4}-[0-9]{2}-[0-9]{2}( [0-9]{2}:[0-9]{2}:[0-9]{2})?$") then (sub(" ";"T")|if test("T") then . else .+"T00:00:00" end|.+"Z"|fromdateiso8601) else . end)|if type=="number" then ((.*1e9|round)/1e9)+0 else . end)]' | sort > "$W/o.txt"
    e=$(date +%s%N); to=$((to+e-m))
    n=$(wc -l <"$W/n.txt"); bad=$(( $(comm -23 "$W/n.txt" "$W/o.txt" | wc -l) + $(comm -13 "$W/n.txt" "$W/o.txt" | wc -l) ))
    tot=$((tot+n)); ok=$((ok+n-bad))
    if [ "$n" -eq 0 ] || [ "$bad" -ne 0 ]; then
      echo "FAIL $(basename "$C") [$file/$sheet] $t native=$n mismatched=$bad"; comm -3 "$W/n.txt" "$W/o.txt" | head -4
      fail=$((fail+1))
    fi
  done < <(jq -r '.tables[]|select(.sqlname)|[.sqlname,.file,.sheet,.hdr_row,(.tbl//-1)]|@tsv' "$W/schema.prg.json")
  rm -rf "$W"
done
echo "tables skipped (no \"a\" in sidecar: csv/pptx/docx/pdf): $noaddr"
echo "cells: $ok/$tot native addresses == jq oracle; native --query $((tn/1000000)) ms vs oracle prg-addr.sh $((to/1000000)) ms ($(( to / (tn>0?tn:1) ))x)"
[ "$tot" -gt 0 ] || { echo "FAIL: zero addressed cells (vacuous)"; exit 1; }
[ "$fail" -eq 0 ] && echo PASS || { echo "FAILED: $fail table(s)"; exit 1; }
