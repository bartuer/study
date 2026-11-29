#!/usr/bin/env bash
# ae-meta-merge.sh BASE OURS THEIRS -- git merge driver for askbench-eval <iter>/meta.json (plan 96 J.3).
# Every shard of an iter writes the SAME meta.json (pair_bench write_meta/mark_status), so 28
# concurrent writers rebasing it hit add/add + content conflicts ("could not apply", c04 PUSH FAILED
# after 5 tries in h4.11w).  ae-sync.sh registers this driver in the clone's LOCAL config
# (.git/info/attributes + merge.aemeta.driver) so the rebase merges instead of stopping:
#   * OURS (the upstream side during a rebase) keeps every scalar key ("first wins", write_meta);
#     keys only THEIRS has are added.
#   * runs = ordered union; model = sorted union of the comma list; n_rows = max;
#     status = complete > partial > aborted (aborted_* kept only when the result is aborted).
# Result is written to OURS (git's %A).  Exit 0 = merged; 1 = unparsable JSON -> git keeps the conflict.
set -uo pipefail
[ $# -ge 3 ] || { sed -n '2,10p' "$0" >&2; exit 2; }
A=$2 B=$3
ja=$(jq -c . "$A" 2>/dev/null) || exit 1; jb=$(jq -c . "$B" 2>/dev/null) || exit 1
[ -n "$ja" ] || ja=null; [ -n "$jb" ] || jb=null
jq --indent 1 -n --argjson a "$ja" --argjson b "$jb" '
  def rank: {"complete":3,"partial":2,"aborted":1}[. // ""] // 0;
  if $a == null then $b elif $b == null then $a else
  ($b + $a) as $m
  | (($a.runs // []) + (($b.runs // []) - ($a.runs // []))) as $runs
  | ([$a.model, $b.model] | map(select(. != null and . != "") | split(",")) | add // [] | unique | join(",")) as $model
  | ([$a.status, $b.status] | max_by(rank)) as $st
  | $m + {runs: $runs, status: $st}
  | if ($a | has("runs")) or ($b | has("runs")) then . else del(.runs) end
  | if ($a | has("status")) or ($b | has("status")) then . else del(.status) end
  | if ($a.n_rows != null or $b.n_rows != null) then .n_rows = ([$a.n_rows // 0, $b.n_rows // 0] | max) else . end
  | if $model != "" then .model = $model else . end
  | if $st != "aborted" then del(.aborted_why, .aborted_utc) else . end
  end' >"$A.aemerge" 2>/dev/null && [ -s "$A.aemerge" ] && mv "$A.aemerge" "$A" || { rm -f "$A.aemerge"; exit 1; }
