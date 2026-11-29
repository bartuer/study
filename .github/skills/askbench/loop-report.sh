#!/usr/bin/env bash
# loop-report.sh -- plan 74 A2: one iteration's ledger as one table, plus delta vs a previous one.
# usage: loop-report.sh ITER [ITER_PREV] [--flips]
#   ITER = dir holding ledger.jsonl (or the ledger file itself, or a bare name under
#          ${ASKBENCH_EVAL:-/workspace/askbench-eval}/).  Rows = ledger.sh D4 rows.
# line 1 (grep-able, plan 74 :test_tool:): qs=<n> pass=<p> rate=<%> [prev qs=.. pass=.. d_pass=..]
# then: per verdict, per why (triage class), per D3 question class (n/pass), provenance shas.
# --flips (plan 75 C2, the D5 gate read-off): qid-level diff over the qids ITER holds (key case/q),
#   line 1: flips=<PASS->FAIL> gains=<FAIL->PASS> qs=<n> [unmatched=<qids not in PREV>]
#   then one row per flip: FLIP <case>/<q> <class> <prev verdict>-><verdict> <why_grade> <run>
# line 3 (plan 77 A4): meta arm=<a> provider=<p> model=<m> source=<s>  from <ITER>/meta.json,
#   or `meta=absent` (old iterations: nothing invented).
# Exit 0 printed; 2 = no ledger.  Model-free (jq only).
set -uo pipefail
EV="${ASKBENCH_EVAL:-/workspace/askbench-eval}"
led() { local p=$1; [ -d "$p" ] || [ -f "$p" ] || p="$EV/$p"
        if [ -d "$p" ] && ! [ -s "$p/ledger.jsonl" ] && ls "$p"/shard.*/ledger.jsonl >/dev/null 2>&1; then
          local t; t=$(mktemp /tmp/loop-report.XXXXXX); cat "$p"/shard.*/ledger.jsonl > "$t"; p=$t   # un-merged iter
        fi; [ -d "$p" ] && p="$p/ledger.jsonl"
        [ -s "$p" ] || { echo "loop-report: no ledger at $p" >&2; exit 2; }; echo "$p"; }
FL=0; A=(); for x in "$@"; do [ "$x" = --flips ] && FL=1 || A+=("$x"); done; set -- "${A[@]}"
[ $# -ge 1 ] || { sed -n '2,11p' "$0" >&2; exit 2; }
MD=$1; [ -d "$MD" ] || [ -f "$MD" ] || MD="$EV/$MD"; [ -f "$MD" ] && MD=$(dirname "$MD")
MJ=$(jq -c . "$MD/meta.json" 2>/dev/null || echo null)
L=$(led "$1") || exit 2; P=""; [ $# -ge 2 ] && { P=$(led "$2") || exit 2; }
if [ $FL = 1 ]; then
  [ -n "$P" ] || { echo "loop-report: --flips needs ITER_PREV" >&2; exit 2; }
  jq -nr --slurpfile a "$L" --slurpfile b "$P" '
    ($b | map({key: (.case + "/" + .q), value: .}) | from_entries) as $pv
    | [$a[] | . as $r | {r: $r, p: $pv[$r.case + "/" + $r.q]}] as $x
    | ($x | map(select(.p != null and .p.verdict == "PASS" and .r.verdict != "PASS"))) as $fl
    | ($x | map(select(.p != null and .p.verdict != "PASS" and .r.verdict == "PASS"))) as $gn
    | ($x | map(select(.p == null)) | length) as $um
    | "flips=\($fl | length) gains=\($gn | length) qs=\($a | length)" + (if $um > 0 then " unmatched=\($um)" else "" end),
      ($fl[] | "FLIP \(.r.case)/\(.r.q) \(.r.class) \(.p.verdict)->\(.r.verdict) \(.r.why_grade // "") \(.r.run // "")")'
  exit 0
fi
jq -nr --slurpfile a "$L" --slurpfile b "${P:-/dev/null}" --arg la "$L" --arg lb "$P" --argjson m "$MJ" '
  def cnt(f): group_by(f) | map({key: (.[0] | f | tostring), value: length}) | from_entries;
  def npass: map(select(.verdict == "PASS")) | length;
  def pct(p; n): if n == 0 then "0" else ((p * 1000 / n | floor) / 10 | tostring) end;
  def d(x; y): (x - y) as $v | if $v > 0 then "+\($v)" else "\($v)" end;
  def tbl(t; f): ($a | cnt(f)) as $x | ($b | cnt(f)) as $y
    | "-- \(t)", ((($x | keys) + ($y | keys) | unique)[] as $k
        | "  \($k)\t\($x[$k] // 0)" + (if $lb != "" then "\t(prev \($y[$k] // 0), \(d($x[$k] // 0; $y[$k] // 0)))" else "" end));
  ($a | length) as $n | ($a | npass) as $p | ($b | length) as $bn | ($b | npass) as $bp
  | "qs=\($n) pass=\($p) rate=\(pct($p; $n))%"
    + (if $lb != "" then " prev qs=\($bn) pass=\($bp) rate=\(pct($bp; $bn))% d_pass=\(d($p; $bp))" else "" end),
    "ledger=\($la)" + (if $lb != "" then " prev=\($lb)" else "" end),
    (if $m == null then "meta=absent" else "meta arm=\($m.arm) provider=\($m.provider) model=\($m.model) source=\($m.source)" end),
    "429 startup_failures=\($a | map(.s429 // 0) | add // 0) session_errors=\($a | map(.e429 // 0) | add // 0) (SDK, not lserver upstream counts)",
    tbl("verdict"; .verdict),
    tbl("why (triage class)"; .why),
    "-- qclass\tn\tpass" + (if $lb != "" then "\tprev n/pass" else "" end),
    (($a + $b | map(.class) | unique)[] as $c
      | ($a | map(select(.class == $c))) as $x | ($b | map(select(.class == $c))) as $y
      | "  \($c)\t\($x | length)\t\($x | npass)" + (if $lb != "" then "\t\($y | length)/\($y | npass)" else "" end)),
    "-- prg_sha \($a | map(.prg_sha) | unique | join(","))  grade_sha \($a | map(.grade_sha) | unique | join(","))  boxes \($a | map(.box) | unique | join(","))",
    "-- missing why: \($a | map(select((.why // "") == "")) | length)  untriaged non-PASS: \($a | map(select(.verdict != "PASS" and .why == "untriaged")) | length)"
'
