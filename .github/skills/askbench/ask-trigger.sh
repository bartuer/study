#!/usr/bin/env bash
# 139/140 trigger audit: one row per real prg-ask run in pair_<tag> traces (run on each box).
# host case class(BYPASS|FULL:<why>|NODB|NOCORPUS|TOKONLY|BIGTABLE|NOMARK)+BATCH+PC  ask_s  case_wall  n_asks  markers
# rows with empty markers are follow-up tool outputs that echo ask paths -- drop them (see fix.archive/w7z3-trigger-audit.md).
R=$(ls -d /workspace/ssg-sim/pair_${1:-w7z3}_* 2>/dev/null | head -1)/r1/onx/traces
for E in "$R"/*/aserver/*/events.jsonl; do
  c=$(basename "$(dirname "$(dirname "$(dirname "$E")")")" | sed -E 's/-[0-9a-f]{8}$//')
  jq -r --arg c "$c" --arg h "$(hostname)" '
    def ts: .timestamp | sub("\\.[0-9]+Z$";"Z") | fromdateiso8601;
    . as $a
    | ($a|map(select(.type=="tool.execution_complete" and ((.data.result.content // "")|test("prg-ask stage:|prg ask: answer\\.json|prg-ask 139"))))) as $y
    | (($a|map(select(.timestamp))|last|ts) - ($a|map(select(.timestamp))|first|ts)) as $wall
    | if ($y|length)==0 then "\($h)\t\($c)\tNOASK\t-\t\($wall)\t0" else
      $y[] as $z | ($a|map(select(.type=="tool.execution_start" and .data.toolCallId==$z.data.toolCallId))|.[0]) as $x
      | ($z.data.result.content) as $o
      | (if ($o|test("corpus build failed")) then "NOCORPUS"
         elif ($o|test("139 B.1: SIMPLE")) then "BYPASS"
         elif ($o|test("139 B.1: not SIMPLE")) then "FULL:" + ($o|capture("not SIMPLE \\((?<w>[a-z.]+)")|.w)
         elif ($o|test("tokens-only \\(no case")) then "NODB"
         elif ($o|test("tokens-only")) then "TOKONLY"
         elif ($o|test("token stream skipped \\(bigtable|bigtable: 1|BIGTABLE")) then "BIGTABLE"
         else "NOMARK" end) as $k
      | (if ($o|test("140 full_agg")) then "+BATCH" else "" end) as $b
      | (if ($o|test("plan.cache: hit|plan cache: hit|plan-cache hit")) then "+PC" else "" end) as $pc
      | (if ($o|test("rows are a cut")) then "+CUT" else "" end) as $cut
      | "\($h)\t\($c)\t\($k)\($b)\($pc)\($cut)\t\(($z|ts) - ($x|ts))\t\($wall)\t\($y|length)\t\([$o|scan("prg-ask(?: [0-9]+ [A-Z.0-9]+)?: [a-z-]+")]|unique|join(";"))" end' <(jq -s . "$E" 2>/dev/null)
done
