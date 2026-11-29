#!/usr/bin/env bash
# clean-spec.sh <corpus-dir> [--force] [--dry] [--key]  -- plan 115 C.1 (G1/G4): ONE model call per corpus -> clean spec.
#
#   1. deterministic build first: `prg-silo.sh corpus DIR` (bin2md --corpus) -> OUT (schema/join artifacts).
#   2. h = sha256(schema + join.prg.jsonl + prompt + model)[0:16] (119 E.5; --key prints it) = the cache key: same h
#      in DIR/clean.spec.json -> reuse, 0 calls ("CACHED"); applying a spec leaves those inputs, so h is stable
#      (was the schema alone: a stale spec survived join/prompt/model changes).
#   3. trigger (G4): >= 1 table with >= 100k rows, or >= 8 tables, or a column bin2md refused/left untyped;
#      else "SKIP" (deterministic build alone) unless --force (which also bypasses the cache: a fresh call).
#   4. prompt = clean-spec-prompt.py (plan 117 B): one line per row-axis table with >= 2 columns (names + types +
#      twin flags, no cells; sqlnames > 24 chars shown as alias T<n>), join.prg.jsonl candidates as key groups +
#      partial joins, refusals.  The model's T<n> are mapped back to real sqlnames (<= 128 chars, bin2md 117 B.1)
#      and the spec trimmed to 1 KB before the gate.  ONE prg-llm.sh call, forced tool whose
#      input_schema IS schema/clean-spec.schema.json; output minified, h overwritten with the real hash,
#      gated by schema/validate.py --clean-spec (size <= 1 KB, names) -> DIR/clean.spec.json.
#   5. rebuild: prg-silo.sh corpus DIR again -- the spec sha is in its build key (.built spec=), so bin2md
#      --corpus --clean-spec runs; OUT/clean.prg.json reports applied/rejected/indexes.
#   4b. 117 S.3: post-validator (clean-spec-prompt.py post) + at most ONE repair call; drops + prompt_sha logged
#      to DIR/.clean-spec.meta.jsonl (hidden: not a corpus file).
#   Rejected model output: NOT written, exit 6, "clean-spec: REJECT", meta {rejected:true,why} (119 E.5 arm label).
# stdout: one line  "clean-spec: <CACHED|WROTE|SKIP|REJECT> DIR h=.. bytes=.. calls=.. ms=.. tokens=in/out aiu=.. out=OUT"
# env: CLEAN_SPEC_LLM (default prg-llm.sh; tests stand a fake model in); PRG_LLM_CALLS_LOG / PRG_LLM_MODEL pass through to prg-llm.sh; CLEAN_SPEC_EFFORT (default low, 117 B.2:
#      reasoning_effort -- medium/default cost 1.5-2.5x the output tokens and 2x the wall on h20a7).  117 B.2: the
#      "answer immediately" header line halves the reasoning tokens left at low (cd25 300 -> 93, same t).
# AIU = rate card fix.archive/copilot-cost.md (gpt-6.1-sol: 200 in / 1000 out AIU per 1M tokens).
set -euo pipefail
H="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
DIR=; FORCE=0; DRY=0; KEY=0
for a in "$@"; do case "$a" in --force) FORCE=1;; --dry) DRY=1;; --key) KEY=1;; -h|--help) sed -n 2,20p "$0"; exit 0;; *) DIR="$a";; esac; done
[ -n "$DIR" ] && DIR="$(cd "$DIR" && pwd)" || { echo "usage: clean-spec.sh <corpus-dir> [--force] [--dry] [--key]" >&2; exit 2; }
t0=$(date +%s%N); ms() { echo $(( ($(date +%s%N)-t0)/1000000 )); }
OUT="$("$H/prg-silo.sh" corpus "$DIR" 2>/dev/null)" || { echo "clean-spec: prg-silo corpus failed on '$DIR'" >&2; exit 5; }
SJ="$OUT/schema.prg.json"; [ -s "$SJ" ] || { echo "clean-spec: SKIP $DIR no schema.prg.json (no table) out=$OUT"; exit 0; }
HASH=$( { cat "$SJ" "$OUT/join.prg.jsonl" "$OUT/schema.prg.sql" "$H/clean-spec-prompt.py" 2>/dev/null; sed -n "/^{ cat <<.EOF.$/,/^EOF$/p" "$0"; echo "${PRG_LLM_MODEL:-gpt-6.1-sol}"; } | sha256sum | cut -c1-16); SPEC="$DIR/clean.spec.json"   # 119 E.5 key
[ "$KEY" = 1 ] && { echo "$HASH"; exit 0; }
if [ "$FORCE" = 0 ] && [ -s "$SPEC" ] && [ "$(jq -r .h "$SPEC" 2>/dev/null)" = "$HASH" ]; then
  echo "clean-spec: CACHED $DIR h=$HASH bytes=$(wc -c <"$SPEC") calls=0 ms=$(ms) out=$OUT"; exit 0; fi
