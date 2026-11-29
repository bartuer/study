#!/usr/bin/env bash
# assert-ask-replay.sh -- plan 70 D4 (arm: host, direct bash).  An answer's
# program is on disk (prg-ask.sh writes ask_dir/NN.sql + answer.json); re-run
# every NN.sql through `bin2md --query` on the same case.prg.db, rebuild cells
# with the same jq/ask-cells.jq, and require answer.json .cells = those cells as evidence
# (q,file,sheet,col,v; plus the A1 `a` on xlsx only -- the write-back target; other formats are read-only).
# usage: assert-ask-replay.sh ASK_DIR...   (default: every ask dir of the
#        sim-cases, after a fresh PRG_ASK_NO_MODEL=1 prg-ask.sh on each)
set -uo pipefail
export LC_ALL=C
HERE="$(cd "$(dirname "$0")/.." && pwd)"
B="${BIN2MD:-bin2md}"
if [ $# -eq 0 ]; then
  ds=()
  for f in "$HERE"/bench/sim-cases/*.json; do
    a=$(PRG_ASK_CELLS=flat PRG_ASK_NO_MODEL=1 "$HERE/prg-ask.sh" "$(jq -r .corpus_dir "$f")/files" "$(jq -r .query "$f")" | jq -r .ask_dir) \
      && [ -n "$a" ] || { echo "FAIL prg-ask $(jq -r .id "$f")"; exit 1; }
    ds+=("$a")
  done
  set -- "${ds[@]}"
fi
fail=0; n=0
for A in "$@"; do
  J="$A/answer.json"; [ -f "$J" ] || { echo "FAIL no $J"; fail=$((fail+1)); continue; }
  DB="$(jq -r .artifacts_dir "$J")/case.prg.db"
  W=$(mktemp -d); : > "$W/cells"
  nq=$(jq '.sql|length' "$J"); ok=1
  for i in $(seq 0 $((nq-1))); do
    s=$(jq -c ".sql[$i]" "$J")
    f="$A/$(jq -r .sql_file <<<"$s")"
    [ -f "$f" ] || { echo "FAIL $A: missing $f"; ok=0; break; }
    [ "$(cat "$f")" = "$(jq -r .sql <<<"$s")" ] || { echo "FAIL $A: $f != .sql[$i].sql"; ok=0; break; }
    "$B" --query "$DB" "$(cat "$f")" </dev/null > "$W/q" 2>/dev/null || { echo "FAIL $A: query $f"; ok=0; break; }
    jq -sc --argjson q "$(jq .q <<<"$s")" --arg file "$(jq -r .file <<<"$s")" --argjson sheet "$(jq -c .sheet <<<"$s")" \
      --argjson at "$(jq -c '.at // null' <<<"$s")" --argjson srcs "$(jq -c '.srcs // null' <<<"$s")" -f "$HERE/jq/ask-cells.jq" "$W/q" \
      | if [ "$(jq -r '.kind // ""' <<<"$s")" = agg ]; then   # same agg relabel as prg-ask.sh step 5 (col = alias, _row -> rowid);
          # 90/D: 87/B.3 wagg puts agg picks in wide asks too -- without this every such answer was "cells differ"
          jq -c --arg t "$(jq -r .table <<<"$s")" --slurpfile H <(jq -sc 'map(select(.r==1)|{key:(.c|tostring), value:.v})|from_entries' "$W/q") \
            '.src //= $t | .col //= (($H[0][.c|tostring] // "?") as $n | if $n == "_row" then "rowid" else $n end)'
        else cat; fi \
      | jq -c --argjson s "$s" 'if $s.truncated == true and ($s.rows_returned|type) == "number" then select(.r <= $s.rows_returned + 1) else . end' >> "$W/cells"
      # 81/C.5 rung 7 keeps the first rows_returned rows of a truncated SQL (no LIMIT in the SQL text): replay applies the same cut
  done
  if [ $ok = 1 ]; then
    # evidence = (q, file, sheet, col, v); an address is checked only where it exists: xlsx `a` (the Office.js
    # write-back target). docx/pdf/csv/pptx are read-only, so their at/r/c/rowid cells are not part of the contract.
    N='[.[] | select(.col != "rowid") | {q, file, sheet, col, v:(.v|tostring)}
        + (if (.file|test("\\.xls[xm]?$";"i")) then {a} else {} end)] | sort | .[]'
    # 53/M.5 default groups[]: expand to flat cells first (answer-cells.py = ctxcore expandGroups; no-op on flat)
    python3 "$HERE/answer-cells.py" "$J" > "$W/flat.json" || cp "$J" "$W/flat.json"
    if cmp -s <(jq -c "[.cells[]] | $N" "$W/flat.json") <(jq -sc "$N" "$W/cells"); then n=$((n+1)); echo "PASS $(basename "$A") sql=$nq cells=$(wc -l < "$W/cells")"
    else echo "FAIL $A: cells differ"; diff <(jq -c "[.cells[]] | $N" "$W/flat.json") <(jq -sc "$N" "$W/cells") | head -4; ok=0; fi
  fi
  [ $ok = 1 ] || fail=$((fail+1)); rm -rf "$W"
done
[ $((n+fail)) -gt 0 ] || { echo "FAIL: nothing replayed (vacuous)"; exit 1; }
[ $fail -eq 0 ] && echo "PASS: $n/$((n+fail)) answers replay (same evidence; A1 exact on xlsx)" || { echo "FAILED: $fail"; exit 1; }
