#!/usr/bin/env bash
# prg-links.sh DIR -- cross-file value links of a case folder (bin2md --join graph), one line per
# linked table pair: A."col" ~ B."col" (n shared).  The planner reads it beside schema.prg.sql to
# find a partner FILE the question never names (75/D.joinmiss_single).  Cap: 8 KB.
set -uo pipefail
HERE="$(cd "$(dirname "$0")" && pwd)"
[ -d "${1:-}" ] || { echo "usage: prg-links.sh DIR" >&2; exit 2; }
OUT="$("$HERE/prg-silo.sh" corpus "$1")" || exit 5
[ -s "$OUT/join.prg.jsonl" ] || exit 0
echo "-- LINKS: tables in different files whose columns share values (join candidates)"
jq -rs --slurpfile S "$OUT/schema.prg.json" -f "$HERE/jq/links.jq" "$OUT/join.prg.jsonl" 2>/dev/null | head -c 8000