read -r NT MAXR NREF < <(jq -r '[(.tables|length), ([.tables[].shape.rows]|max // 0)] | @tsv' "$SJ" | tr '\n' ' '; grep -c -- '--refused' "$OUT/schema.prg.sql" || true)
if [ "$FORCE" = 0 ] && [ "${MAXR:-0}" -lt 100000 ] && [ "${NT:-0}" -lt 8 ] && [ "${NREF:-0}" = 0 ]; then
  echo "clean-spec: SKIP $DIR tables=$NT max_rows=$MAXR refused=$NREF (G4 trigger not met; --force) out=$OUT"; exit 0; fi
P=$(mktemp); trap 'rm -f "$P" "$P".*' EXIT
set +o pipefail   # prompt block truncates with head: SIGPIPE upstream must not abort (115/D 0abe01, cd06 425 join lines)
{ cat <<'EOF'
You write the CLEAN SPEC for a folder of tables already loaded into SQLite by bin2md. Return ONLY the tool call.
Answer immediately from the listing: no analysis, no verification.  k FIRST (117 S.3): the spec only ADDS hints,
so give one k edge per table pair that "joins per table pair" shows sharing an id (prefer contain >= 0.8, a kid
side, many shared values), until every listed table that has such a pair is connected.
Fields (all optional except h): t=[[table,col,"date|num|key"]] typed twins bin2md must add for RAW columns whose
values are dates/numbers/ids stored as text (it then creates col__dt / col__num / col__key); k=[["t.c","t.c",card]]
equality join edges (use the __key twin when one exists on both sides, card 1:n|n:1|1:1|n:n); i=[[table,[cols]]]
indexes only on BIG tables' join/filter columns; g=[[table,[grain cols]]] the row grain (unique id cols);
u=[[view,[tables]]] only when several tables are parts of one; n= <=200 char note for the query planner
(which twin to use for joins/sums/dates; <= 120 chars). Use EXACT table/column names below; a long table name is
shown as an alias T<n> -- write the alias, it is mapped back. "X__all" is a view over fragment tables of one
table. Give t for the listed mixed/untyped date targets FIRST; never spend t on a column marked DT (its __dt
already exists), nor on any column whose requested twin already exists. For a BIG fact table's distinct date
roles, use separate [join key,date twin] indexes (within the i budget): an index with several date columns
cannot serve their independent range filters. t is never on a join column.
BUDGET (117 S.3): <= 8 k, <= 4 t, <= 3 i, g/u only if essential, n <= 60 chars;
total <= 1 KB AFTER aliases are expanded -- over it, t then k is trimmed (k is worth more than t).
h: write "00000000".
EOF
  echo
  python3 "$H/clean-spec-prompt.py" prompt "$OUT" "$P.map"   # 117 B: T<n> aliases, one line/table, key groups
  grep -- '--refused' "$OUT/schema.prg.sql" | sed 's/^ *//' | head -20
} > "$P"
set -o pipefail
PB=$(wc -c <"$P")
# the tool's input_schema = clean-spec.schema.json minus descriptions/title and (117 B.2) minus the
# pattern/size limits (-435 input tokens on cd25); the full schema still gates the output (validate.py).
jq 'walk(if type=="object" then del(.description, .title, ."$schema", .pattern, .maxItems, .minItems, .uniqueItems,
  .additionalProperties, .maxLength) else . end)' "$H/schema/clean-spec.schema.json" > "$P.tool"
