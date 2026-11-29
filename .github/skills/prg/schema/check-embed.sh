#!/usr/bin/env bash
# check-embed.sh — no-drift guard: the JSON Schema embedded in SKILL.md MUST
# equal the compiled schema/parse.schema.min.json byte-for-byte.  Exit 0 in
# sync, 1 on drift.  (Plan 43 CKP-2.3.)
#
# The embed is delimited in SKILL.md by these exact marker lines so extraction
# is unambiguous:
#   <!-- prg:parse-schema:begin -->
#   ```json
#   {...one line...}
#   ```
#   <!-- prg:parse-schema:end -->
set -euo pipefail

here="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
skill="${here}/../SKILL.md"
minf="${here}/parse.schema.min.json"

[ -f "$skill" ] || { echo "check-embed: SKILL.md not found at $skill" >&2; exit 1; }
[ -f "$minf" ]  || { echo "check-embed: min schema not found (run the regen pipe first)" >&2; exit 1; }

# Extract the single json line between the begin marker's ```json fence and the
# closing fence.
embedded="$(awk '
  /<!-- prg:parse-schema:begin -->/ {inblk=1; next}
  /<!-- prg:parse-schema:end -->/   {inblk=0}
  inblk && /^```/ {infence = !infence; next}
  inblk && infence {print}
' "$skill")"

if [ -z "$embedded" ]; then
  echo "check-embed: no embedded parse-schema block found in SKILL.md" >&2
  exit 1
fi

if diff <(printf '%s\n' "$embedded") "$minf" >/dev/null 2>&1; then
  echo "check-embed: IN SYNC"
else
  echo "check-embed: DRIFT — embedded block != $minf" >&2
  diff <(printf '%s\n' "$embedded") "$minf" >&2 || true
  exit 1
fi

# plan 90 B.1: the step schemas derive from ONE source each -- no drift allowed.
#   ask-intent $defs.slots.{source,term,task} title/description == slots.schema.min.json (the model's slot contract)
#   ask-query  $defs.op == answer.schema.json sql[].op (the manifest entry IS an answer.sql[] item)
#   every *.schema.json is a valid Draft 2020-12 schema
rc=0
same() { if [ "$(jq -cS "$2" "$1")" = "$(jq -cS "$4" "$3")" ]; then echo "check-embed: IN SYNC $5"; else echo "check-embed: DRIFT $5" >&2; rc=1; fi; }
for k in source term task; do
  same "$here/ask-intent.schema.json" ".\"\$defs\".slots.properties.$k|{title,description}" \
       "$here/slots.schema.min.json" ".properties.$k|{title,description}" "ask-intent slots.$k == slots.schema.min.json"
done
same "$here/ask-query.schema.json" '."$defs".op' "$here/answer.schema.json" '.properties.sql.items.properties.op' \
     "ask-query \$defs.op == answer.schema.json sql[].op"
if python3 -c 'import jsonschema' 2>/dev/null; then
  for f in "$here"/*.schema.json; do
    python3 -c 'import json,sys,jsonschema; jsonschema.Draft202012Validator.check_schema(json.load(open(sys.argv[1])))' "$f" 2>/dev/null \
      || { echo "check-embed: INVALID schema $(basename "$f")" >&2; rc=1; }
  done
  [ "$rc" = 0 ] && echo "check-embed: all schema/*.schema.json valid Draft 2020-12"
fi
exit "$rc"

