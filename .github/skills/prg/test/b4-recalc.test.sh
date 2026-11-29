#!/usr/bin/env bash
# 84 B.4: PRG_RECALC=1 recalcs fully-uncached xlsx in the corpus copy (soffice), never the source.
# Fixture: S3-7371 "Copy of Outage_Log_2024 (1).xlsx" (5 formulas, 0 cached <v>).
set -u; H="$(cd "$(dirname "$0")/.." && pwd)"; pass=0; fail=0
ok(){ if [ "$2" = "$3" ]; then pass=$((pass+1)); echo "PASS $1 ($2)"; else fail=$((fail+1)); echo "FAIL $1 got=$2 want=$3"; fi; }
SRC=/workspace/datasets/microcosmo/crossapp-cases-1224/cases/soc-15-2021.00_task-7371_v2/files
command -v soffice >/dev/null || { echo "SKIP no soffice"; exit 0; }
[ -d "$SRC" ] || { echo "SKIP no fixture $SRC"; exit 0; }
W=$(mktemp -d); trap 'rm -rf "$W"' EXIT; cp -r "$SRC" "$W/files"
sha0=$(cd "$W/files" && sha256sum * | sha256sum)
eq(){ sqlite3 "$1/case.prg.db" "select name from sqlite_master where type='table'" | while read -r t; do
  sqlite3 "$1/case.prg.db" "select * from \"$t\"" -separator $'\x1f' 2>/dev/null; done | tr $'\x1f' '\n' | grep -c '^=' ; }
uv(){ cat "$1"/*.xlsx.prg.jsonl | jq -c 'select(.k=="cell" and has("f") and (.v|tostring|startswith("=")))' | wc -l; }
nf(){ cat "$1"/*.xlsx.prg.jsonl | jq -c 'select(.k=="cell" and has("f"))' | wc -l; }
export PRG_CACHE_HOME="$W/prg-cache" COPILOT_AGENT_SESSION_ID=b4test-$$; mkdir -p "$HOME/.copilot/session-state/$COPILOT_AGENT_SESSION_ID/files"
O=$(PRG_RECALC=0 "$H/prg-silo.sh" corpus "$W/files" 2>/dev/null)
ok off.uncached_v "$(uv "$O")" 5; ok off.f "$(nf "$O")" 5; ok off.db_eq_text "$(eq "$O")" 3
O2=$(PRG_RECALC=1 "$H/prg-silo.sh" corpus "$W/files" 2>"$W/err")
ok same_out "$O2" "$O"; ok on.uncached_v "$(uv "$O")" 0; ok on.f_kept "$(nf "$O")" 5; ok on.db_eq_text "$(eq "$O")" 0
ok on.stderr_recalc "$(grep -c "recalc 'Copy of Outage" "$W/err")" 1
ok on.real_file "$( [ -L "$O/Copy of Outage_Log_2024 (1).xlsx" ] && echo link || echo file)" file
ok src_untouched "$(cd "$W/files" && sha256sum * | sha256sum)" "$sha0"
O3=$(PRG_RECALC=0 "$H/prg-silo.sh" corpus "$W/files" 2>/dev/null); ok toggle_rebuild "$(uv "$O3")" 5
rm -rf "$HOME/.copilot/session-state/$COPILOT_AGENT_SESSION_ID"
echo "b4-recalc: $pass pass, $fail fail"; [ "$fail" = 0 ]