if [ "$DRY" = 1 ]; then cat "$P"; echo "clean-spec: DRY prompt_bytes=$PB" >&2; exit 0; fi
PH=$(sha256sum "$P" | cut -c1-16)   # 117 S.3: prompt hash per corpus (two corpora, one prompt = a leak: cd12 = cd13)
U="$P.usage"; : > "$U"; tm=$(date +%s%N)
call() { PRG_LLM_USAGE_LOG="$U" "${CLEAN_SPEC_LLM:-$H/prg-llm.sh}" - --tool-schema "$P.tool" --tool-name clean_spec \
  --max-tokens 1200 --effort "${CLEAN_SPEC_EFFORT:-low}" < "$1" > "$P.out" 2>"$P.err" || { echo "clean-spec: model call failed rc=$? ($(head -c 200 "$P.err"))" >&2; exit 3; }
  jq -c --arg h "$HASH" '.h=$h | with_entries(select(.value != null and .value != [] and .value != ""))' "$P.out" > "$P.spec" 2>/dev/null \
    || { echo "clean-spec: model output not JSON: $(head -c 300 "$P.out")" >&2; exit 6; }
  python3 "$H/clean-spec-prompt.py" back "$P.map" "$P.spec" 2>"$P.trim" || { echo "clean-spec: alias map-back failed" >&2; exit 6; }
  python3 "$H/clean-spec-prompt.py" post "$OUT" "$P.spec" "$P.drop" 2>/dev/null || { echo "clean-spec: post-validator failed" >&2; exit 6; }; }
# 117 S.3 post-validator (model-free; the spec only ADDS): drop k with n_shared=0 / no column / n:n without kid,
# drop a date|num t on a join endpoint or kid.  Something dropped -> ONE repair call (the prompt + the drops),
# whose output is post-validated again (and its drops kept); the drops go to DIR/.clean-spec.meta.jsonl.
: > "$P.drop"; call "$P"; REP=0; ND=$(wc -l <"$P.drop")
if [ "$ND" -gt 0 ]; then
  { cat "$P"; echo; echo "== REJECTED in your previous answer (the spec only adds; keep everything else) =="
    jq -r '"\(.f) \(.e|tojson): \(.why)"' "$P.drop" | head -20
    echo "Return the corrected spec: no k edge without shared values, no date/num twin on a join key."; } > "$P.rep"
  cp "$P.spec" "$P.spec0"; call "$P.rep"; REP=1; fi
MMS=$(( ($(date +%s%N)-tm)/1000000 )); CALLS=$(wc -l <"$U"); TI=$(jq -s 'map(.usage.prompt_tokens // 0)|add // 0' "$U"); TO=$(jq -s 'map(.usage.completion_tokens // 0)|add // 0' "$U")
AIU=$(awk -v i="$TI" -v o="$TO" 'BEGIN{printf "%.3f", (i*200 + o*1000)/1e6}')
VDB=(); [ -f "$OUT/case.prg.db" ] && VDB=(--db "$OUT/case.prg.db")   # 115 U.3: k:no_overlap
if ! python3 "$H/schema/validate.py" --clean-spec "${VDB[@]}" "$P.spec" >"$P.val" 2>&1; then
  WHY=$(head -c 300 "$P.val" | tr '\n' ' ')
  jq -nc --arg h "$HASH" --arg ph "$PH" --argjson pb "$PB" --argjson rep "$REP" --arg why "$WHY" \
    '{h:$h, prompt_sha:$ph, prompt_bytes:$pb, repair:$rep, rejected:true, why:$why}' >> "$DIR/.clean-spec.meta.jsonl"
  echo "clean-spec: REJECT $DIR h=$HASH calls=$CALLS model_ms=$MMS prompt_sha=$PH why=$WHY -- spec not written; deterministic build stands out=$OUT"; exit 6; fi
cp "$P.spec" "$SPEC"
jq -nc --arg h "$HASH" --arg ph "$PH" --argjson pb "$PB" --argjson rep "$REP" --slurpfile d "$P.drop" \
  '{h:$h, prompt_sha:$ph, prompt_bytes:$pb, repair:$rep, dropped:$d}' >> "$DIR/.clean-spec.meta.jsonl"
OUT="$("$H/prg-silo.sh" corpus "$DIR" 2>/dev/null)" || { echo "clean-spec: rebuild with spec failed" >&2; exit 5; }
AP=$(jq -r '"applied=\(.applied|length) rejected=\(.rejected|length) indexes=\(.indexes) index_ms=\(.index_ms)"' "$OUT/clean.prg.json" 2>/dev/null || echo "applied=?")
echo "clean-spec: WROTE $DIR h=$HASH bytes=$(wc -c <"$SPEC") calls=$CALLS model_ms=$MMS ms=$(ms) prompt_bytes=$PB prompt_sha=$PH dropped=$(wc -l <"$P.drop") repair=$REP tokens=$TI/$TO aiu=$AIU $AP$(sed -n 1p "$P.trim" | sed "s/^/ /") out=$OUT"
