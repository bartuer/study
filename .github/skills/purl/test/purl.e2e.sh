#!/usr/bin/env bash
# 106 Z.3 E2E (live network): one utterance, 2 sources -> purl x2 -> prg ask -> answer.json
# must cite >= 1 file per source (cells or token_stream; files mapped to src via purl.prg.jsonl).
# Usage: purl.e2e.sh [DIR] [Q]   env SRCS="wikipedia:XLOOKUP msdocs:XLOOKUP" KEY=XLOOKUP
set -uo pipefail
R="$(cd "$(dirname "${BASH_SOURCE[0]}")/../../../.." && pwd)"
D="${1:-$(mktemp -d /tmp/purl.e2e.XXXX)}"; Q="${2:-What does XLOOKUP do and which Office version introduced it?}"
SRCS="${SRCS:-wikipedia:XLOOKUP msdocs:XLOOKUP}"
KEY="${KEY:-XLOOKUP}"   # relevance: >= 1 cited file per source must contain KEY (not just "a file was cited")
mkdir -p "$D"; export PRG_ASK_OUT="$D.out"; rm -rf "$PRG_ASK_OUT"; mkdir -p "$PRG_ASK_OUT"
want=()
while IFS= read -r sq; do
  s="${sq%%:*}"; q="${sq#*:}"; want+=("$s")
  "$R/.github/skills/purl/purl.sh" "$s" "$q" "$D" -n 2 >/dev/null || { echo "FAIL purl $s rc $?"; exit 1; }
done < <(printf '%s\n' "$SRCS" | sed -E 's/ ([a-z]+):/\n\1:/g')
"$R/.github/skills/prg/prg-ask.sh" "$D" "$Q" >/dev/null 2>"$D.ask.err" || { echo "FAIL prg-ask"; tail -3 "$D.ask.err"; exit 1; }
A="$PRG_ASK_OUT/answer.json"
# cited base files: strip the .prg.md/.prg.jsonl artifact suffix, map to src via the manifest
jq -r --slurpfile M <(jq -c . "$D/purl.prg.jsonl") '
  ($M | map(select(.src) | (.file|split("/")|last) as $b | {key:$b, value:.src}, {key:($b|sub("\\.prg\\.json$";".md")), value:.src}) | from_entries) as $src
  | [.. | objects | .file? // empty | strings | sub("\\.prg\\.(md|jsonl)$";"") | split("/") | last]
  | unique | map("\($src[.] // "?")\t\(.)") | .[]' "$A" > "$D.cites"
rc=0
for s in "${want[@]}"; do
  n=$(awk -F'\t' -v s="$s" '$1==s' "$D.cites" | wc -l)
  k=$(awk -F'\t' -v s="$s" '$1==s{print $2}' "$D.cites" | while IFS= read -r f; do grep -qi -- "$KEY" "$D/$f" 2>/dev/null && echo "$f"; done | wc -l)
  if [ "$n" -ge 1 ] && [ "$k" -ge 1 ]; then echo "PASS $s cited $n file(s), $k contain '$KEY': $(awk -F'\t' -v s="$s" '$1==s{printf "%s ",$2}' "$D.cites")"
  elif [ "$n" -ge 1 ]; then echo "FAIL $s cited $n file(s) but none contain '$KEY' (off-topic hits)"; rc=1
  else echo "FAIL $s cited 0 files"; rc=1; fi
  for f in $(awk -F'\t' -v s="$s" '$1==s{print $2}' "$D.cites"); do head -c 1 "$D/$f" 2>/dev/null | grep -q '{' && { echo "FAIL $s: $f is raw JSON, not text"; rc=1; }; done
done
echo "purl.e2e: answer.json -> $A rc $rc"; exit $rc
