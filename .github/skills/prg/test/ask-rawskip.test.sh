#!/usr/bin/env bash
# bin2md 15 F.2 (lever 3): a structured ask over a big workbook table (prg-ask BIGTABLE=1, SQL mode) skips prg-raw.sh
# (the token search over a 1M-row sheet ran into its 20 s deadline: -26.1 s per ask, 15.E).  Offline, model-free
# (PRG_ASK_NO_MODEL=1), fixture f84.xlsx with PRG_BIGTABLE_CELLS=1 so its 3x4 sheet is "big".
#   gate on  -> meta.bigtable=1, meta.token_stream_skipped="bigtable", prg-raw.sh not run (shim log empty), rc 0, the SQL arm runs (same sql/cells as with the search)
#   PRG_ASK_RAW_BIGTABLE=1 -> prg-raw.sh runs, no token_stream_skipped
#   gate off (default PRG_BIGTABLE_CELLS: f84 is small) -> prg-raw.sh runs, no token_stream_skipped
set -u; H="$(cd "$(dirname "$0")/.." && pwd)"; pass=0; fail=0
ok(){ if [ "$2" = "$3" ]; then pass=$((pass+1)); echo "PASS $1 ($2)"; else fail=$((fail+1)); echo "FAIL $1 got=$2 want=$3"; fi; }
command -v bin2md >/dev/null || { echo "SKIP no bin2md"; exit 0; }
FX="$H/test/fixtures/f84.xlsx"; [ -f "$FX" ] || { echo "SKIP no fixture $FX"; exit 0; }
W=$(mktemp -d); trap 'rm -rf "$W"' EXIT
# a private copy of the skill dir whose prg-raw.sh logs each run, so "skipped" is a count, not a guess
cp -a "$H" "$W/prg"; mv "$W/prg/prg-raw.sh" "$W/prg/prg-raw.real.sh"
printf '#!/usr/bin/env bash\n[ "${1:-}" = --ledger ] || echo x >> "%s/raw.n"\nexec "%s/prg/prg-raw.real.sh" "$@"\n' "$W" "$W" > "$W/prg/prg-raw.sh"; chmod +x "$W/prg/prg-raw.sh"
mkdir -p "$W/d"; cp "$FX" "$W/d/"
export PRG_ASK_NO_MODEL=1 PRG_ASK_SCHEMA=off PRG_CACHE_HOME="$W/store" PURL_HOME="$W/purl"; unset COPILOT_AGENT_SESSION_ID PRG_ASK_RAW_BIGTABLE
Q="what is the total amt?"; runs(){ cat "$W/raw.n" 2>/dev/null | wc -l; }
ask(){ env "$@" "$W/prg/prg-ask.sh" "$W/d" "$Q" 2>"$W/err"; }
ask PRG_BIGTABLE_CELLS=1 > "$W/on.json"; ok on.rc $? 0
ok on.bigtable "$(jq -r .meta.bigtable "$W/on.json")" 1
ok on.skipped "$(jq -r '.meta.token_stream_skipped // "-"' "$W/on.json")" bigtable
ok on.raw_runs "$(runs)" 0; ok on.line "$(grep -c 'token stream skipped (bigtable' "$W/err")" 1
ok on.sql_ran "$( [ "$(jq '.sql|length' "$W/on.json")" -gt 0 ] && echo y)" y
ask PRG_BIGTABLE_CELLS=1 PRG_ASK_RAW_BIGTABLE=1 > "$W/keep.json"; ok keep.rc $? 0
ok keep.raw_runs "$(runs)" 1; ok keep.not_skipped "$(jq -r '.meta.token_stream_skipped // "-"' "$W/keep.json")" -
ok keep.same_sql "$(jq -c '[.sql[]|{sql,rows_total}]' "$W/keep.json")" "$(jq -c '[.sql[]|{sql,rows_total}]' "$W/on.json")"
ok keep.same_cells "$(jq -c .cells "$W/keep.json")" "$(jq -c .cells "$W/on.json")"
ask > "$W/off.json"; ok off.rc $? 0
ok off.bigtable "$(jq -r .meta.bigtable "$W/off.json")" 0; ok off.raw_runs "$(runs)" 2
ok off.not_skipped "$(jq -r '.meta.token_stream_skipped // "-"' "$W/off.json")" -
echo "ask-rawskip: $pass pass, $fail fail"; [ "$fail" = 0 ]
