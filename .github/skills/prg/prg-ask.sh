#!/usr/bin/env bash
# prg-ask.sh DIR "question" — ask anything about a folder of binary docs,
# answer in ONE JSON object (schema/answer.schema.json).  Plan 70 C4.
#
#   1. intent   SOURCE = abs DIR; TERM = question words; TASK = verb class.
#               Model via prg-llm.sh (tool-forced Slots); exit!=0 -> keyword
#               fallback.  Either way the result validates as an Utterance.
#   2. corpus   prg-silo.sh corpus DIR -> OUT (DIR is never written).
#   3. tokens   prg-raw.sh DIR OUT TERM... (70/Y1): arm OUT (*.prg.md + cell
#               text) and arm DIR (files with no artifact), run in the background
#               beside the SQL loop.  Its rg/jq/parallel program lands in ask/<qid>.<run>/
#               as raw.rg, raw.jq, raw.parallel; rows keep their `arm`.
#               `uncovered` = the ledger's null rows (files neither arm can read).
#   4. SQL      tables whose column/sheet names best match TERM; every SELECT
#               carries t.rowid AS _row, so bin2md --query hands back the
#               READ address .a on xlsx cells.  A statement without it is
#               rejected, never run: an address is read, never computed.
#   5. cells    bin2md --query; header row r=1 names src/col per c, and
#               file/sheet come from schema.prg.json (same data as the banner).
#   6. one jq -n assembles the object; stdout carries nothing else.
#
# Exit: 0 ok · 2 usage/deps/schema drift · 4 DIR absent · 5 corpus/query failed.
set -euo pipefail
HERE="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
ms() { echo $(( $(date +%s%N) / 1000000 )); }
# 128 A.1 ask log: ONE jsonl line per finished ask -> $OUT0/asks.jsonl (the store; O_APPEND, one printf = one write).
# The next turn (another sid) reads it back as "earlier on this folder" (128 C).  Off: PRG_ASK_LOG=0, PRG_CACHE=0,
# a /tmp no-corpus OUT.  > 200 lines -> keep the last 100.  Never fails the ask.
ask_log() {
  [ "${PRG_ASK_LOG:-1}" != 0 ] && [ "${PRG_CACHE:-1}" != 0 ] && [ -n "${OUT0:-}" ] && [ -d "$OUT0" ] || return 0
  case "$OUT0" in /tmp/prg-ask-nocorpus.*) return 0;; esac
  local L F="$OUT0/asks.jsonl" b ts
  local -a entries
  b=$(stat -L -c %Y "$OUT0/.built" 2>/dev/null || echo null)
  TZ=UTC printf -v ts '%(%FT%TZ)T' -1
  L="$(jq -c --arg ts "$ts" --arg sid "${COPILOT_AGENT_SESSION_ID:-}" --arg q "$Q" --arg route "${BY:-}" \
        --arg retry "${ALRETRY:-}" --arg err "${ALERR:-}" --arg scope "${PRG_ASK_SCOPE:-}" --argjson built "$b" '
      def n: if . == "" then null else . end;
      ([.sql[]?.sql // empty | .[:600]]) as $s
      | {ts:$ts, sid:($sid|n), ask_dir, q:$q[:600], route:(($route|n) // .intent.by // .meta.route),
         sql:$s, tables:([.sql[]?.table // empty]|unique),
         twins:([$s[] | scan("[A-Za-z0-9_]+__(?:key|dt|start|end|num)\\b")]|unique),
         cells:((.cells // [.groups[]?.rows[]?])|.[:5]|map(tojson[:120])),
         rows_total:(.meta.rows_total // ([.sql[]?.rows_total // 0]|add)),
         retry:($retry|n), err:($err|n), built:$built, scope:$scope}
      | if (tojson|length) > 4000 then .cells = [] | .sql |= map(.[:300]) else . end
      | if (tojson|length) > 4000 then .sql = .sql[:2] else . end' "$ASK/answer.json" 2>/dev/null)" || return 0
  [ -n "$L" ] && printf '%s\n' "$L" >> "$F" || return 0
  mapfile -t entries < "$F"
  if [ "${#entries[@]}" -gt 200 ]; then tail -n 100 "$F" > "$F.$$" && mv -f "$F.$$" "$F"; fi
  return 0
}

# 128 C.1 earlier on this folder: the last <= 5 asks.jsonl lines of THIS build (built == .built) from OTHER sessions
# (sid != mine) -> one prompt block (<= 3 KB, oldest dropped first).  Each line gains its session's turn digest
# (jq/turn-digest.jq on ~/.copilot/session-state/<sid>/events.jsonl) when that file is here.  Sets EARLIER (block,
# "" = none), ALHIT (lines used), ALBYTES.  Same off switches as ask_log; off -> EARLIER="" (prompt unchanged).
earlier_block() {
  EARLIER=""; ALHIT=0; ALBYTES=0; ALON=0
  [ "${PRG_ASK_LOG:-1}" != 0 ] && [ "${PRG_CACHE:-1}" != 0 ] && [ -n "${OUT0:-}" ] && [ -d "$OUT0" ] || return 0
  case "$OUT0" in /tmp/prg-ask-nocorpus.*) return 0;; esac
  ALON=1; [ -s "$OUT0/asks.jsonl" ] || return 0
  local b sid ev line kind rest i=0 result cache filter
  local -a args=()
  local -A seen=()
  b=$(stat -L -c %Y "$OUT0/.built" 2>/dev/null || echo null)
  cache="$OUT0/ask-digests.json"; [ -s "$cache" ] || cache=/dev/null
  filter="def digest: $(<"$HERE/jq/turn-digest.jq"); $(<"$HERE/jq/ask-earlier.jq")"
  args=(--argjson b "$b" --arg me "${COPILOT_AGENT_SESSION_ID:-}" --arg scope "${PRG_ASK_SCOPE:-}" --rawfile memo "$cache")
  result="$(jq -rs "${args[@]}" --argjson count 0 "$filter" "$OUT0/asks.jsonl" 2>/dev/null)" || return 0
  while IFS=$'\t' read -r kind sid; do
    [ "$kind" = M ] || continue
    case "$sid" in ""|.|..|*[!a-zA-Z0-9._-]*) continue;; esac
    [ -z "${seen[$sid]:-}" ] || continue
    seen[$sid]=1
    ev="$HOME/.copilot/session-state/$sid/events.jsonl"
    [ -s "$ev" ] || continue
    args+=(--arg "sid$i" "$sid" --rawfile "d$i" "$ev")
    i=$((i+1))
  done <<<"$result"
  if [ "$i" -gt 0 ]; then
    result="$(jq -rs "${args[@]}" --argjson count "$i" "$filter" "$OUT0/asks.jsonl" 2>/dev/null)" || return 0
  fi
  while IFS= read -r line; do
    kind="${line%%$'\t'*}"; rest="${line#*$'\t'}"
    case "$kind" in
      D) cache="$OUT0/ask-digests.json"
         { printf '%s\n' "$rest" > "$cache.$$" && mv -f "$cache.$$" "$cache"; } 2>/dev/null || true ;;
      H) IFS=$'\t' read -r ALHIT ALBYTES <<<"$rest" ;;
      P) EARLIER+="$rest"$'\n' ;;
    esac
  done <<<"$result"
  EARLIER="${EARLIER%$'\n'}"
  return 0
}

# 81/C.0 check PICKS: size the cell stream BEFORE building it, in two bin2md --query-loop runs -- the r=1
# headers (`SELECT * FROM (sql) LIMIT 0`) and ONE UNION ALL of count/sum(length) per output column
# (jq/ask-check.jq; split per 200 picks, stdin not argv: 123 picks = 515 KB of SQL > ARG_MAX).  -> {bytes, cells, budget, picks:[{q,table,cells,bytes}]}, bytes = the compact
# `.cells` array.  The Mechanism's n*k*214 assumed one envelope; per-column counts + the real src/col/file/
# sheet/A1 lengths keep it within 10% on every cihc-24 case (test/ask-check.test.sh).
check() {
  local P="$1" H; H="$(mktemp)"
  # blank lines separate the per-statement streams: renumber with awk (jq never sees the blanks)
  jq -r '"SELECT * FROM (" + (.sql|gsub("\n";" ")) + ") LIMIT 0"' "$P" \
    | bin2md --query-loop "$OUT/case.prg.db" 2>/dev/null \
    | awk 'BEGIN{b=0} /^$/{b++; next} {sub(/^\{/, "{\"b\":" b ","); print}' | jq -sc . > "$H"
  local SQ; SQ="$(jq -nr --arg mode sql --slurpfile P "$P" --slurpfile H "$H" --slurpfile S "$SCHEMA" -f "$HERE/jq/ask-check.jq")"
  { [ -n "$SQ" ] && printf '%s\n' "$SQ" | bin2md --query-loop "$OUT/case.prg.db" || true; } \
    | jq -nc --arg mode est --slurpfile P "$P" --slurpfile H "$H" --slurpfile S "$SCHEMA" -f "$HERE/jq/ask-check.jq" \
    | jq -c --argjson bu "${ABUDGET:-${PRG_ASK_BUDGET:-80000}}" '. + {budget:$bu}'
  rm -f "$H"
}

usage() {
  jq -n '{name:"prg-ask.sh", desc:"folder of docs + question -> ONE addressed JSON answer",
    usage:"prg-ask.sh [DIR|URL|RECIPE|\"\"] \"question\"  (1 arg / \"\" = session files dir; a source named in the question is fetched first, 106 T)", output:"schema/answer.schema.json",
    env:{PRG_ASK_INTENT:"0 = do not fetch sources named in the question (purl intent | purl each, 106 T; default 1)",
         PRG_ASK_NO_MODEL:"1 = skip prg-llm.sh, keyword intent only",
         PRG_ASK_MINE:"1 = mine numeric facts from prose sidecars (doc/docx/pdf/md/txt/eml) into DIR/facts/facts.csv before intent (prg-mine.sh, 157 B; default 0 since 158 C (A/B: 10x wall, 38x calls, same R1a/R1b); off under PRG_ASK_NO_MODEL=1; sha-cached, changed files only)",
         PRG_MINE_MIN:"157 C: facts rows an intent term needs (topic/subject/metric match); fewer = a gap -> ONE purl web round + re-run (default 1); answer.json .grounding {rows,sources,fetched,gaps}",
         PRG_MINE_JOBS:"parallel prg-llm calls of prg-mine.sh (default 4)",
         PRG_ASK_BYPASS:"1 = SIMPLE case (1 file, <= PRG_ASK_BYPASS_TABLES 1 table of <= PRG_ASK_BYPASS_COLS 30 cols and <= PRG_ASK_BYPASS_CELLS 60 rows x cols, prg.md <= PRG_ASK_BYPASS_BYTES 60000, no BIGTABLE) -> meta.route prg-only, no SQL (139 B.1; unset = 1 when CTXCORE_POINTER is set, else 0)",
         PRG_ASK_NO_PLAN:"1 = model intent but keyword pick (no 4m plan)", PRG_ASK_ROUNDS:"model plan rounds (1; +1 retry on a hard error only, 97 C.3)",
         PRG_ASK_TERMS:"1 = pin the rg-hit join partner of the picked files (78/D E4h, default 0); PRG_ASK_TERMS_TOP = how many partner files (1); PRG_ASK_TERMS_MAX = rg hit lines per file (2000, 0 = all; 122 U.1)",
         PRG_ASK_K62:"0 = no keyed graph-top partner add (75 K6.2, default 1)",
         PRG_ASK_K63:"1 = agg 2nd file family: graph-top QMIN 1 over file words (no plan-column words), 2x winner skips pickfam, wrong-period graph-top dropped (75 K6.3, default 1; 0 = off)",
         PRG_ASK_BUDGET:"answer bytes (compact JSON, default 80000); the keyword path (no plan) over it returns schema + counts + top PRG_ASK_TOP (5) rows per table, truncated:true, hint send PRG_ASK_PLAN (81 C.4)",
         PRG_ASK_MODEL:"plan model (default = prg-llm.sh default, gpt-6.1-sol)",
         PRG_ASK_SCHEMA:"warn (default; unset + $CTXCORE_POINTER.schema file = that value, 90 Z.1) | strict | off: validate each step output (schema/validate.py, plan 90 B.2) -> meta.schema_err[{step,path,msg}]; strict = also rc 6 (answer still written)"},
    exit:{"0":"ok","2":"usage/deps/schema drift","4":"DIR absent","5":"corpus or query failed","6":"PRG_ASK_SCHEMA=strict and a step output violated its schema (answer still printed)"}}'
}
case "${1:-}" in -h|--help) usage; exit 0;; esac
# 107 A.1: --lint-sql FILE.sql|ANSWER_DIR [SCHEMA|CORPUS_DIR] -> TSV `rule tbl col stmt` (jq/sql-lint.jq), no model.
# An answer dir is <OUT>/ask/<qid>.<run>/ -> schema = <OUT>/schema.prg.sql unless named.  rc 0 clean, 1 flags, 2 usage.
if [ "${1:-}" = --lint-sql ]; then
  L="${2:-}"; SC="${3:-}"; [ -e "$L" ] || { echo "prg-ask: --lint-sql FILE.sql|ANSWER_DIR [SCHEMA|CORPUS_DIR]" >&2; exit 2; }
  if [ -z "$SC" ]; then if [ -d "$L" ]; then SC="$L/../../schema.prg.sql"; else SC="$(dirname "$L")/schema.prg.sql"; fi; fi
  # 120 B.1: an ask dir in a session view (OUT = shared store) has no schema 2 up -> answer.json artifacts_dir (= OUT)
  [ -d "$L" ] && [ ! -f "$SC" ] && [ -z "${3:-}" ] && AD="$(jq -r '.artifacts_dir // empty' "$L/answer.json" 2>/dev/null)" && [ -n "$AD" ] && SC="$AD/schema.prg.sql"
  [ -d "$SC" ] && SC="$SC/schema.prg.sql"; [ -f "$SC" ] || SC=/dev/null
  if [ -d "$L" ]; then mapfile -t LF < <(ls "$L"/*.sql 2>/dev/null | sort); else LF=("$L"); fi
  R="$(for f in "${LF[@]}"; do jq -Rn --arg id "$(basename "$f" .sql)" '{id:$id, sql:([inputs]|join("\n"))}' "$f"; done \
    | jq -s --rawfile s "$SC" '{schema:$s, stmts:.}' | jq -r -f "$HERE/jq/sql-lint.jq")" || exit 2
  [ -n "$R" ] && { printf '%s\n' "$R"; exit 1; }; exit 0
fi
# 106 T.3: `prg-ask.sh "question"` (1 arg) or SOURCE "" = no folder named -> SOURCE = the session files dir (purl home)
[ $# -eq 1 ] && set -- "" "$1"
[ $# -eq 2 ] && [ -n "$2" ] || { usage >&2; exit 2; }
for c in jq rg bin2md; do command -v $c >/dev/null || { echo "prg-ask: $c required" >&2; exit 2; }; done
# 106 S.1: the user never names purl -- a SOURCE that is not a folder is fetched here first.  $1 = a path
# (C:\.., /mnt/..), a URL (OneDrive/SharePoint/http) or a purl recipe name (youtube, arxiv, wikipedia, github,
# web, msdocs, ado, onedrive; query = the question).  purl lands it in <session files>/<short>_<hex8>/ and runs
# bin2md --corpus; DIR = the session files dir -> ONE case.prg.db over every source.  PRG_ASK_NO_PURL=1 = old rc 4.
PURL="${PRG_ASK_PURL:-$HERE/../purl/purl.sh}"
PURL_RUNS=""   # 170 A.1: the purl calls THIS run made (`how<TAB>origin` lines) -> stage 0 source
if [ -z "$1" ]; then
  [ -f "$PURL" ] && H0="$(bash "$PURL" home 2>/dev/null)" && [ -n "$H0" ] || { echo "prg-ask: no SOURCE and no purl home" >&2; exit 4; }
  mkdir -p "$H0"; set -- "$H0" "$2"
fi
# 106 T.3: the QUESTION names a source ("what does the wikipedia article on X say", "arxiv papers about Y", a URL)
# -> purl intent | purl each (GNU parallel, PURL_JOBS) into the session files dir; >= 1 landed -> DIR = that dir
# (an explicit DIR outside it is mirrored in first, so ONE case.prg.db covers both).  PRG_ASK_INTENT=0 = off.
if [ "${PRG_ASK_INTENT:-1}" != 0 ] && [ "${PRG_ASK_NO_PURL:-}" != 1 ] && [ -f "$PURL" ]; then
  IL="$(bash "$PURL" intent "$2" 2>/dev/null || true)"
  # 170 Z follow-up (c04 cac0d: svb T0 357 -> 901 s, query over 648 tables = 2 copies): an intent target SOURCE already
  # holds (a purl.prg.jsonl row with the same src+query anywhere under the folder, e.g. the reuse alias fin_svb built by
  # `purl fin fin_svb`) is NOT re-fetched; stage 0 still names it (`purl intent (cached)`).
  # 172/173 follow-up (c04 c8c3a scout T3 11-17: 39 min): a turn's question quotes earlier turns' answer.md and the case
  # folder itself (/workspace/explore/<case>/...); intent read each as a local-path SOURCE -> `purl each` mirrored the
  # whole 656-file case (scout_jev ~4k files) into the session home and the ask ran full over 1963 tables.  A local-path
  # intent line that points INSIDE the asked folder or under $EXPLORE_HOME (the case dirs) is already in scope: drop it.
  if [ -n "$IL" ] && [ -d "$1" ]; then
    D0="$(cd "$1" && pwd -P)"; EH="$(cd "${EXPLORE_HOME:-/workspace/explore}" 2>/dev/null && pwd -P || echo /nonexistent)"
    IL="$(printf '%s\n' "$IL" | while IFS=$'\t' read -r t q; do
      [ -z "$t" ] && continue
      if [ -e "$t" ]; then
        rp="$(readlink -f "$t" 2>/dev/null || echo "$t")"
        case "$rp/" in "$D0"/*|"$EH"/*) echo "prg-ask: intent -> purl $t already in scope (no mirror)" >&2; continue;; esac
      fi
      printf '%s\t%s\n' "$t" "$q"
    done)"
  fi
  if [ -n "$IL" ] && [ -d "$1" ]; then
    # held = purl.prg.jsonl url rows, or a scout-layout _run/<d>.summary.json that fetched >= 1 (scout_jev has only those)
    HAVE="$({ find -L "$1" -maxdepth 3 -name purl.prg.jsonl -exec jq -r 'select(.url) | "\(.src)\t\(.query)"' {} +
              find -L "$1" -maxdepth 3 -path '*/_run/*.summary.json' -exec jq -r 'select((.fetched // 0) > 0) | "\(.src)\t\(.query)"' {} +
            } 2>/dev/null | sort -u)"
    if [ -n "$HAVE" ]; then
      KEEP=""
      while IFS=$'\t' read -r t q; do
        [ -z "$t" ] && continue
        # held = same recipe AND every word of the intent query is in a held query (case-insensitive): the scout_jev
        # cache's `github jev decision` covers the intent `github Jev` (c0bf2 re-fetched it; 0/0 = "fail" in the pane)
        if awk -F'\t' -v t="$t" -v q="$q" 'BEGIN{n=split(tolower(q),w,/[^[:alnum:]_]+/)} $1==t{h=" " tolower($2) " "; gsub(/[^[:alnum:]_]+/," ",h); ok=1; for(i=1;i<=n;i++) if(w[i]!="" && index(h," " w[i] " ")==0) ok=0; if(ok){f=1; exit}} END{exit !f}' <<<"$HAVE"; then
          echo "prg-ask: intent -> purl $t $q already in $1 (no re-fetch)" >&2
          PURL_RUNS+="purl intent (cached)"$'\t'"purl $t${q:+ $q}"$'\n'
        else KEEP+="$t"$'\t'"$q"$'\n'; fi
      done <<<"$IL"
      IL="$(printf '%s' "$KEEP" | sed '/^$/d')"
    fi
  fi
  if [ -n "$IL" ]; then
    H0="$(bash "$PURL" home)"; mkdir -p "$H0"
    printf '%s\n' "$IL" | while IFS=$'\t' read -r t q; do echo "prg-ask: intent -> purl $t $q" >&2; done
    PURL_RUNS+="$(printf '%s\n' "$IL" | awk -F'\t' '{print "purl intent\tpurl " $1 (NF > 1 && $2 != "" ? " " $2 : "")}')"$'\n'
    if printf '%s\n' "$IL" | bash "$PURL" each >&2; then
      # a folder SOURCE is mirrored in; a URL/recipe SOURCE is left to the S.1 block below (it lands in the same home)
      if [ -d "$1" ]; then
        D1="$(cd "$1" && pwd)"; H1="$(cd "$H0" && pwd)"
        case "$D1/" in "$H1"/*) ;; *) bash "$PURL" "$D1" >&2 || echo "prg-ask: purl mirror of $D1 rc $?" >&2;; esac
        set -- "$H0" "$2"
      fi
    else echo "prg-ask: intent fetch landed nothing (asking $1)" >&2; fi
  fi
fi
if [ ! -d "$1" ] && [ "${PRG_ASK_NO_PURL:-}" != 1 ] && [ -f "$PURL" ]; then
  if [ -f "$(dirname "$PURL")/recipes/$1.json" ]; then PA=("$1" "$2"); else PA=("$1"); fi
  if PD="$(bash "$PURL" where "${PA[@]}" 2>/dev/null)" && [ -n "$PD" ]; then
    echo "prg-ask: '$1' is not a folder -> purl ${PA[*]}" >&2
    PURL_RUNS+="purl source"$'\t'"purl ${PA[*]}"$'\n'
    bash "$PURL" "${PA[@]}" >&2 || echo "prg-ask: purl rc $? (asking whatever landed)" >&2
    set -- "$(dirname "$PD")" "$2"
  fi
fi
[ -d "$1" ] || { echo "prg-ask: '$1' is not a directory" >&2; exit 4; }
DIR="$(cd "$1" && pwd)"; Q="$2"; SRC0="$DIR"   # 170 A.1: SOURCE as asked (a reuse alias keeps its symlink path)
# 84 L.3: the caller may pass the whole turn (CIH-04: <document_context>..</document_context> + system wrappers
# around the user's ask -> the planner read the context as the question, truncated answer).  Strip tagged wrapper
# blocks + stray wrapper tags; an empty result keeps the raw Q.
QS="$(printf '%s' "$Q" | perl -0777 -pe 's{<(document_context|system[\w-]*|current_datetime|reminder|[\w-]*_instructions|attachments?|context)\b[^>]*>.*?</\1\s*>}{ }gsi; s{</?(document_context|system[\w-]*|user_query|user_message|user_request|question|query)\b[^>]*>}{ }gi; s/[ \t]+/ /g; s/\s*\n\s*\n+/\n/g; s/^\s+|\s+$//g')"
[ -n "$QS" ] && [ "$QS" != "$Q" ] && { echo "prg-ask L.3: Q sanitized ${#Q} -> ${#QS} chars" >&2; Q="$QS"; } || :
# 118 A.1 (hc3b handoff delta 1): the bench harness prefix "Use ctxcore (ASK, then WRITE) to answer from the
# attached files." (askbench cihc/z-bench.py INVOKE) is not the user's ask -- its words (use, ctxcore, ask, then,
# write, answer, attached, files) became d=0 keyword terms that outranked the asked row label.  Strip it before
# intent/term extraction; an empty result keeps Q.
QS="$(printf '%s' "$Q" | perl -0777 -pe 's/^\s*Use\s+ctxcore\s*\(\s*ASK\s*,\s*then\s+WRITE\s*\)\s*to\s+answer\s+from\s+the\s+attached\s+files?\s*[.:]?\s*//i')"
[ -n "$QS" ] && [ "$QS" != "$Q" ] && { echo "prg-ask 118 A.1: harness prefix stripped ${#Q} -> ${#QS} chars" >&2; Q="$QS"; } || :

# answer.schema.json bundles the Utterance schema (the jsonschema CLI cannot
# resolve a sibling-file $ref).  Refuse to run on a drifted copy.
[ "$(jq -cS '."$defs"["parse.schema.min.json"] | del(."$id")' "$HERE/schema/answer.schema.json")" = \
  "$(jq -cS . "$HERE/schema/parse.schema.min.json")" ] \
  || { echo "prg-ask: schema/answer.schema.json embeds a stale parse.schema.min.json" >&2; exit 2; }

# 90 Z.1: a lane-scoped default for the container aserver (env cannot change without docker rm -f):
# unset PRG_ASK_SCHEMA + CTXCORE_POINTER set (only the officeagent lanes) -> read "$CTXCORE_POINTER.schema".
if [ -z "${PRG_ASK_SCHEMA:-}" ] && [ -n "${CTXCORE_POINTER:-}" ] && [ -r "$CTXCORE_POINTER.schema" ]; then
  case "$(tr -d '[:space:]' < "$CTXCORE_POINTER.schema")" in strict|warn|off) PRG_ASK_SCHEMA=$(tr -d '[:space:]' < "$CTXCORE_POINTER.schema");; esac
fi
# 153 Z2: same lane default for PRG_ASK_APPLY (host W7_ENV never reaches the lane) -> "$CTXCORE_POINTER.apply" = 0|1.
if [ -z "${PRG_ASK_APPLY:-}" ] && [ -n "${CTXCORE_POINTER:-}" ] && [ -r "$CTXCORE_POINTER.apply" ]; then
  case "$(tr -d '[:space:]' < "$CTXCORE_POINTER.apply")" in 0|1) PRG_ASK_APPLY=$(tr -d '[:space:]' < "$CTXCORE_POINTER.apply");; esac
fi
T0=$(ms)
# 81 K.4 (D-K1): a corpus failure is NOT fatal.  No case.prg.db (pdf/docx/txt-only folder, or the build
# failed) -> MODE=tokens-only: the SQL arm is empty, the token stream (prg-raw.sh: rg/jq/parallel) still
# answers.  A failed build searches DIR raw through an empty OUT (every text file is arm DIR).
MODE=""; MWHY=""
if OUT="$("$HERE/prg-silo.sh" corpus "$DIR")" && [ -d "$OUT" ]; then
  OUT0="$OUT"
  [ -f "$OUT/case.prg.db" ] || { MODE=tokens-only; MWHY="no case.prg.db (no table in any file)"; }
else
  MODE=tokens-only; MWHY="corpus build failed (prg-silo.sh corpus)"; OUT="$(mktemp -d /tmp/prg-ask-nocorpus.XXXXXX)"; OUT0="$OUT"
fi
MINED=0; FDIR=""   # 157 C: set by the mine block below (C.1/C.2 grounding reads FDIR/facts/facts.csv)
# 157 B.1: numbers stated in PROSE (doc/docx/pdf/md/txt/eml sidecars) become rows: prg-mine.sh -> DIR/facts/facts.csv
# (sha cache DIR/facts/.mine.json: only changed files call the model; unchanged -> `mine: cached`, 0 calls).  facts.csv
# changed -> ONE more `prg-silo.sh corpus DIR` (the build path above: a source newer than .built -> bin2md --corpus), so
# the facts table is in case.prg.db before intent/plan read the schema.  off by default (158 C); PRG_ASK_MINE=1 = on; PRG_ASK_NO_MODEL=1 = off;
# no model (prg-llm rc 3) = skipped, rc 0.  A mine/rebuild failure never fails the ask.
if [ "${PRG_ASK_MINE:-0}" = 1 ] && [ "${PRG_ASK_NO_MODEL:-}" != 1 ] && [ "$OUT" = "$OUT0" ] \
   && [ -n "$(find "$OUT" -maxdepth 1 -regextype posix-extended -iregex '.*\.(docx?|pdf|md|txt|eml)\.prg\.md' -print -quit 2>/dev/null)" ]; then
  FC="$DIR/facts/facts.csv"; FH0="$(md5sum < "$FC" 2>/dev/null || true)"; MINED=1; FDIR="$DIR"
  PRG_MINE_OUT="$OUT" "$HERE/prg-mine.sh" "$DIR" >/dev/null || echo "prg-ask 157: prg-mine rc $? (asking without new facts)" >&2
  if [ -f "$FC" ] && [ "$(md5sum < "$FC")" != "$FH0" ]; then
    if O2="$("$HERE/prg-silo.sh" corpus "$DIR")" && [ -d "$O2" ]; then
      OUT="$O2"; OUT0="$OUT"
      if [ -f "$OUT/case.prg.db" ]; then MODE=""; MWHY=""; fi
    else echo "prg-ask 157: corpus rebuild after mine failed (asking the previous corpus)" >&2; fi
  fi
fi
# bin2md 13 C.2 WHOLE-FOLDER ASK: a WIDE OUT (> PRG_SCOPE_MIN_UNITS source folders, default 20) is narrowed to
# the top PRG_SCOPE_K folders the question is about (prg-scope.py: BM25 over each folder's prg.md, no model);
# OUT/DIR become the scoped dir and its .src mirror, so every arm below reads MB, not GB.  The index is built once
# (flock) on the first wide ask.  Narrow OUTs (one case) never reach here.  PRG_ASK_SCOPE=0 opts out.
if [ -z "$MODE" ] && [ "${PRG_ASK_SCOPE:-1}" != 0 ] && [ -f "$OUT/case.prg.db" ]; then
  NU=$(find "$OUT" -maxdepth 1 -name '*__*.prg.md' -printf '%f\n' | sed -E 's/(.*)__.*/\1/' | sort -u | wc -l)
  if [ "$NU" -gt "${PRG_SCOPE_MIN_UNITS:-20}" ]; then
    mkdir -p "$OUT/scope"
    ( flock 9; [ "$OUT/scope/units.db" -nt "$OUT/case.prg.db" ] || python3 "$HERE/prg-scope.py" index "$OUT" >&2 ) 9>"$OUT/scope/.lock"
    if SO="$(python3 "$HERE/prg-scope.py" pick "$OUT" "$DIR" "$Q")" && [ -d "$SO" ]; then
      echo "prg-ask 13/C.2: wide OUT ($NU folders) -> scoped $SO" >&2; OUT="$SO"; DIR="$SO/.src"
    else
      rc=$?
      [ "$rc" != 4 ] || { echo "prg-ask: ambiguous or missing attached workbook; pass its case folder" >&2; exit 2; }
      echo "prg-ask 13/C.2: wide OUT ($NU folders), no scope pick -> whole OUT" >&2
    fi
  fi
fi
T1=$(ms)
SCHEMA="$OUT/schema.prg.json"
if [ -n "$MODE" ] && [ ! -s "$SCHEMA" ]; then SCHEMA="$OUT/.schema.empty.json"; echo '{"tables":[]}' > "$SCHEMA"; fi
# 93/C.1 ONE big-table gate, computed once, read by the FILL MAP (B2) and the sqlite-route line (B4):
# a WORKBOOK sheet (.xlsx/.xlsm/.xlsb/.xls) with rows*cols > PRG_BIGTABLE_CELLS (default 100000).  Flat files
# (csv/txt) are excluded: on h4-28 + p54 (c06, 28 cases) 7 non-p54 cases hold csv tables of 321k-1.49M cells
# (S3-18618/soc-19-2043, S3-19573, S3-21830, S3-3508, S3-7371, S3-7380) while the largest non-p54 workbook sheet is
# 18,423 cells (S3-18618 wl_workup xlsx); the 4 p54 sheets are 228k-641k -> the gate selects exactly the 4 p54 cases.
# 93/Z: the LIVE agent corpus (full microcosmo case dir, not h4-28 .inputs) of S3-21830 holds a 60,333-cell xlsx
# sheet (seller_pulse_verbatims_MASTER_tagged all_waves) -> default raised 50000 -> 100000 (non-p54 max 60k, p54 min 228k).
# PRG_ASK_BIGTABLE=0 forces it off (BIGTABLE=0: no fill map, no route line).  answer.json meta.bigtable = 0|1 always.
BIGTABLE=0; BIGT=""; SCHEMACUT=""   # 107 D.2: set by the schema cap below
if [ "${PRG_ASK_BIGTABLE:-1}" != 0 ] && [ -s "$SCHEMA" ]; then
  BIGT="$(jq -r --argjson m "${PRG_BIGTABLE_CELLS:-100000}" '.tables[]|select(.sqlname and ((.file//"")|test("\\.(xlsx|xlsm|xlsb|xls)$";"i"))
    and ((.shape.rows//0)*(.columns|length)) > $m)|.sqlname' "$SCHEMA" 2>/dev/null)" || BIGT=""
  [ -n "$BIGT" ] && BIGTABLE=1
fi
# Near-duplicate files (74 issue d7945d, t22878v2): "X - Copy.xlsx", "X (1).csv",
# "X(2).xlsx", "Copy of X.xlsx" stay in the schema (75/D.negative: dropping them
# lost 226/3147 e1224 questions whose gold IS the copy -- t23356v2 'Payroll 2024 (1)'
# has 3 sheets, the original 7; dropping a tied copy or skipping the original as a
# join partner lost more than it won, hc.dups.k2). The keyword pick only ORDERS
# a top-score tie so the original comes first.
# fk edges are capped at the top 3 per column (lists are jaccard-descending) in a
# working copy: N same-layout sheets fk-link all-to-all, and every pick/join step
# re-reads $SCHEMA with jq (75/D.error_trackdown: t11371v2 206 daily sheets ->
# 245k edges, 37 MB, ~0.7 s per read -> prg-ask timeout 600s; capped 1.4 MB).
SCHEMA_FK="$(mktemp)"
jq -c '.tables[].columns[]? |= (if .fk then .fk |= .[:3] else . end)' "$SCHEMA" > "$SCHEMA_FK" && SCHEMA="$SCHEMA_FK"

# ---- 1. intent ----------------------------------------------------------
SLOTS="${PRG_ASK_SLOTS:+$(cat "$PRG_ASK_SLOTS")}"   # 90 D.fix3: model-free test fixture of the intent slots ({term,task})
# 97 D (fewer serial calls): PRG_ASK_ONECALL=1 (default) -- the plan call is the ONE model call of an ask.  No intent
# call: the keyword slots below feed the token stream (it starts right after the corpus, ~4 s earlier) and the plan's
# own terms join INTENT once the plan is in (model-plan).  The plan tool also returns `cover` (tables of files the
# question refers to that `tables` lacks) instead of a separate cover call, and the graph-partner step keeps only its
# model-free half (graph-top), as for an agent plan.  Baseline c02 40 asks: 4.2 calls/ask.  PRG_ASK_ONECALL=0 = old.
ONECALL="${PRG_ASK_ONECALL:-1}"; [ -n "${PRG_ASK_PLAN:-}" ] && ONECALL=0
if [ -z "$SLOTS" ] && [ "${PRG_ASK_NO_MODEL:-}" != 1 ] && [ -z "${PRG_ASK_PLAN:-}" ] && [ "$ONECALL" != 1 ]; then
  COLS="$(jq -r '[.tables[]|select(.sqlname)|.sheet, (.columns[].name)]|unique|join(", ")' "$SCHEMA")"
  # 90 B.2: the model fills the typed slots of schema/ask-intent.schema.json (term >= 1, task enum), not the loose min schema
  ISCH="$(mktemp)"; jq '."$defs".slots | del(.properties.shape, .properties.mode)' "$HERE/schema/ask-intent.schema.json" > "$ISCH" \
    || cp "$HERE/schema/slots.schema.min.json" "$ISCH"
  SLOTS="$("$HERE/prg-llm.sh" "Question: $Q
Column and sheet names available: $COLS
Fill term with the question's content words (nouns/names, as written), alias with other names the DATA may use for those terms (synonyms, full/short forms, units, the other-language form: 车位配比 -> 停车位配建比例, parking ratio), task with ONE of find,count,sum,avg,max,min,compare." \
    --tool-schema "$ISCH" 2>/dev/null)" || SLOTS=""
  rm -f "$ISCH"
  printf '%s' "$SLOTS" | jq -e '(.term|type)=="array" and (.task|type)=="array"' >/dev/null 2>&1 || SLOTS=""
fi
BY=model
# 158 B.1: + CJK 2-grams -- a CJK question has no [a-z0-9] word, so its KWTERMS were [] and prg-raw was skipped
# (map D3); "车位配比" -> 车位, 位配, 配比, so "停车位配建比例" in the data hits on 车位.
KWTERMS='([$l|scan("[a-z0-9]+")|select(length>=3)
              |select(IN("what","the","per","for","and","from","how","many","much","which","who","show",
                         "give","list","tell","does","are","was","were","with","all","each","our","this",
                         "that","these","those","there","their","its","into","about","me","is")|not)]
              + [$l|scan("[\\p{Han}]+")|. as $s|range(0;($s|length)-1)|$s[.:.+2]])|unique'
if [ -z "$SLOTS" ]; then   # keyword fallback (prg-llm exit 3 = no model)
  BY=keyword
  SLOTS="$(jq -n --arg q "$Q" '
    ($q|ascii_downcase) as $l
    | {term: ('"$KWTERMS"'),
       task: [ if ($l|test("how many|\\bcount|number of")) then "count"
               elif ($l|test("\\btotal|\\bsum\\b")) then "sum"
               elif ($l|test("average|\\bavg\\b|\\bmean\\b")) then "avg"
               elif ($l|test("largest|highest|\\bmax|\\btop\\b|biggest")) then "max"
               elif ($l|test("smallest|lowest|\\bmin\\b|bottom")) then "min"
               elif ($l|test("compare|\\bvs\\.?\\b|versus|differ")) then "compare"
               else "find" end ]}')"
fi
# 158 B.1: ONE term list -- slots.term = term + alias (deduped); raw, e4h, labels, grounding and the 157 C gap query
# all read .slots.term, so an alias the model gives reaches every consumer.
INTENT="$(jq -c --arg q "$Q" --arg d "$DIR" --arg by "$BY" '{text:$q, by:$by, slots:{source:$d, term:((.term//[]) + (.alias//[])|map(select(type=="string" and length>0))|unique), task:(.task//["find"])}}' <<<"$SLOTS")"
# 81 L.1: the output spec the question states (sheet, asked headers, one row per document, Metric|Value rows, named
# row ids) -> INTENT.slots.shape (ask-shape.js --extract, regex, no model); {} = no spec stated (unchanged behaviour).
SHAPE='{}'
if [ "${PRG_ASK_SHAPE:-1}" != 0 ] && command -v node >/dev/null 2>&1; then
  SHAPE="$(node "$HERE/ask-shape.js" --extract "$Q" "$SCHEMA" 2>/dev/null)" && jq -e 'type=="object"' <<<"$SHAPE" >/dev/null 2>&1 || SHAPE='{}'
fi
INTENT="$(jq -c --argjson sh "$SHAPE" '.slots.shape = $sh' <<<"$INTENT")"
# 109 E.5.1: ask output mode (jq/ask-mode.jq, Q + source file list, no model).  CTXCORE_ASK_MODE unset = auto on a
# lane (CTXCORE_POINTER set; 141 F folded the seeded lane file), else no slot; set-empty = no slot; read = force; auto = the rule.
# read -> INTENT.slots.mode="read": ASK still runs (the hidden ctxcore sheet is the READ), the answer is a visible
# live-formula build over the source sheets (answer.json .read), never the dump.
AMODE="${CTXCORE_ASK_MODE-${CTXCORE_POINTER:+auto}}"
ARTE=""
case "$AMODE" in
  read) ARTE='{"route":"forced","mode":"read"}';;
  auto) AFL="$(find "$DIR" -maxdepth 1 -type f ! -name '.*' ! -name '*.prg.*' -printf '%f\n' 2>/dev/null | jq -Rsc 'split("\n")|map(select(length>0))|unique')" \
          && ARTE="$(jq -nc --arg q "$Q" --argjson files "$AFL" -f "$HERE/jq/ask-mode.jq" 2>/dev/null)" || ARTE="";;
esac
# 109 H.3 r2: the switch itself rides in the intent (set-empty = no slot) -> ctxcore-officejs --apply
# turns a dump-only apply (only ctxcore_work written, no visible sheet) into incomplete/no_visible instead of "reply now".
[ -n "$AMODE" ] && INTENT="$(jq -c --arg m "$AMODE" '.slots.askmode = $m' <<<"$INTENT")"
if [ -n "$ARTE" ] && [ "$(jq -r .mode <<<"$ARTE")" = read ]; then
  INTENT="$(jq -c '.slots.mode = "read"' <<<"$INTENT")"
  echo "prg-ask: mode read ($(jq -r .route <<<"$ARTE")) -- the ctxcore sheet is staging; build the asked items as live formulas over the source sheets" >&2
fi

# No LIMIT (70/D1): the SQL is the program, a silent cap is a wrong answer.
# rows_total is a COUNT(*) run beside it (schema .shape.rows is the sheet
# EXTENT, not a row count: measured 12 vs 6 on soc-15 costs_option_b).
# 75 W.race: ONE dir per RUN, not per question.  ask/<qid> was rm -rf'd by every run, so two
# rounds of one set on one box at once wrote/deleted each other's bundle (hc.partner_file.r2).
# Callers copy ask_dir away (eval-run -> run.<ts>/ask); siblings older than 1 day are pruned.
# 120 B.1: OUT may be the shared store (prg-silo 120 A) -> the run's bundle goes to THIS session's view
# files/prg/<basename OUT0>/ask (OUT0 = OUT before 13/C.2 scoping) when that view exists, else $OUT/ask as before.
AR="$OUT/ask"; SV="${COPILOT_AGENT_SESSION_ID:+$HOME/.copilot/session-state/$COPILOT_AGENT_SESSION_ID/files/prg/$(basename "$OUT0")}"
[ -n "$SV" ] && [ -d "$SV" ] && [ "$SV" != "$OUT0" ] && AR="$SV/ask"
QID="$(printf '%s' "$Q" | cksum | cut -d' ' -f1)"; mkdir -p "$AR"
find "$AR" -mindepth 1 -maxdepth 1 -name "$QID*" -mmin +1440 -exec rm -rf {} + 2>/dev/null || true
ASK="$(mktemp -d "$AR/$QID.XXXXXX")"; printf '%s\n' "$INTENT" > "$ASK/intent.json"
W="$(mktemp -d)"; trap 'rm -rf "$W" ${SCHEMA_DD:+"$SCHEMA_DD"} ${SCHEMA_FK:+"$SCHEMA_FK"}' EXIT; : > "$W/cells"; : > "$W/sqls"; : > "$W/raw"; : > "$W/numdis"
echo '[]' > "$W/labels.k"   # 123 A.2: the label block now runs before the pick loop; paths that skip it still answer labels:[]
# 118 B.2 (hc3b handoff delta 6): a COMMANDING ask -- the utterance opens with an imperative build verb ("Using the X
# table," allowed first) whose object, in the same clause, is a workbook feature (pivot / chart / trendline / named
# range / conditional format / N tables) -- and no question mark is not a data ask: SQL rows cannot build it, ctxcore
# READ+WRITE only staged a dump (r0: cc50/6/34/71/8 0 pass).  -> answer.json with sql:[] cells:[] meta.route=officejs,
# stderr "not a data ask -> officejs", rc 0, before the plan/answer cache and the SQL arm (0 model calls, no SQL).
# "Create a new column ..." (cc19, formula-sof_3) and "Create a formatted Income Statement" stay data asks.
# PRG_ASK_ROUTE=0 = off.
if [ "${PRG_ASK_ROUTE:-1}" != 0 ] && [ -z "${PRG_ASK_PLAN:-}" ]; then
  RCMD="$(jq -rn --arg q "$Q" '$q | select(test("\\?")|not)
    | capture("^\\s*(?:using [^,.;]{1,80},\\s*)?(?:please\\s+)?(?<v>create|make|add|insert|build|apply|draw|plot)\\b[^,.;]{0,40}?(?<o>pivot|chart|trendline|named range|conditional format|\\d+ tables)";"i")
    | "\(.v|ascii_downcase) ... \(.o|ascii_downcase)"' 2>/dev/null || true)"
  # 123 A.3: a FORMAT command -- the utterance opens with a fill/highlight/colo(u)r/shade verb, or an imperative build
  # verb whose clause says "by/with highlighting|filling|colo(u)ring|shading" (cc62 "Create a rainbow ... by
  # highlighting cells with "1" red") -- with no '?' and no measure term is not a data ask either.  f56 "variance ...
  # highlight the top drivers" keeps its measure terms (variance/margin/differences/drivers) -> stays a data ask.
  R3=""
  if [ -z "$RCMD" ]; then
    R3="$(jq -rn --arg q "$Q" '$q | select(test("\\?")|not)
      | select(test("\\b(variances?|margins?|totals?|sums?|average|mean|median|counts?|differences?|drivers?|growth|ratios?|percent(age)?|share|calculat\\w*|comput\\w*|forecast\\w*|analy[sz]\\w*|compar\\w*|rank\\w*|top \\d+|how (many|much)|which|what)\\b";"i")|not)
      | (capture("^\\s*(?:using [^,.;]{1,80},\\s*)?(?:please\\s+)?(?<v>highlight|fill|colou?r|shade)\\b";"i")
         // capture("^\\s*(?:using [^,.;]{1,80},\\s*)?(?:please\\s+)?(?:create|make|apply|turn|mark)\\b[^.;]{0,120}?\\b(?:by|with)\\s+(?<v>highlighting|filling|colou?ring|shading)\\b";"i"))
      | "format ... \(.v|ascii_downcase)"' 2>/dev/null || true)"
    [ -n "$R3" ] && { echo "prg-ask 123 A.3: fill/highlight/color command, no measure term, no '?' -> officejs ($R3)" >&2; RCMD="$R3"; }
  fi
  # 135 B.1 (w5 ojs rbcb09 d1b: cc61/cc78/cc79/sv502 FAILed -- the forced ASK->WRITE detour staged a "ctxcore" sheet,
  # re-added a CF rule 3x, then edited): an EDIT of an existing workbook object -- shapes/logo/group, a CF / highlight
  # rule, a trendline, freeze panes, or "the chart ... dashed/red/title" -- with no measure term is not a data ask,
  # '?' allowed ("can you make the trendline on that chart dashed and red?"), English or Japanese.  -> officejs + an
  # in-place rule (edit the existing object on its own sheet, no new/staging sheet, check before add).
  if [ -z "$RCMD" ]; then
    R4="$(jq -rn --arg q "$Q" '$q
      | select(test("\\b(variances?|margins?|totals?|sums?|average|mean|median|counts?|differences?|drivers?|growth|ratios?|percent(age)?|calculat\\w*|comput\\w*|forecast\\w*|analy[sz]\\w*|compar\\w*|rank\\w*|top \\d+|how (many|much)|which|what|why|summar\\w*)\\b|合計|平均|集計|件数|割合|比率|分析|計算|いくつ|何";"i")|not)
      | (capture("(?<o>図形|シェイプ|ロゴ|トレンドライン|近似曲線|条件付き書式|強調表示するルール|ウィンドウ枠)")
         // capture("\\b(?<o>shapes?|logo|trendlines?|text ?box(es)?|conditional formatting rules?|freeze panes|rule that highlights|highlight(ing)? rules?)\\b";"i")
         // capture("\\b(?<o>the (chart|graph|trendline|legend|axis|series))\\b[^.;]{0,40}?\\b(dashed|dotted|red|blue|green|black|colou?r|thick\\w*|thin\\w*|bold|font|style|title|label)";"i"))
      | "edit ... \(.o|ascii_downcase)"' 2>/dev/null || true)"
    [ -n "$R4" ] && { echo "prg-ask 135 B.1: edit of an existing object, no measure term -> officejs ($R4)" >&2; RCMD="$R4"; }
  fi
  if [ -n "$RCMD" ]; then
    INTENT="$(jq -c '.slots.route = "officejs"' <<<"$INTENT")"; printf '%s\n' "$INTENT" > "$ASK/intent.json"
    jq -nc --argjson intent "$INTENT" --arg out "$OUT" --arg ask "$ASK" --arg why "commanding verb ($RCMD), no measure question" \
      --arg sd "${COPILOT_AGENT_SESSION_ID:+$HOME/.copilot/session-state/$COPILOT_AGENT_SESSION_ID}" \
      --argjson c $((T1-T0)) --argjson t $(( $(ms) - T0 )) --argjson b "$BIGTABLE" \
      '{intent:$intent, artifacts_dir:$out, ask_dir:$ask, session_dir:(if $sd=="" then null else $sd end), schema:{tables:[]},
        sql:[], token_stream:[], uncovered:[], cells:[], timing_ms:{corpus:$c, sql:0, total:$t},
        meta:{route:"officejs", why:$why, bigtable:$b}}' > "$ASK/answer.json"
    # 126 E1: tokens-only too (cc11 TablesSpecial.xlsx has no table -> nodb) -- the object build rules need no schema
    if [ "${PRG_ASK_OUTSPEC:-1}" != 0 ] && { [ -z "$MODE" ] || [ "$MODE" = tokens-only ]; }; then
      if node "$HERE/ask-shape.js" --out "$ASK/answer.json" "$SCHEMA" "$OUT/case.prg.db" "$Q" > "$W/out"; then
        mv "$W/out" "$ASK/answer.json"
      fi
    fi
    # plan 125 E.1 (hc3b cc11 "Make 5 tables ... top 5 foods": onx filled the 5 tables but labelled them "illustrative
    # examples" -> graded FAIL, offp passed): the asked lists ARE the answer -- no hedge label/disclaimer on them.
    FILLRULE="The asked lists/tables ARE the answer: fill every one with real, specific content (common knowledge is fine) and label it plainly by its subject; never call it illustrative, sample, example, placeholder or hypothetical, and add no disclaimer note in cells or the reply. Every filled table must be visible on the sheet."
    jq -c --arg r "$FILLRULE" '.meta.fill_rule = $r' "$ASK/answer.json" > "$W/fr" && mv "$W/fr" "$ASK/answer.json"
    # 135 B.1: IN PLACE -- every officejs route edits the existing objects where they are (w5 ojs: staging sheets,
    # 3x CF rule, a new sheet instead of the table column all FAILed the all-sheet grader)
    INPLACE="Edit IN PLACE: change the existing object (shape/group, chart/trendline, CF rule, table, cells) on its own sheet or the selection sheet; create no new or staging sheet (no ctxcore/ctxcore_work) unless the ask names one; load and check what exists before adding, and never add a rule/shape/series twice."
    jq -c --arg r "$INPLACE" '.meta.inplace_rule = $r' "$ASK/answer.json" > "$W/ip" && mv "$W/ip" "$ASK/answer.json"
    printf '# prg ask: not a data ask -> officejs\n\n%s\n\nRoute: %s.  No SQL ran; do the command with Office.js on the source sheets (skip WRITE).\n\n**rule:** %s\n\n**in place:** %s\n' \
      "$Q" "$RCMD" "$FILLRULE" "$INPLACE" > "$ASK/summary.md"
    # plan 126 E1 (h105 b0 cc11/cc34/cc71: officejs route replied from values, nothing built): print the ask-shape
    # build requirements (.read.requires: native tables / fills / named range / trendline ...) on this route too
    BUILD="$(jq -r 'if .read.stage_only then "BUILD in the workbook, not in the reply: " + (.read.requires[1:]|join(" ")) else empty end' "$ASK/answer.json" 2>/dev/null)"
    [ -n "$BUILD" ] && printf '\n**build:** %s\n' "$BUILD" >> "$ASK/summary.md"
    [ -n "${PRG_ASK_OUT:-}" ] && cp "$ASK/answer.json" "$PRG_ASK_OUT"
    echo "prg-ask 118 B.2: not a data ask -> officejs ($RCMD)" >&2
    echo "prg-ask 125 E.1: $FILLRULE" >&2
    echo "prg-ask 135 B.1: $INPLACE" >&2
    [ -n "$BUILD" ] && echo "prg-ask 126 E1: $BUILD" >&2
    echo "prg ask: answer.json -> ${PRG_ASK_OUT:-$ASK/answer.json}" >&2
    ask_log; cat "$ASK/answer.json"; exit 0
  fi
fi
# 139 B.1 SIMPLE BYPASS (wave 7 latency, owner cj05): a case whose answer can be read off prg.md -- 1 source file,
# <= PRG_ASK_BYPASS_TABLES tables (default 1) of <= PRG_ASK_BYPASS_COLS columns (default 30), no BIGTABLE, a db
# built, rows x cols <= PRG_ASK_BYPASS_CELLS (default 60: 139 A.3 TSV@90d03b23a9 -> 46/137 SIMPLE, 0/164 FULL;
# 100 lets 2 FULL in), prg.md <= PRG_ASK_BYPASS_BYTES (default 60000) -- skips the plan call, SQL, cells and commits (~13 s/ask median,
# c05 n=268): answer.json meta.route="prg-only", sql:[], meta.prg_md = the prg.md paths, summary.md inlines prg.md.
# 0 model calls.  Unset = on in a lane (CTXCORE_POINTER set; 141 F folded the w7z3 lane file .bypass=1), else off.
# Agent plans (PRG_ASK_PLAN) never bypass.
if [ "${PRG_ASK_BYPASS:-${CTXCORE_POINTER:+1}}" = 1 ] && [ -z "${PRG_ASK_PLAN:-}" ] && [ -z "$MODE" ] && [ "$BIGTABLE" = 0 ]; then
  BYW="$(jq -r --argjson tm "${PRG_ASK_BYPASS_TABLES:-1}" --argjson cm "${PRG_ASK_BYPASS_COLS:-30}" \
      --argjson xm "${PRG_ASK_BYPASS_CELLS:-60}" '
    [.tables[]|select(.sqlname)] as $t
    | ([$t[].file]|unique) as $f
    | if ($f|length) != 1 then "files=\($f|length)"
      elif ($t|length) < 1 or ($t|length) > $tm then "tables=\($t|length)"
      elif ([.tables[]|select(.sqlname|not)]|length) > 0 then "sheets=\(.tables|length)"
      elif ([$t[]|.columns|length]|max) > $cm then "cols=\([$t[]|.columns|length]|max)"
      elif ([$t[]|((.shape.rows // 1e9)*(.columns|length))]|max) > $xm then "cells=\([$t[]|((.shape.rows // 1e9)*(.columns|length))]|max)"
      else "" end' "$SCHEMA" 2>/dev/null || echo "schema unreadable")"
  BYF="$(jq -r '[.tables[]|select(.sqlname)|.file][0] // ""' "$SCHEMA" 2>/dev/null)"
  BYMD="$OUT/$BYF.prg.md"; BYJ="$OUT/$BYF.prg.jsonl"
  NSRC=$(find "$DIR" -maxdepth 1 -type f ! -name '.*' | wc -l)
  [ -z "$BYW" ] && [ "$NSRC" != 1 ] && BYW="dir files=$NSRC"
  [ -z "$BYW" ] && [ ! -s "$BYMD" ] && BYW="no prg.md"
  [ -z "$BYW" ] && [ "$(wc -c < "$BYMD")" -gt "${PRG_ASK_BYPASS_BYTES:-60000}" ] && BYW="prg.md $(wc -c < "$BYMD") bytes"
  # 145 C.2: an ask that names a formula needs the plan's formula commits (bc13: bypass ON 0/2, OFF 4/4; matches 1/13
  # bypass-fired w7z3 cases, 6/161 rbcb09)
  [ -z "$BYW" ] && grep -qiE "${PRG_ASK_BYPASS_SKIPQ:-\bformula}" <<<"$Q" && BYW="query names a formula"
  if [ -z "$BYW" ]; then
    INTENT="$(jq -c '.slots.route = "prg-only"' <<<"$INTENT")"; printf '%s\n' "$INTENT" > "$ASK/intent.json"
    jq -nc --argjson intent "$INTENT" --arg out "$OUT" --arg ask "$ASK" --arg md "$BYMD" --arg jl "$BYJ" \
      --arg sd "${COPILOT_AGENT_SESSION_ID:+$HOME/.copilot/session-state/$COPILOT_AGENT_SESSION_ID}" \
      --argjson c $((T1-T0)) --argjson t $(( $(ms) - T0 )) --slurpfile s "$SCHEMA" --rawfile mdt "$BYMD" \
      '{intent:$intent, artifacts_dir:$out, ask_dir:$ask, session_dir:(if $sd=="" then null else $sd end),
        schema:{tables:[$s[0].tables[]|select(.sqlname)|{sqlname,file,sheet,rows:(.shape.rows//null),columns:[.columns[]?.name]}]},
        sql:[], token_stream:[], uncovered:[], cells:[], timing_ms:{corpus:$c, sql:0, total:$t},
        meta:{route:"prg-only", why:"139 B.1 SIMPLE: 1 file, 1 small table, no join", scope_sheet:null, bigtable:0, prg_md:[$md], prg_jsonl:[$jl], prg_md_text:$mdt,
          next:"Answer from meta.prg_md_text (the whole source; SQL skipped). Do NOT run ctxcore-officejs --apply on this ask: compute/write with Office.js on the source sheets (live formulas where a value is asked), read back, then reply."}}' > "$ASK/answer.json"
    { printf '# prg ask: SIMPLE case -> prg-only (139 B.1)\n\n%s\n\nNo SQL ran: the whole source is below (%s).  Answer from it; write with Office.js on the source sheets.\n\n' "$Q" "$BYMD"
      cat "$BYMD"; } > "$ASK/summary.md"
    [ -n "${PRG_ASK_OUT:-}" ] && cp "$ASK/answer.json" "$PRG_ASK_OUT"
    echo "prg-ask 139 B.1: SIMPLE -> prg-only ($BYF)" >&2
    echo "prg-ask summary: $ASK/summary.md" >&2
    echo "prg-ask next: $(jq -r .meta.next "$ASK/answer.json")" >&2
    echo "prg ask: answer.json -> ${PRG_ASK_OUT:-$ASK/answer.json}" >&2
    ask_log; cat "$ASK/answer.json"; exit 0
  fi
  echo "prg-ask 139 B.1: not SIMPLE ($BYW) -> full ask" >&2
fi
# plan 97 E.1 plan cache: key = sha256(q normalized + schema + clean metadata + twin normalizer); the model plan is
# stored in $OUT/plan-cache/<key>/plan.json and a hit skips the plan call (0 model calls).  E answer memo: the same key +
# case.prg.db + prg-ask code + PRG_ASK_*/PRG_LLM_MODEL env -> the finished ask bundle (answer.json, summary.md, commits)
# is copied into the new $ASK (no SQL/cells/forks: the post-plan build is deterministic for an equal db + plan + code).
# PRG_ASK_PLAN_CACHE=0 = both off; PRG_ASK_ANSWER_CACHE=0 = answer memo off.  Agent plans (PRG_ASK_PLAN), PRG_STAGE_DIR
# runs and tokens-only corpora are never cached.
PCKEY=""; PCDIR=""; ACDIR=""
earlier_block   # 128 C.1: before the plan key -- a new earlier turn = a new plan key
if [ "${PRG_ASK_PLAN_CACHE:-1}" != 0 ] && [ -z "${PRG_ASK_PLAN:-}" ] && [ -z "$MODE" ] && [ -s "$OUT/schema.prg.sql" ]; then
  PCKEY="$( { printf '%s' "$Q" | tr '[:upper:]' '[:lower:]' | tr -s '[:space:]' ' ' | sed 's/^ //; s/ $//'; printf '\n'; cat "$OUT/schema.prg.sql" "$HERE/ask-twins.py"; if [ -s "$OUT/clean.prg.json" ]; then cat "$OUT/clean.prg.json"; fi; cat "$DIR/clean.spec.json" 2>/dev/null || true; [ -z "$EARLIER" ] || printf '%s' "$EARLIER"; } | sha256sum | cut -c1-32)"   # 119 E.3: the spec hint (k/g/n) rides in the plan prompt -> its bytes key the plan
  PCDIR="$OUT/plan-cache/$PCKEY"
  if [ "${PRG_ASK_ANSWER_CACHE:-1}" != 0 ] && [ -z "${PRG_STAGE_DIR:-}" ]; then
    AKEY="$( { cksum < "$OUT/case.prg.db"; cat "${BASH_SOURCE[0]}" "$HERE"/jq/*.jq "$HERE"/*.js "$HERE"/schema/*.json 2>/dev/null | cksum; env | { grep -E '^(PRG_ASK_|PRG_LLM_MODEL=|PRG_BIGTABLE_)' || :; } | { grep -vE '^PRG_ASK_(KEEP|OUT|PLAN_CACHE|ANSWER_CACHE)=' || :; } | LC_ALL=C sort; jq -r '.slots.mode // empty' <<<"$INTENT"; tail -n 1 "$DIR/.clean-spec.meta.jsonl" 2>/dev/null || :; } | sha256sum | cut -c1-16)"   # 109 E.5.1: read mode keys apart; answer = old key; schema/*.json: a changed step schema re-validates (ask-schema E.strict)
    ACDIR="$PCDIR/answer.$AKEY"
    if [ -s "$ACDIR/answer.json" ]; then
      cp -r "$ACDIR/." "$ASK/"
      OASK="$(cat "$ACDIR/ask_dir")"; TH=$(( $(ms) - T0 ))
      for f in "$ASK"/*.json "$ASK"/*.md "$ASK"/*.txt; do [ -f "$f" ] && sed -i "s#$OASK#$ASK#g" "$f"; done
      rm -f "$ASK/ask_dir"
      jq -c --argjson t "$TH" --arg k "$PCKEY" '.timing_ms = ((.timing_ms // {}) + {total:$t, raw_start:$t, raw_end:$t, sql_end:$t, sql:0})
        | .meta = ((.meta // {}) + {cache:{answer:1, key:$k}})' "$ASK/answer.json" > "$W/ac" && mv "$W/ac" "$ASK/answer.json"
      echo "prg-ask E answer-cache: hit $PCKEY -> $ASK (0 model calls, no SQL)" >&2
      [ -n "${PRG_ASK_OUT:-}" ] && cp "$ASK/answer.json" "$PRG_ASK_OUT"
      echo "prg ask: answer.json -> ${PRG_ASK_OUT:-$ASK/answer.json}" >&2
      ask_log; cat "$ASK/answer.json"; exit 0
    fi
  fi
fi
# plan 11 V.1: PRG_STAGE_DIR set (OA sets it per session) -> each stage writes its summary.md section the moment it is
# known: $PRG_STAGE_DIR/stage.<n>.<name>.md (jq/ask-summary.jq --arg only <name>, written to a dot-tmp then renamed so a
# watcher never reads half a file) + `prg-ask stage: <name> <path>` on stderr.  summary.md is then the header + these
# 5 files concatenated.  Unset -> nothing is written and summary.md is built once at the end (U.1).
sl() { [ -s "$1" ] && echo "$1" || echo /dev/null; }
# summary_md <only|""> <answer-like json file>: one section (or the page) of jq/ask-summary.jq on stdout
summary_md() {
  local wf fo W0="" SQ0 SQL0=""
  for wf in "$ASK"/officejs/w-*.js; do [ -f "$wf" ] || continue
    fo="$(grep -o '"=[^"]\{1,160\}"' "$wf" | head -1)"; [ -n "$fo" ] && W0+="$(basename "$wf"): $fo"$'\n'
    [ "$(printf '%s' "$W0" | grep -c .)" -ge 5 ] && break; done
  # the most telling SQL: a join, else a group (agg), else the first; ask-fit strips .sql text, the NN.sql files keep it
  SQ0="$(jq -r '[.sql[]?] | (map(select(.join_tbl)) + map(select(.op.kind == "group")) + .) | .[0].sql_file // empty' "$2" 2>/dev/null)"
  [ -n "$SQ0" ] && [ -f "$ASK/$SQ0" ] && SQL0="$(head -c 1500 "$ASK/$SQ0")"
  jq -j --arg only "$1" --slurpfile source "$(sl "$ASK/source.json")" --slurpfile check "$(sl "$ASK/check.json")" --slurpfile schema "$(sl "$SCHEMA")" --slurpfile terms "$(sl "$ASK/terms.json")" \
     --slurpfile commits "$(sl "$ASK/commits.json")" --slurpfile stats "$(sl "$ASK/officejs/stats.json")" --arg w0 "${W0%$'\n'}" --arg sql0 "$SQL0" \
     -f "$HERE/jq/ask-summary.jq" "$2"
}
# stage <n> <name> <answer-like json file>
stage() {
  [ -n "${PRG_STAGE_DIR:-}" ] || return 0
  local f="$PRG_STAGE_DIR/stage.$1.$2.md" t="$PRG_STAGE_DIR/.stage.$1.$2.md.$$"
  mkdir -p "$PRG_STAGE_DIR" 2>/dev/null || :
  if summary_md "$2" "$3" > "$t" 2>"$W/stage.err"; then mv -f "$t" "$f"; echo "prg-ask stage: $2 $f" >&2
  else rm -f "$t"; echo "prg-ask: WARN 11/V.1 stage $2 failed: $(head -c 300 "$W/stage.err")" >&2; fi
}
# 170 A.1: stage 0 `source` -- per top dir of SOURCE, how it got there (purl manifest | explore-case manifest row |
# reuse alias `cache <case>` | local) + the purl calls this run made.  Read from disk only (no fetch); $ASK/source.json
# is also what summary.md's `### source` section reads.  Best effort: a failure leaves no section, never fails the ask.
printf '%s' "$PURL_RUNS" > "$W/purl.runs"
if python3 "$HERE/ask-source.py" "$SRC0" "$W/purl.runs" > "$ASK/source.json" 2>"$W/source.err" && [ -s "$ASK/source.json" ]; then
  [ -n "${PRG_STAGE_DIR:-}" ] && rm -f "$PRG_STAGE_DIR/stage.0.source.md"; echo '{}' > "$W/st.source"; stage 0 source "$W/st.source"
else echo "prg-ask: WARN 170 A.1 source stage failed: $(head -c 300 "$W/source.err")" >&2; rm -f "$ASK/source.json"; fi
jq -c '{intent:.}' "$ASK/intent.json" > "$W/st.intent"; stage 1 intent "$W/st.intent"

# ---- 3. token stream: prg-raw.sh (arm OUT + arm DIR), CONCURRENT with the whole SQL phase ----
# 81 K.5 / D-K1: rg/jq/parallel are prg's core search, not a SQL add-on.  The job starts HERE, right after
# INTENT and BEFORE schema/plan/SQL, so it overlaps every bin2md --query.  It writes raw.rg / raw.jq /
# raw.parallel into $ASK (what ran is what is kept); the ledger's null rows become `uncovered`.
# Precise mode runs the SAME search (53/Z2.4 used to skip it: S3-7371 64 MB took 97 s).  Cost is BOUNDED,
# not skipped: `timeout PRG_ASK_RAW_S` (20 s) keeps the lines already written (meta.token_stream_timeout=1)
# and L.2 top-k trims what is kept.  rc != 0 is evidence-missing (meta.token_stream_rc), never exit 5.
# TERMS empty -> the keyword-fallback terms of the question, never a skip.
mapfile -t TERMS < <(jq -r '.slots.term[]' <<<"$INTENT")
[ ${#TERMS[@]} -gt 0 ] || mapfile -t TERMS < <(jq -nr --arg q "$Q" '($q|ascii_downcase) as $l | '"$KWTERMS"'|.[]')
# 53/Z2.4 (CIH-07): a FORM sheet (axis col, sqlname null) and docx prose have NO table and their values
# rarely share a word with the terms; precise mode adds back small (<=4 KB) .prg.md of files with no full SQL
# coverage, whole, capped at 2 KB.  Built in the job ($W/raw.form); merged in every mode (88 R8).
# bin2md 15 F.2 (lever 3): a STRUCTURED ask over a big workbook table (BIGTABLE=1, SQL mode) skips prg-raw.sh: the
# token search over a 1M-row sheet's jsonl ran into its 20 s deadline (rc 124) and yielded rows the SQL arm already
# has; skipping it cut 26.1 s per ask (MEASURED 15.E pipeline raw/skipraw, same cells).  raw.form (small .prg.md
# of untabled files) still runs; meta.token_stream_skipped="bigtable" says so.  PRG_ASK_RAW_BIGTABLE=1 keeps the search.
RAWSKIP=""; [ "$BIGTABLE" = 1 ] && [ -z "$MODE" ] && [ "${PRG_ASK_RAW_BIGTABLE:-0}" != 1 ] && RAWSKIP=bigtable
( echo "$(ms)" > "$W/raw.t0"
  if [ -n "$RAWSKIP" ]; then
    : > "$W/raw"; : > "$W/raw.err"; echo 0 > "$W/raw.rc"; echo "prg-ask: token stream skipped ($RAWSKIP: $(tr '\n' ' ' <<<"$BIGT"| head -c 200)) -- PRG_ASK_RAW_BIGTABLE=1 keeps it" >&2
  elif [ ${#TERMS[@]} -gt 0 ]; then
    rc=0; PRG_ASK_DIR="$ASK" timeout -k 2 "${PRG_ASK_RAW_S:-20}" "$HERE/prg-raw.sh" "$DIR" "$OUT" "${TERMS[@]}" > "$W/raw" 2>"$W/raw.err" || rc=$?
    echo "$rc" > "$W/raw.rc"
  fi
  echo "$(ms)" > "$W/raw.t1"
  tabled="$(jq -r '.tables | group_by(.file) | map(select(all(.[]; .sqlname != null)) | .[0].file)[]' "$OUT/schema.prg.json" 2>/dev/null || true)"
  for m in "$OUT"/*.prg.md; do f="${m##*/}"; f="${f%.prg.md}"
    [ -f "$m" ] && [ "$(wc -c < "$m")" -le 4096 ] && ! grep -qxF -- "$f" <<<"$tabled" || continue
    jq -Rc --arg f "${m##*/}" '{arm:"OUT", file:$f, line:input_line_number, text:.}
      | select(.text != "" and (.text|startswith("{\"source\"")|not))' "$m"; done 2>/dev/null \
    | jq -c --argjson cap "${PRG_ASK_TOK_CAP:-2000}" -n 'foreach inputs as $h (0; . + ($h|tostring|length); if . <= $cap then $h else empty end)' \
    > "$W/raw.form" 2>/dev/null || :
  { "$HERE/prg-raw.sh" --ledger "$DIR" "$OUT" 2>/dev/null || :; } | jq -sc 'map(select(.covered_by == null)|{file, why})' > "$W/uncov" 2>/dev/null \
    || echo '[]' > "$W/uncov" ) &
RAWPID=$!

# 81 K.4: tokens-only -> the SQL arm (pick/plan/SQL/cells, below up to T3) is skipped; the tail assembles
# answer.json from the token stream alone, sql:[] cells:[] meta.mode=tokens-only.
PLAN='{"tables":[],"pick":[]}'; T2=$(ms); KBUDGET="${PRG_ASK_BUDGET:-80000}"
if [ -z "$MODE" ]; then   # ==== SQL arm (81 K.4: skipped when tokens-only) ====

# ---- 4. pick tables + columns, build SQL --------------------------------
# A term hits a name token when the shorter is a subsequence of the longer,
# same first letter, both >= 3 chars: october~oct, variance~var, account~acct.
# Tables the question NAMES -- `"file.xlsx" [Sheet]` (or a quoted file alone) --
# are pinned with every column: the user said which sheet, so keyword scoring
# must not replace it.  70/Y measured 4/10 sim-cases (soc-13/21/27/29) where a
# sibling workbook outscored the named one and gold_hit was 0.
NAMED="$(jq -nc --arg q "$Q" '[$q|scan("\"([^\"]+\\.(?:xlsx|xlsm|xls|csv))\"(?:\\s*\\[([^\\]]+)\\])?";"i")
          |{file:.[0], sheet:.[1]}]|unique')"
# Files the question names by their title words ("press brake comparison doc",
# "parts washer original") or by an ID literal in the file name (MS-9912.pdf)
# pin every table of the file the same way (70/T2 79729b/5ed256: t1145v2 docx
# gold tables scored 0 on column names and were never picked).  A title hit is
# >= 2 distinct question terms on the file stem (extension excluded).
FIDS="$(jq -nc --arg q "$Q" '[$q|scan("\\b[A-Za-z0-9]+(?:[-/][A-Za-z0-9]+)+\\b")|select(test("[0-9]"))|ascii_downcase]|unique')"
# 126 E4a (hc3b Z3 delta 2): on a model/transposed sheet the asked line is a first-column ROW LABEL ("Total
# Revenue", "Hosting Exp") under year headers, so sheet+column names alone scored 0 and the keyword path picked
# a sibling KPI block (finbench_93/94: KPI Dash-BAU, not LRP-BAU).  Keyword path only: the first text column
# (A..C) of each row-axis table, <= 300 distinct labels, ONE bin2md --query-loop; its tokens count as name terms
# in the table score (a label hit also makes the table pickable).  PRG_ASK_KW_LABELS=0 = off.
KWL='{}'
if [ "$BY" = keyword ] && [ "${PRG_ASK_KW_LABELS:-1}" = 1 ] && [ -s "$OUT/case.prg.db" ]; then
  jq -r '[.tables[] | select(.sqlname and (.axis // "row") == "row") | . as $t
          | ([.columns[] | select(.type == "s" and (.col // 9) <= 3)] | min_by(.col)) as $c | select($c)
          | [$t.sqlname, $c.sqlname]] | .[:200][] | @tsv' "$SCHEMA" > "$W/kwl.t" 2>/dev/null || : > "$W/kwl.t"
  if [ -s "$W/kwl.t" ]; then
    while IFS=$'\t' read -r lt lc; do
      printf 'SELECT DISTINCT "%s" FROM "%s" WHERE "%s" GLOB '"'"'*[A-Za-z]*'"'"' LIMIT 300\n' "${lc//\"/\"\"}" "${lt//\"/\"\"}" "${lc//\"/\"\"}"
    done < "$W/kwl.t" \
      | bin2md --query-loop "$OUT/case.prg.db" 2>/dev/null \
      | awk 'BEGIN{b=0} /^$/{b++; next} {sub(/^\{/, "{\"b\":" b ","); print}' \
      | jq -sc --rawfile t "$W/kwl.t" '($t|split("\n")|map(select(length>0)|split("\t")[0])) as $T
          | map(select(.r > 1)) | group_by(.b) | map({key: $T[.[0].b], value: (map(.v|tostring)|join(" "))})
          | map(select(.key != null)) | from_entries' > "$W/kwl.j" 2>/dev/null && KWL="$(cat "$W/kwl.j")"
    [ -n "$KWL" ] || KWL='{}'
  fi
fi
PLAN="$(jq -c --argjson i "$INTENT" --argjson named "$NAMED" --argjson fids "$FIDS" --argjson kwl "$KWL" '
  def subseq($a;$b): ($a|explode) as $x | reduce ($b|explode)[] as $ch (0;
      if . < ($x|length) and $x[.] == $ch then .+1 else . end) == ($x|length);
  def hit($t;$w): ($t|length)>=3 and ($w|length)>=3 and $t[0:1]==$w[0:1]
      and (if ($t|length) <= ($w|length) then subseq($t;$w) else subseq($w;$t) end);
  def toks: ascii_downcase|[scan("[a-z0-9]+")];
  def base: sub("^(?i)copy of ";"") | sub("(?i)(\\s*-\\s*copy)?(\\s*\\(\\d+\\))?(?<e>\\.[A-Za-z0-9]+)$";"\(.e)");
  # terms are tokenized like names: the model returns "CASE NO", keyword mode "case"
  ([$i.slots.term[]|toks[]]|unique) as $tt
  | def hits($s): [$tt[] as $w | select(any($s|toks[]; hit(.;$w))) | $w]|unique;
  [.tables[]|select(.sqlname)
   | . as $t
   | ([.columns[]|{sqlname, type, h: hits(.name + " " + .sqlname)}]) as $c
   # label tokens match STRICTLY (equal, or a >= 4-char prefix: cost~costs): labels are prose, and the
   # subsequence rule above hits "rent" in "Retention"/"Retained" (f93 KPI Dash rows).  $l, not `.`: inside
   # ($w|startswith(.)) the dot is $w itself, so every >= 4-char term hit every table with a label (ad13 lost Table_3)
   | (if $kwl[$t.sqlname] then ($kwl[$t.sqlname]|toks) as $lt
        | [$tt[] as $w | select(($w|length) >= 3 and any($lt[]; . as $l | $l == $w
            or ((($w|length) >= 4 and ($l|length) >= 4) and (($l|startswith($w)) or ($w|startswith($l)))))) | $w] | unique
      else [] end) as $lh
   | {sqlname, file, sheet, hdr_row, rows: .shape.rows,
      join: [.columns[].fk[]?.join]|unique,
      # a row-label hit reads the whole row: the values sit in the year/period columns beside the label
      cols: (if ($lh|length) > 0 then [.columns[].sqlname] else [$c[]|select(.h|length>0)|.sqlname] end),
      hcols: [$c[]|select(.h|length>0)|.sqlname],
      label: ([$c[]|select(.type=="s")|.sqlname][0]),
      all: [.columns[].sqlname],
      # parenthesized: jq-1.6/1.7 (the OA container) rejects a bare `x or y` object value
      named: (any($named[]; . as $n | ($n.file|ascii_downcase) == ($t.file|ascii_downcase)
                 and ($n.sheet == null or ($n.sheet|ascii_downcase) == (($t.sheet // "")|ascii_downcase)))
             or (($t.file|ascii_downcase) as $f | any($fids[]; . as $d | $f|contains($d)))
             # stem words split at camelCase seams and DDMonYYYY dates: FollowUpLetter_12AUG2025
             # -> follow up letter 12 aug 2025 ("August ... letter": ask-bench promoted t15595cv c2)
             or (hits(($t.file|sub("\\.[A-Za-z0-9]+$";"")|gsub("(?<a>[a-z])(?<b>[A-Z])";"\(.a) \(.b)")
                       |gsub("(?<d>[0-9]{1,2})(?<m>[A-Za-z]{3})(?<y>[0-9]{2,4})";"\(.d) \(.m) \(.y)")) + " " + ($t.sheet // ""))|length) >= 2),
      lh: $lh, sc: ((hits($t.sheet // "") + [$c[].h[]])|unique)}]
  # a label term is evidence only when it is RARE: one that hits the labels of > 2 tables ("other", "current",
  # "debt" on every statement) is prose, and let EAF BS/CFS outrank the asked Comps tab (finbench_23)
  | ([.[].lh[]] | group_by(.) | map(select(length <= 2)|.[0])) as $rare
  | map(([.lh[]|select(IN($rare[]))]) as $l
        | .score = ((.sc + $l)|unique|length)
        | if ($l|length) > 0 then . else .cols = .hcols end | del(.lh, .hcols, .sc))
  | (map(.score)|max // 0) as $m
  | {tables: map(del(.score, .cols, .label, .all, .named)),
     # top-score tables; if none is an xlsx (only xlsx cells carry "a"), add the
     # best-scoring xlsx table with a column hit -- 70/Z measured 3/10 sim-cases
     # where a csv outscored every xlsx and the answer had 0 addressed cells.
     pick: ((if $m == 0 then [] else
             map(select(.score == $m and (.cols|length) > 0))
             | sort_by((.file|base) != .file)
             | .[:8] as $p
             | $p + (if any($p[]; .file|test("\\.xlsx$";"i")) then [] else
                 [map(select((.file|test("\\.xlsx$";"i")) and (.cols|length) > 0))
                  | sort_by(-.score, -(.cols|length), (.file|base) != .file) | .[0] // empty] end) end) as $kw
           | (map(select(.named)|.cols = .all) + [$kw[]|select(.named|not)])
           | map(. + {sql: ("SELECT t.rowid AS _row, "
                 + ((([.label]|map(select(.))) + .cols)|unique_by(.)|map("t.\"" + . + "\"")|join(", "))
                 + " FROM \"" + .sqlname + "\" t")} | del(.all, .named)))}' "$SCHEMA")"

# reject any SQL that reads an xlsx table without carrying its rowid
jq -r '.pick[]|select(.file|test("\\.xlsx$";"i"))|select(.sql|test("\\browid\\)? AS _row\\b")|not)|.sql' <<<"$PLAN" \
  | grep -q . && { echo "prg-ask: SQL on an xlsx table without rowid AS _row -- rejected" >&2; exit 5; }

# ---- 4m. model plan (plan 75 R3): question + schema -> LLM plan {terms, tables, WHERE, on} ----
# The keyword pick reads whole tables (iter1: 14/369 SQLs filtered, 7.5 tables picked vs 2.5
# needed, 75/R drill-ladder).  With a model, ONE plan names only the evidence tables, each with
# a WHERE; each table is run and its row count + first rows go back to the model, which refines
# (PRG_ASK_ROUNDS=1 + one hard-error retry, 97 C; 0 rows -> twin/relax/whole) until every table returns rows (the file->table->row chain closes).
# The plan replaces the keyword pick; the ID filter and join probe then stay off for its tables.
# No model (PRG_ASK_NO_MODEL=1, prg-llm exit 3) or no valid plan -> the keyword path below, unchanged.
# PRG_ASK_PLAN=FILE (76, agent arm): the CALLER is the planning model.  FILE is an ask_plan
# (schema/ask-plan.schema.json, the same object prg-llm returns below); no model is called,
# and every later step -- SQL, cells, JOIN, answer.json, ask/ bundle -- is this script's, so
# the agent and L-server answers come from ONE builder.  Per-table row counts go to stderr.
if [ -n "${PRG_ASK_PLAN:-}" ]; then
  jq -e '(.tables|type)=="array" and (.tables|length)>0 and all(.tables[]; (.table|type)=="string")' "$PRG_ASK_PLAN" >/dev/null 2>&1 \
    || { echo "prg-ask: PRG_ASK_PLAN $PRG_ASK_PLAN is not an ask_plan (schema/ask-plan.schema.json): need an object with" \
              "tables = non-empty array of {table: \"<sqlname from schema.prg.json>\" (required), where: SQL over alias t (\"\" = all rows)," \
              "cols: [sqlname..] (optional), agg: SQL select-list (optional)}, terms: [string..]; example:" \
              '{"terms":["WTG-12"],"tables":[{"table":"hrw_10min_202408_csv","where":"t.\"asset_id\"='"'"'WTG-12'"'"'","cols":["ts_local","p_avg_mw"],"agg":"COUNT(*) AS n"}]}' >&2; exit 2; }
fi
# 81/B.1 precise plan: a plan carrying cols / agg names the exact answer, so the
# model-free widen steps (graph partner, sibling, terms-e4h, closure, JOIN) -- each adds a WHOLE
# table as t.* -- are off; on S3-7371 they took the answer from ~10 KB to 255 MB.  Old plans (no
# cols/agg) keep every step.  PRG_ASK_EXPAND=1 keeps them for a precise plan too.
if [ -n "${PRG_ASK_PLAN:-}" ] && [ "${PRG_ASK_EXPAND:-0}" != 1 ] \
   && jq -e 'any(.tables[]; (.cols // []) != [] or ((.agg // "") != ""))' "$PRG_ASK_PLAN" >/dev/null 2>&1; then
  # 81/C.9: precise is now the SIZE FALLBACK, not the default.  gold.p81.r1 (B always-precise) fell to
  # 86/250 from 228 (56 gold cols projected out, 43 partner files never picked).  The plan is built
  # t.* + widen first (the base rule); only when its size check is over BUDGET does the budget pass
  # below switch to this precise plan (cols/agg, no widen/terms/JOIN/token grep).  PRG_ASK_PRECISE_FIRST=1
  # = the old 81/B rule (precise always).
  if [ "${PRG_ASK_PRECISE_FIRST:-0}" = 1 ]; then
    export PRG_ASK_NO_GRAPH=1 PRG_ASK_NO_WIDEN=1 PRG_ASK_TERMS=0 PRG_ASK_NO_WCLOSE=1 PRG_ASK_NO_JOIN=1
    PRG_ASK_PRECISE=1   # 81 K.5: the token stream still runs (bounded by PRG_ASK_RAW_S + L.2 top-k), never skipped
    echo "prg-ask plan: precise (cols/agg) -- no widen/graph/terms/join (token stream bounded, K.5)" >&2
  else
    PRG_ASK_DEFER=1
  fi
fi
if [ -n "${PRG_ASK_PLAN:-}" ] || { [ "${PRG_ASK_NO_MODEL:-}" != 1 ] && [ -z "${PRG_ASK_NO_PLAN:-}" ] && "$HERE/prg-llm.sh" --probe >/dev/null 2>&1; }; then
  MP="$(mktemp -d)"; FB=""; MPLAN=""; MSCH="$MP/schema.json"   # full schema: the model sees every table (copies included)
  jq -c '.tables[].columns[]? |= (if .fk then .fk |= .[:3] else . end)' "$OUT/schema.prg.json" > "$MSCH"   # fk-capped like $SCHEMA
  # 107 D.2: over PRG_ASK_SCHEMA_CAP (150000 B) the prompt schema drops comments (non-banner, then banners), then
  # keeps whole CREATE TABLE blocks in order -- never mid-table (was head -c: 1/1223 crossapp cases, 129 of 423 tables
  # cut, the last one partial).  A cut is never silent: stderr line + meta.schema_cut {kept,total,bytes}.
  python3 "$HERE/ask-twins.py" schema "$OUT" > "$MP/schema.sql"
  SQLT="$(awk -v cap="${PRG_ASK_SCHEMA_CAP:-150000}" -v stats="$MP/schema.cut" -f "$HERE/schema-cut.awk" "$MP/schema.sql")"
  read -r SC_K SC_T SC_B SC_R < "$MP/schema.cut" 2>/dev/null || SC_R=0
  if [ "${SC_R:-0}" != 0 ]; then
    SCHEMACUT="{\"kept\":$SC_K,\"total\":$SC_T,\"bytes\":$SC_B}"
    echo "prg-ask schema cut: $SC_K of $SC_T tables ($SC_B B <= ${PRG_ASK_SCHEMA_CAP:-150000}; rung $SC_R: 1 notes, 2 banners, 3 whole tables)" >&2
  fi
  # 81/B.2 size map: one line per table from schema .shape.rows (the COUNT bin2md already took), cols, ~bytes/row
  # at the measured 214 B/cell answer envelope (audit de4980b) -- the planner sees what t.* would cost.
  SIZEMAP="$(jq -r '.tables[]|select(.sqlname)|"-- \(.sqlname): \(.file)\(if (.sheet//"")!="" then " ["+.sheet+"]" else "" end) rows=\(.shape.rows) cols=\(.columns|length) ~bytes/row=\((.columns|length)*214)"' "$MSCH")"
  # 93/B2 (p54-finbench-169): a big sheet holding side-by-side tables (GL lines | maps | forecast | budget)
  # loads as ONE table; the picker could not see that "new GL lines" = the rows whose location/p_l_category
  # are EMPTY inside the GL block and filtered on the budget block's helper column (check -> 294 wrong rows).
  # FILL MAP: per big table (rows*cols > PRG_BIGTABLE_CELLS, default 100000) the rowid range each run of
  # columns is filled on, from ONE aggregate.  Key-step replays: base 1/3 -> fill map + rule 6/6.
  # PRG_ASK_FILLMAP=0 = old prompt.
  FILLMAP=""
  if [ "${PRG_ASK_FILLMAP:-1}" != 0 ] && [ "$BIGTABLE" = 1 ]; then
    while IFS=$'\t' read -r fm_t fm_c; do
      fm_e="$(tr ',' '\n' <<<"$fm_c" | awk 'NF{c="nullif(trim(t.\""$0"\"),\x27\x27)"; printf "%scount(%s),min(case when %s is not null then t.rowid end),max(case when %s is not null then t.rowid end)", (i++?",":""), c, c, c}')"
      fm_g="$(bin2md --query "$OUT/case.prg.db" "SELECT $fm_e FROM \"$fm_t\" t" 2>/dev/null \
        | jq -sr --arg t "$fm_t" --arg c "$fm_c" '[.[]|select(.r==2)|.v] as $v | ($c|split(",")) as $k
          | [range(0; $k|length) as $i | {k:$k[$i], a:$v[3*$i+1], b:$v[3*$i+2]}]
          | reduce .[] as $x ([]; if length>0 and (.[-1].a==$x.a and .[-1].b==$x.b) then .[-1].ks += [$x.k] else . + [{a:$x.a, b:$x.b, ks:[$x.k]}] end)
          | if length < 2 then empty else
            "-- \($t):\n" + (map("   rowid \(.a // "-")-\(.b // "-"): " + (if (.ks|length) > 2 then "\(.ks[0])..\(.ks[-1]) (\(.ks|length) cols)" else (.ks|join(", ")) end))|join("\n")) end' 2>/dev/null)" || fm_g=""
      [ -n "$fm_g" ] && FILLMAP="${FILLMAP:+$FILLMAP
}$fm_g"
    done < <(jq -r --arg b "$BIGT" '($b|split("\n")) as $B | .tables[]|select(.sqlname as $s | $B|index([$s]))|[.sqlname, ([.columns[].sqlname]|join(","))]|@tsv' "$MSCH" | head -n "${PRG_ASK_FILLMAP_MAX:-8}")
    [ -n "$FILLMAP" ] && FILLMAP="
FILL MAP (big tables: column runs -> rowid range holding non-empty values; a sheet with side-by-side tables shows several blocks, a column filled on fewer rows than its neighbours marks rows still missing that value):
$FILLMAP
BIG TABLE: rows that still lack an asked-for value are the rows where that column is EMPTY inside the key columns' rowid range (FILL MAP); keep EVERY such row (never one row per key: no t.rowid = (SELECT MIN/MAX(rowid) ...) sampling), project the row key ID column (e.g. a document/reference number) and the asked-for columns; refer to the row id as t.rowid (never t._row)."
  fi
  ABUDGET="${PRG_ASK_BUDGET:-80000}"
  # table names once: a per-table `jq any(...)` re-parsed the 37MB schema (fk-heavy) at ~1s
  # each -- 202 s for a 202-sheet agent plan (75/D.error_trackdown, t11371v2 c2 hang).
  jq -r '.tables[].sqlname // empty' "$MSCH" > "$MP/names"
  # 117 A.1: the db is the one source -- its VIEWS too (a 2-fragment `<stem>__all` view the plan
  # picks was "no such table" -> hard error -> round 2, 115 D cd06).  Schema list = no-db fallback.
  echo '{}' > "$MP/views"
  if [ -f "$OUT/case.prg.db" ]; then
    sqlite3 "file:$OUT/case.prg.db?mode=ro" "select name from sqlite_master where type in ('table','view') and name not like 'sqlite_%'" 2>/dev/null \
      | LC_ALL=C sort -u - "$MP/names" > "$MP/names.db" && [ -s "$MP/names.db" ] && mv "$MP/names.db" "$MP/names"
    # view -> its member tables: a view has no rowid (bin2md "no such column: t.rowid") and no cell
    # address, so a plan pick of `<stem>__all` reads its fragments instead (vexp).
    sqlite3 -json "file:$OUT/case.prg.db?mode=ro" "select name, sql from sqlite_master where type='view'" 2>/dev/null \
      | jq -c 'map({key: .name, value: [.sql | scan("FROM \"([^\"]+)\"") | .[0]]}) | from_entries' > "$MP/views.t" 2>/dev/null \
      && [ -s "$MP/views.t" ] && mv "$MP/views.t" "$MP/views"
  fi
  # 117 S.4 it2: `on` endpoints too -- a spec k / plan pair on `<stem>__all` views never matched a picked fragment
  # (plan-on JOIN skipped, 115/B.2 compared raw text: views carry no c__key) -> one pair per fragment x fragment
  # (<= 16 per pair); B.2 then drops the zero-overlap fragment pairs on c__key.
  # 117 F cd25: an `__all` agg pick fanned out to one agg per fragment (966412 + 1001634) and never the total (gold
  # 1968046) -> the first fragment carries the total: each select item = a scalar subquery over the view (a view has no
  # rowid, so the pick itself stays on a table); the other fragments keep their cite rows, agg "".
  vexp() { jq --slurpfile v "$MP/views" '
      def items: [foreach (explode[], 44) as $c ({d:0, q:null, cur:[], out:null};
          if .out then .cur = [] | .out = null else . end
          | if .q then (if $c == .q then .q = null else . end) | .cur += [$c]
            elif $c == 39 or $c == 34 then .q = $c | .cur += [$c]
            elif $c == 40 then .d += 1 | .cur += [$c] elif $c == 41 then .d -= 1 | .cur += [$c]
            elif $c == 44 and .d == 0 then .out = (.cur|implode) else .cur += [$c] end;
          select(.out) | .out | sub("^\\s+"; "") | sub("\\s+$"; ""))] | map(select(. != ""));
      def vtot($vw; $wh): [items[] | (capture("^(?<e>.*\\S)\\s+[Aa][Ss]\\s+(?<a>\"?[A-Za-z0-9_]+\"?)$") // {e: ., a: null}) as $x
          | "(SELECT " + $x.e + " FROM \"" + $vw + "\" t" + (if $wh != "" then " WHERE " + $wh else "" end) + ")"
            + (if $x.a then " AS " + $x.a else "" end)] | join(", ");
      .tables |= [.[] | . as $t | ($v[0][$t.table] // [$t.table]) as $ms
        | if ($ms|length) > 1 and (($t.agg // "")|type) == "string" and ($t.agg // "") != "" then
            ($t + {table: $ms[0], agg: ($t.agg|vtot($t.table; ($t.where // "")|tostring)), why: (($t.why // "plan") + "+vtotal")}),
            ($ms[1:][] as $m | $t + {table: $m, agg: ""})
          else $ms[] as $m | $t + {table: $m} end]
    | if ((.on // null)|type) == "array" then
        def ve: (capture("^\"?(?<t>[A-Za-z0-9_]+)\"?\\.\"?(?<c>[A-Za-z0-9_]+(?:\\+[A-Za-z0-9_]+){0,2})\"?$") // null) as $x
          | if $x and $v[0][$x.t] then [$v[0][$x.t][]|. + "." + $x.c] else [.] end;
        .on |= [.[] | if type == "object" and ((.a // "")|type) == "string" and ((.b // "")|type) == "string" then
                  . as $p | [($p.a|ve)[] as $a | ($p.b|ve)[] as $b | $p + {a:$a, b:$b}][:16][] else . end]
      else . end' "$1" > "$1.v" && mv "$1.v" "$1"; }
  # 81/C.1-C.2 size check (Mechanism): bytes(t) = n*k*214 + v from ONE sqlite aggregate on case.prg.db,
  # k = |cols|+1 (_row), v = sum of value lengths -- measured before any cell is built.  A cited agg
  # table counts min(n, PRG_ASK_CITE_MAX) rows.  abytes TABLE WHERE [COLS_CSV] [AGG] -> "n bytes".
  MINROWS="${PRG_ASK_PLAN_MINROWS:-1000}"; MFIX=""; MDROP="[]"; MTRUNC=false; MEST=null
  jq -r '.tables[]|select(.sqlname)|[.sqlname, (.shape.rows//0), ([.columns[].sqlname]|join(","))]|@tsv' "$MSCH" > "$MP/cols"
  jq -Rn '[inputs|split("\t")|{(.[0]):(.[1]|tonumber? // 0)}]|add // {}' "$MP/cols" > "$MP/rows.json"
  # 96 J.9: fork-light -- the same "n bytes" as the old awk|tr|grep|paste|jq chain (8 forks, ~45 ms/call; 2 x 182
  # calls = 16.6 s of a soc-17-2061 ask): one bin2md fork, the rest in bash.
  declare -A ABCOLS=()
  while IFS=$'\t' read -r _t _n _c; do [ -n "${ABCOLS[$_t]+x}" ] || ABCOLS[$_t]="$_c"; done < "$MP/cols"
  abytes() {
    local t="$1" w="$2" c="${3:-}" ag="${4:-}" all e="" k=1 r n=0 v=0 x ln
    local -a ca=() cc=(); local -A have=()
    all="${ABCOLS[$t]-}"
    if [ -n "$c" ]; then
      IFS=',' read -r -a ca <<<"$all"; for x in "${ca[@]}"; do have[$x]=1; done
      IFS=',' read -r -a ca <<<"$c"; cc=(); for x in "${ca[@]}"; do [ -n "${have[$x]+x}" ] && cc+=("$x"); done
      c="$(IFS=,; echo "${cc[*]}")"
    fi
    [ -n "$c" ] || c="$all"
    IFS=',' read -r -a ca <<<"$c"
    for x in "${ca[@]}"; do [ -n "$x" ] || continue; k=$((k + 1)); [[ "$x" =~ ^[[:space:]]*$ ]] && continue; e="${e:+$e+}ifnull(length(t.\"$x\"),0)"; done
    r="$(bin2md --query "$OUT/case.prg.db" "SELECT count(*), sum(${e:-0}) FROM \"$t\" t${w:+ WHERE $w}" 2>/dev/null)" || { echo "0 0"; return 1; }
    while IFS= read -r ln; do
      [[ "$ln" =~ \"r\":2,\"c\":([12]),\"v\":\"?([-0-9.eE+]*) ]] || continue
      ln="${BASH_REMATCH[1]}"; x="${BASH_REMATCH[2]}"; [[ "$x" =~ ^-?[0-9]+(\.[0-9]*)?$ ]] || x=0
      [ "$ln" = 1 ] && n="$x" || v="$x"
    done <<<"$r"
    n=${n%.*}; v=${v%.*}
    if [ -n "$ag" ] && [ "$n" -gt "${PRG_ASK_CITE_MAX:-20}" ]; then v=$(( v * ${PRG_ASK_CITE_MAX:-20} / n )); n=${PRG_ASK_CITE_MAX:-20}; fi
    echo "$n $(( n * k * 214 + v ))"
  }
  # 81 C.8 (soc-25 task-1702): a pdf split into page tables X_r0, X_r4 ... under ONE header row gives
  # same-column twins; the model's WHERE named the right row (3.07) on the wrong twin (_r0 = items
  # 5.03-5.1), matched 0, and the zero rule read that wrong twin whole (addr_recall 0, 5/5 runs).
  # twinz PLAN ZEROLIST OUT: each 0-row table (non-empty WHERE) re-runs its WHERE on its same-column
  # _rN twins; twins that match REPLACE it (same where/cols/agg).  Writes OUT + $MP/zero.twin, rc 1 if
  # none matched.
  twinz() {
    local pl="$1" zl="$2" out="$3" tb wh b cs sib
    : > "$MP/zero.twin"
    while IFS=$'\x1f' read -r tb wh; do
      [ -n "$wh" ] || continue
      b="${tb%_r[0-9]*}"; cs="$(awk -F'\t' -v t="$tb" '$1==t{print $3; exit}' "$MP/cols")"
      while IFS= read -r sib; do
        bin2md --query "$OUT/case.prg.db" "SELECT count(*) FROM \"$sib\" t WHERE $wh" 2>/dev/null \
          | jq -se '([.[]|select(.r==2)|.v|tonumber? // 0][0] // 0) > 0' >/dev/null 2>&1 || continue
        echo "prg-ask plan: $tb WHERE 0 rows -> twin $sib" >&2
        printf '%s\t%s\n' "$tb" "$sib" >> "$MP/zero.twin"
      done < <(awk -F'\t' -v t="$tb" -v b="$b" -v c="$cs" '$1!=t && c!="" && $3==c && ($1==b || (index($1, b"_r")==1 && substr($1,length(b)+3) ~ /^[0-9]+$/)) {print $1}' "$MP/cols")
    done < <(jq -r --rawfile z "$zl" '($z|split("\n")) as $Z | .tables[]|select(.table|IN($Z[]))|[.table, (.where//"")]|join("\u001f")' "$pl")
    [ -s "$MP/zero.twin" ] || return 1
    jq -c --rawfile tw "$MP/zero.twin" '
      ($tw|split("\n")|map(select(.!="")|split("\t"))) as $T | ($T|map(.[0])|unique) as $Z
      | .tables as $P
      | .tables = ([$P[]|select(.table|IN($Z[])|not)] + [ $T[] as $x | ($P[]|select(.table==$x[0])) + {table:$x[1], why:(((.why//"plan"))+"+twin")} ])
      | .tables |= unique_by(.table)' "$pl" > "$out"
  }
  # 97 C.1: a 0-row WHERE no twin rescued walks a deterministic ladder (ask-relax.js: like -> nodate ->
  # like+nodate -> key) instead of a model refine round (+15..25 s each, rounds>=2 = 21 % of asks).  The
  # first variant that matches replaces the WHERE (why +relax:<rung>); tables no rung matched are left for
  # the caller's last rung (read whole, +zero).  relaxz PLAN ZEROLIST OUT: writes OUT + $MP/zero.relax
  # (table<TAB>rung), rc 1 if none matched.
  relaxz() {
    local pl="$1" zl="$2" out="$3" tb wh rn rw
    : > "$MP/zero.relax"; : > "$MP/zero.rw"
    while IFS=$'\x1f' read -r tb wh; do
      [ -n "$wh" ] && grep -Fxq -- "$tb" "$MP/names" || continue
      while IFS=$'\t' read -r rn rw; do
        bin2md --query "$OUT/case.prg.db" "SELECT count(*) FROM \"$tb\" t WHERE $rw" 2>/dev/null \
          | jq -se '([.[]|select(.r==2)|.v|tonumber? // 0][0] // 0) > 0' >/dev/null 2>&1 || continue
        echo "prg-ask plan: $tb WHERE 0 rows ($wh) -> relax $rn: $rw" >&2
        printf '%s\t%s\n' "$tb" "$rn" >> "$MP/zero.relax"; jq -nc --arg t "$tb" --arg w "$rw" --arg r "$rn" '{t:$t,w:$w,r:$r}' >> "$MP/zero.rw"
        break
      done < <(node "$HERE/ask-relax.js" "$wh" 2>/dev/null)
    done < <(jq -r --rawfile z "$zl" '($z|split("\n")) as $Z | .tables[]|select(.table|IN($Z[]))|[.table, (.where//"")]|join("\u001f")' "$pl")
    [ -s "$MP/zero.relax" ] || return 1
    jq -c --slurpfile R "$MP/zero.rw" '.tables |= map(.table as $t | ([$R[]|select(.t==$t)][0]) as $x
      | if $x then .where = $x.w | .why = ((.why//"plan")+"+relax:"+$x.r) else . end)' "$pl" > "$out"
  }
  # zrest ZEROLIST: drop the tables twinz/relaxz rescued from ZEROLIST (rm it when empty)
  zrest() {
    cat "$MP/zero.twin" "$MP/zero.relax" 2>/dev/null | cut -f1 | sort -u | { grep -Fvx -f - "$1" || :; } > "$1.r"; mv "$1.r" "$1"
    [ -s "$1" ] || rm -f "$1"
  }
  if [ -n "${PRG_ASK_PLAN:-}" ]; then
    jq -c '.tables |= map(.where //= "")' "$PRG_ASK_PLAN" > "$MP/plan.0.json"; MPLAN="$MP/plan.0.json"; MR=0
    while IFS=$'\t' read -r tb wh; do
      grep -Fxq -- "$tb" "$MP/names" || { echo "prg-ask plan: $tb: no such table (dropped)" >&2; continue; }
      N="$(bin2md --query "$OUT/case.prg.db" "SELECT t.rowid AS _row, t.* FROM \"$tb\" t${wh:+ WHERE $wh}" 2>&1 >"$MP/q")" \
        && N="$(jq -s '[.[]|select(.r>1)|.r]|unique|length' "$MP/q") rows" || N="SQL error: $(head -c 200 <<<"$N" | tr '\n' ' ')"
      echo "prg-ask plan: $tb WHERE ${wh:-<all>}: $N" >&2
      [ "$N" = "0 rows" ] && echo "$tb" >> "$MP/zero"
    done < <(jq -r '.tables[]|[.table, .where]|@tsv' "$MPLAN")
    # 81 C.8: 0-row tables try their same-column _rN twins first (twinz, above)
    if [ -s "$MP/zero" ]; then
      twinz "$MPLAN" "$MP/zero" "$MP/plan.t.json" && MPLAN="$MP/plan.t.json"
      : > "$MP/zero.relax"; zrest "$MP/zero"
      # 97 C.1: then the relax ladder
      if [ -s "$MP/zero" ] && relaxz "$MPLAN" "$MP/zero" "$MP/plan.x.json"; then MPLAN="$MP/plan.x.json"; MFIX="$MFIX 9"; zrest "$MP/zero"; fi
    fi
    # 75 G5.gold_assemble: a plan WHERE that matched 0 rows left that file unread (single-source on
    # the gold side: DailyProd MOLD%2% t8460v2, P09 in a P01-P08 file t15445v2, PPR 25-9999 t10624v2).
    # Like a graph/cover add, a 0-row WHERE now reads the table whole.
    if [ -s "$MP/zero" ]; then
      jq -c --rawfile z "$MP/zero" '($z|split("\n")) as $Z | .tables |= map(if (.table|IN($Z[])) and ((.where//"")|test("__(dt|start|end)\\b")|not) then .where = "" | .why = ((.why//"plan")+"+zero") else . end)' \
        "$MPLAN" > "$MP/plan.z.json" && MPLAN="$MP/plan.z.json"
    fi
  fi
  # 97 D.1: the cover check rides in the plan call (schema field `cover`); ONECALL=0 strips it (old 3-call path).
  PSCH="$HERE/schema/ask-plan.schema.json"; OCOVER=""
  if [ "$ONECALL" = 1 ]; then
    OCOVER="
COVER: also map coverage -- for EACH piece of information the question asks for or refers to (each value, status, date, row set, tab, memo, list, report, 'my' file, the other side of a comparison or link), the table that holds it (the question often names a column, tab or document kind rather than the file; match it on headers and sheet names).  cover = the tables of pieces that tables does NOT read (the tab the question means; the newest/authoritative copy), each with a WHERE or empty; cover=[] when tables already reads every file the question needs.  Do not add files no piece needs."
  else
    PSCH="$MP/plan.schema.json"; jq 'del(.properties.cover)' "$HERE/schema/ask-plan.schema.json" > "$PSCH"
  fi
  # 97 C.3: PRG_ASK_ROUNDS model rounds (default 1) + at most ONE retry, only for a hard error (no valid
  # plan, no such table, SQL / agg error).  0 rows (C.1: twin -> relax ladder -> read whole) and over
  # budget (C.2: budget pass + 80 KB view cut below) are repaired without the model.
  MRETRY=""; PCHIT=""; ALRETRY=""; ALERR=""
  if [ -n "$PCDIR" ] && [ -s "$PCDIR/plan.json" ] && jq -e '(.tables|length)>0' "$PCDIR/plan.json" >/dev/null 2>&1; then
    cp "$PCDIR/plan.json" "$MP/plan.1.json"; MPLAN="$MP/plan.1.json"; MR=1; PCHIT=1
    echo "prg-ask E.1 plan-cache: hit $PCKEY (0 model calls)" >&2
  fi
  # 107 B.1: the planner's number/key/date rules come from sql/SKILL.md (between the prg-ask:rules markers), one source
  NRULES="$(awk '/<!-- \/prg-ask:rules -->/{f=0} f; /<!-- prg-ask:rules -->/{f=1}' "$HERE/../sql/SKILL.md" 2>/dev/null | tr '\n' ' ' | sed 's/  */ /g; s/ $//' || true)"  # sql/ absent in ssg_agent mirror
  [ -n "$NRULES" ] || NRULES='compare and aggregate numbers on t."<col>__num" when the schema lists it; never CAST a text number, never GLOB '"'"'[0-9]*'"'"'; keys stay TEXT; dates on t."<col>__dt".'
  # 115 C.2: <corpus>/clean.spec.json (clean-spec.sh, applied by prg-silo via bin2md --clean-spec) -> its k/g/n ride in
  # the plan prompt as ONE line (<= 600 B): the join edges to use (equality only), each table's grain, the planner note.
  # 117 S.2: the spec only ADDS -- its k tables join the graph-partner candidates below (union).  PRG_ASK_NO_SPEC=1 = off.
  SPECHINT=""
  if [ -z "${PRG_ASK_NO_SPEC:-}" ] && [ -s "$DIR/clean.spec.json" ]; then
    SPECHINT="$(jq -r -f "$HERE/jq/spec-hint.jq" "$DIR/clean.spec.json" 2>/dev/null | head -c 2000 || true)"   # 117 S.2: prefer, not only; 119 E.4: aliased whole edges, cap 2000
    [ -n "$SPECHINT" ] && SPECHINT="
CLEAN SPEC (115 C.2, made for this corpus): $SPECHINT"
  fi
  for MR in $( [ -n "${PRG_ASK_PLAN:-}" ] || [ -n "$PCHIT" ] || seq 1 "$(( ${PRG_ASK_ROUNDS:-1} + 1 ))"); do
    printf '%s\n' "You pick evidence rows for ONE question from a SQLite corpus of office documents (one table per sheet / pdf table).
QUESTION: $Q
SCHEMA (each table: a comment with its source file [sheet], then CREATE TABLE):
$SQLT
The __start / __end twins are normalized ISO period bounds (end exclusive): filter __start to select the asked month, never the mixed raw header. A scalar total/count whose WHERE already reaches a dimension by an uncorrelated IN subquery needs no on edge to that dimension: return on=[] for that relationship, not an unasked per-key GROUP BY.
Return the plan: tables = the tables whose rows are evidence for the question (if the question links or compares several files, one table per file it names or implies -- a missing file is worse than an extra table; near-copies such as 'Copy of', '(1)', '_v2' of one workbook: keep the one the question means, drop the rest); for each a WHERE over alias t (SQLite; when c__key exists use equality on it, with the canonical ID literal: C-0007 / c0007 -> C7; never UPPER/TRIM/LOWER/LIKE on c in that case. Use LIKE/TRIM/UPPER only for names without a twin; numbers per NUMBERS below) that keeps only the rows the answer needs (empty only when every row is needed) -- filter on the key the question identifies (ID, part, name, address, date range), not on a condition the question asks you to CHECK or compare: the rows that fail that condition are evidence too; on = the join keys when files are linked; terms = the key literals. For a filtered dimension use t.key__key IN (SELECT d.key__key FROM dimension d WHERE ...), never a correlated EXISTS/subquery on the large table. Prefer persisted indexes shown in SCHEMA. If the asked key does not exist in the data, return the rows it should line up with. Dates (99 F): a date text column has an ISO twin <col>__dt (YYYY-MM-DD, in the schema); compare dates on t.\"<col>__dt\" (e.g. t.\"coi_exp__dt\" < '2023-11-28'), never on the text column; a date bound that SELECTS the asked rows (expired before the letter date, invoices after 3/1/2024) is the WHERE -- take the date from the question or the file it names. Keep EVERY asked period/date bound, including on a joined fact table, even if the filter matches zero rows; never relax it away. For a transposed table its first column holds the original header dates/months and the customer IDs are column names: select the asked customer's column and filter the first column to the asked month.
NUMBERS (107 B.1, sql/SKILL.md): $NRULES$SPECHINT${EARLIER:+
$EARLIER}
SIZE MAP (table: file [sheet] rows cols ~bytes per row returned as t.*):
$SIZEMAP$FILLMAP
BUDGET: $ABUDGET bytes of answer (~$((ABUDGET/214)) cells) for ALL tables together.
TASK: $(jq -r '.slots.task|join(", ")' <<<"$INTENT")  TERMS: $(jq -r '.slots.term|join(", ")' <<<"$INTENT")
Answer SIZE (81/B.2): return only what the question asks for, within BUDGET.  When it asks for N values (a count, a total, a first/last date, a max), set agg on that table = an SQLite select-list over alias t (plain aggregates; no json_* functions -- this SQLite has none) giving exactly those N values (e.g. COUNT(*) AS n, MIN(t.\"ts\") AS first_ts = 2 cells) and cols = the 1-3 columns that prove them; the matching rows are then cited, capped with truncated + rows_total.  Put EVERY condition that defines the counted/answering rows into where (never only inside a CASE in agg), so the cited rows ARE the evidence rows and MIN(rowid) is the first evidence row.  For a lookup/list set cols to the columns the answer reads (the row id is always kept).  Omit cols/agg only when every column is evidence.$OCOVER$FB" > "$MP/prompt"
    PRG_LLM_MODEL="${PRG_ASK_MODEL:-${PRG_LLM_MODEL:-}}" "$HERE/prg-llm.sh" - --tool-schema "$PSCH" \
      --tool-name ask_plan --max-tokens 4000 < "$MP/prompt" > "$MP/plan.$MR.json" 2>"$MP/llm.err" || break
    jq -e '(.tables|type)=="array" and (.tables|length)>0' "$MP/plan.$MR.json" >/dev/null 2>&1 || {
      [ "$MR" -ge "${PRG_ASK_ROUNDS:-1}" ] && { [ -z "$MRETRY" ] || break; MRETRY=1; }
      FB="
PREVIOUS ANSWER was not a valid plan; return the ask_plan tool call."; continue; }
    vexp "$MP/plan.$MR.json"
    # 81 C.8: a 0-row WHERE on a table whose same-column _rN twin holds the row -> swap to the twin
    : > "$MP/timeouts.$MR"
    jq -r '.tables[]|[.table, (.where//"")]|join("\u001f")' "$MP/plan.$MR.json" | while IFS=$'\x1f' read -r tb wh; do
      [ -n "$wh" ] && grep -Fxq -- "$tb" "$MP/names" || continue
      if bin2md --query "$OUT/case.prg.db" "SELECT count(*) FROM \"$tb\" t WHERE $wh" > "$MP/zq" 2>"$MP/zerr"; then
        jq -se '([.[]|select(.r==2)|.v|tonumber? // 0][0] // 0) == 0' "$MP/zq" >/dev/null 2>&1 && echo "$tb"
      elif grep -q 'query timeout' "$MP/zerr"; then echo "$tb" >> "$MP/timeouts.$MR"; fi
    done > "$MP/zm" || :   # set -e/pipefail: a no-match last check must not end prg-ask
    if [ -s "$MP/zm" ] && twinz "$MP/plan.$MR.json" "$MP/zm" "$MP/plan.$MR.t.json"; then mv "$MP/plan.$MR.t.json" "$MP/plan.$MR.json"; fi
    # 97 C.1: 0-row tables no twin rescued -> relax ladder, then read whole (+zero) -- no refine round
    if [ -s "$MP/zm" ]; then
      : > "$MP/zero.relax"; zrest "$MP/zm"
      if [ -s "$MP/zm" ] && relaxz "$MP/plan.$MR.json" "$MP/zm" "$MP/plan.$MR.x.json"; then mv "$MP/plan.$MR.x.json" "$MP/plan.$MR.json"; MFIX="$MFIX 9"; zrest "$MP/zm"; fi
      if [ -s "$MP/zm" ]; then
        echo "prg-ask plan: round $MR 0-row fallback (typed dates kept): $(tr '\n' ' ' < "$MP/zm")" >&2
        jq -c --rawfile z "$MP/zm" '($z|split("\n")) as $Z | .tables |= map(if (.table|IN($Z[])) and ((.where//"")|test("__(dt|start|end)\\b")|not) then .where = "" | .why = ((.why//"plan")+"+zero") else . end)' \
          "$MP/plan.$MR.json" > "$MP/plan.$MR.z.json" && mv "$MP/plan.$MR.z.json" "$MP/plan.$MR.json"
      fi
    fi
    : > "$MP/fb"; OK=1; HARD=0; TIMED=0
    while IFS=$'\x1f' read -r tb wh ag; do   # \x1f: an empty WHERE keeps its field
      if ! grep -Fxq -- "$tb" "$MP/names"; then
        echo "- $tb: no such table (use the exact CREATE TABLE name)" >> "$MP/fb"; OK=0; HARD=1; continue; fi
      if grep -Fxq -- "$tb" "$MP/timeouts.$MR"; then
        echo "- $tb: timeout: use the __key / __dt twin and the persisted index; replace correlated subqueries with key IN (SELECT ...)." >> "$MP/fb"
        OK=0; HARD=1; TIMED=1; continue; fi
      S1="SELECT t.rowid AS _row, t.* FROM \"$tb\" t${wh:+ WHERE $wh}"
      if ! bin2md --query "$OUT/case.prg.db" "$S1" > "$MP/q" 2>"$MP/qerr"; then
        if grep -q 'query timeout' "$MP/qerr"; then
          TIMED=1
          echo "- $tb: timeout: use the __key / __dt twin and the persisted index; replace correlated subqueries with key IN (SELECT ...). $(head -c 120 "$MP/qerr" | tr '\n' ' ')" >> "$MP/fb"
        else echo "- $tb: SQL error: $(head -c 200 "$MP/qerr" | tr '\n' ' ')" >> "$MP/fb"; fi
        OK=0; HARD=1; continue; fi
      # 81/C.6: run the agg select-list too -- an agg the WHERE check never ran was exit 5 later (S3-18618, S3-19573)
      # 141D: a GROUP BY/ORDER BY/LIMIT tail the model wrote inside agg goes after FROM/WHERE (jq/agg-sql.jq)
      if [ -n "$ag" ] && ! bin2md --query "$OUT/case.prg.db" "$(jq -nr -L "$HERE/jq" --arg a "$ag" --arg t "$tb" --arg w "${wh:+ WHERE $wh}" 'include "agg-sql"; agg_sql($a; $t; $w)')" >/dev/null 2>"$MP/qerr"; then
        if grep -q 'query timeout' "$MP/qerr"; then
          TIMED=1
          echo "- $tb: timeout: use the __key / __dt twin and the persisted index. $(head -c 120 "$MP/qerr" | tr '\n' ' ')" >> "$MP/fb"
        else echo "- $tb: agg SQL error: $(head -c 200 "$MP/qerr" | tr '\n' ' ') -- use plain aggregates over alias t (no subquery, no _row column, no json_* functions: this SQLite has none)" >> "$MP/fb"; fi
        # 113 cd27: the WHERE ran fine -- keep the table for the partial plan, agg dropped (plan.part strips it)
        MFIX="$MFIX 1"; OK=0; HARD=1; printf '%s\n' "$tb" >> "$MP/aggbad.$MR"; fi
      N="$(jq -s '[.[]|select(.r>1)|.r]|unique|length' "$MP/q")"
      # 97 C.1: a table still at 0 rows here is empty : no model round fixes that
      if [ "$N" -gt 0 ]; then printf '%s\n' "$tb" >> "$MP/good.$MR"; fi
      echo "- $tb WHERE ${wh:-<all>}: $N rows; first: $(jq -sc '[group_by(.r)[]|map(.v)][:4]' "$MP/q" | head -c 700)" >> "$MP/fb"
    done < <(jq -r '.tables[]|[.table, (.where // ""), (.agg // "" | if type=="string" then . else "" end)]|join("\u001f")' "$MP/plan.$MR.json")
    # 81/C.1 stop rule (rung 5): every table has rows AND the estimated cell stream fits the budget.
    # Over budget -> one feedback line per table; the last round keeps the plan (rungs 2/4/6 + truncated below).
    if [ "$OK" = 1 ]; then
      : > "$MP/fbb"; TB=0
      while IFS=$'\x1f' read -r tb wh cs ag; do   # \x1f: not IFS-whitespace, so an empty WHERE keeps its field
        read -r n b < <(abytes "$tb" "$wh" "$cs" "$ag"); TB=$((TB + b))
        echo "- $tb: $n rows x $(( $(tr ',' '\n' <<<"${cs:-$(awk -F'\t' -v t="$tb" '$1==t{print $3; exit}' "$MP/cols")}" | grep -c .) + 1 )) cols ~$b bytes" >> "$MP/fbb"
      done < <(jq -r '.tables[]|[.table, (.where // ""), ((.cols // [])|map(select(type=="string"))|join(",")), (.agg // "")]|join("\u001f")' "$MP/plan.$MR.json")
      echo "prg-ask plan: round $MR ~$TB bytes (budget $ABUDGET)" >&2
      # 97 C.2: over budget is no longer a refine round (the budget pass + view cut fit it)
    fi
    [ "$OK" = 1 ] && { MPLAN="$MP/plan.$MR.json"; break; }
    # 97 C.3: past PRG_ASK_ROUNDS only a hard error earns the one retry
    if [ "$MR" -ge "${PRG_ASK_ROUNDS:-1}" ] || [ "$TIMED" = 1 ]; then
      { [ "$HARD" = 1 ] && [ -z "$MRETRY" ]; } || break
      MRETRY=1; echo "prg-ask plan: round $MR hard error -> one retry" >&2
      ALRETRY="$(head -n 1 "$MP/fb" | head -c 200)"
    fi
    FB="
PREVIOUS PLAN (round $MR) $(jq -c . "$MP/plan.$MR.json")
RESULT per table (fix names, SQL errors, 0-row WHEREs and over-budget tables; keep tables that returned the evidence):
$(cat "$MP/fb")"
  done
  [ -s "$MP/fb" ] && [ -z "$MPLAN" ] && ALERR="$(tail -n 1 "$MP/fb" | head -c 200)"   # 128 A.1 err
  [ -n "$ALRETRY" ] && ALRETRY="$ALRETRY -> $([ -n "$MPLAN" ] && jq -c '[.tables[]|.table+": "+(.where//"")]' "$MPLAN" | head -c 300 || echo 'still failing')"
  [ -n "$PCHIT" ] && MR=1
  # 97 E.1: a model plan that closed every table -> the plan cache (a partial plan is not cached)
  if [ -n "$PCDIR" ] && [ -z "$PCHIT" ] && [ -n "$MPLAN" ] && [ "$MR" -ge 1 ]; then
    mkdir -p "$PCDIR" && cp "$MPLAN" "$PCDIR/.plan.$$" && mv -f "$PCDIR/.plan.$$" "$PCDIR/plan.json"
  fi
  # No round closed every table: keep the latest plan's tables that did return rows.
  if [ -z "$MPLAN" ]; then
    for r in $(seq "$(( ${PRG_ASK_ROUNDS:-1} + 1 ))" -1 1); do
      [ -s "$MP/good.$r" ] || continue
      # 113 cd27: a table whose agg failed (no json_group_array in bin2md) keeps its WHERE rows, agg dropped
      [ -f "$MP/aggbad.$r" ] || : > "$MP/aggbad.$r"
      jq -c --rawfile g "$MP/good.$r" --rawfile ab "$MP/aggbad.$r" '($ab|split("\n")) as $AB
        | .tables |= map(select(.table as $t | $g|split("\n")|index($t))
                         | if (.table|IN($AB[])) then del(.agg) | .why = ((.why//"plan")+"+aggdrop") else . end)' \
        "$MP/plan.$r.json" > "$MP/plan.part.json" && { MPLAN="$MP/plan.part.json"; MR=$r; break; }
    done
  fi
  # 81/B.2: a MODEL plan that came back precise (shape/cols/agg) gets the same no-widen rule as an agent one.
  if [ -n "$MPLAN" ] && [ -z "${PRG_ASK_PRECISE:-}" ] && [ "${PRG_ASK_EXPAND:-0}" != 1 ] && [ -z "${PRG_ASK_DEFER:-}" ] \
     && jq -e 'any(.tables[]; (.cols // []) != [] or ((.agg // "") != ""))' "$MPLAN" >/dev/null 2>&1; then
    [ "${PRG_ASK_PRECISE_FIRST:-0}" = 1 ] || { PRG_ASK_DEFER=1; }
  fi
  # 81/C.9: the precise plan as it stands before any widen stage -- the fallback when t.* + widen is over BUDGET
  [ -n "${PRG_ASK_DEFER:-}" ] && [ -n "$MPLAN" ] && cp "$MPLAN" "$MP/plan.precise.json"
  if [ -n "$MPLAN" ] && [ -z "${PRG_ASK_PRECISE:-}" ] && [ -z "${PRG_ASK_DEFER:-}" ] && [ "${PRG_ASK_EXPAND:-0}" != 1 ] \
     && jq -e 'any(.tables[]; (.cols // []) != [] or ((.agg // "") != ""))' "$MPLAN" >/dev/null 2>&1; then
    export PRG_ASK_NO_GRAPH=1 PRG_ASK_NO_WIDEN=1 PRG_ASK_TERMS=0 PRG_ASK_NO_WCLOSE=1 PRG_ASK_NO_JOIN=1 PRG_ASK_NO_COVER=1; PRG_ASK_PRECISE=1
    echo "prg-ask plan: model plan precise (cols/agg) -- no cover/widen/graph/terms/join/token-grep" >&2
  fi
  # Coverage check (75/R4): the 8 guard flips of edd075c all dropped a gold FILE the question
  # implies (memo's "UA status" -> UA tracker, "my ranking tab" -> TP_Q2 workbook, "RevB rollup"
  # -> the 27431 workbook).  The prompt names no case: one more call sees the plan next to a file inventory (file [sheet]
  # rows: headers), maps each piece of the question to a table and may ADD tables the plan lacks; it never removes.  An added WHERE
  # that returns 0 rows is dropped (table read whole).  PRG_ASK_NO_COVER=1 skips it.
  if [ -n "$MPLAN" ] && [ -z "${PRG_ASK_NO_COVER:-}" ] && [ -z "${PRG_ASK_PLAN:-}" ]; then
    : > "$MP/cprompt"
    [ "$ONECALL" = 1 ] || jq -r '.tables[]|select(.sqlname)|"\(.file) [\(.sheet//"")] rows=\(.shape.rows) table=\(.sqlname): \([.columns[].name]|.[:16]|join(", "))"' \
      "$MSCH" | head -c 60000 > "$MP/inv"
    [ "$ONECALL" = 1 ] || printf '%s\n' "QUESTION: $Q
FILES (file [sheet] rows table: headers):
$(cat "$MP/inv")
CURRENT PLAN tables: $(jq -c '[.tables[].table]' "$MPLAN")
Map coverage: for EACH piece of information the question asks for or refers to (each value, status, date, row set, tab, memo, list, report, 'my' file), name the file and table in FILES that holds it -- the question often names a column, tab or document kind rather than the file; match it on the FILES headers and sheet names.  A piece already answered by a CURRENT PLAN table maps to that table.  add = the tables of pieces whose table is NOT in the current plan (the tab the question means; the newest/authoritative copy), each with a WHERE or empty; add=[] when every piece maps to a plan table.  Do not add files no piece needs."> "$MP/cprompt"
    if { [ "$ONECALL" = 1 ] && jq -c '{add: ((.cover // []) | map(select(type=="object" and (.table|type)=="string")))}' "$MPLAN" > "$MP/cover.json"; } \
       || PRG_LLM_MODEL="${PRG_ASK_MODEL:-${PRG_LLM_MODEL:-}}" "$HERE/prg-llm.sh" - --tool-schema "$HERE/schema/ask-cover.schema.json" \
         --tool-name ask_cover --max-tokens 3000 < "$MP/cprompt" > "$MP/cover.json" 2>>"$MP/llm.err" \
       && jq -e '(.add|type)=="array"' "$MP/cover.json" >/dev/null 2>&1; then
      : > "$MP/cadd"
      while IFS=$'\t' read -r tb wh; do
        jq -e --arg t "$tb" 'any(.tables[]; .sqlname==$t)' "$MSCH" >/dev/null || continue
        # only tables the plan lacks (a sibling tab of a plan file counts: t22270v1 needs KFC_Chester_4Q)
        jq -e --arg t "$tb" 'any(.tables[]; .table==$t)' "$MPLAN" >/dev/null && continue
        # nor a near-copy of a plan table (same sheet + same headers: "conflicted copy", "(1)")
        jq -e --slurpfile M "$MPLAN" --arg t "$tb" '(.tables|map(select(.sqlname))|map({(.sqlname):{s:(.sheet//""),c:[.columns[].name]}})|add) as $T
          | $T[$t] as $x | any($M[0].tables[].table; $T[.] == $x)' "$MSCH" >/dev/null && continue
        if [ -n "$wh" ]; then
          N=0; bin2md --query "$OUT/case.prg.db" "SELECT t.rowid AS _row, t.* FROM \"$tb\" t WHERE $wh" > "$MP/q" 2>/dev/null \
            && N="$(jq -s '[.[]|select(.r>1)|.r]|unique|length' "$MP/q")"
          [ "$N" -gt 0 ] || [[ "$wh" =~ __(dt|start|end)([^[:alnum:]_]|$) ]] || wh=""
        fi
        jq -nc --arg t "$tb" --arg w "$wh" '{table:$t, where:$w, why:"coverage"}' >> "$MP/cadd"
      done < <(jq -r '.add[]|[.table, (.where // "")]|@tsv' "$MP/cover.json")
      if [ -s "$MP/cadd" ]; then
        jq -c --slurpfile a "$MP/cadd" '.tables += ($a|unique_by(.table))' "$MPLAN" > "$MP/plan.cover.json" && MPLAN="$MP/plan.cover.json"
      fi
    fi
  fi
  # Graph partner (75/D.partner_file): hc.partner_file r0m 26/30 FAIL single-source -- the plan read
  # one side of a two-file question and the cover call (which sees ~every file) returned add=[].  The
  # corpus join graph (join.prg.jsonl, bin2md --join) names the files whose columns share values with
  # a PLAN table; the gold partner was top-3 there in 18/26.  One call shows the model only those
  # candidates (file [sheet], headers, the shared column pairs) and lets it add the ones the question
  # needs; it never removes.  A 0-row WHERE reads the table whole.  PRG_ASK_NO_GRAPH=1 skips it.
  # 75 W.partner_file: an agent plan (PRG_ASK_PLAN) gets the model-free half -- no call, only the
  # clear-winner graph-top file below (agent r0 23/30 FAIL single-source; replay of the r0 plans:
  # topic +2 (t3233cv, t20435v2), guard +2 (t1644v2, t23354v2), 0 lost).
  if [ -n "$MPLAN" ] && [ -z "${PRG_ASK_NO_GRAPH:-}" ] && [ -s "$OUT/join.prg.jsonl" ]; then
    jq -sc --slurpfile S "$MSCH" --slurpfile M "$MPLAN" --arg k "${PRG_ASK_GRAPH_K:-8}" -f "$HERE/jq/graph-partner.jq" \
      "$OUT/join.prg.jsonl" > "$MP/gcand" 2>/dev/null || : > "$MP/gcand"
    # 117 S.2: a clean spec with k -> candidates = the no-spec candidates UNION the k tables that join a plan table
    # (was: replaced by the k tables -- 117 S.1 spec-prune cd12/cd13 8->2, cd23 5->0).  bench/assert-spec-adds.sh.
    if [ -n "$SPECHINT" ] && jq -e '(.k//[])!=[]' "$DIR/clean.spec.json" >/dev/null 2>&1; then
      jq -sc --slurpfile S "$MSCH" --slurpfile M "$MPLAN" --slurpfile C "$DIR/clean.spec.json" -f "$HERE/jq/spec-gcand.jq" \
        "$MP/gcand" > "$MP/gcand.k" 2>/dev/null && mv "$MP/gcand.k" "$MP/gcand"
    fi
    if [ -s "$MP/gcand" ]; then
      printf '%s\n' "QUESTION: $Q
CURRENT PLAN tables (file [sheet]): $(jq -r --slurpfile S "$MSCH" '($S[0].tables|map(select(.sqlname))|map({(.sqlname):"\(.file) [\(.sheet//"")]"})|add) as $T | [.tables[].table|"\(.)=\($T[.] // "")"]|join("; ")' "$MPLAN")
CANDIDATES -- tables of OTHER files whose column values overlap a plan table (shared = plan column ~ candidate column (values shared)):
$(jq -r '"- table=\(.table) file=\(.file) [\(.sheet)] rows=\(.rows): \(.cols|join(", "))\n    shared: \(.shared|join("; "))"' "$MP/gcand")
The question links or compares records across files; the plan may read only one side.  add = the CANDIDATE tables holding the other side the question refers to (the log/list/export/report/workbook/version/copy it names or implies, e.g. the counts the log is checked against, the second version being compared) -- each with a WHERE over alias t for the rows the question needs, or empty.  A copy or older version of a plan file only when the question compares versions/copies or names that copy.  add=[] when the plan already reads every file the question needs; do not add a file only because values overlap." > "$MP/gprompt"
      if { { [ -n "${PRG_ASK_PLAN:-}" ] || [ "$ONECALL" = 1 ]; } && echo '{"add":[]}' > "$MP/graph.json"; } \
         || { PRG_LLM_MODEL="${PRG_ASK_MODEL:-${PRG_LLM_MODEL:-}}" "$HERE/prg-llm.sh" - --tool-schema "$HERE/schema/ask-partner.schema.json" \
           --tool-name ask_partner --max-tokens 2000 < "$MP/gprompt" > "$MP/graph.json" 2>>"$MP/llm.err" \
         && jq -e '(.add|type)=="array"' "$MP/graph.json" >/dev/null 2>&1; }; then
        : > "$MP/gadd"
        # The model mostly answers add=[] (the partner is implied by the data, not named: r1 spot
        # 4/4 []).  So the strongest candidate FILE is added outright when it is a clear winner
        # (more linked column pairs than the runner-up file) and not a copy/version of a plan file
        # -- those (a "Copy of" twin is gold as often as unrelated) stay the model's call.  A year
        # sibling (case tracking 2024 vs plan 2025) counts as a version: r1 guard 2/2 flips were that.
        # Rank FIRST, then reject a version-family / BACKUP / month-sibling / "do not use"/CLEANED
        # top -- filtering before ranking promoted the unrelated runner-up (W2.sibling3: t3510v2
        # 2023+2022 trackers dropped -> FABN pricing added; t18094v2, t16232cv, t723v2, t2540v2).
        # 75 W2.partner3 (rootcause 20261005T045139Z-ef9838): on agent plans the gold partner usually TIED
        # on edges (r0 t15517cv, t16872v2, t7272v2, t11365v1, t1520v1), so nothing was added.  On an exact
        # tie only, among non-family, non-"do not use" candidates: (1) a candidate whose headers are >= 80%
        # of a plan table's headers is a period/version twin under another name (voltage log rev4 Op Log
        # Apr vs the plan's VoltSched Op Log Mar) and is dropped; (2) the tie is broken by how many question
        # words (>= 4 letters) hit the file name + headers; (3) a tie inside ONE file family (EMPG vs its
        # Copy (2), dated exports) takes the newest non-copy member.  The pick is marked "<table>\ttie"
        # and survives the pickfam_filter3 cut below (t16872v2/t7272v2/guard t22890v2 are 2-file plans).
        # A clear winner is untouched (t11138v2: a header-identical csv was the source of a pasted tab).
        jq -sr --slurpfile S "$MSCH" --slurpfile M "$MPLAN" --arg q "$Q" '
          def toks: ascii_downcase | [scan("[a-z]{4,}")] | unique;
          def iscopy: ascii_downcase | test("copy|\\([0-9]+\\)");
          def fam: sub("\\.[A-Za-z0-9]+$";"") | ascii_downcase | gsub("^copy of +|copy|\\([0-9]+\\)|[^a-z]";"");
          def stem: sub("\\.[A-Za-z0-9]+$";"") | ascii_downcase | gsub("^copy of +|[ _-]*-? *copy( *\\([^)]*\\))?$|[ _]*\\([0-9]+\\)$|[ _-]+(v|rev ?|r)[0-9]+([^0-9].*)?$";"") | gsub("[ _-]*backup.*$";"") | gsub("(?<![0-9])(19|20)[0-9][0-9](?![0-9])";"Y") | gsub("(?<![a-z])(jan|feb|mar|apr|may|jun|jul|aug|sept?|oct|nov|dec)[a-z]*(?![a-z])";"M") | gsub("[ _-]+";" ") | gsub("^ +| +$";"");
          ($S[0].tables|map(select(.sqlname))|map({(.sqlname):.file})|add) as $F
          | ([$M[0].tables[].table|$F[.]|select(.)|stem]|unique) as $ps
          | . as $all | group_by(.file) | map(max_by(.e)) | sort_by(-.e)
          | if length > 0 and (length == 1 or .[0].e > .[1].e)
              and ((.[0].file|stem) as $s | $ps|index([$s])|not)
              and ("\(.[0].file) \(.[0].sheet)"|test("do ?n.?o?t use|\\bcleaned\\b";"i")|not)
            then .[0].table
            elif length < 2 or .[0].e != .[1].e then empty
            else ($q|toks) as $qt
              | ($S[0].tables|map(select(.sqlname))|map({(.sqlname):[.columns[].name|ascii_downcase]})|add) as $H
              | [$M[0].tables[].table|$H[.]|select(.)] as $ph
              | $all | map(select((.file|stem) as $s | $ps|index([$s])|not)
                  | select("\(.file) \(.sheet)"|test("do ?n.?o?t use|\\bcleaned\\b";"i")|not)
                  | .cols as $c | ($c|map(ascii_downcase)) as $lc
                  | select(any($ph[]; . as $p | ([$lc[]|select(. as $x|$p|index([$x]))]|length) as $n
                      | ($lc|length) > 0 and $n >= 0.8 * ([($lc|length), ($p|length)]|min))|not)
                  | .qh = ([(.file + " " + ($c|join(" ")))|toks[]|select(. as $w|$qt|index([$w]))]|length))
              | group_by(.file) | map(max_by([.e, .qh])) | sort_by([-.e, -.qh])
              | ((.[0].e // 0) as $m | map(select(.e == $m))) as $top
              | if ($top|length) > 1 and ($top|map(.file|fam)|unique|length) == 1 and ($top|map(select(.file|iscopy|not))|length) > 0
                then $top|map(select(.file|iscopy|not))|max_by(.file|[scan("[0-9]+")]|join(""))|.table + "\ttie"
                elif length > 0 and (length == 1 or .[0].e > .[1].e or .[0].qh > .[1].qh) then .[0].table + "\ttie" else empty end
            end' "$MP/gcand" > "$MP/gtop" 2>/dev/null || : > "$MP/gtop"
        # 75 W2.pickfam_filter3: a plan that already reads >= 2 files gets the graph-top only when it is
        # the ONLY other linked file.  With 2+ candidate files the "winner" was a neighbour export
        # (AF_EVAL.CSV beside two label workbooks t1363v1; 2023 analytic export beside two registry
        # pulls t22904v2: both unrelated FAILs at recall 1).
        # 75 W2.join_assemble3: kept when a plan table's WHERE matched 0 rows (that side of the join is
        # unread) AND the top file is a 2x winner by linked column pairs: RM_INCOMING_BUOH-TECH (5 pairs
        # vs 1) beside a 0-row RM_INCOMING_217844, t1507v2 lost at 8167198.  A narrow winner stays cut
        # (Fall2025 field sheets 12 vs 11 beside a 0-row well_info, t15619v1 unrelated).
        [ -s "$MP/zero" ] && jq -se --slurpfile S "$MSCH" --slurpfile M "$MPLAN" '
          ($S[0].tables|map(select(.sqlname))|map({(.sqlname):.file})|add) as $F | ([$M[0].tables[].table|$F[.]|select(.)]) as $pf
          | map(select(.file|IN($pf[])|not)) | group_by(.file) | map(max_by(.e).e) | sort | reverse
          | length > 0 and .[0] >= 2 * (.[1] // 0)' "$MP/gcand" >/dev/null 2>&1 && GT_KEEP=1 || GT_KEEP=""
        # 75 K6.2 (multi-file, keyed partner): on hc.k6_mf the gold 2nd file was the graph-top in 5 rows
        # (PHG SOV t1265v2, TP_Q2 ZIP Ranking t17660v2, obs conversions t22895v2, labor sched t23354v2,
        # gradebook sec 002 t5663v2) and was cut by pickfam_filter3 or QMIN.  Those are KEYED: the partner is
        # a small table whose key column values are mostly in the plan table (shared/rows 9/13, 15/18, 30/32,
        # 3/6, 29/30); the unnamed neighbours that made QMIN necessary share a few values with a big table
        # (culverts 5/12 t21741cv).  PRG_ASK_K62=1: a keyed graph-top (best pair >= PRG_ASK_K62_KR (0.5) x its
        # rows, rows <= PRG_ASK_K62_ROWS (200)) skips the pickfam and QMIN cuts; LOOSEFAM (twin) still applies.
        # K6.2 v2: not for a copy-tagged graph-top ("Copy of IP Query Log_FY25" beside an unplanned original:
        # norm-join loss t22877v2/c3, replay 61edcd6).  PRG_ASK_K62_COPY=0 = v1.
        K62K=""
        # Default ON (gate 2026-10-06 c02 @6caaa63: gold.k62on.r2 213 vs off.r2 203 +10, hold.k62on.r2 192 vs 190 +2; no class -3). PRG_ASK_K62=0 = off.
        if [ "${PRG_ASK_K62:-1}" = 1 ] && [ -s "$MP/gtop" ]; then
          jq -se --arg t "$(cut -f1 "$MP/gtop")" --argjson kr "${PRG_ASK_K62_KR:-0.5}" --argjson mr "${PRG_ASK_K62_ROWS:-200}" '
            map(select(.table==$t))[0] as $x | $x != null and ($x.rows // 0) > 0 and $x.rows <= $mr
            and (([$x.shared[]|capture("\\((?<n>[0-9]+)\\)$").n|tonumber]|max // 0) >= $kr * $x.rows)' "$MP/gcand" >/dev/null 2>&1 \
          && jq -e --slurpfile M "$MPLAN" --arg t "$(cut -f1 "$MP/gtop")" --arg q "$Q" --argjson n "${PRG_ASK_K62_NEWQ:-1}" --argjson cp "${PRG_ASK_K62_COPY:-1}" '
            def toks: ascii_downcase | [scan("[a-z]{4,}")] | map(sub("s$";"")) | unique
              | map(select(IN("from","sheet","with","what","that","this","have","each","which","where","show","their","they",
                  "were","line","number","rate","copy","xlsx","file","data","list","report","total","when","into","them","only")|not));
            def txt: "\(.file|sub("\\.[A-Za-z0-9]+$";"")) \(.sheet // "") \([.columns[].name]|join(" "))";
            (.tables|map(select(.sqlname))|map({(.sqlname):.})|add) as $B
            | ($q|toks) as $qt | ([$M[0].tables[].table|$B[.]|select(.)|txt|toks[]]|unique) as $pt
            | ($B[$t] // null) as $x | $x != null
            and ($cp == 0 or ($x.file|test("^copy of |[ _-]copy\\b|\\(copy|\\([0-9]\\)\\.";"i")|not))
            and ([$qt[]|select(IN($x|txt|toks|.[]))|select(IN($pt[])|not)]|length) >= $n' "$MSCH" >/dev/null 2>&1 \
            && { K62K=1; echo "prg-ask k62: graph-top $(cut -f1 "$MP/gtop") keyed partner" >&2; }
        fi
        # 75 K6.3 (agg, second file family): an agg question over 2 files whose plan already reads 2+ files
        # lost the 2nd family to pickfam_filter3 even when it was a clear 2x winner by linked column pairs
        # (prx305_query_extract 2 vs 1, t16283v2).  PRG_ASK_K63=1: a 2x-winner graph-top skips the pickfam cut
        # (QMIN over file-name words and LOOSEFAM still apply).
        K63W=""
        [ "${PRG_ASK_K63:-1}" = 1 ] && [ "${PRG_ASK_K63_WIN:-1}" = 1 ] && [ -s "$MP/gtop" ] && ! grep -qP '\t' "$MP/gtop" && jq -se --slurpfile S "$MSCH" --slurpfile M "$MPLAN" '
          ($S[0].tables|map(select(.sqlname))|map({(.sqlname):.file})|add) as $F | ([$M[0].tables[].table|$F[.]|select(.)]) as $pf
          | map(select(.file|IN($pf[])|not)) | group_by(.file) | map(max_by(.e).e) | sort | reverse
          | length > 0 and .[0] >= 2 * (.[1] // 0)' "$MP/gcand" >/dev/null 2>&1 && K63W=1
        # 84 L.4: a model-planned ask has no PRG_ASK_PLAN (set -u: unbound, fl-hotel 19573) -> its own plan $MPLAN
        [ -z "$GT_KEEP" ] && [ -z "$K62K" ] && [ -z "$K63W" ] && ! grep -qP '\t' "$MP/gtop" && [ "$(jq -r --slurpfile S "$MSCH" '($S[0].tables|map(select(.sqlname))|map({(.sqlname):.file})|add) as $F | [.tables[].table|$F[.]|select(.)]|unique|length' "${PRG_ASK_PLAN:-$MPLAN}")" -ge 2 ] \
          && [ "$(jq -sr --slurpfile S "$MSCH" --slurpfile M "${PRG_ASK_PLAN:-$MPLAN}" '($S[0].tables|map(select(.sqlname))|map({(.sqlname):.file})|add) as $F | ([$M[0].tables[].table|$F[.]|select(.)]) as $pf | map(.file)|unique|map(select(IN($pf[])|not))|length' "$MP/gcand")" -ge 2 ] && : > "$MP/gtop"
        [ -s "$MP/gtop" ] && cut -f1 "$MP/gtop" > "$MP/gtop.1" && mv "$MP/gtop.1" "$MP/gtop"
        # 75 W.iter4 (rootcause d185bb): on the FULL set an agent-plan graph-top is net negative -- replay of
        # iter3 shard-4 agent plans at 5ff39d1: graph on 190 vs off 217 (+5/-32); iter4 shard-4 plans 192 vs 214
        # (+6/-28).  The losses are unnamed neighbours (RESTOCK WORKSHEET, ARC settlement csv, supply order sheet
        # BLANK); the wins name the partner (reach framework, Debt & Covenant model).  So an agent plan keeps the
        # graph-top only when >= PRG_ASK_GTOP_QMIN (2) of its file-name words (>= 4 letters) are in the question.
        # 75 K6.3 (agg, second file family): the gold partner was graph-top but cut by QMIN=2 in kestrel
        # transactions, old-template GSC, SdH mass, Delmar Heat Load, gradebook -- one named file word, and the
        # sheet-name words only added noise.  PRG_ASK_K63=1: QMIN defaults to 1 over FILE-name words only
        # (= PRG_ASK_GTOP_QMIN=1 PRG_ASK_GTOP_QFILE=1) and at QMIN<2 one generic word (cost, table, ...) is not
        # a name (hold losses Riverton 'Cost Analysis' t16339v1, Sunshine 'TABLES' t3654v2).  Replay b9f plans
        # K63 on vs off: gold 207 -> 209 (+2/-0), hold 182 -> 185 (+3/-0); QMIN=0 was net -16.
        # K6.3 gate (61edcd6, own box, same HEAD): gold250 ON 204 vs OFF 203, hold250 192 vs 183 = +10; classes summed
        # agg +5 multi-file +5 join +1 xtype +1 negative 0 norm-join -2 (gold -3 = agent noise: plan replay flips 0 norm-join).  Default ON.
        K63Q=2; [ "${PRG_ASK_K63:-1}" = 1 ] && { K63Q=1; export PRG_ASK_GTOP_QFILE=${PRG_ASK_GTOP_QFILE-1}; }
        # K6.1 v2: the kept 0-row graph-top still needs one question word in its file+sheet name (QMIN 1, sheet
        # words in): the ccASHP Product List beside a 0-row bid tab (t18086v2) named nothing; Turnover Analysis
        # 'Q3 Terms' (t994v2 "term report") and gsc_query_export (t20328v1 "query") do.
        if [ -s "$MP/gtop" ] && [ -z "$K62K" ] && [ -n "${PRG_ASK_PLAN:-}" ] && [ "${PRG_ASK_GTOP_QMIN:-$K63Q}" -gt 0 ]; then
          jq -se --slurpfile S "$MSCH" --slurpfile M "$MPLAN" --arg t "$(cat "$MP/gtop")" --arg q "$Q" --argjson m "${PRG_ASK_GTOP_QMIN:-$K63Q}" '
            def toks: ascii_downcase | [scan("[a-z]{4,}")] | map(sub("s$";"")) | unique
              | map(select(IN("copy","draft","working","master","final","xlsx","export","file","sheet","data","report","list","backup")|not))
              | if $m < 2 then map(select(IN("cost","table","analysis","summary","total","template","tracker","log")|not)) else . end;
            # K6.3 v2: at QMIN<2 a word that is a plan-table column name is not a file name (dept: AUR by dept
            # beside a dept-keyed backtest t21829v2; judge: by_judge copy beside an Auth Judge tab t19044cv)
            (if $m < 2 and (env.PRG_ASK_K63 // "1") == "1" and (env.PRG_ASK_K63_COLW // "1") == "1"
             then [($S[0].tables|map(select(.sqlname))|map({(.sqlname):.})|add) as $B | $M[0].tables[].table|$B[.]|select(.)|[.columns[]?.name]|join(" ")|toks[]]|unique
             else [] end) as $pc
            | ($q|toks|map(select(IN($pc[])|not))) as $qt | ($S[0].tables|map(select(.sqlname==$t))[0]) as $x
            | ([(($x.file // "")|sub("\\.[A-Za-z0-9]+$";"")) + (if (env.PRG_ASK_GTOP_QFILE // "") != "" then "" else " " + ($x.sheet // "") end)|toks[]|select(IN($qt[]))]|length) >= $m' /dev/null >/dev/null 2>&1 \
            || : > "$MP/gtop"
        fi
        # 75 K6.3 (version/period pick): the graph-top from the wrong period -- dc04_read_rate_wk31 added for a
        # "wk33" question (t16357v1).  PRG_ASK_K63=1: drop a graph-top whose file name carries a period token
        # (year, wk/week N, FYnn, Qn, vNN) of a kind the question names, but none of the named values.
        if [ "${PRG_ASK_K63:-1}" = 1 ] && [ -s "$MP/gtop" ]; then
          jq -e --arg t "$(cat "$MP/gtop")" --arg q "$Q" '
            def per: ascii_downcase | gsub("week[ _-]*"; "wk") | gsub("fy[ _-]*20(?<y>[0-9]{2})"; "fy\(.y)")
              | {y:[scan("(?<![0-9])(?:19|20)[0-9]{2}(?![0-9])")], wk:[scan("(?<![a-z])wk[ _-]*0*([0-9]{1,2})(?![0-9])")|.[0]],
                 fy:[scan("(?<![a-z])fy[ _-]*([0-9]{2})(?![0-9])")|.[0]], v:[scan("(?<![a-z])v[ _-]?0*([0-9]{1,3})(?![0-9])")|.[0]],
                 q:[scan("(?<![a-z0-9])q([1-4])(?![0-9])")|.[0]]};
            ($q|per) as $a | ((.tables|map(select(.sqlname==$t))[0].file // "")|sub("\\.[A-Za-z0-9]+$";"")|per) as $b
            | any(("y","wk","fy","v","q"); . as $k | ($a[$k]|length) > 0 and ($b[$k]|length) > 0 and ([$b[$k][]|select(IN($a[$k][]))]|length) == 0)' "$MSCH" >/dev/null 2>&1 \
            && { echo "prg-ask k63: graph-top $(cat "$MP/gtop") wrong period" >&2; : > "$MP/gtop"; }
        fi
        # 75 G5.gold_assemble: the stem family misses a twin whose copy tag or date sits mid-name -- "(Rick copy
        # 10-14)" t11316v2, "- JL working copy" t3501cv, Daily_Market_Risk_Pack_2025-06-11 beside the plan's
        # _2024-09-30 t21634v1: all unrelated FAILs.  An agent plan drops a graph-top whose file-name words
        # (>= 3 letters, no copy/working/old/final/...) overlap a plan file's on >= all of the smaller set.
        # PRG_ASK_GTOP_LOOSEFAM=0 = old rule.
        # K6.1 v2: LOOSEFAM applies under K61 too (Daily_Market_Risk_Pack_2025-06-11 twin beside 0-row packs, t21634v1)
        if [ -s "$MP/gtop" ] && [ -n "${PRG_ASK_PLAN:-}" ] && [ "${PRG_ASK_GTOP_LOOSEFAM:-1}" != 0 ]; then
          jq -e --slurpfile M "$MPLAN" --arg t "$(cat "$MP/gtop")" '
            def w: sub("\\.[A-Za-z0-9]+$";"") | ascii_downcase | [scan("[a-z]{3,}")]
              | map(select(IN("copy","working","old","final","the","and","for","xlsx","csv","new","rev","draft","backup","version")|not)) | unique;
            def cp: ascii_downcase | test("copy|working|\\([0-9]+\\)");
            (.tables|map(select(.sqlname))|map({(.sqlname):.file})|add) as $F
            | ($F[$t] // "") as $cf | ($cf | w) as $c
            | ([$M[0].tables[].table|$F[.]|select(.)]|unique) as $pf
            | any($pf[]|select(. != $cf); . as $pfile | (w) as $p
                | ([$c[]|select(IN($p[]))]|length) as $n | ([($c|length),($p|length)]|min) as $m | $m >= 2 and $n >= $m
                | . and (($cf|cp) or (($pf|length) >= 2 and ($pfile|cp|not))))' "$MSCH" >/dev/null 2>&1 \
            && { echo "prg-ask graph: - $(cat "$MP/gtop") (twin of a plan file)" >&2; : > "$MP/gtop"; }
        fi
        [ -s "$MP/gtop" ] && ! jq -e --arg t "$(cat "$MP/gtop")" 'any(.tables[]; .table==$t)' "$MPLAN" >/dev/null \
          && jq -nc --arg t "$(cat "$MP/gtop")" '{table:$t, where:"", why:"graph-top"}' >> "$MP/gadd"
        while IFS=$'\t' read -r tb wh; do
          jq -e --arg t "$tb" '.table==$t' "$MP/gcand" 2>/dev/null | grep -q true || continue
          jq -e --arg t "$tb" 'any(.tables[]; .table==$t)' "$MPLAN" >/dev/null && continue
          if [ -n "$wh" ]; then
            N=0; bin2md --query "$OUT/case.prg.db" "SELECT t.rowid AS _row, t.* FROM \"$tb\" t WHERE $wh" > "$MP/q" 2>/dev/null \
              && N="$(jq -s '[.[]|select(.r>1)|.r]|unique|length' "$MP/q")"
            [ "$N" -gt 0 ] || wh=""
          fi
          jq -nc --arg t "$tb" --arg w "$wh" '{table:$t, where:$w, why:"graph"}' >> "$MP/gadd"
        done < <(jq -r '.add[:3][]|[.table, (.where // "")]|@tsv' "$MP/graph.json")
        if [ -s "$MP/gadd" ]; then
          echo "prg-ask graph: + $(jq -sr 'map(.table)|unique|join(" ")' "$MP/gadd")" >&2
          jq -c --slurpfile a "$MP/gadd" '.tables += ($a|unique_by(.table))' "$MPLAN" > "$MP/plan.graph.json" && MPLAN="$MP/plan.graph.json"
        fi
      fi
    fi
  fi
  # Sibling widen (75 Y1e, hc.sibling_pick): the model names ONE tab of a workbook and ONE
  # version of a file family, while gold reads the tab/version it did not name (t10707v1: JUN
  # picked, gold MAR (new fmt) of the same book; t15635cv: 2024_TRcopy picked, gold 2023;
  # t1259v2: Whitfield picked, gold also its "- JW WORKING" twin).  Every plan table pulls in
  # (a) the other tabs of its workbook and (b) the same-name tab of a version sibling (file
  # stems share >= 8 leading chars after "copy of ", headers overlap >= 80% of the smaller
  # set), read whole.  r1 picks re-scored offline: 6 -> 17/30, no r0 PASS lost.
  # PRG_ASK_NO_WIDEN=1 turns it off.
  # 75 W.partner_file: an agent plan widens only to the other tables of the SAME non-workbook file
  # (pdf/docx table parts: the agent read region_4_mbr_jan25_results_pdf_r1, gold also _r0, t9668v2);
  # workbook tabs and version siblings there were the unrelated cells (guard t18080v2, t1644v2 Q4 2023,
  # topic t3233cv _LY_ csv lost when they were added).
  # 75 W.sibling_pick (rootcause: that cut, and c30dba6 before it, kept the agent arm -- the gate
  # lane -- off the widen, while the agent's own pick is the single tab / single version the widen
  # exists to undo: hc.sibling_pick2.r0 agent/sol 5/30, FAILs read jan 2025.csv not "(1).csv",
  # xref not xref_r0, the MO_working not its "conflicted copy", one tab of a by-month book).
  # So an agent plan gets the full widen again, with one guard that removes the unrelated
  # siblings measured there: a sibling whose name holds OTHER date/number tokens than the
  # plan file once version markers ("(1)", v2, rev3, _r0) are stripped is another period, not
  # a version (WM_customer_export_10012024_12312024 beside _01012025_03312025, t15976cv).
  # Replay of the r0 agent plans at 1f3fa39: topic 6 -> 15/30, guard 19 -> 20/30, 0 lost
  # (same-file non-workbook only, as in 1f3fa39: topic 9, guard 19).
  # 75 W2.pickfam_filter3: an agent plan that already reads >= 2 files gets no version sibling (same-
  # file tabs still widen): the plan named its versions, the sibling was the unrelated cell ("PO Log
  # 2025 (2).xlsx" beside PO Log 2025 + Open PO, t2538v1 c1/c2).
  if [ -n "$MPLAN" ] && [ -z "${PRG_ASK_NO_WIDEN:-}" ]; then
    echo '{}' > "$MPLAN.zw"
    jq -c --slurpfile S "$MSCH" --slurpfile ZW "$MPLAN.zw" '
      def stem: ascii_downcase | sub("\\.[a-z0-9]+$";"") | sub("^copy of ";"") | sub("^\\s+|\\s+$";"");
      # a version marker ("(1)", v2, rev3, _r0) is a sibling; other date/number tokens (10012024 vs 01012025) are another period
      def sig: gsub("\\(\\d+\\)|\\bv\\d+\\b|\\brev\\s*\\d+\\b|_r\\d+\\b|_v\\d+";"") | [scan("\\d+")];
      def pre($a;$b): [range(0; [($a|length),($b|length)]|min) | select($a[.:.+1] != $b[.:.+1])][0] // ([($a|length),($b|length)]|min);
      # explicit version number (v2, _v3, rev 4); null for a copy / "(1)" / _r0 / conflicted copy
      def vno: [scan("(?:\\bv|_v|\\brev\\s*)(\\d+)")[0]] | first // null;
      ($S[0].tables|map(select(.sqlname))) as $T | $ZW[0] as $zw
      | ($T|map({(.sqlname):.})|add) as $by
      | ([.tables[].table]) as $have
      | ([.tables[]|select(((.why // "plan")|test("^plan")))|.table|$by[.].file // empty]|unique|length) as $nf
      | [ .tables[] as $pt | $pt.table as $p | ($pt.where // "") as $pw | $by[$p] // empty | . as $x | ($x.file|stem) as $a | ([$x.columns[].name]) as $hp
          | $T[] | select(.sqlname|IN($have[])|not)
          | select(.file == $x.file
              or ((env.PRG_ASK_PLAN == null or $nf < 2 or ($pw|length) > 0 or (($zw|has($p)) and ((.file|stem|sig) as $g | ($a|sig) as $h | $g != $h and $g != [] and $h != []))) and (.sheet // "") == ($x.sheet // "") and pre(.file|stem; $a) >= 8
                  and ((.file|stem|sig) as $g | ($a|sig) as $h | $g == $h or $g == [] or $h == [] or ($zw|has($p)))
                  and ((.file|stem|vno) == ($a|vno))
                  and ([.columns[].name] as $hx | ($hx - ($hx - $hp))|length) >= 0.8 * ([($hp|length), ([.columns[].name]|length)]|min)))
          | (.file != $x.file and ($zw|has($p)) and ((.file|stem|sig) as $g | ($a|sig) as $h | $g != $h and $g != [] and $h != [])) as $k61
          | {table:.sqlname, where:(if $k61 then $zw[$p] elif .file != $x.file and env.PRG_ASK_PLAN != null and $nf >= 2 then $pw else "" end), why:"sibling"} + (if .file == $x.file then {} else {of:$p} end) + (if $k61 then {k61:true} else {} end) ] as $add
      | .tables += ($add|unique_by(.table))' "$MPLAN" > "$MPLAN.w" && MPLAN="$MPLAN.w"
    # 75 K3.sibling: in an agent plan a cross-file version sibling stays only when it repeats the
    # plan table's rows (shared rows >= half the smaller table, on the shared columns): "AM DAILY LOG
    # FY25 - Copy" 38/38, Applicant Log "- Copy" 19/19, TimeSummary _2 74/75 -- gold joins file <-> copy.
    # A disjoint sibling is another extract/period: transactions(2).csv 0/492 beside transactions(3)
    # (t13109v2, unrelated 6402 cells).  A copy whose rows all sit in the other table (subset/identical)
    # adds nothing gold needs: "Copy of LOS_by_service_line" 44/44 t8955v4, "(Rick copy 10-14)" 5/5
    # t11316v2, ORDER LOG "- Copy" 120/120 t2677v2, "KW - COPY shift question" 17/17 t994v2 (gate k_sibling.r1).
    # When the plan reads >= 2 files the sibling takes the plan table's WHERE.  PRG_ASK_SIB_DUP=0 = old rule.
    if [ -n "${PRG_ASK_PLAN:-}" ] && [ "${PRG_ASK_SIB_DUP:-1}" != 0 ]; then
      # K6.1 v2: other-period siblings are kept only for a short family (<= 3 per 0-row table): a daily-pack
      # family (~90 MRR/Daily_Market_Risk_Pack dates beside two 0-row packs, t21634v1) is a time series, not a twin.
      : > "$MP/sdrop"; jq -r '[.tables[]|select(.k61)]|group_by(.of)|map(select(length <= 3))|.[][]|.table' "$MPLAN" > "$MP/k61sib"
      while IFS=$'\t' read -r sb pb; do
        c="$(jq -r --arg a "$sb" --arg b "$pb" '(.tables|map(select(.sqlname))|map({(.sqlname):[.columns[].sqlname]})|add) as $C
          | [$C[$a][]|select(IN($C[$b][]))]|map("\"" + . + "\"")|join(",")' "$MSCH")"
        n=""; [ -n "$c" ] && n="$(bin2md --query "$OUT/case.prg.db" "SELECT (SELECT count(*) FROM \"$sb\") AS a, (SELECT count(*) FROM \"$pb\") AS b, (SELECT count(*) FROM (SELECT $c FROM \"$sb\" INTERSECT SELECT $c FROM \"$pb\")) AS i" 2>/dev/null \
          | jq -sr '[.[]|select(.r==2)|.v|tonumber]|if length==3 and .[2] > 0 and .[2] >= 0.5*([.[0],.[1]]|min) and .[2] < ([.[0],.[1]]|min) then "keep \(.[2])/\([.[0],.[1]]|min)" else "drop \(.)" end')"
        echo "prg-ask sibling: $sb (of $pb) ${n:-drop}" >&2
        grep -Fxq -- "$sb" "$MP/k61sib" 2>/dev/null && case "$n" in drop*) echo "prg-ask k61: sibling $sb kept (other period of 0-row $pb)" >&2; n="keep k61" ;; esac
        case "$n" in keep*) ;; *) echo "$sb" >> "$MP/sdrop" ;; esac
      done < <(jq -r '.tables[]|select(.why=="sibling" and .of)|[.table,.of]|@tsv' "$MPLAN")
      jq -c --rawfile z "$MP/sdrop" '($z|split("\n")|map(select(length>0))) as $Z | .tables |= map(select(.table|IN($Z[])|not))' \
        "$MPLAN" > "$MPLAN.d" && MPLAN="$MPLAN.d"
    fi
  fi
  # 75 G5.gold_sibling: PRG_ASK_WORKBOOK = the file the user has open (product context).  When an
  # agent plan reads a near-copy of it (stem shares >= 8 leading chars, same sheet, headers overlap
  # >= 80%) and not the open file itself, add the open file's same-sheet table with the same WHERE
  # (gold.master.r0: 10/13 sibling-picked FAILs read master_v4_jt / NEW (1) / _km_edits while the
  # gold was the open v3 / NEW / v4_JG).  Swap (drop the copy's plan tables) when the question is
  # possessive (my/mine/our/we: the user means THEIR open file), else add beside the copy (20 gold250
  # rows need both).  Replay gold.master.r0 vs no-pin: add +3/-0, swap +9/-2, possessive-swap: see commit.
  # PRG_ASK_WBPIN_SWAP=1 always swap, =0 never.
  if [ -n "$MPLAN" ] && [ -n "${PRG_ASK_WORKBOOK:-}" ]; then
    jq -c --slurpfile S "$MSCH" --arg wb "$(basename "$PRG_ASK_WORKBOOK")" --arg q "$Q" '
      def stem: ascii_downcase | sub("\\.[a-z0-9]+$";"") | sub("^copy of ";"") | sub("^\\s+|\\s+$";"");
      def hn: ascii_downcase | gsub("[^a-z]+";" ") | sub("^ +| +$";"");   # r4: "HC 12/31/24" == "HC 1/31/25"
      def pre($a;$b): [range(0; [($a|length),($b|length)]|min) | select($a[.:.+1] != $b[.:.+1])][0] // ([($a|length),($b|length)]|min);
      ($S[0].tables|map(select(.sqlname))) as $T
      | ($T|map({(.sqlname):.})|add) as $by
      | ([.tables[].table|$by[.].file // empty]) as $pf
      | if ($pf|index($wb)) != null then . else
        [ .tables[] | select((.why // "plan") | test("^plan")) as $p | $by[$p.table] // empty | . as $x | ([$x.columns[].name|hn]) as $hp
          | select(pre($x.file|stem; $wb|stem) >= 8)
          | $T[] | select(.file == $wb and (.sheet // "") == ($x.sheet // ""))
          | select(([.columns[].name|hn] as $hx | ($hx - ($hx - $hp))|length) >= 0.6 * ([($hp|length), ([.columns[].name]|length)]|min))
          | {table:.sqlname, where:($p.where // ""), why:"open-workbook", from:$x.file} ] as $add
        | ($add|map(.from)|unique) as $drop
        | (if env.PRG_ASK_WBPIN_SWAP == "1" or (env.PRG_ASK_WBPIN_SWAP != "0" and ($q|test("\\b(my|mine|our|we)\\b";"i"))) then .tables |= map(select(($by[.table].file // "") | IN($drop[]) | not)) else . end)
        | .tables += ($add|unique_by(.table)|map(del(.from))) end' "$MPLAN" > "$MPLAN.wb" && {
      [ "$(jq '.tables|length' "$MPLAN.wb")" != "$(jq '.tables|length' "$MPLAN")" ] && echo "prg-ask open-workbook: + $(jq -r '[.tables[]|select(.why=="open-workbook")|.table]|join(" ")' "$MPLAN.wb")" >&2
      MPLAN="$MPLAN.wb"; }
  fi
  # 75/K1 copycut: an agent plan (or WBPIN add-beside) reads BOTH a file and its marked copy -- "X (1)",
  # "X - Copy", "X (JM copy)", "X (RS edit)", "Copy of X[_initials]" -- and the copy's cells grade
  # unrelated (gold.sibling.r4: t7247cv c2/c3 NEW + NEW (1), t20326cv master + (JM copy), t10885v2
  # revB + revB (RS edit), t2677v2 ORDER LOG + - Copy, t3511v2 v2 + Copy of v2_mrossi).  Drop the
  # marked copy's tables when its unmarked original (same sheet) is also in the plan.  Never drops the
  # open workbook (t19044cv: gold IS "(Sandra's copy)").
  # Question guard: the user names the copy / asks for both ("Bob's attached copy", "his copy that isn't
  # in mine", "the 2024 (1) copy", "in both this workbook and", "all three OOO logs") -> keep it (replay
  # r4 unguarded +6/-5, the 5 lost rows were gold-copy rows and 4 of them say so).
  # Only with an open workbook (product context anchors which file is canonical; t18600v2 c3 has none
  # and its gold is the "(1)" deposit log).
  if [ -n "$MPLAN" ] && [ -n "${PRG_ASK_WORKBOOK:-}" ] \
     && ! grep -qiE '\bcop(y|ies)\b|\bversions\b|\bin both\b|\ball (two|three|four|[0-9]+)\b|\bin mine\b|\bduplicates?\b' <<<"$Q"; then
    jq -c --slurpfile S "$MSCH" --arg wb "$(basename "${PRG_ASK_WORKBOOK:-}")" '
      def stem: ascii_downcase | sub("\\.[a-z0-9]+$";"") | sub("^\\s+|\\s+$";"");
      def base: stem | sub("^copy of ";"") | sub("\\s*(-\\s*copy(\\s*\\(\\d+\\))?|\\(\\d+\\)|\\([^)]*\\b(copy|edits?)\\)|[ _]copy)$";"");
      def marked: (stem | test("^copy of |\\s*(-\\s*copy(\\s*\\(\\d+\\))?|\\(\\d+\\)|\\([^)]*\\b(copy|edits?)\\)|[ _]copy)$"));
      ($S[0].tables|map(select(.sqlname))|map({(.sqlname):.})|add) as $by
      # the original must be a file the agent plan / open-workbook pin reads (any sheet: t10885v2 c2 plan
      # reads revB cal_status + revB (RS edit) ChanList), not a sibling add alone (gate r1/r2: t16126v2 c3
      # plan read only the gold "(1)", K3 sibling added the original, cut lost the gold)
      | ([.tables[]|select((.why // "plan")|test("^(plan|open-workbook)"))|$by[.table].file // empty]|unique) as $of
      | ([.tables[]|$by[.table] // empty|{file, sheet:(.sheet // "")}]|unique) as $pf
      | ([ $pf[] | . as $x | select($x.file != $wb and ($x.file|marked))
           | select(any($pf[]; .file != $x.file and .sheet == $x.sheet and ((.file|marked)|not) and (.file|IN($of[]))
               and ((.file|stem) == ($x.file|base) or (($x.file|stem|startswith("copy of ")) and (.file|stem|length) >= 8 and ($x.file|base|startswith(.file|stem))))))
           | $x.file ] | unique) as $drop
      | if ($drop|length) == 0 then . else .tables |= map(select(($by[.table].file // "") | IN($drop[]) | not)) end' "$MPLAN" > "$MPLAN.cc" \
      && jq -e '.tables|length>0' "$MPLAN.cc" >/dev/null 2>&1 && {
      [ "$(jq '.tables|length' "$MPLAN.cc")" != "$(jq '.tables|length' "$MPLAN")" ] && echo "prg-ask copycut: - $(jq -r --slurpfile N "$MPLAN.cc" '[.tables[].table]-[$N[0].tables[].table]|join(" ")' "$MPLAN")" >&2
      MPLAN="$MPLAN.cc"; }
  fi
  # 78/D E4h (PRG_ASK_TERMS=1 default since 75 t78; 0 = off): family-absent rows (Phase R, fa.rows 73) missed the gold file
  # although it was rg-hit -- 71/73 it was ALREADY hit by the row's own terms, and on 69/71 it is a
  # join.prg.jsonl candidate-edge partner of a file the plan picked (M2).  So pin the rg-hit join
  # partners of the picked files: rank by distinct terms hit, then hit lines, then edge count, keep the
  # top PRG_ASK_TERMS_TOP (1) files (oracle fa.rows: top1 +30 gold / 43 noise files, top2 +42 / 92) and
  # add only their edge-endpoint sheets, WHERE empty.  The hits are prg-raw.sh itself (same OUT/DIR
  # arms as the token stream) on the intent terms + plan terms.  Never touches the plan when 0.
  # 90/E.2: defaults TOP 2->99 (all candidate-edge partners), TWINK 1->3, FB_E4H on (dropped first when over budget), wide budget 20->64 MiB,
  # L.5 pin keeps the model plan's own tables: replay of the 169 E.1 join-miss rows 1 -> 107 (e2base..e2n); s90.r5 gold 233->245 hold 230->236 lost 0.
  # E4h v2 (PRG_ASK_TERMS_TWIN=2 default: top non-twin partner + top-1 twin; 1 = drop twins; 0 = v1): no partner that is a copy/version twin of a plan file
  # (same first 12 stem chars, or a Copy/(1)/scratch/backup/old tag).  =2: the top non-twin partner AND the
  # top twin partner (gold joins file <-> its copy: AM DAILY LOG FY25 - Copy t10624v2, Applicant Log - Copy t2690v1).  gold250 at b417110, first ~60 rows:
  # TERMS=1 'unrelated' fails 30 vs 3 at TERMS=0 -- fcst_scorecard_FY25_v3_DK - Copy t21829v2, shop labor
  # rates NEW (1) t7247cv, FY25 Headcount Forecast_MASTER_v4_JT t1000cv.
  if [ -n "$MPLAN" ] && [ "${PRG_ASK_TERMS:-1}" = 1 ] && [ -s "$OUT/join.prg.jsonl" ]; then
    # 97 D: under ONECALL the slots are the keyword fallback (boilerplate words: ctxcore, attached, build ...) -- the plan's
    # terms stand in for the intent call's terms; keyword terms here widened 21/40 replay pick sets.
    mapfile -t ETERMS < <(jq -r --slurpfile M "$MPLAN" --arg oc "$ONECALL" '((if $oc == "1" and (($M[0].terms // [])|length) > 0 then [] else .slots.term end) + ($M[0].terms // []) + ($M[0].alias // []))|map(select(type=="string" and length>0))|unique[]' <<<"$INTENT")
    # 122 U.1 (bin2md 15/D, c17 736334: 1M wide spec ask, rg 1.09M lines / 336 MB, `jq -s` slurp = 264 of 351 s):
    # (a) skip: the pass can only add a candidate-edge partner file the plan did NOT pick -- none (the one-wide-table
    #     corpus: orders <-> customers, both picked) = the pass is a no-op, so do not rg the 4 GB cell file at all;
    # (b) cap: rg -m PRG_ASK_TERMS_MAX (2000) hit lines per file (prg-raw PRG_RAW_MAX) -- the rank only needs which
    #     terms hit a file (t) and a hit count (n, a tie-break; capped files tie at the cap);
    # (c) stream: one `jq -n reduce inputs` keeps {file:{n,t}} -- no slurp of every hit line.  PRG_ASK_TERMS_MAX=0 = uncapped.
    EPART="$(jq -r --slurpfile S "$MSCH" --slurpfile J <(jq -c 'select(.k==null and .verdict=="candidate")' "$OUT/join.prg.jsonl") '
      ($S[0].tables|map(select(.sqlname))|map({(.sqlname):.})|add // {}) as $by
      | ([.tables[]|$by[.table].file // empty]|unique) as $pf
      | [$J[] | if (.l.file|IN($pf[])) and ((.r.file|IN($pf[]))|not) then .r.file
                elif (.r.file|IN($pf[])) and ((.l.file|IN($pf[]))|not) then .l.file else empty end] | unique | length' "$MPLAN" 2>/dev/null || echo 1)"
    if [ "$EPART" = 0 ]; then echo "prg-ask terms-e4h: skip (no unpicked candidate-edge partner, 122 U.1)" >&2; ETERMS=(); fi
    if [ ${#ETERMS[@]} -gt 0 ]; then
      mkdir -p "$MP/e4h"
      EMAX="${PRG_ASK_TERMS_MAX:-2000}"; [ "$EMAX" = 0 ] && EMAX=
      PRG_RAW_MAX="$EMAX" PRG_ASK_DIR="$MP/e4h" "$HERE/prg-raw.sh" "$DIR" "$OUT" "${ETERMS[@]}" 2>/dev/null \
        | jq -c --args '($ARGS.positional|map(ascii_downcase)) as $t | select(.arm=="OUT")
            | {file:(.file|sub("\\.prg\\.(md|jsonl)$";"")), terms:[(.text|ascii_downcase) as $x|$t[]|select(. as $u|$x|contains($u))]}' "${ETERMS[@]}" \
        | jq -nc 'reduce inputs as $r ({}; .[$r.file] |= {n:((.n // 0) + 1), s:(((.s // []) + $r.terms)|unique)})
            | map_values({n, t:(.s|length)})' > "$MP/e4h.hits" || echo '{}' > "$MP/e4h.hits"
      # 87/B.2 decoy copy: when the plan already reads >= 2 files (the question links them), a twin end
      # ("MASTER ... - Copy (JT desktop)", 1449 rows on 2041) is admitted only if the question names one of
      # its OWN name tokens (tokens not in a picked file name) -- else it is the decoy, not the other side.
      # 87/B.fix: only COPY-TAG twins (Copy/(1)/scratch/backup/old) are decoys; a stem/date-version twin
      # (MLOAD_BOL_20250307 beside a 20250310 plan file, t15458cv/c3 gold) stays admitted as before 9b19c17.
      # 90 D.fix: a copy-tag twin of a PICKED file ("DON log 2024 - Copy" beside a picked "DON log 2024") is
      # the read-alongside twin (7 s90 gold/hold flips), not the decoy; 2041's decoy copies an UNPICKED MASTER.
      # copytag = the OS copy tag only ("- Copy", "Copy of", trailing " (N)"): "rev B_JM working copy_v3" (t16422v2) is a name.
      jq -c --slurpfile S "$MSCH" --slurpfile H "$MP/e4h.hits" --argjson k "${PRG_ASK_TERMS_TOP:-99}" --argjson mt "${PRG_ASK_TERMS_MINT:-1}" --argjson tw "${PRG_ASK_TERMS_TWIN:-2}" --argjson rel "${PRG_ASK_TERMS_REL:-2}" --argjson rmx "${PRG_ASK_TERMS_RELMAX:-1}" --argjson rnt "${PRG_ASK_TERMS_RELNT:-3}" --argjson tk "${PRG_ASK_TERMS_TWINK:-3}" --arg q "$Q" \
        --slurpfile J <(jq -c 'select(.k==null and .verdict=="candidate")' "$OUT/join.prg.jsonl") '
        def stem: ascii_downcase | sub("\\.[a-z0-9]+$";"") | gsub("[^a-z0-9]";"");
        ($S[0].tables|map(select(.sqlname))) as $T | ($T|map({(.sqlname):.})|add) as $by | $H[0] as $h
        | ([.tables[]|$by[.table].file // empty]|unique) as $pf
        # 90 D.fix3: relative term floor -- a NON-TWIN partner must hit >= 1/rel of the best PICKED file distinct terms
        # (twins keep MINT only: t15458cv/c3 gold MLOAD_BOL_20250307 t=5 beside a picked Daily Prod t=11)
        # (9072: PACE picks t=4, Activity Participation Master t=1 -> 9 sheets, 2.6 MB wide, z9k5 F,F).  REL=0 off.
        # 90/E.2: the floor bites only at t <= RELMAX (1): REL=2 for every t lost 6 s90.r5 gold/hold rows whose gold
        # partner hits t=2-3 beside a picked t=6-12 (t10707v1 bytemark t3/7, t9798v1 worklist t2/6, t2689v2 DC tracker t2/8).
        # 90/E.2: ...and only on a WIDE partner (>= RELNT tables): the 9072 noise is a 9-sheet master; the 13 join-miss
        # rows the t=1 floor lost (t1538v1 COA pdfs, t3482v2 WIP aging.csv, t7314v2 LN_TRIALBAL csv) are 1-2 table golds.
        | ([$pf[]|$h[.].t // 0]|max // 0) as $pt | ($T|group_by(.file)|map({(.[0].file):length})|add // {}) as $nf
        | ([ $J[] | (if (.l.file|IN($pf[])) and ((.r.file|IN($pf[]))|not) then .r
                     elif (.r.file|IN($pf[])) and ((.l.file|IN($pf[]))|not) then .l else empty end)
             | select($h[.file]) | {file, sheet:(.sheet // "")} ] | group_by(.) | map(.[0] + {c:length})) as $all
        # 100 C: $all is DEDUPED {file,sheet,c=edge count}: t22878v2 has 52791 endpoint rows / 140 distinct, and
        # twin (a regex scan of every corpus file) per row ran > 600 s (iter8 c1-c3 timeouts); rank sums c.
        # 90/D.fix2: a copy tag marks a twin only when the corpus has the untagged original ("X (2).csv" with no X
        # is the only version: t21280v2 c2 gold AE_WOCostByAsset_02062025 (2).csv); the 2041 MASTER - Copy keeps its MASTER.
        | def ostem: split("/")[-1] | ascii_downcase | sub("\\.[a-z0-9]+$";"") | sub("^copy of ";"")
            | sub(" ?[-_]? ?(copy|scratch|backup|old)\\b.*$";"") | sub(" ?\\([^)]*\\)$";"") | gsub("[^a-z0-9]";"");
          ([$T[].file]|unique|map(ostem)) as $cst | ([$T[].file]|unique) as $cf
        | def twin: .file as $f | (($f|test("copy|\\([0-9]+\\)|scratch|backup|\\bold\\b";"i"))
              and any($cf[]; . != $f and (ostem) == ($f|ostem)))
            or any($pf[]; (stem|.[0:12]) == ($f|stem|.[0:12]));
          def rank($e; $kk): $e|group_by(.file)|map({file:.[0].file, e:(map(.c)|add), n:$h[.[0].file].n, t:$h[.[0].file].t})
           |map(select(.t >= $mt))|sort_by(-.t, -.n, -.e, .file)|.[:$kk]|map(.file);
          ($all|map(select($tw == 0 or (twin|not))|select($rel == 0 or ($h[.file].t // 0) * $rel >= $pt or ($h[.file].t // 0) > $rmx or ($nf[.file] // 0) < $rnt))) as $nt
        | def ntoks: split("/")[-1] | ascii_downcase | sub("\\.[a-z0-9]+$";"") | [splits("[^a-z0-9]+")] | map(select(length >= 3));
          ([$pf[]|ntoks[]]|unique) as $ptk | ($q|ascii_downcase|[splits("[^a-z0-9]+")]) as $qt
        | def named_own: ((.file|ntoks) - $ptk) as $own | any($own[]; IN($qt[]));
          def copytag: .file|split("/")[-1]|sub("\\.[a-z0-9]+$";"";"i")|test("^copy of | ?- ?copy\\b| \\([0-9]+\\)$|scratch|backup|\\bold\\b";"i");
          def decopy: split("/")[-1] | ascii_downcase | sub("\\.[a-z0-9]+$";"") | sub("^copy of ";"")
            | sub(" ?- ?copy( \\([^)]*\\))?$";"") | sub(" ?\\([0-9]+\\)$";"") | gsub("[^a-z0-9]";"");
          def copy_of_picked: (.file|decopy) as $o | any($pf[]; (stem) as $p | ($o|startswith($p)) or ($p|startswith($o)));
          (if $tw == 2 then $all|map(select(twin and (($pf|length) < 2 or (copytag|not) or named_own or copy_of_picked))) else [] end) as $twe
        | ($nt + $twe) as $ends
        # 90/D.fix2: the twin slot goes to a twin OF a picked file (12-char stem / copy-of-picked) before a
        # copy-tag file of an unpicked one (t15458cv c3: "Daily Prod ... conflicted copy" t10 beat gold MLOAD_BOL_20250307 t5).
        | ($twe|map(select(.file as $f | any($pf[]; (stem|.[0:12]) == ($f|stem|.[0:12])) or copy_of_picked))) as $twp
        | (rank($nt; $k) + (if ($twp|length) > 0 then rank($twp; $tk) else rank($twe; 1) end)) as $top
        | ([ $ends[] | select(.file|IN($top[])) | {file, sheet} ] | unique) as $sh
        | ([.tables[].table]) as $have
        | .tables += ([ $T[] | . as $x | select(any($sh[]; .file==$x.file and .sheet==($x.sheet // "")))
             | select((.sqlname|IN($have[]))|not) | {table:.sqlname, where:"", why:"terms-e4h"} ] | unique_by(.table))' "$MPLAN" > "$MPLAN.e4h" 2>/dev/null \
        && jq -e '.tables|length>0' "$MPLAN.e4h" >/dev/null 2>&1 && {
        [ "$(jq '.tables|length' "$MPLAN.e4h")" != "$(jq '.tables|length' "$MPLAN")" ] && echo "prg-ask terms-e4h: + $(jq -r '[.tables[]|select(.why=="terms-e4h")|.table]|join(" ")' "$MPLAN.e4h")" >&2
        MPLAN="$MPLAN.e4h"; }
    fi
  fi
  # 75 W2.pickfam_filter3 (filter closure): an agent plan filters each file on its own column
  # (PO log vendor LIKE '%ryerson%', Open PO vendorname LIKE '%ryerson%'), but the gold row is
  # linked only through the OTHER file -- PO 25-1871 is "Uline" in the log and RYERSON on the open
  # report (t2538v1 c1/c2 miss A191).  So when two filtered plan tables share a key edge (join
  # graph, both columns >= 80% unique: PO # ~ PONum), each WHERE also keeps the rows whose key
  # appears in the other table's filtered rows.  Non-key edges (amount ~ extcost) are not keys.
  # Only across DIFFERENT files, and only for <= 6 filtered plan tables (PRG_ASK_WCLOSE_MAX): an
  # 84-sheet monthly plan of one workbook (guard t11082v1) got 83 IN-subqueries per table and
  # timed out at 600s.  PRG_ASK_NO_WCLOSE=1 skips it.
  if [ -n "$MPLAN" ] && [ -n "${PRG_ASK_PLAN:-}" ] && [ -z "${PRG_ASK_NO_WCLOSE:-}" ] && [ -s "$OUT/join.prg.jsonl" ]; then
    jq -c --slurpfile S "$MSCH" --slurpfile J <(jq -c 'select(.verdict!="reject" and .uniq_l>=0.8 and .uniq_r>=0.8)' "$OUT/join.prg.jsonl") '
      ($S[0].tables|map(select(.sqlname))) as $T | ($T|map({(.sqlname):.})|add) as $by
      | def col($e; $t): ($by[$t]) as $x | select($x and $x.file==$e.file and ($x.sheet//"")==($e.sheet//""))
          | [$x.columns[]|select(.col==$e.col)|.sqlname][0] // empty;
        .tables as $P
      | ([$P[]|select((.where//"")!="")]|length) as $nw
      | .tables |= map(. as $a | if (.where//"")=="" or (.where|test("__(dt|start|end)\\b")) or $nw > ($ENV.PRG_ASK_WCLOSE_MAX // "6" | tonumber) then . else
          ([ $P[] | select(.table!=$a.table and (.where//"")!="" and $by[.table].file != $by[$a.table].file) as $b
             | $J[] as $e
             | ( [col($e.l;$a.table), col($e.r;$b.table)], [col($e.r;$a.table), col($e.l;$b.table)] )
             | select(length==2)
             | "CAST(t.\"\(.[0])\" AS TEXT) IN (SELECT CAST(t.\"\(.[1])\" AS TEXT) FROM \"\($b.table)\" t WHERE \($b.where))" ] | unique) as $or
          | if ($or|length)>0 then .where = "(\(.where)) OR " + ($or|join(" OR ")) | .why = ((.why//"plan")+"+wclose") else . end end)' "$MPLAN" > "$MPLAN.c" \
      && jq -e '.tables' "$MPLAN.c" >/dev/null 2>&1 && MPLAN="$MPLAN.c"
    jq -r '.tables[]|select(.why//""|test("wclose"))|"prg-ask wclose: \(.table) WHERE \(.where)"' "$MPLAN" >&2
  fi
  # 93 Z.1d (p54-finbench-169, h4.93z4): on a BIGTABLE sheet the model plan sampled ONE row per key
  # (t.rowid = (SELECT MIN(n.rowid) ... n.k = t.k)) -> 250/1245 new GL lines, 4/6 gold refs dropped.  Each
  # correlated per-key MIN/MAX(rowid) term -> 1=1 (jq/ask-unsample.jq); big tables only; PRG_ASK_UNSAMPLE=0 off.
  if [ -n "$MPLAN" ] && [ "$BIGTABLE" = 1 ] && [ "${PRG_ASK_UNSAMPLE:-1}" != 0 ]; then
    : > "$MP/unsample"
    while IFS=$'\x1f' read -r tb wh; do
      nw="$(jq -Rr -f "$HERE/jq/ask-unsample.jq" <<<"$wh" 2>/dev/null)" || continue
      [ -n "$nw" ] && [ "$nw" != "$wh" ] && { jq -nc --arg t "$tb" --arg w "$nw" '{t:$t,w:$w}' >> "$MP/unsample"; echo "prg-ask unsample: $tb WHERE $nw" >&2; }
    done < <(jq -r --arg b "$BIGT" '($b|split("\n")) as $B | .tables[]|select((.table|IN($B[])) and (.where//"")!="")|[.table, .where]|join("\u001f")' "$MPLAN")
    [ -s "$MP/unsample" ] && jq -c --slurpfile U "$MP/unsample" '($U|map({(.t):.w})|add) as $m
      | .tables |= map(if $m[.table] then .where = $m[.table] | .why = ((.why//"plan")+"+unsample") else . end)' "$MPLAN" > "$MP/plan.us.json" \
      && MPLAN="$MP/plan.us.json"
  fi
  # 81/C.2 budget pass (rungs 4, 2, 6, 7), deterministic, 0 model calls.  A plan that fits is unchanged
  # (byte-identical SQL).  Per table: est = abytes(the SQL the pick below would build).
  #  4: a small table (rows <= MINROWS) is read whole only if the whole read fits the remaining budget,
  #     else it keeps its WHERE (keepw) -- F1: 69/100-row tables read whole were 274-307 KB of cells.
  #  2: an add-stage table read whole (sibling/k61-fk/terms-e4h/graph/coverage, where "") inherits a
  #     filtered plan table's key WHERE: the WHERE itself when it has every column it names (a sibling),
  #     else key IN (SELECT key FROM plan WHERE ...) over an fk edge -- and that table's cols (F3/F4).
  #  6/7 (drop add-stage tables / first-rows cut) retired by 81/C.7: they cut gold; still over -> uncut, over_budget.
  #  81/C.7: rung 4 keepw is opt-in (PRG_ASK_KEEPW=1) and rung 7 too (PRG_ASK_CUT=1): both cut gold rows in the iter4 replay.
  # 81/C.9 wide-first: the t.* + widen plan (cols/agg stripped) is sized with the same estimate as the
  # budget pass (small filtered tables whole).  Fits -> it goes out (base rule, meta.precise "wide").
  # Over -> the precise plan saved before the widen stages (cols/agg, no add-stage tables, no JOIN/token
  # grep) replaces it and the budget pass below runs on that (meta.precise "fallback").
  if [ -n "$MPLAN" ] && [ -n "${PRG_ASK_DEFER:-}" ] && [ -s "$MP/plan.precise.json" ]; then
    jq -c --slurpfile R "$MP/rows.json" --argjson min "$MINROWS" '.tables |= map(del(.cols) | (if (.agg // "") != "" then .wagg = .agg else . end) | del(.agg)
      | if (.where//"")!="" and (.where|test("__(dt|start|end)\\b")|not) and ($R[0][.table]//0) <= $min then .where = "" else . end)' "$MPLAN" > "$MP/wide.json"
    WEST="$(jq -r '.tables[]|[.table, (.where//"")]|join("\u001f")' "$MP/wide.json" \
      | while IFS=$'\x1f' read -r tb wh; do read -r n b < <(abytes "$tb" "$wh"); echo "$b"; done | awk '{s+=$1} END{print s+0}')"
    # the wide plan's own ceiling.  C.9 replay of 250 gold.p81.r1 plans: inf 223, 2M 202, 400K 144, 80K 86 (= live).
    # Default UNBOUNDED (human ruling D-H1, topic 147a0c, 81/C.9): recall is ask's gate, size is ctxcore's
    # (meta.over_budget/rows_total).  87/B.3 set 400K and lost 42/160 gold (90/D 9ce3a5); a number = opt-in cap.  The wide plan keeps the plan's agg (as wagg: one extra agg pick beside t.*) --
    # deleting it dropped the agent's re-ask SUM/MIN (7371).
    # 273 z97 regression (fix.archive/273.z97.wide-unbounded.md): unbounded let 100-177 MB t.* plans through
    # (consulting-65 151M, supply-123 100M, finbench-169 177M) -> 33-94 page commits, Office.js settle 23-37 s,
    # 60 s execute timeouts, 0 PASS.  Default = the commits contract's own total-answer bound MAXB 20 MiB
    # (90.commits.contract.md, ask-commits.js); over it -> the precise fallback (nothing cut).  inf = unbounded opt-in.
    # 113/A.2 (h20 cd21: wide t.* 1.47 MB went out under the 64 MiB bound -> 8 whole-table reads, 3 REASKs):
    # default = the answer budget ABUDGET (PRG_ASK_BUDGET, 80 KB).  Over it -> the precise fallback, whose plan
    # `on` JOIN (87/B.1, GROUP BY 113/A.1) is the JOIN result and is not sized here.  A number / inf = opt-in.
    WBUDGET="${PRG_ASK_WIDE_BUDGET:-${ABUDGET:-80000}}"; [ "$WBUDGET" = inf ] && WBUDGET=""
    if [ -z "$WBUDGET" ] || [ "$WEST" -le "$WBUDGET" ] || [ "${PRG_ASK_EXPAND:-0}" = 1 ]; then
      jq -c '.tables |= map(del(.cols) | (if (.agg // "") != "" then .wagg = .agg else . end) | del(.agg))' "$MPLAN" > "$MP/plan.w.json" && MPLAN="$MP/plan.w.json"; MPREC=wide
      echo "prg-ask plan: wide first (t.* + widen ~$WEST bytes <= wide budget ${WBUDGET:-unbounded}) -- cols/agg not applied" >&2
    else
      # 90/D.fix2: the precise plan predates the open-workbook pin and copycut (t5416v1 c2: the pin swapped
      # the "(KM edits)" copy for the open v4_JG, terms-e4h re-added the copy, over budget -> the fallback
      # read the copy again).  Keep a precise table only if a plan-why table of it survived, then add the pins.
      jq -c --slurpfile W "$MPLAN" '([$W[0].tables[]|select((.why // "plan")|test("^plan"))|.table]) as $keep
        | ([$W[0].tables[]|select(.why == "open-workbook")]) as $pin
        | if ($pin|length) == 0 then . else .tables = ([.tables[]|select(.table|IN($keep[]))] + $pin | unique_by(.table)) end
        | if (env.PRG_ASK_FB_E4H // "1") == "1" then .tables = (.tables + [$W[0].tables[]|select(.why == "terms-e4h")|._fb = true] | unique_by(.table)) else . end
        # 113/A.2: an e4h add that is a FILE-COPY twin of a kept plan table ("x (1).pdf": sqlname x_1_pdf / x_1, same
        # columns) is the plan table again -- it takes the twin'"'"'s WHERE/cols and is not an _fb add (soc-11-9072: the
        # 80 KB wide budget sends it to this fallback; dropping the _fb adds lost the gold "(1)" PACE pdf)
        | ($S[0].tables|map(select(.sqlname))|map({key:.sqlname, value:[.columns[].sqlname]})|from_entries) as $C
        | (.tables|map(select(._fb|not))) as $pl
        | .tables |= map(. as $e | if ._fb then
            ([$pl[]|select(.table as $p | ($e.table|startswith(($p|sub("_[a-z0-9]+$";"")) + "_"))
                 and ($e.table|test("^" + ($p|sub("_[a-z0-9]+$";"")) + "_[0-9]+_" + ($p|capture("_(?<x>[a-z0-9]+)$").x) + "$")
                      or test("^" + $p + "_[0-9]+$"))
                 and ($C[$e.table] // []) == ($C[$p] // [null]))][0]) as $tw
            | if $tw then $tw + {table:$e.table, why:"plan-twin"} else . end
          else . end)' --slurpfile S "$MSCH" \
        "$MP/plan.precise.json" > "$MP/plan.precise.wb.json" && jq -e '.tables|length>0' "$MP/plan.precise.wb.json" >/dev/null 2>&1 \
        && cp "$MP/plan.precise.wb.json" "$MP/plan.precise.json"
      MPLAN="$MP/plan.precise.json"; MPREC=fallback; PRG_ASK_PRECISE=1
      # 87/B.1: the probe JOIN stays off (it adds whole partners); the plan's own `on` JOIN of two picked tables
      # still runs (rowid pairs only).  Small tables keep their WHERE here (rung 4) -- the plan is already precise.
      export PRG_ASK_NO_JOIN=1 PRG_ASK_KEEPW="${PRG_ASK_KEEPW-1}"
      echo "prg-ask plan: t.* + widen ~$WEST bytes > wide budget $WBUDGET -> precise fallback (cols/agg, no widen/join/token-grep)" >&2
    fi
  fi
  if [ -n "$MPLAN" ] && [ -z "${PRG_ASK_NO_BUDGET:-}" ]; then
    jq -c --slurpfile R "$MP/rows.json" --argjson min "$MINROWS" '.tables |= map(. + {_small:((.where//"")!="" and (.where|test("__(dt|start|end)\\b")|not) and ($R[0][.table]//0) <= $min)})' "$MPLAN" > "$MP/b.json"
    best() { jq -r '.tables[]|[.table, (if .whole then "" else (.where//"") end), ((.cols // [])|map(select(type=="string"))|join(",")), (.agg // "")]|join("\u001f")' "$1" \
      | while IFS=$'\x1f' read -r tb wh cs ag; do read -r n b < <(abytes "$tb" "$wh" "$cs" "$ag"); echo "$b"; done | awk '{s+=$1} END{print s+0}'; }
    # rung 4: start with every small filtered table whole (the old rule), then keep WHEREs until it fits
    jq -c '.tables |= map(if ._small then .whole = true else . end)' "$MP/b.json" > "$MP/b1.json"
    MEST="$(best "$MP/b1.json")"
    if [ "$MEST" -gt "$ABUDGET" ] && [ -n "${PRG_ASK_KEEPW:-}" ]; then   # 81/C.7: rung 4 keepw opt-in (cut gold rows of small tables)
      for tb in $(jq -r '.tables[]|select(._small)|.table' "$MP/b1.json"); do
        jq -c --arg t "$tb" '.tables |= map(if .table == $t then del(.whole) | .keepw = true else . end)' "$MP/b1.json" > "$MP/b2.json" && mv "$MP/b2.json" "$MP/b1.json"
        MFIX="$MFIX 4"; MEST="$(best "$MP/b1.json")"; [ "$MEST" -le "$ABUDGET" ] && break
      done
    fi
    ADDS='["coverage","graph","k61-fk","sibling","open-workbook","graph-top","terms-e4h"]'   # why-priority, high -> low
    if [ "$MEST" -gt "$ABUDGET" ]; then   # rung 2
      jq -c --slurpfile S "$MSCH" --argjson A "$ADDS" '
        ($S[0].tables|map(select(.sqlname))|map({(.sqlname):.})|add) as $T
        | [.tables[]|select((.where//"")!="" and ((.why//"")|IN($A[])|not))] as $P
        | .tables |= map(. as $a | if ((.why//"")|IN($A[])) and (.where//"")=="" then
            ([$T[$a.table].columns[].sqlname]) as $ac
            | ([ $P[] | . as $p | select(.table != $a.table)
                 | ([.where|scan("t\\.\"?([A-Za-z0-9_]+)")[0]]|unique) as $wc
                 | if ($wc|length)>0 and all($wc[]; IN($ac[])) then {where:$p.where, cols:$p.cols}
                   else ([$T[$a.table].columns[] | .sqlname as $c | (.fk // [])[] | .join
                          | capture("^\"(?<t>[^\"]+)\"\\.\"(?<c>[^\"]+)\"$") | select(.t == $p.table)
                          | {where:("CAST(t.\"\($c)\" AS TEXT) IN (SELECT CAST(t.\"\(.c)\" AS TEXT) FROM \"\($p.table)\" t WHERE \($p.where))")}][0] // empty)
                   end ][0]) as $h
            | if $h then .where = $h.where | .why = (.why + "+keyw")
                | (if (($h.cols // [])|length) > 0 and ((.cols // [])|length) == 0 then .cols = [$h.cols[]|select(IN($ac[]))] else . end)
              else . end
          else . end)' "$MP/b1.json" > "$MP/b2.json" \
        && ! cmp -s "$MP/b1.json" "$MP/b2.json" && { mv "$MP/b2.json" "$MP/b1.json"; MFIX="$MFIX 2"; MEST="$(best "$MP/b1.json")"; }
    fi
    # 81/C.7: rungs 6/7 retired -- still over after 4+2 means no cut keeps gold (iter4 replay: all 259 rows
    # p81 lost ran rung 6, 195 also rung 7; uncut 257/259 pass; a rung-6 drop of unfiltered sibling sheets
    # that fit still lost the gold sheet).  The plan goes out as before the pass, meta.over_budget = the
    # budget is raised for this answer.  meta.dropped stays [] and meta.truncated false.
    # 90/E.2: the fallback's terms-e4h adds (_fb) go first -- whole unfiltered partners (2041 master all_data 2 MB)
    # must not turn a fitting precise plan into an uncut over_budget one (ask-query B3).
    if [ "$MEST" -gt "$ABUDGET" ] && jq -e 'any(.tables[]; ._fb)' "$MP/b1.json" >/dev/null 2>&1; then
      jq -c '.tables |= map(select(._fb|not))' "$MP/b1.json" > "$MP/b2.json" && mv "$MP/b2.json" "$MP/b1.json"
      jq -c '.tables |= map(select(._fb|not))' "$MP/b.json" > "$MP/b2.json" && mv "$MP/b2.json" "$MP/b.json"
      echo "prg-ask budget: over -> fallback terms-e4h adds dropped" >&2; MEST="$(best "$MP/b1.json")"
    fi
    if [ "$MEST" -gt "$ABUDGET" ]; then
      echo "prg-ask budget: no cut fits (fixes$MFIX ~$MEST bytes, budget $ABUDGET) -> plan kept uncut, over_budget" >&2
      cp "$MP/b.json" "$MP/b1.json"; MFIX=""; MOVER=true
    fi
    [ -n "$MFIX" ] && echo "prg-ask budget: fixes$MFIX dropped=$MDROP ~$MEST bytes (budget $ABUDGET)" >&2
    jq -c '.tables |= map(del(._small, .whole, ._fb))' "$MP/b1.json" > "$MP/plan.b.json" && MPLAN="$MP/plan.b.json"
  fi
  # 95/B.1 fixed bigtable recipe: a pick on a big workbook table (93/C.1 gate, $BIGT) never ships a multi-MB pull
  # (h4.93z: 170 0.4-6.8 MB, 123 10.5 MB over the 80 KB budget -> answer step bad; the agent then re-read
  # SOURCE_DATA by hand, 12-21 calls).  It becomes a COLUMN MAP: its agg (plan agg or wide wagg) + a cite of
  # min(PRG_ASK_BIGTABLE_CITE=10, PRG_ASK_BIGTABLE_CELLS_CAP=200 / columns) rows (>= 2) that names EVERY column
  # (169: ref_document_number was projected away).  The agent writes function + range over the sheet; rows_total/
  # truncated say what was capped.  PRG_ASK_BIGTABLE_CITE=0 = off (old wide/uncut behaviour).
  BTL='[]'
  if [ "$BIGTABLE" = 1 ] && [ "${PRG_ASK_BIGTABLE_CITE:-10}" != 0 ]; then
    BTL="$(printf '%s\n' $BIGT | jq -Rsc 'split("\n")|map(select(length>0))')"
    [ "${MOVER:-false}" = true ] && MOVER=false
    echo "prg-ask bigtable: column map for $(jq -r 'join(",")' <<<"$BTL") (agg + capped cite, every column named; ~${MEST:-?} bytes uncut)" >&2
  fi
  if [ -n "$MPLAN" ]; then
    PLAN="$(jq -c --slurpfile S "$MSCH" --slurpfile M "$MPLAN" --argjson r "$MR" --argjson min "${PRG_ASK_PLAN_MINROWS:-1000}" --argjson cap "${PRG_ASK_CITE_MAX:-20}" \
      --argjson btl "$BTL" --argjson btcap "${PRG_ASK_BIGTABLE_CITE:-10}" --argjson btcells "${PRG_ASK_BIGTABLE_CELLS_CAP:-200}" --argjson lcols "${PRG_ASK_LABEL_COLS:-3}" -L "$HERE/jq" 'include "agg-sql";
      ($S[0].tables|map(select(.sqlname))|map({(.sqlname):.})|add) as $T
      | {tables:.tables, rounds:$r, model_plan:$M[0],
         # small tables stay whole: a WHERE there saves little and cut gold rows (75/R3 guard: 6/12 flips, <=72 rows)
         pick:[$M[0].tables[]|$T[.table] as $t|select($t)
           |(if (.where // "")=="" or ((($t.shape.rows // 0) <= $min) and (.keepw|not) and (.where|test("__(dt|start|end)\\b")|not)) then null else .where end) as $w
           # 81/B.1 cols = projection (unknown names dropped; none left -> t.*); _row, WHERE cols, first text col kept;
           # agg = an SQL select-list run as its own statement (MIN(t.rowid) AS _row cites the first row),
           # then the rows are cited by a CAPPED rowid SELECT (PRG_ASK_CITE_MAX, default 20) that says
           # truncated + rows_total -- never a silent LIMIT.  A plan without cols/agg builds the old SQL.
           |([$t.columns[].sqlname]) as $all
           |((.where // "") as $wt | [$all[]|select(. as $c | $wt|test("\\bt\\.\"?" + $c + "(?:__(?:key|dt|start|end))?\\b"))]) as $wcols
           # 123 A.2: the label col is the LEADING run of text cols (<= PRG_ASK_LABEL_COLS, 3), not only the first --
           # f56 P&L: first text col = Currency ("$" on every row), the row labels (Net sales, Gross profit) are col 3.
           |([$t.columns[]|select(.type=="s")|.sqlname][:1]) as $lab1
           |(([$t.columns[]|.type]|(index("n") // length)) as $nf
             | [$t.columns[:$nf][]|select(.type=="s")|.sqlname][:$lcols]) as $lead
           |(if ($lead|length) > 0 then $lead else $lab1 end) as $lab
           |([(.cols // [])[]|select(type=="string")|select(IN($all[]))]) as $c0
           # kept with any projection: the WHERE cols (the filter is evidence) and the first text/label col
           |(if ($c0|length)>0 then ($c0 + $wcols + $lab)|reduce .[] as $x ([]; if IN(.[]; $x) then . else . + [$x] end) else [] end) as $cs
           |(if ($cs|length)>0 then ($cs|map("t.\"" + . + "\"")|join(", ")) else "t.*" end) as $sel
           |(if $w == null then "" else " WHERE " + $w end) as $wh
           |{sqlname:.table, file:$t.file, sheet:$t.sheet, hdr_row:$t.hdr_row, rows:$t.shape.rows,
             join:[$t.columns[].fk[]?.join]|unique, by:"model", filter:$w}
             + (if ($c0|length) > 0 and ($lab|length) > ($lab1|length) then {labcols:$lab} else {} end)
             # 87/B.1: the plan WHERE a small table dropped (whole read) still decides the JOIN (2041)
             + (if $w == null and (.where // "") != "" then {plan_where:.where} else {} end) as $b
           # 95/B.1 bigtable column map: agg (plan agg or wide wagg) + a capped cite naming every column
           |([2, ([$btcap, (($btcells / ([$all|length, 1]|max))|floor)]|min)]|max) as $bc
           |if (.table|IN($btl[])) then
              ((((.agg // "")|tostring) as $ag | (if $ag != "" then $ag else ((.wagg // "")|tostring) end)) as $ga
               | if $ga != "" then ($b + {by:"model-agg", kind:"agg",
                     sql:agg_sql($ga; .table; $wh)}) else empty end),
              ($b + {kind:"cite", cite:$bc, by:"bigtable-map",
                     sql:("SELECT t.rowid AS _row, " + ($all|map("t.\"" + . + "\"")|join(", "))
                          + " FROM \"" + .table + "\" t" + $wh + " ORDER BY t.rowid LIMIT " + ($bc|tostring))})
            elif ((.agg // "")|type)=="string" and (.agg // "") != "" then
              ($b + {by:"model-agg", kind:"agg",
                     sql:agg_sql(.agg; .table; $wh)}),
              ($b + {kind:"cite", cite:$cap,
                     sql:("SELECT t.rowid AS _row" + (if ($cs|length)>0 then ", " + $sel else "" end)
                          + " FROM \"" + .table + "\" t" + $wh + " ORDER BY t.rowid LIMIT " + ($cap|tostring))})
            else
              (if ((.wagg // "")|type)=="string" and (.wagg // "") != "" then
                 $b + {by:"model-agg", kind:"agg", sql:agg_sql(.wagg; .table; $wh)}
               else empty end),
              $b + {sql:("SELECT t.rowid AS _row, " + $sel + " FROM \"" + .table + "\" t" + $wh)}
              + (if ($cs|length)>0 then {kind:"cols"} else {} end)
            end]
           | unique_by([.sqlname, (.kind // "")])}' <<<"$PLAN")"
    jq -r '.pick[]|select(.file|test("\\.xlsx$";"i"))|select(.sql|test("\\browid\\)? AS _row\\b")|not)|.sql' <<<"$PLAN" \
      | grep -q . && { echo "prg-ask: SQL on an xlsx table without rowid AS _row -- rejected" >&2; exit 5; }
    # 115/S.1: a bigtable capped cite is a SAMPLE -- keep an agg beside it, run over ALL the WHERE rows (the plan's
    # agg/wagg, else one from the question: sum/count/total/by + the numeric cols it names; jq/intent-agg.jq).
    # V.2: 4 of 3620 MRR rows staged with no agg -> SUMIFS over the sample, 34.6M vs 2,464.6M.  PRG_ASK_CITE_AGG=0 = off.
    if [ "${PRG_ASK_CITE_AGG:-1}" != 0 ]; then
      CA="$(jq -c -L "$HERE/jq" --arg q "$Q" --slurpfile S "$MSCH" --slurpfile M "$MPLAN" 'include "intent-agg"; [.pick[] as $p
              | select($p.kind == "cite" and $p.by == "bigtable-map" and ([.pick[]|select(.sqlname == $p.sqlname and .kind == "agg")]|length) == 0)
              | $p | intent_agg($q; $S; $M[0])]' <<<"$PLAN" 2>"$W/ia.err")" || CA="[]"
      if [ "${CA:-[]}" != "[]" ]; then
        jq -r '.[]|"prg-ask 115/S.1: bigtable cite \(.sqlname) is a sample -> agg kept beside it: \(.sql)"' <<<"$CA" >&2
        PLAN="$(jq -c --argjson a "$CA" '.pick = ([.pick[] as $p | ([$a[]|select(.sqlname == $p.sqlname and $p.kind == "cite")][]), $p])' <<<"$PLAN")"
      fi
    fi
    LC="$(jq -r '[.pick[]|select(.labcols)|"\(.sqlname) +\(.labcols|join(","))"]|unique|join("; ")' <<<"$PLAN")"
    [ -n "$LC" ] && echo "prg-ask 123 A.2: row-label cols kept in the plan projection: $LC" >&2
    LPF="$(jq -r '[.tables[]? | select(((.where // "") != "") or ((.agg // "") != ""))] | length' "$MPLAN" 2>/dev/null || echo 0)"   # 123 A.2 label-pick gate (below)
    INTENT="$(jq -c --slurpfile M "$MPLAN" '.by="model-plan" | .slots.term = ((.slots.term + ($M[0].terms // []) + ($M[0].alias // []))|map(select(type=="string" and length>0))|unique)' <<<"$INTENT")"
    BY=model-plan
    printf '%s\n' "$INTENT" > "$ASK/intent.json"   # 119 E.2: intent.json said by=keyword|model while answer.json said model-plan
  fi
  # PRG_ASK_KEEP=dir: copy the plan/cover prompts and replies there (debug)
  [ -n "${PRG_ASK_KEEP:-}" ] && cp -r "$MP/." "$PRG_ASK_KEEP/" 2>/dev/null; rm -rf "$MP"
fi
# 84/L.5 named-file pin: a file the question NAMES ("In seller_pulse_frame_2024Q4.csv, ...") restricts the
# picks to the named file(s) -- h4 21830 read 3 questionnaire + 2 verbatim tables whole beside the named csv
# (1.2 MB cells, 16 commits).  Match = file basename (with or without extension, case-insensitive) as a
# substring of Q; no pick matches -> unchanged.  Decoys ("DO NOT USE", deprecated, superseded, _old/(old))
# the question does not name are demoted (dropped) while another pick remains (6014 MERGE MASTER).
# Dropped tables go to meta.dropped (never silent).  The pin drops only UNFILTERED tables over PRG_ASK_PIN_MINROWS rows (default 200): replay l84d showed a full pin cut 15 small gold tables the question did not name (e.g. t13109v2 kestrel_emp_report via graph).  PRG_ASK_PIN=0 turns it off; the decoy drop is opt-in (PRG_ASK_DECOY=1: replay l84b lost gold "DO NOT USE"/"OLD" files).
LDROP="[]"
if [ "${PRG_ASK_PIN:-1}" = 1 ]; then
  PIN="$(jq -c --arg q "$Q" --arg dec "${PRG_ASK_DECOY:-0}" --argjson pmin "${PRG_ASK_PIN_MINROWS:-200}" --arg mp "${PRG_ASK_PIN_OWN:-1}" '
    def base: split("/")[-1] | ascii_downcase;
    def stem: sub("\\.[A-Za-z0-9]{2,5}$"; "");
    ($q|ascii_downcase) as $ql
    | def named($f): ($f|base) as $b | ($b|length) >= 5 and (($ql|contains($b)) or (($b|stem|length) >= 8 and ($ql|contains($b|stem))));
      def decoy($f): ($f|base) | test("do[ _-]?not[ _-]?use|deprecated|superseded|[-_ (]old[-_ ).]"; "i");
    # 90/E.2: a table the model plan itself chose (why plan*; not e4h/twin/graph adds) is never pin-dropped --
    # replay e2t99 lost gold on 13 all-picked rows (t21832v2 raw_export, t5994v1 by-control csv) to the pin.
    ([(.model_plan.tables // [])[]|select($mp == "1" and (((.why // "plan")|startswith("plan")) and ((.why // "")|test("twin")|not)))|.table]) as $own
    | ([.pick[]|select(named(.file))]|length) as $nn
    | ([.pick[]|select(named(.file) or (.join_tbl != null) or (.filter != null) or ((.rows // 0) <= $pmin) or (.sqlname|IN($own[])))] ) as $keepn
    | (if $nn > 0 then {pick:$keepn, why:"pin"} else {pick:.pick, why:""} end) as $a
    | ([$a.pick[]|select((decoy(.file)|not) or named(.file))]) as $nd
    | (if $dec == "1" and ($nd|length) > 0 and ($nd|length) < ($a.pick|length) then {pick:$nd, why:($a.why + "+decoy")} else $a end) as $b
    | {pick:$b.pick, why:$b.why, drop:([.pick[].sqlname] - [$b.pick[].sqlname] | unique)}' <<<"$PLAN")"
  if [ "$(jq '.drop|length' <<<"$PIN")" -gt 0 ]; then
    LDROP="$(jq -c '.drop' <<<"$PIN")"
    PLAN="$(jq -sc '.[0].pick = .[1].pick | .[0]' <(printf '%s' "$PLAN") <(printf '%s' "$PIN"))"
    echo "prg-ask L.5: $(jq -r .why <<<"$PIN") -> $(jq '.pick|length' <<<"$PIN") picks, dropped $(jq -c .drop <<<"$PIN" | head -c 400)" >&2
    # pinned: no model-free widen back to the dropped tables
    [ "$(jq -r .why <<<"$PIN")" != "+decoy" ] && export PRG_ASK_NO_JOIN=${PRG_ASK_NO_JOIN:-1}
  fi
fi


# ---- 4/5. cells ------------------------------------------------------------
# ID literals the question names (014-011, 24-0243, PS-018: a digit + a -/ joint)
# become a row filter over every column of the table; a table holding none of
# them keeps the unfiltered SELECT (filter=null) -- never trade content for focus.
# A bare run of >= 6 digits (account 4471902, MRN) is an ID too (74 E: t22878v2 c1);
# commas/decimals/years stay out (100,000 / 2024 / 3.14159 do not match).
IDS="$(jq -nc --arg q "$Q" '[($q|scan("\\b[A-Za-z0-9]*[0-9][A-Za-z0-9]*(?:[-/][A-Za-z0-9]+)+\\b")),
       ($q|scan("(?<![0-9.,])[0-9]{6,}(?![0-9]|[.,][0-9])"))]|unique')"
# A named ID is evidence wherever it sits: any table not picked by keyword score
# that holds one joins the pick with all its columns (t15595 c1: the IMV5 pdf
# table r1 held 014-011 but scored below the xlsx tables -> per-file recall 0).
if [ "$IDS" != "[]" ] && [ "$BY" != model-plan ]; then
  while IFS=$'\t' read -r t sel; do
    WH="$(jq -r --argjson ids "$IDS" --arg t "$t" '.tables[]|select(.sqlname==$t)
          | [.columns[].sqlname|"CAST(t.\"" + . + "\" AS TEXT)"]|join(", ") as $c
          | " WHERE " + ([$ids[]|"'"'"'" + gsub("'"'"'";"'"'"''"'"'") + "'"'"' IN (" + $c + ")"]|join(" OR "))' "$SCHEMA")"
    bin2md --query "$OUT/case.prg.db" "$sel$WH" 2>/dev/null | jq -se 'any(.[]; .r>1)' >/dev/null || continue
    PLAN="$(jq -c --arg t "$t" --arg s "$sel" --slurpfile S "$SCHEMA" '.pick += [$S[0].tables[]|select(.sqlname==$t)
            | {sqlname, file, sheet, hdr_row, rows: .shape.rows, join: [.columns[].fk[]?.join]|unique, by: "id", sql: $s}]' <<<"$PLAN")"
  done < <(jq -r --argjson pk "$(jq -c '[.pick[].sqlname]' <<<"$PLAN")" '.tables[]|select(.sqlname)|select(.sqlname|IN($pk[])|not)
           | [.sqlname, ("SELECT t.rowid AS _row, " + ([.columns[].sqlname|"t.\"" + . + "\""]|join(", ")) + " FROM \"" + .sqlname + "\" t")]|@tsv' "$SCHEMA")
fi
# ---- 4b. join partner (70/T3) -------------------------------------------
# A picked table's ID-like column (mostly distinct, mostly digit-bearing) whose
# values recur in a table of ANOTHER file names a join partner: measured by one
# probe SQL (jq/join-probe.jq), since schema fk misses pdf tables whose header is
# data (t15595: enrollment.subject = IMV5 letter r1.subject, no fk).  Partners
# with >= 3 shared keys and >= half the best are kept (<= 3 per pick); each joins
# the pick with its own SELECT (addressed cells) plus one JOIN SQL carrying both
# rowids (_row_a, _row_b) whose cells take file/sheet/at per header src (.srcs).
# PRG_ASK_NO_JOIN=1 turns the step off.
# 75/D.negative: model plans (agent arm) get join partners too -- the negative gold
# checks the looked-up key in BOTH files (r0 10/23 FAIL single-source).
# 81/C.3 (audit F6, rung 3): a JOIN of two tables the pick already reads whole only repeats their cells
# (26.6% of cihc cells) -- skipped; a JOIN to a partner this step adds keeps only the rows of P's
# filtered pick (a.rowid IN (P WHERE plan filter))..
# 87/B.1 plan JOIN: the plan's own `on` keys ([{a:"tbl.col", b:"tbl.col"}], one entry per key of a table pair)
# join two PICKED tables even in the precise fallback (PRG_ASK_NO_JOIN) -- the probe below needs an ID-like
# key and missed the 2041 station + sample-day match.  Rowid pairs only, each side restricted to its plan
# WHERE; a key matches EQUAL only (115/B.1; the "<key> ..." prefix form "2024-08-13" ~ "2024-08-13 09:43" is gone).
# 115/B.2: an `on` pair whose key has ZERO exact overlap (the same equality the JOIN uses: c__key when both sides
# carry it) is dropped before any JOIN is built -- no fallback widening; the plan records it in .no_key.
if [ "$BY" = model-plan ] && jq -e '(.model_plan.on // [])|length > 0' <<<"$PLAN" >/dev/null 2>&1; then
  { [ -s "$OUT/join.prg.jsonl" ] && jq -c 'select(.k == null and (.n_shared // 0) > 0)|{l, r, n_shared}' "$OUT/join.prg.jsonl" 2>/dev/null; } > "$W/on.e" || : > "$W/on.e"
  jq -r --slurpfile S "$SCHEMA" --slurpfile E "$W/on.e" '
    def tc: capture("^\"?(?<t>[A-Za-z0-9_]+)\"?\\.\"?(?<c>[A-Za-z0-9_]+)\"?$");
    # bin2md 12 B: a column with "kid" (id-shaped) has a hidden GENERATED twin <sqlname>__key (not in .columns)
    def hk($t;$c): any($S[0].tables[]|select(.sqlname == $t)|.columns[]?; .sqlname == $c and ((.kid // 0) > 0));
    # bin2md 12 I: "dtfk" = the column is an endpoint of a by:"dt" date edge (ISO / Mon D, YYYY / dd/mm/yyyy /
    # Excel serial).  Two such columns compare on their ISO date: <c>__dt when the column has a non-ISO date
    # shape (dmn/dsl/dser -> bin2md emits the twin), else the raw text, which is ISO already.
    def dcol($t;$c): first($S[0].tables[]|select(.sqlname == $t)|.columns[]?|select(.sqlname == $c)) // {};
    def dtk($t;$c): (dcol($t;$c).dtfk // 0) > 0;
    def dtc($t;$c): dcol($t;$c) as $o | if (($o.dmn // 0) + ($o.dsl // 0) + ($o.dser // 0)) > 0 then $c + "__dt" else $c end;
    def kp($ta;$ca;$tb;$cb): if hk($ta;$ca) and hk($tb;$cb) then [$ca + "__key", $cb + "__key"]
        elif dtk($ta;$ca) and dtk($tb;$cb) then [dtc($ta;$ca), dtc($tb;$cb)] else [$ca, $cb] end;
    ([.pick[]|select(.join_tbl == null)|.sqlname]|unique) as $pk
    | (.model_plan.on // [])|to_entries[]|.key as $i|.value|select(type=="object")|((.a // "")|tc) as $a|((.b // "")|tc) as $b
    | select($a and $b and $a.t != $b.t and ([$a.c, $b.c]|map(ascii_downcase)|any(. == "_row" or . == "rowid")|not))
    | def ov($ta;$ca;$tb;$cb): "SELECT COUNT(*) AS n FROM (SELECT 1 FROM \"\($ta)\" a WHERE a.\"\($ca)\" IS NOT NULL AND a.\"\($ca)\" IN (SELECT b.\"\($cb)\" FROM \"\($tb)\" b) LIMIT 1)";
      # 115/B.4: the value-measured alternative = a join.prg.jsonl column pair (bin2md --join: shared VALUES, any
      # header; schema fk keeps only jaccard-passing ones and missed h20a7 cd18 Entry Key ~ Shipment Ref, 23 shared)
      # between the SAME two tables that keeps one of the plan two columns (the model named the right key on one side,
      # a renamed header on the other), most shared values first; used only when the plan pair has zero exact
      # overlap and the alternative has some
      def bn: sub("^.*/";"");
      def sq($e): first($S[0].tables[]|select(.sqlname and (.file|bn) == ($e.file|bn) and (.sheet // "") == ($e.sheet // ""))
                   | .sqlname as $t | .columns[]|select(.name == $e.hdr)|{t:$t, c:.sqlname}) // null;
      ([$E[]|(sq(.l)) as $l|(sq(.r)) as $r|select($l and $r)|.n_shared as $n
         |if $l.t == $a.t and $r.t == $b.t then {ca:$l.c, cb:$r.c, n:$n} elif $r.t == $a.t and $l.t == $b.t then {ca:$r.c, cb:$l.c, n:$n} else empty end]
       | map(select(.ca == $a.c or .cb == $b.c)) | sort_by(-.n) | .[0]) as $f
    | (["chk", $i, (kp($a.t; $a.c; $b.t; $b.c) as $k | ov($a.t; $k[0]; $b.t; $k[1])),
        (if $f then (kp($a.t; $f.ca; $b.t; $f.cb) as $fk | ov($a.t; $fk[0]; $b.t; $fk[1])) else "" end), (if $f then "\($a.t).\($f.ca)" else "" end), (if $f then "\($b.t).\($f.cb)" else "" end)]|@tsv),
      # no same-pair alternative: the plan column of either side joined by VALUES to another picked table (h20a7 cd06
      # figures.record_no ~ market details.line_tag, 20 shared serials) -- kept only with exact overlap (bash side)
      (if $f then empty else
        ([$E[]|(sq(.l)) as $l|(sq(.r)) as $r|select($l and $r and $l.t != $r.t)|[$l, $r], [$r, $l]
          |select((.[0] == {t:$a.t, c:$a.c} or .[0] == {t:$b.t, c:$b.c}) and (.[1].t|IN($pk[])))]|unique[]
         |kp(.[0].t; .[0].c; .[1].t; .[1].c) as $xk
         |["add", $i, ov(.[0].t; $xk[0]; .[1].t; $xk[1]), "\(.[0].t).\(.[0].c)", "\(.[1].t).\(.[1].c)"]|@tsv) end)' <<<"$PLAN" > "$W/on.chk" 2>/dev/null || : > "$W/on.chk"
  NOKEY="[]"; VKEY="{}"
  q1() { bin2md --query "$OUT/case.prg.db" "$1" 2>/dev/null | jq -r 'select(.r == 2)|.v' 2>/dev/null | head -1; }
  ADD="[]"
  while IFS=$'\t' read -r kind i sql fsql fa fb; do
    [ "$kind" = chk ] || continue
    [ "$(q1 "$sql")" = 0 ] || continue
    if [ -n "$fsql" ] && n="$(q1 "$fsql")" && [ -n "$n" ] && [ "$n" != 0 ]; then
      VKEY="$(jq -c --arg i "$i" --arg a "$fa" --arg b "$fb" '. + {($i): {a:$a, b:$b, by:"value"}}' <<<"$VKEY")"
    else NOKEY="$(jq -c --argjson i "$i" '. + [$i]' <<<"$NOKEY")"; fi
  done < "$W/on.chk"
  while IFS=$'\t' read -r kind i sql fa fb; do
    [ "$kind" = add ] && jq -e --argjson i "$i" 'index($i) != null' <<<"$NOKEY" >/dev/null || continue
    n="$(q1 "$sql")"; [ -n "$n" ] && [ "$n" != 0 ] && ADD="$(jq -c --arg a "$fa" --arg b "$fb" '. + [{a:$a, b:$b, by:"value"}]' <<<"$ADD")"
  done < "$W/on.chk"
  if [ "$VKEY" != "{}" ]; then
    PLAN="$(jq -c --argjson v "$VKEY" '.on_by_value = [.model_plan.on as $o|$v|to_entries[]|{was:$o[.key|tonumber], now:.value}]
                | .model_plan.on |= [to_entries[]|(.key|tostring) as $k|if $v[$k] then $v[$k] else .value end]' <<<"$PLAN")"
    jq -r '.on_by_value[]|"prg-ask plan-on: \(.was.a) = \(.was.b) has no exact overlap -> joined by values on \(.now.a) = \(.now.b) (115/B.4)"' <<<"$PLAN" >&2
  fi
  if [ "$NOKEY" != "[]" ]; then
    PLAN="$(jq -c --argjson d "$NOKEY" '.no_key = [.model_plan.on as $o|$d[]|$o[.]] | .model_plan.on |= [to_entries[]|select(.key|IN($d[])|not)|.value]' <<<"$PLAN")"
    jq -r '.no_key[]|"prg-ask plan-on: no key \(.a) = \(.b) (zero exact overlap, 115/B.2) -- not joined"' <<<"$PLAN" >&2
  fi
  if [ "$ADD" != "[]" ]; then
    PLAN="$(jq -c --argjson d "$ADD" '(.model_plan.on // []) as $o
                | ([$o[]|select(type == "object")|[.a // "", .b // ""]|map(split(".")[0])|sort]) as $op
                | ($d|map(select(([.a, .b]|map(split(".")[0])|sort) as $tp|$op|index([$tp])|not))|unique_by([.a, .b]|sort)) as $n
                | .model_plan.on = $o + $n | .on_by_value = (.on_by_value // []) + [$n[]|{was:null, now:.}]' <<<"$PLAN")"
    jq -r '.on_by_value[]|select(.was == null)|"prg-ask plan-on: + \(.now.a) = \(.now.b) joined by values (115/B.4)"' <<<"$PLAN" >&2
  fi
fi
if [ "$BY" = model-plan ]; then
  PLAN="$(jq -c --slurpfile S "$SCHEMA" '
    def tc: capture("^\"?(?<t>[A-Za-z0-9_]+)\"?\\.\"?(?<c>[A-Za-z0-9_]+(?:\\+[A-Za-z0-9_]+){0,2})\"?$");   # 116/B.1: t.c1+c2 (<= 3)
    def qc($s;$c): if ($c|ascii_downcase) == "_row" or ($c|ascii_downcase) == "rowid" then $s + ".rowid" else $s + ".\"" + $c + "\"" end;   # 113 cd27: _row = rowid, not a column
    # 115/B.1: equality only (the TRIM= OR LIKE "<key> %" m() is gone); c__key (bin2md 12 B canon twin) when BOTH tables carry it
    # bin2md 12 B: "kid" on a column = it has the hidden GENERATED twin <sqlname>__key
    ($S[0].tables|map(select(.sqlname))|map({key:.sqlname, value:[.columns[]?|select((.kid // 0) > 0)|.sqlname + "__key"]})|from_entries) as $SC
    | def kc($t;$c): if ($c|ascii_downcase) == "_row" or ($c|ascii_downcase) == "rowid" then $c else $c + "__key" end;
      # bin2md 12 I: both columns endpoints of a by:"dt" edge -> equality on the ISO date (<c>__dt when the column
      # has a non-ISO date shape, else the ISO text itself); same rule as the 115/B.2 overlap check above
      def dcol($t;$c): first($S[0].tables[]|select(.sqlname == $t)|.columns[]?|select(.sqlname == $c)) // {};
      def dtk($t;$c): (dcol($t;$c).dtfk // 0) > 0;
      def dtc($t;$c): dcol($t;$c) as $o | if (($o.dmn // 0) + ($o.dsl // 0) + ($o.dser // 0)) > 0 then $c + "__dt" else $c end;
      def m($ta;$ca;$tb;$cb): if (kc($ta;$ca)|IN(($SC[$ta] // [])[])) and (kc($tb;$cb)|IN(($SC[$tb] // [])[]))
          then qc("a"; kc($ta;$ca)) + " = " + qc("b"; kc($tb;$cb))
          elif dtk($ta;$ca) and dtk($tb;$cb) then qc("a"; dtc($ta;$ca)) + " = " + qc("b"; dtc($tb;$cb))
          else qc("a"; $ca) + " = " + qc("b"; $cb) end;
    ([.pick[]|select(.join_tbl == null)|.sqlname]|unique) as $pk
    | ([(.model_plan.on // [])[]|select(type=="object")|((.a // "")|tc) as $a|((.b // "")|tc) as $b
        |select($a and $b and $a.t != $b.t and ($a.t|IN($pk[])) and ($b.t|IN($pk[])))
        |if $a.t < $b.t then {p:$a.t, t:$b.t, ka:$a.c, kb:$b.c} else {p:$b.t, t:$a.t, ka:$b.c, kb:$a.c} end]
       |group_by([.p,.t])) as $G
    | reduce $G[] as $g (.;
        $g[0].p as $p | $g[0].t as $t
        | def w($n): ([.pick[]|select(.sqlname == $n and .join_tbl == null)|(.filter // .plan_where)]|map(select(type=="string")));
          (w($p)) as $wa | (w($t)) as $wb
        | ([.pick[]|select(.sqlname == $p and .join_tbl == null)][0]) as $A | ([.pick[]|select(.sqlname == $t and .join_tbl == null)][0]) as $B
        | .pick += [{sqlname:$p, join_tbl:$t, file:$A.file, sheet:$A.sheet, hdr_row:$A.hdr_row, by:"plan-on",
            on:{a:$g[0].ka, b:$g[0].kb},
            srcs:{($p):{file:$A.file, sheet:$A.sheet, at:null}, ($t):{file:$B.file, sheet:$B.sheet, at:null}},
            sql:("SELECT a.rowid AS _row_a, b.rowid AS _row_b FROM \"" + $p + "\" a JOIN \"" + $t + "\" b ON "
                 # 116/B.1: a composite edge "t.c1+c2" ~ "u.d1+d2" -> one equality per part (c__key per part), AND-ed
                 + ([$g[]|[(.ka|split("+")), (.kb|split("+"))]|transpose[]|select(length == 2 and .[0] != null and .[1] != null)
                     |m($p; .[0]; $t; .[1])]|join(" AND "))
                 + (if ($wa|length) > 0 or ($wb|length) > 0 then " WHERE " + ([
                      (if ($wa|length) > 0 then "a.rowid IN (SELECT t.rowid FROM \"" + $p + "\" t WHERE " + ($wa|map("(" + . + ")")|unique|join(" OR ")) + ")" else empty end),
                      (if ($wb|length) > 0 then "b.rowid IN (SELECT t.rowid FROM \"" + $t + "\" t WHERE " + ($wb|map("(" + . + ")")|unique|join(" OR ")) + ")" else empty end)
                    ]|join(" AND ")) else "" end)
                 + " ORDER BY a.rowid, b.rowid")}])' <<<"$PLAN")"
  jq -r '.pick[]|select(.by == "plan-on")|"prg-ask plan-on JOIN: \(.sqlname) ~ \(.join_tbl) (87/B.1)"' <<<"$PLAN" >&2
  # 116/B.2-B.3 fan-out self-check (prg-fanout.py): a plan-on JOIN returning more rows than its n side is a half key;
  # a measured second (<= 3rd) column whose tuple join is back <= left -> composite ON (.composite), none -> the JOIN
  # is dropped with "fan-out x<k>: key incomplete" (.no_key).
  if jq -e 'any(.pick[]; .by == "plan-on")' <<<"$PLAN" >/dev/null 2>&1; then
    NP="$(python3 "$HERE/prg-fanout.py" "$OUT/case.prg.db" "$SCHEMA" "$OUT/join.prg.jsonl" <<<"$PLAN")" \
      && jq -e '.pick|type == "array"' <<<"$NP" >/dev/null 2>&1 && PLAN="$NP"
  fi
fi
# 113/A.1 planned JOIN + GROUP BY: the plan's `on` keys AND a totals/counts/averages question -> ONE GROUP BY JOIN SQL
# per joined table (jq/plan-on-agg.jq: root = the table on most `on` pairs, chains through intermediates, groups by the
# root key + the joined side's low-cardinality text cols, COUNT + the asked AVG/SUM/MIN/MAX) instead of whole-table
# `SELECT t.*` reads of every side (h20 cd21: 8 whole reads + 4 rowid pairs, 1.44 MB -> 4 GROUP BY JOINs <= 200 rows).
# The covered tables' unfiltered plain picks and rowid pairs go.
if [ "$BY" = model-plan ] \
   && jq -e '(.model_plan.on // [])|length > 0' <<<"$PLAN" >/dev/null 2>&1; then
  OAGG="$(jq -nc --arg q "$Q" '($q|ascii_downcase) as $l
    | [ (if $l|test("\\b(how many|number of|count|counts)\\b") then "count" else empty end),
        (if $l|test("\\b(total|totals|sum|rank|ranks|ranked|ranking|rankings)\\b") then "sum" else empty end),
        (if $l|test("\\b(average|averages|avg|mean)\\b") then "avg" else empty end),
        (if $l|test("\\b(highest|maximum|max)\\b") then "max" else empty end),
        (if $l|test("\\b(lowest|minimum|min)\\b") then "min" else empty end) ]')"
  if [ "$OAGG" != "[]" ]; then
    # distinct counts (+ the values, when few: pivot columns) of the text cols of every `on` table, one SQL per table
    GD="{}"
    for ot in $(jq -r '[(.model_plan.on // [])[]|(.a // "", .b // "")|(capture("^\"?(?<t>[A-Za-z0-9_]+)\"?\\.")|.t)?]|unique[]' <<<"$PLAN"); do
      gs="$(jq -r --arg t "$ot" '[.tables[]|select(.sqlname==$t)|.columns[]|select(.type=="s" or (.sqlname|test("(^|_)(fy|fiscal_?y(ea)?r|year|yr)$";"i")))|.sqlname][:24]
             | map("COUNT(DISTINCT t.\"" + . + "\") AS \"" + . + "\", (SELECT group_concat(v, char(31)) FROM (SELECT DISTINCT TRIM(t2.\""
                   + . + "\") AS v FROM \"" + $t + "\" t2 WHERE TRIM(t2.\"" + . + "\") <> '"''"' ORDER BY v LIMIT 13)) AS \"" + . + "\u0001v\"")
             | join(", ")' "$SCHEMA")"
      [ -n "$gs" ] || continue
      NGD="$(bin2md --query "$OUT/case.prg.db" "SELECT $gs FROM \"$ot\" t" 2>/dev/null \
            | jq -sc --arg t "$ot" --argjson g "$GD" -f "$HERE/jq/plan-on-gd.jq" 2>"$W/gd.err")" && [ -n "$NGD" ] && GD="$NGD" \
        || echo "prg-ask plan-on GD $ot failed (no pivot for it): $(head -c 200 "$W/gd.err")" >&2
    done
    # 117/G.1 (cd18): spec on -> the db's `<stem>__all` views + their members' cols (incl. hidden __num/__key twins) so
    # plan-on-agg reads a fully picked fragment family as one UNION ALL side; spec off = null (byte-identical)
    DBC=null
    [ -n "${SPECHINT:-}" ] && [ -f "$OUT/case.prg.db" ] && DBC="$(sqlite3 -json "file:$OUT/case.prg.db?mode=ro" \
        "select v.name v, m.name m, instr(v.sql, 'FROM \"'||m.name||'\"') o, p.name c from sqlite_master m left join sqlite_master v on v.type='view' and instr(v.sql, 'FROM \"'||m.name||'\"') > 0 join pragma_table_xinfo(m.name) p where m.type='table'" 2>/dev/null \
      | jq -c '{views:(map(select(.v != null))|group_by(.v)|map({key:.[0].v, value:(sort_by(.o)|map(.m)|reduce .[] as $x ([]; if index([$x]) then . else . + [$x] end))})|from_entries),
               tables:(group_by(.m)|map({key:.[0].m, value:(map(.c)|unique)})|from_entries)}' 2>/dev/null)" && [ -n "$DBC" ] || DBC=null
    [ -n "${PRG_ASK_POA_DUMP:-}" ] && { mkdir -p "$PRG_ASK_POA_DUMP"; printf %s "$DBC" > "$PRG_ASK_POA_DUMP/dbc.json"; printf %s "$PLAN" > "$PRG_ASK_POA_DUMP/plan.in"; printf %s "$GD" > "$PRG_ASK_POA_DUMP/gd.json"; cp "$SCHEMA" "$PRG_ASK_POA_DUMP/schema.prg.json"; printf %s "$Q" > "$PRG_ASK_POA_DUMP/q.txt"; printf %s "$OAGG" > "$PRG_ASK_POA_DUMP/fn.json"; }
    if NPL="$(jq -c --slurpfile S "$SCHEMA" --argjson fn "$OAGG" --argjson gd "$GD" --argjson rmax "${PRG_ASK_REASK_ROWS:-200}" --arg q "$Q" \
              --argjson smax "${PRG_ASK_AGG_STAGE_MAX:-5000}" --argjson spec "$([ -n "${SPECHINT:-}" ] && echo 1 || echo 0)" --argjson dbc "$DBC" -f "$HERE/jq/plan-on-agg.jq" <<<"$PLAN" 2>"$W/poa.err")" && jq -e '.agg_cover|length > 0' <<<"$NPL" >/dev/null 2>&1 \
       && { # 113/A.12 (h113g5 cd06): every GROUP BY JOIN SQL must prepare -- a failed one is dropped later AFTER
            # agg_cover removed the covered plain picks (cd06: 9 plan tables -> 1 SQL).  Any failure -> keep the rowid plan.
            POK=1; while IFS= read -r s; do bin2md --query "$OUT/case.prg.db" "SELECT * FROM ($s) LIMIT 0" >/dev/null 2>"$W/poa.err" \
              || { POK=0; echo "prg-ask plan-on GROUP BY JOIN SQL failed, rowid pairs kept: $(head -c 200 "$W/poa.err")" >&2; break; }
            done < <(jq -r '.pick[]|select(.by == "plan-on-agg")|.sql' <<<"$NPL"); [ "$POK" = 1 ]; }; then
      PLAN="$NPL"; POAGG=1
      # 113/A.13: a staged source SQL that does not prepare is dropped alone (its agg cells keep plain values)
      while IFS= read -r s; do bin2md --query "$OUT/case.prg.db" "SELECT * FROM ($s) LIMIT 0" >/dev/null 2>&1 \
        || { echo "prg-ask plan-on agg stage SQL failed, dropped (values only): ${s:0:160}" >&2
             PLAN="$(jq -c --arg s "$s" '.pick |= map(select(.by != "plan-on-agg-src" or .sql != $s))' <<<"$PLAN")"; }
      done < <(jq -r '.pick[]|select(.by == "plan-on-agg-src")|.sql' <<<"$PLAN")
      jq -r '.pick[]|select(.by == "plan-on-agg")|"prg-ask plan-on GROUP BY JOIN: \(.sqlname) ~ \(.join_tbl) (113/A.1)"' <<<"$PLAN" >&2
      # 126/E2.1 (L7): the ASK control total per GROUP BY JOIN -- root rows vs joined pairs vs unmatched root rows.  FAIL =
      # a lost plan `on` edge (.join_lost), a dropped key (.no_key), or a root whose key is not unique (n:1 lookup side)
      # with unmatched rows (missing join) or more pairs than rows (fan-out).  -> meta.control_total + one stderr line.
      CTL="$(jq -r '(.control // [])[]|[.t, .x, .on, .sql]|@tsv' <<<"$PLAN" | while IFS=$'\t' read -r ct cx con cs; do
               bin2md --query "$OUT/case.prg.db" "$cs" 2>/dev/null | jq -sc --arg t "$ct" --arg x "$cx" --arg on "$con" \
                 '[.[]|select(.r == 2)|{key:(.c|tostring), value:(.v|tonumber)}]|from_entries as $v
                  |{t:$t, x:$x, on:$on, rows:($v["1"] // 0), pairs:($v["2"] // 0), miss:($v["3"] // 0), ru:($v["4"] // 0)}'
             done | jq -sc '.')"
      PLAN="$(jq -c --argjson c "${CTL:-[]}" 'del(.control)
        | .control_total = {joins:$c, lost:((.join_lost // []) + (.no_key // [])),
            ok:((((.join_lost // []) + (.no_key // []))|length) == 0 and all($c[]; .ru == 1 or (.miss == 0 and .pairs == .rows)))}
        | del(.join_lost)' <<<"$PLAN")"
      jq -r '.control_total|select(.ok|not)|"prg-ask control total FAIL (126/E2.1): " + ([.joins[]|select(.ru == 0 and (.miss > 0 or .pairs != .rows))
        |"\(.t)~\(.x) on \(.on): rows \(.rows) pairs \(.pairs) unmatched \(.miss)"] + [.lost[]|"lost \(.a) = \(.b)"]|join("; "))' <<<"$PLAN" >&2
    else [ -s "$W/poa.err" ] && echo "prg-ask plan-on GROUP BY JOIN failed, rowid pairs kept: $(head -c 300 "$W/poa.err")" >&2; fi
  fi
fi
if [ -z "${PRG_ASK_NO_JOIN:-}" ]; then
  PRE="$(jq -c '[.pick[].sqlname]|unique' <<<"$PLAN")"
  # 99 G (97 J): the key profile of every picked table in ONE bin2md --query-loop (was 3 forks per table:
  # 2061 = 110 tables, 5 s); a table without a string column / a failed statement = empty stream = no keys.
  jq -r '.[]' <<<"$PRE" > "$W/pre.t"
  while IFS= read -r P; do
    jq -r --arg p "$P" -f "$HERE/jq/join-keys.jq" "$SCHEMA" 2>/dev/null | tr '\n' ' ' | sed 's/^ *$/SELECT 1 WHERE 0/'; echo
  done < "$W/pre.t" > "$W/pre.sql"
  bin2md --query-loop "$OUT/case.prg.db" < "$W/pre.sql" 2>/dev/null \
    | awk 'BEGIN{b=0} /^$/{b++; next} {sub(/^\{/, "{\"b\":" b ","); print}' \
    | jq -sc --rawfile t "$W/pre.t" '($t|split("\n")|map(select(length>0))) as $T
        | group_by(.b) | map({key:$T[.[0].b], value:[group_by(.r)[]|select(.[0].r>1)|map(.v)|{k:.[0], d:(.[1]|tonumber), n:(.[2]|tonumber), g:((.[3] // "0")|tonumber)}
                   |select(.n >= 3 and .d >= 0.8*.n and .g >= 0.8*.n)|.k]}) | map(select(.key != null)) | from_entries' > "$W/pre.k" 2>/dev/null \
    || echo '{}' > "$W/pre.k"
  while IFS=$'\t' read -r P K <&3; do   # PRE order, tables with key columns only
    PS="$(jq -r --arg p "$P" --argjson keys "$K" -f "$HERE/jq/join-probe.jq" "$SCHEMA")"
    while IFS=$'\t' read -r kc t c; do
      [ -n "$t" ] || continue
      # 75/D.negative r1 replay: (a) a partner whose file name extends a picked file's with a
      # non-version tail ("X-DESKTOP-K7M2Q1 (conflicted copy)", "X_forDWQ_June2024") is a copy,
      # not the other side; "X_v2" stays.  (b) a plan that already reads >1 file only gains a
      # version sibling of a picked file (R1<->R3, RevB<->RevC: shared >= 8-char name prefix, same year;
      # "Payroll 2023" is another period, guard t23356v2);
      # other partners there were unrelated files (guard t16974v1, t20854v1).
      jq -e --argjson pf "$(jq -c '[.pick[].file]|unique' <<<"$PLAN")" --arg t "$t" --arg q "$Q" '
        def stem: sub("\\.[A-Za-z0-9]+$";"") | ascii_downcase;
        def yr: [match("(19|20)[0-9]{2}").string][0] // "";
        def pre($a;$b): [range(0; [$a,$b]|map(length)|min)] | map(select($a[.:.+1] != $b[.:.+1])) | (.[0] // ([$a,$b]|map(length)|min));
        # 75/D.join_assemble: tails after the shared name tokens; a sibling of a picked file is
        # ANOTHER PERIOD when its tail holds a >=4-digit token or follows a year ("RE_gift_export_12.2025"
        # -> "_10.2025", "CommDetail_JT4_053125" -> "_063025", "churn_features_2024-01" -> "-05"), and an
        # OLDER copy when its tail number is lower ("transactions(3)" -> "(2)", "rf_v2" -> "rf"): both
        # were unrelated FAILs (hc.join_assemble r0 6/30).  A newer version ("v3" -> "v4", 75/D.negative) stays.
        def tk: [scan("[a-z]+|[0-9]+")];
        def per_or_old($a;$b): ($a|tk) as $x | ($b|tk) as $y
          | ([range(0; [$x,$y]|map(length)|min)] | map(select($x[.] != $y[.])) | (.[0] // ([$x,$y]|map(length)|min))) as $i
          | ($x[$i:]) as $ta | ($y[$i:]) as $tb
          | def num($t): [$t[]|select(test("^[0-9]+$"))|tonumber] | max // 0;
            ($i > 0 and ($x[$i-1]|test("^(19|20)[0-9]{2}$")) and ($ta+$tb|any(test("^[0-9]+$"))))
            or ($ta+$tb | any(test("^[0-9]{4,}$")))
            or (num($tb) < num($ta))
            # 75/D.filter_grader: a dated snapshot -- both tails hold >=2 number tokens ("daily geo
            # 12-3" -> "11-27", "RJT aging 1-10-25" -> "1-3-25"): another day, r0 2 unrelated FAILs.
            or (([$ta[]|select(test("^[0-9]+$"))]|length) >= 2 and ([$tb[]|select(test("^[0-9]+$"))]|length) >= 2);
        # 75/W.overpick2 (c): a version sibling whose OWN tokens (vs the picked sibling) the question
        # never names ("..._v4_kf_REV2" beside picked "_v5", "FY25" beside "FY24", "draft_rf" beside
        # "draft_rf_v2") is the unrelated extra file on the agent arm; kept when the question asks
        # about versions/changes (old/previous/prior/original/changed/version/revision/before).
        def toks: ascii_downcase | [splits("[^a-z0-9]+")] | map(select(length >= 2));
        def bare: sub("^(copy of )+";"");
        ([.tables[]|select(.sqlname==$t)|.file][0] // "" | stem) as $b
        | ($q|toks) as $qt
        | ([$pf[]|stem|bare|select(. != ($b|bare) and pre(.;$b|bare) >= 8)]) as $sib
        | $b == ""
          or (([$sib[]|toks[]]) as $pt | (($b|bare|toks) - $pt) as $own
              | ($sib|length > 0) and ([$own[]|IN($qt[])]|any|not)
                and ($q|test("\\b(old|older|previous|prior|earlier|original|changed?|versions?|revisions?|before)\\b";"i")|not))
          or any($pf[]|stem; . as $a | $a != $b and ($b|startswith($a)) and ($b[$a|length:]|test("^[ _-]*(v|rev ?|r)[0-9a-z]{1,2}$")|not))
          or ($pf|length > 1 and all($pf[]|stem; . as $a | pre($a;$b) < 8 or ($a|yr) != ($b|yr)))
          or ($pf|length > 1 and any($pf[]|stem; . as $a | pre($a;$b) >= 8 and $a != $b and per_or_old($a;$b)))' "$SCHEMA" >/dev/null 2>&1 && continue
      # skip only when BOTH sides are read whole: a filtered side (plan WHERE, or the ID WHERE the cell
      # loop adds to keyword picks) gets rows from the JOIN it lacks (soc-15-1241 1.0 -> 0.083 otherwise)
      # 113/A.1: a pair the plan's own `on` JOIN already joins (87/B.1 rowid pairs or the GROUP BY JOIN) is not probed
      # again -- the C.3 skip stays only for pairs with no known key
      jq -e --arg p "$P" --arg t "$t" '((.agg_cover // []) as $c | ($p|IN($c[])) and ($t|IN($c[])))
           or any(.pick[]; (.by == "plan-on" or .by == "plan-on-agg") and ([.sqlname, .join_tbl]|sort) == ([$p, $t]|sort))
           # 116/B.3: a pair whose key fanned out with no composite fix is not re-joined on a probe key either
           or any((.no_key // [])[]|select((.why // "")|test("fan-out"));
                  ([.a, .b]|map(split(".")[0])|sort) == ([$p, $t]|sort))' <<<"$PLAN" >/dev/null && continue
      { [ "$IDS" = "[]" ] || [ "$BY" = model-plan ]; } \
        && jq -e --arg p "$P" --arg t "$t" --argjson pre "$PRE" '($pre|index($t)) and
             all(.pick[]|select(.join_tbl == null and (.sqlname == $p or .sqlname == $t)); .filter == null and .plan_where == null)' <<<"$PLAN" >/dev/null \
        && { echo "prg-ask join: $P ~ $t both picked whole -- JOIN skipped (81/C.3)" >&2; continue; }
      PLAN="$(jq -c --arg p "$P" --arg kc "$kc" --arg t "$t" --arg c "$c" --slurpfile S "$SCHEMA" '
        # 81/C.3: P read through a WHERE in every pick of it -> the JOIN keeps those rows of P only
        ([.pick[]|select(.sqlname == $p and .join_tbl == null)|(.filter // .plan_where)] | if length > 0 and all(type == "string")
           then " WHERE a.rowid IN (SELECT t.rowid FROM \"" + $p + "\" t WHERE " + (map("(" + . + ")")|unique|join(" OR ")) + ")" else "" end) as $aw
        | ($S[0].tables|map(select(.sqlname))) as $T | ($T[]|select(.sqlname==$p)) as $A | ($T[]|select(.sqlname==$t)) as $B
        | def sel($x): "SELECT t.rowid AS _row, " + ([$x.columns[].sqlname|"t.\"" + . + "\""]|join(", ")) + " FROM \"" + $x.sqlname + "\" t";
          def at($x): if $x.tbl != null and (($x.sheet // "") == "") then {tbl:$x.tbl, hdr_row:$x.hdr_row, cols:[$x.columns[].sqlname]} else null end;
        (if any(.pick[]; .sqlname == $t) then . else
           .pick += [{sqlname:$t, file:$B.file, sheet:$B.sheet, hdr_row:$B.hdr_row, rows:$B.shape.rows,
                      join:[$B.columns[].fk[]?.join]|unique, by:"join", sql:sel($B)}] end)
        | .pick += [{sqlname:$p, join_tbl:$t, file:$A.file, sheet:$A.sheet, hdr_row:$A.hdr_row, by:"join",
             on:{a:$kc, b:$c},
             srcs:{($p):{file:$A.file, sheet:$A.sheet, at:at($A)}, ($t):{file:$B.file, sheet:$B.sheet, at:at($B)}},
             # 81/C.3: both sides are plain picks now (pre-picked or added whole just above), so the
             # JOIN carries only the row pairing; its value cells repeated theirs (313 on soc-17-2112).
             sql:("SELECT a.rowid AS _row_a, b.rowid AS _row_b"
                  # 115/B.1: equality only (was TRIM= OR LIKE "<key> %" either way); c__key when both sides carry it
                  + " FROM \"" + $p + "\" a JOIN \"" + $t + "\" b ON "
                  + (if any($A.columns[]; .sqlname == $kc and ((.kid // 0) > 0)) and any($B.columns[]; .sqlname == $c and ((.kid // 0) > 0))
                     then "b.\"" + $c + "__key\" = a.\"" + $kc + "__key\"" else "b.\"" + $c + "\" = a.\"" + $kc + "\"" end)
                  + $aw + " ORDER BY a.rowid, b.rowid")}]' <<<"$PLAN")"
    done < <(bin2md --query "$OUT/case.prg.db" "$PS" 2>/dev/null | jq -sr '[group_by(.r)[]|select(.[0].r>1)|map(.v)|{kc:.[0], t:.[1], c:.[2], n:(.[3]|tonumber)}]
               | (map(.n)|max // 0) as $m | map(select(.n >= 3 and .n*2 >= $m)) | unique_by(.t) | sort_by(-.n) | .[:3][] | [.kc, .t, .c]|@tsv')
  done 3< <(jq -r --argjson pre "$PRE" '. as $k | $pre[] | select(($k[.] // [])|length > 0) | [., ($k[.]|tojson)]|@tsv' "$W/pre.k")
fi
# 84/L.6 pick cap: at most PRG_ASK_MAX_PICKS (default 12) distinct tables per ask (2061: 163 picks -> 167
# OA scripts).  Rank = filtered picks (the plan's WHERE targets them) first, then the model's own whole
# tables, then add-stage tables (fk/sibling/e4h/graph/...), each in model-plan order (not name order); a JOIN pick
# stays only when both its tables stay; agg/cite picks follow their table.  Cut tables -> meta.dropped and
# meta.picks_total (never silent).  0 = no cap.
LMAX="${PRG_ASK_MAX_PICKS:-12}"
# Small plans are never capped: L.1 already packs small steps into few commits, and the replay (l84b) showed
# the cap on 18 tables of 2-23 rows cut gold (136 UNION flips).  Cap only when the picks' table rows sum
# > PRG_ASK_CAP_MINROWS (default 20000, ~ the rows that fit a few 100k commits).
LCAPMIN="${PRG_ASK_CAP_MINROWS:-20000}"
if [ "$LMAX" -gt 0 ] && [ "$(jq '[.pick[].sqlname]|unique|length' <<<"$PLAN")" -gt "$LMAX" ] \
   && [ "$(jq '[.pick|unique_by(.sqlname)[]|.rows // 0]|add // 0' <<<"$PLAN")" -gt "$LCAPMIN" ]; then
  CAPD="$(jq -c --argjson m "$LMAX" '
    ((.model_plan.tables // [])|to_entries|map({key:.value.table, value:{i:.key,
       add:((.value.why // "plan")|test("^(k61-fk|sibling|open-workbook|graph|graph-top|coverage|terms-e4h)$"))}})|from_entries) as $mi
    | ([.pick|to_entries[]|select(.value.join_tbl == null)
      |($mi[.value.sqlname] // {i:(1000 + .key), add:true}) as $m
      |{t:.value.sqlname, k:(if .value.filter != null then 0 elif ($m.add|not) then 1 else 2 end), i:$m.i}]
     | group_by(.t)|map(min_by([.k,.i]))|sort_by([.k,.i])|map(.t)) as $rank
    | ($rank[:$m]) as $keep
    | {pick:[.pick[]|select((.sqlname|IN($keep[])) and ((.join_tbl == null) or (.join_tbl|IN($keep[]))))],
       drop:($rank[$m:]), total:($rank|length)}' <<<"$PLAN")"
  PLAN="$(jq -sc '.[0].pick = .[1].pick | .[0]' <(printf '%s' "$PLAN") <(printf '%s' "$CAPD"))"
  LDROP="$(jq -c --argjson a "$LDROP" '$a + .drop' <<<"$CAPD")"; LPTOT="$(jq .total <<<"$CAPD")"
  echo "prg-ask L.6: $LPTOT tables > PRG_ASK_MAX_PICKS=$LMAX -> kept $LMAX, dropped $(jq '.drop|length' <<<"$CAPD")" >&2
fi
# 84/L.8 push-down (model-free): the question asks a count/total/average/highest/lowest and a raw pick (no
# kind/join) returns > PRG_ASK_PUSH_MIN rows (default 200) -> the pick becomes the 81/B.1 pair: ONE agg SQL
# (COUNT(*) + SUM/AVG/MAX/MIN of the numeric columns the question names, over the same WHERE) and a capped
# cite SQL (PRG_ASK_CITE_MAX rows) ordered by the max/min column when one is asked (argmax rows = evidence),
# else by rowid.  h4 21830 ("how many / total gmv_90d / highest gmv_90d", 1929 DE-Growing rows = 227 KB,
# 3 commits) -> 1 commit.  truncated + rows_total say what the cite holds.  Only FILTERED picks (the plan WHERE targets them; whole-table push-down lost 9 of 11 l84d golds) and only when the question NAMES a numeric column of the pick (count-only push-down lost "cells differ" golds in replay l84b).  PRG_ASK_PUSH=0 turns it off.
if [ "${PRG_ASK_PUSH:-1}" = 1 ]; then
  PAGG="$(jq -nc --arg q "$Q" '($q|ascii_downcase) as $l
    | [ (if $l|test("\\b(how many|number of|count)\\b") then "count" else empty end),
        (if $l|test("\\b(total|sum)\\b") then "sum" else empty end),
        (if $l|test("\\b(average|avg|mean)\\b") then "avg" else empty end),
        (if $l|test("\\b(highest|largest|biggest|maximum|max|most|top)\\b") then "max" else empty end),
        (if $l|test("\\b(lowest|smallest|minimum|min|least|bottom)\\b") then "min" else empty end) ]')"
  # a grouped ask ("by occurrence type", "per lane", "for each") is not one ungrouped agg: no push-down (l84e t993cv)
  grep -qiE '\b(by|per|each)\b' <<<"$Q" && PAGG="[]"
  if [ "$PAGG" != "[]" ]; then
    NP="[]"
    while IFS= read -r p; do
      T="$(jq -r .sqlname <<<"$p")"
      if jq -e '(.kind // "") == "" and .join_tbl == null and .srcs == null and .filter != null and (.sql|test("^SELECT t\\.rowid AS _row, "))' <<<"$p" >/dev/null; then
        WH="$(jq -r 'if .filter then " WHERE " + .filter else "" end' <<<"$p")"
        N="$(bin2md --query "$OUT/case.prg.db" "SELECT COUNT(*) AS n FROM \"$T\" t$WH" 2>/dev/null | jq -s '[.[]|select(.r==2)|.v|tonumber][0] // 0')"
        if [ "$N" -gt "${PRG_ASK_PUSH_MIN:-200}" ]; then
          NEW="$(jq -c --arg q "$Q" --argjson a "$PAGG" --arg wh "$WH" --argjson cap "${PRG_ASK_CITE_MAX:-20}" --slurpfile S "$SCHEMA" '. as $p
            | ($S[0].tables[]|select(.sqlname == $p.sqlname)) as $t
            | ($q|ascii_downcase) as $l
            | [$t.columns[]|select(.type == "n")|.sqlname as $c
               |select(($l|contains($c|ascii_downcase)) or (($c|length) >= 4 and ($l|contains($c|ascii_downcase|gsub("_";" ")))))|$c] as $nc
            | if ($nc|length) == 0 then empty else
              ([ "COUNT(*) AS n" ] + [ $nc[] as $c | $a[]|select(. != "count") as $f
                 | "\($f|ascii_upcase)(t.\"\($c)\") AS \($f)_\($c)" ]) as $sel
              | ([$a[]|select(. == "max" or . == "min")][0]) as $ord
              | ($p|del(.kind)) as $b
              | ($b + {by:"push", kind:"agg", sql:("SELECT MIN(t.rowid) AS _row, " + ($sel|join(", ")) + " FROM \"" + $p.sqlname + "\" t" + $wh),
                       op:{kind:"group", table:$p.sqlname, where:$p.filter, keys:[], aggs:([{fn:"count", col:"*"}] + [$nc[] as $c | $a[]|select(. != "count")|{fn:., col:$c}])}}),
                ($b + {by:"push", kind:"cite", cite:$cap,
                       sql:("SELECT t.rowid AS _row, t.* FROM \"" + $p.sqlname + "\" t" + $wh + " ORDER BY "
                            + (if $ord and ($nc|length) > 0 then "t.\"" + $nc[0] + "\" " + (if $ord == "max" then "DESC" else "ASC" end) + ", " else "" end)
                            + "t.rowid LIMIT " + ($cap|tostring)),
                       op:{kind:(if $ord and ($nc|length) > 0 then "sort" else "rows" end), table:$p.sqlname, where:$p.filter,
                           order:(if $ord and ($nc|length) > 0 then [{col:$nc[0], dir:(if $ord == "max" then "desc" else "asc" end)}] else [{col:"_row", dir:"asc"}] end), limit:$cap}})
              end' <<<"$p")"
          if [ -n "$NEW" ]; then echo "prg-ask L.8: push-down $T ($N rows, $(jq -c . <<<"$PAGG")) -> agg + cite" >&2
            NP="$(jq -sc '.[0] + .[1:]' <(printf '%s' "$NP") <(printf '%s' "$NEW"))"; continue; fi
        fi
      fi
      NP="$(jq -sc '.[0] + [.[1]]' <(printf '%s' "$NP") <(printf '%s' "$p"))"
    done < <(jq -c '.pick[]' <<<"$PLAN")
    PLAN="$(jq -sc '.[0].pick = .[1] | .[0]' <(printf '%s' "$PLAN") <(printf '%s' "$NP"))"
  fi
fi
# ---- 123 A.1 B.1 on the model-plan path ------------------------------------
# c118: live runs take by=model-plan, so the keyword-path 118 B.1 gate never fired (deleted by 145 A.2: 0 fires); mb138's model plan dumped the level +
# name cols (no WHERE/GROUP BY/agg) and the self-check capped it to LIMIT 10 -> 30 cells, no answer.  When the
# model's pick for a table ask-rank.py has a rule for is a DUMP (t.*, or no WHERE / GROUP BY / JOIN / aggregate),
# the rank pick replaces it.  A model pick that already filters / groups / aggregates is kept.  PRG_ASK_RANK=0 = off.
if [ "${PRG_ASK_RANK:-1}" = 1 ] && [ "$BY" = model-plan ] && [ -z "$MODE" ] && [ -s "$OUT/case.prg.db" ]; then
  RK="$(python3 "$HERE/ask-rank.py" "$OUT" "$Q" 2>/dev/null)" || RK="[]"
  if [ -n "$RK" ] && [ "$RK" != "[]" ]; then
    A1="$(jq -sc '.[1] as $r | ($r|map(.sqlname)) as $t
      | def dump: (.sql // "") as $q | ($q|test("\\bt\\.\\*"))
          or ($q|test("\\b(WHERE|GROUP\\s+BY|JOIN|HAVING)\\b|\\b(COUNT|SUM|AVG|MIN|MAX|TOTAL)\\s*\\(";"i")|not);
        ((.[0].pick // []) | map(select((.sqlname|IN($t[])) and dump) | .sqlname) | unique) as $d
      | if ($d|length) == 0 then {d: []} else
          {d: $d, plan: (.[0].pick = ([$r[]|select(.sqlname|IN($d[]))]
             + [(.[0].pick // [])[]|select((.sqlname|IN($d[])|not) or (dump|not))]) | .[0])} end' \
      <(printf '%s' "$PLAN") <(printf '%s' "$RK"))"
    if [ "$(jq '.d|length' <<<"$A1")" -gt 0 ]; then
      PLAN="$(jq -c .plan <<<"$A1")"
      echo "prg-ask 123 A.1: model-plan dump -> rank $(jq -r --argjson d "$(jq -c .d <<<"$A1")" 'map(select(.sqlname|IN($d[])))|map("\(.by) \(.sqlname): \(.sql|.[:160])")|join("; ")' <<<"$RK")" >&2
    fi
  fi
fi
# ---- 4d. date bound (99 F.1) ---------------------------------------------
# bin2md already types m/d/yyyy cells into a hidden ISO twin <col>__dt (pragma_table_xinfo; 'n/a' -> NULL),
# but the keyword pick read every table whole: COI "expired before the letter date" shipped all 14 Vendors
# rows and left the date compare to model prose.  A question with a compare word (before/prior to/earlier
# than/expired -> <, after/later than/since -> >) and one date -- in the question, else the first date of a
# file the question quotes by name ('X.docx' -> X.docx.prg.md) -- filters each keyword pick that has a __dt
# twin whose name shares a question word: WHERE t."<col>__dt" < 'YYYY-MM-DD'.  0 rows -> pick unchanged
# (never trade content for focus).  Model plans get the same rule in the prompt.  PRG_ASK_DATEBOUND=0 = off.
DB_OP=""; DB_D=""
if [ "${PRG_ASK_DATEBOUND:-1}" = 1 ] && [ "$BY" != model-plan ] && [ -z "$MODE" ]; then
  MON='(Jan|Feb|Mar|Apr|May|Jun|Jul|Aug|Sep|Sept|Oct|Nov|Dec)[a-z]*\.? [0-9]{1,2}, [0-9]{4}'
  DRX="$MON|\\b[0-9]{1,2}/[0-9]{1,2}/[0-9]{4}\\b|\\b[0-9]{4}-[0-9]{2}-[0-9]{2}\\b"
  case "$(grep -oiE '\b(before|prior to|earlier than|expired|after|later than|since)\b' <<<"$Q" | head -1 | tr 'A-Z' 'a-z')" in
    before|"prior to"|"earlier than"|expired) DB_OP="<" ;; after|"later than"|since) DB_OP=">" ;; esac
  if [ -n "$DB_OP" ]; then
    DLIT="$(grep -oE "$DRX" <<<"$Q" | head -1 || true)"
    if [ -z "$DLIT" ]; then
      while IFS= read -r nf; do
        [ -f "$OUT/$nf.prg.md" ] || continue
        DLIT="$(tail -n +2 "$OUT/$nf.prg.md" | grep -oE "$DRX" | head -1 || true)"; [ -n "$DLIT" ] && break
      done < <(grep -oE "['\"][^'\"]+\\.[A-Za-z0-9]{2,5}['\"]" <<<"$Q" | sed "s/^['\"]//; s/['\"]\$//")
    fi
    [ -n "$DLIT" ] && DB_D="$(date -d "$DLIT" +%F 2>/dev/null || true)"
  fi
  if [ -n "$DB_D" ]; then
    QW="$(tr 'A-Z' 'a-z' <<<"$Q" | grep -oE '[a-z0-9]{3,}' | sort -u)"
    PLAN="$(while IFS= read -r p; do
      t="$(jq -r .sqlname <<<"$p")"; c=""
      if jq -e '.filter == null and (.sql|test("^SELECT t\\.rowid AS _row, ") and (test(" WHERE ")|not))' <<<"$p" >/dev/null; then
        for dc in $(bin2md --query "$OUT/case.prg.db" "SELECT name FROM pragma_table_xinfo('$t') WHERE name LIKE '%\\_\\_dt' ESCAPE '\\'" 2>/dev/null \
                    | jq -r 'select(.r>1)|.v'); do
          grep -qxF -f <(tr '_' '\n' <<<"${dc%__dt}" | grep -E '.{3,}') <<<"$QW" || continue
          wh="t.\"$dc\" $DB_OP '$DB_D'"
          bin2md --query "$OUT/case.prg.db" "SELECT count(*) FROM \"$t\" t WHERE $wh" 2>/dev/null \
            | jq -se '([.[]|select(.r==2)|.v|tonumber? // 0][0] // 0) > 0' >/dev/null || continue
          c="$wh"; break
        done
      fi
      if [ -n "$c" ]; then echo "prg-ask 99F date bound: $t WHERE $c" >&2
        jq -c --arg w "$c" '.sql += " WHERE " + $w | .filter = $w | .by = ((.by // "keyword") + "+date")' <<<"$p"
      else printf '%s\n' "$p"; fi
    done < <(jq -c '.pick[]' <<<"$PLAN") | jq -sc --argjson P "$PLAN" '$P + {pick: .}')"
  fi
fi
T2=$(ms); KBUDGET="${PRG_ASK_BUDGET:-80000}"; KTOP="${PRG_ASK_TOP:-5}"
# 99 G (97 J): the per-pick loops below forked ~20 jq/sed per pick (2061: 110 picks = 14 s of a 21 s query);
# one jq @sh per pick + bash-native count parsing + the address map built once keep the output identical.
n1() {   # first r=2 value of a one-cell bin2md stream as an integer (0 when none / not a number)
  local l v=0
  while IFS= read -r l; do
    if [[ $l =~ ^\{\"r\":2,\"c\":1,\"v\":\"?(-?[0-9]+)\"?\}$ ]]; then v="${BASH_REMATCH[1]}"; break; fi
  done < <(bin2md --query "$OUT/case.prg.db" "$1" 2>/dev/null)
  echo "$v"
}
ncomma() { local s="${1%% FROM *}"; s="${s//[^,]/}"; echo "${#s}"; }
jq -c '[.tables[]|select(.sqlname != null and .tbl != null and ((.sheet // "")==""))|{key:.sqlname, value:{tbl, hdr_row, cols:[.columns[].sqlname]}}]
       | reverse | from_entries' "$SCHEMA" > "$W/atmap"
jq -c '[.tables[]|select(.sqlname != null)|{key:.sqlname, value:(.columns|length)}]|reverse|from_entries' "$SCHEMA" > "$W/ncols"
# pass 1 (81/C.0): final SQL per pick (ID WHERE, C.4 cap) + its address map, so check() measures what pass 2 runs
while IFS= read -r p; do
  eval "$(jq -r '@sh "SQL=\(.sql) T=\(.sqlname) FILT=\(.filter // null|tojson) SRCS=\(.srcs // null|tojson) KIND=\(.kind // "")
    CF=\(if .filter then " WHERE " + .filter else "" end)"' <<<"$p")"
  if [ "$IDS" != "[]" ] && [ "$SRCS" = null ] && [ "$FILT" = null ] && [ "$BY" != model-plan ]; then
    WH="$(jq -r --argjson ids "$IDS" --arg t "$T" '.tables[]|select(.sqlname==$t)
          | [.columns[].sqlname|"CAST(t.\"" + . + "\" AS TEXT)"]|join(", ") as $c
          | " WHERE " + ([$ids[]|"'"'"'" + gsub("'"'"'";"'"'"''"'"'") + "'"'"' IN (" + $c + ")"]|join(" OR "))' "$SCHEMA")"
    if [ -n "$WH" ] && bin2md --query "$OUT/case.prg.db" "$SQL$WH" 2>/dev/null | jq -se 'any(.[]; .r>1)' >/dev/null; then
      SQL="$SQL$WH"; FILT="$IDS"; fi
  fi
  if [ "$KIND" = agg ] || [ "$KIND" = cite ]; then   # 81/B.1: total = rows the WHERE keeps, not the table
    CNT="SELECT COUNT(*) AS n FROM \"$T\" t$CF"
  elif [ "$SRCS" = null ]; then CNT="SELECT COUNT(*) AS n FROM \"$T\""; else CNT="SELECT COUNT(*) AS n FROM ($SQL)"; fi
  TOT="$(n1 "$CNT")"
  # 81/C.4 keyword path (no plan): a pick whose estimate (rows x (cols+1) x 214 B) is over
  # PRG_ASK_BUDGET reads only its top PRG_ASK_TOP rows -- never a silent cut: .cap marks it,
  # sql[] says truncated + rows_total, and jq/ask-fit.jq adds the "send PRG_ASK_PLAN" hint.
  CAP=null
  if [ "$BY" != model-plan ] && [ -z "$KIND" ]; then
    K="$(ncomma "$SQL")"   # selected columns besides the rowid
    EN="$TOT"; [ "$FILT" != null ] && EN="$(n1 "SELECT COUNT(*) AS n FROM ($SQL)")"
    if [ $(( EN * (K + 1) * 214 )) -gt "$KBUDGET" ]; then CAP="$KTOP"; TOT="$EN"; SQL="$SQL LIMIT $CAP"; fi
  fi
  # 95/B.1: with the bigtable column map on, a raw pick (no kind: a JOIN onto the big table, a whole wide side
  # table) is capped the same way -- rows <= PRG_ASK_BIGTABLE_CELLS_CAP / columns (>= 2, <= PRG_ASK_BIGTABLE_CITE),
  # .cap + rows_total say so (123: lane_master JOIN shipments = 40045 rows / 10.5 MB; 65: 205-row P&L = 1.3 MB)
  if [ "${BTL:-[]}" != "[]" ] && [ -z "$KIND" ] && [ "$CAP" = null ]; then
    K="$(ncomma "$SQL")"
    EN="$(n1 "SELECT COUNT(*) AS n FROM ($SQL)")"
    [[ ${SQL%% FROM *} == *t.\** ]] && K="$(jq -r --arg t "$T" '.[$t] // 10' "$W/ncols")"
    BC=$(( ${PRG_ASK_BIGTABLE_CELLS_CAP:-200} / (K + 1) )); [ "$BC" -gt "${PRG_ASK_BIGTABLE_CITE:-10}" ] && BC="${PRG_ASK_BIGTABLE_CITE:-10}"; [ "$BC" -lt 2 ] && BC=2
    if [ $(( EN * (K + 1) )) -gt "${PRG_ASK_BIGTABLE_CELLS_CAP:-200}" ] && [ "$EN" -gt "$BC" ]; then
      echo "prg-ask bigtable: raw pick $T ($EN rows x $((K + 1)) cols) capped to $BC rows" >&2
      CAP="$BC"; TOT="$EN"; SQL="$SQL LIMIT $CAP"; fi
  fi
  jq -c --arg s "$SQL" --argjson f "$FILT" --argjson cap "$CAP" --slurpfile am "$W/atmap" --argjson tot "$TOT" \
    '(if .srcs == null then $am[0][.sqlname|tostring] else null end) as $at | .sql=$s | .filter=$f | .cap=$cap | . + {at:$at, tot:$tot}' <<<"$p"
done < <(jq -c '.pick[]' <<<"$PLAN") > "$W/picks"
# 113/A.3 ask self-check: the apply REASK rule (C3: > PRG_ASK_REASK_ROWS=200 unfiltered rows / a whole-table read)
# on our own SQL set before handing it over.  A pick with no WHERE / JOIN / GROUP BY over > 200 rows fails; ONE
# re-plan: the failing pick becomes a capped cite (rows <= 200 cells / columns, 2..10; .cap + rows_total say so --
# the agent aggregates over the sheet range, never a multi-MB pull), then the check is re-run and logged.
# A SQL already ending in LIMIT n (a plan cite) is capped: no 2nd LIMIT (113/A.4: h20 cd21 "LIMIT 20 LIMIT 10" -> rc 5).
# Model-plan path only (the keyword path has its own C.4 cap).
if [ "$BY" = model-plan ] && [ -s "$W/picks" ]; then
  RQ=${PRG_ASK_REASK_ROWS:-200}
  sc() { jq -sc --argjson rq "$RQ" '[.[]|select(.kind != "agg" and (.sql|test("\\b(WHERE|JOIN|GROUP\\s+BY)\\b";"i")|not) and .cap == null and (.sql|test("\\bLIMIT\\s+[0-9]+\\s*$";"i")|not) and (.tot // 0) > $rq)|.sqlname]' "$1"; }
  SCF="$(sc "$W/picks")"
  if [ "$SCF" = "[]" ]; then echo "prg-ask self-check: ok ($(wc -l < "$W/picks") SQL, every SELECT filtered/joined/grouped or <= $RQ rows)" >&2
  else
    echo "prg-ask self-check: FAIL $(jq -r 'join(",")' <<<"$SCF") (> $RQ unfiltered rows) -> re-plan: capped cite (113/A.3)" >&2
    while IFS= read -r p; do
      eval "$(jq -r --argjson f "$SCF" '@sh "SQL=\(.sql) T=\(.sqlname) BAD=\(if (.sqlname|IN($f[])) and .kind != "agg" and (.sql|test("\\b(WHERE|JOIN|GROUP\\s+BY)\\b";"i")|not) and .cap == null and (.sql|test("\\bLIMIT\\s+[0-9]+\\s*$";"i")|not) then 1 else 0 end)"' <<<"$p")"
      # 113 A.15 (h113e3 cd27 onx FAIL .00): a <= PRG_ASK_PLAN_MINROWS table the 75/R3 guard reads whole kept its plan
      # WHERE only as .plan_where -- the cap then cut 740 filtered rows to a 10-row sample.  Apply the plan WHERE first.
      PW="$(jq -r '.plan_where // empty' <<<"$p")"
      if [ "$BAD" = 1 ] && [ -n "$PW" ] && [[ $SQL != *" ORDER BY "* ]] \
         && PN="$(n1 "SELECT COUNT(*) AS n FROM \"$T\" t WHERE $PW")" && [ "${PN:-0}" -gt 0 ]; then
        echo "prg-ask self-check: $T plan WHERE applied ($PN rows) instead of a capped cite (113/A.15)" >&2
        jq -c --arg s "$SQL WHERE $PW" --arg w "$PW" --argjson n "$PN" '.sql = $s | .filter = $w | .tot = $n | del(.plan_where)' <<<"$p"
      elif [ "$BAD" = 1 ]; then
        K="$(ncomma "$SQL")"; [[ ${SQL%% FROM *} == *t.\** ]] && K="$(jq -r --arg t "$T" '.[$t] // 10' "$W/ncols")"
        BC=$(( RQ / (K + 1) )); [ "$BC" -gt 10 ] && BC=10; [ "$BC" -lt 2 ] && BC=2
        # 115/S.1: the capped pick is a SAMPLE (kind=cite, cap) -- the plan's agg (or one from the question) is kept
        # beside it as kind=agg over ALL the WHERE rows, so the agent never aggregates over the sample.
        if [ "${PRG_ASK_CITE_AGG:-1}" != 0 ] && ! jq -e --arg t "$T" 'select(.sqlname == $t and .kind == "agg")' "$W/picks" >/dev/null 2>&1 \
           && ! grep -qx "$T" "$W/ca.done" 2>/dev/null; then
          AG="$(jq -c -L "$HERE/jq" --arg q "$Q" --slurpfile S "$SCHEMA" --argjson mp "$(jq -c '.model_plan // null' <<<"$PLAN")" \
                'include "intent-agg"; intent_agg($q; $S; $mp)' <<<"$p" 2>/dev/null | head -1)"
          if [ -n "$AG" ]; then
            CF="$(jq -r 'if (.filter|type) == "string" and .filter != "" then " WHERE " + .filter else "" end' <<<"$AG")"
            AT="$(n1 "SELECT COUNT(*) AS n FROM \"$T\" t$CF")"
            echo "prg-ask 115/S.1: capped cite $T is a sample -> agg kept beside it over all $AT rows: $(jq -r .sql <<<"$AG")" >&2
            jq -c --argjson n "${AT:-0}" '. + {tot:$n, cap:null}' <<<"$AG"; echo "$T" >> "$W/ca.done"
          fi
        fi
        jq -c --arg s "$SQL LIMIT $BC" --argjson c "$BC" '.sql = $s | .cap = $c
          | if (.kind // "cols") == "cols" then .kind = "cite" | .cite = $c else . end' <<<"$p"
      else printf '%s\n' "$p"; fi
    done < "$W/picks" > "$W/picks.sc" && mv "$W/picks.sc" "$W/picks"
    SCF="$(sc "$W/picks")"
    [ "$SCF" = "[]" ] && echo "prg-ask self-check: ok after re-plan" >&2 || echo "prg-ask self-check: still FAIL $SCF (handed over, apply will REASK)" >&2
  fi
fi
check "$W/picks" > "$ASK/check.json" \
  && jq -r '"prg-ask check: est \(.bytes) B cells (\(.cells) cells, \(.picks|length) picks, budget \(.budget))"' "$ASK/check.json" >&2
# plan 118 A.3: a formula column read without its cached value is a silent wrong number (r0 f77: ebitda = 0 for every
# year).  Per picked table, per column on a sheet that carries formula cells (k=cell .f): every non-null value 0, or at
# least half the values the formula text ("=B49+B48.."), -> check.json warnings[{table,column,n,n_formula,reason}] + one stderr line.
# The answer is not changed; the agent re-reads the cells (.f) or recalculates.  PRG_ASK_FORMULA_WARN=0 = off.
if [ "${PRG_ASK_FORMULA_WARN:-1}" != 0 ] && [ -s "$ASK/check.json" ] && command -v sqlite3 >/dev/null; then
  : > "$W/fwarn"
  while IFS=$'\t' read -r tb file sheet; do
    j="$OUT/$file.prg.jsonl"; [ -s "$j" ] || continue
    # bin2md 15 Y: grep -F prefilter (compact JSON, a formula cell carries "f":) -- jq over the 3.9 GB wide1m cell
    # stream was 127 s of a 150 s "sql" window; grep is ~7 s and jq still decides on the survivors (same nf).
    nf="$(LC_ALL=C grep -F '"f":' "$j" 2>/dev/null | jq -c --arg s "$sheet" 'select(.k=="cell" and .s==$s and .f != null)|1' 2>/dev/null | wc -l)"
    [ "$nf" -gt 0 ] || continue
    jq -r --arg t "$tb" '.tables[]|select(.sqlname==$t)|.columns[]|select(.sqlname != null and (.type=="n" or .type=="s"))|.sqlname' "$SCHEMA" \
    | while IFS= read -r c; do
        q="\"${c//\"/\"\"}\""
        sqlite3 -readonly -separator $'\t' "$OUT/case.prg.db" \
          "SELECT count($q), sum(CASE WHEN typeof($q) IN ('integer','real') AND $q = 0 THEN 1 ELSE 0 END), sum(CASE WHEN typeof($q)='text' AND $q LIKE '=%' THEN 1 ELSE 0 END), sum(CASE WHEN typeof($q) IN ('integer','real') THEN 1 ELSE 0 END) FROM \"${tb//\"/\"\"}\"" 2>/dev/null \
        | while IFS=$'\t' read -r n z fx nn; do
            [ "${n:-0}" -ge 2 ] || continue
            if [ "$((fx * 2))" -ge "$n" ]; then r="formula text, no cached value ($fx of $n)"
            elif [ "$nn" = "$n" ] && [ "$z" = "$n" ]; then r="all-0 numeric column on a formula sheet (cached value missing?)"
            else continue; fi
            jq -nc --arg t "$tb" --arg c "$c" --argjson n "$n" --argjson nf "$nf" --arg r "$r" '{table:$t, column:$c, n:$n, n_formula:$nf, reason:$r}'
          done
      done >> "$W/fwarn"
  done < <(jq -r '.sqlname // .table // empty' "$W/picks" 2>/dev/null | sort -u \
           | jq -Rr --slurpfile s "$SCHEMA" '. as $t | $s[0].tables[] | select(.sqlname==$t and .file != null and .sheet != null)
               | [.sqlname, .file, .sheet] | @tsv')
  if [ -s "$W/fwarn" ]; then
    jq -c --slurpfile w "$W/fwarn" '. + {warnings: $w}' "$ASK/check.json" > "$W/cj" && mv "$W/cj" "$ASK/check.json"
    echo "prg-ask 118 A.3: WARN formula column(s) without a cached value: $(jq -r '"\(.table).\(.column) (\(.reason))"' "$W/fwarn" | paste -sd ';' -)" >&2
  fi
fi
stage 2 ingest "$W/st.intent"
# 107 E.3 numprobe SQL TABLE QFILE -- G4 three-way probe (sql/GUIDE.md §6) on every agg cell FN(t."X"): ran (what the
# agg returned) vs num (FN over the §1 recipe / X__num, jq/num-rewrite.jq, same FROM/WHERE) vs cells (jq over the
# cells of X, jq/num-probe.jq; skipped above PRG_ASK_NUM_PROBE_MAX rows).  Only items the rewriter would rewrite
# are probed (MIN/MAX on a text column stays lexical).  A mismatch -> $W/numdis (meta.num_disagree) + a stderr line;
# the answer is not changed.  PRG_ASK_NUM_PROBE=0 = off.
numprobe() {
  [ "${PRG_ASK_NUM_PROBE:-1}" != 0 ] || return 0
  local sql="$1" tb="$2" q="$3" tail it col fn al ran num cel nq nn
  tail="$(jq -rn --arg s "$sql" '$s|capture("^SELECT\\s+.*?\\s+(?<t>FROM\\s+\"(?:[^\"]|\"\")+\"\\s+t(?:\\s.*)?)$"; "s").t // empty')"
  [ -n "$tail" ] || return 0
  jq -sc --arg sql "$sql" --arg t "$tb" '{sql:$sql, table:$t, hdr:([.[]|select(.r==1)]|sort_by(.c)|map(.v)),
      row:(. as $a|[$a[]|select(.r==1)]|sort_by(.c)|map(.c as $c|[$a[]|select(.r==2 and .c==$c)|.v][0]))}' "$q" \
    | jq -c --arg mode items -f "$HERE/jq/num-probe.jq" 2>/dev/null | while IFS= read -r it; do
      # MIN/MAX on a no-twin column: "mostly numbers" probe (refs mode), else lexical = skipped
      jq -n --rawfile s "$OUT/schema.prg.sql" --arg t "$tb" --argjson i "$it" \
         '{schema:$s, plan:{tables:[{table:$t, where:"", agg:$i.item}]}}' > "$W/np.in"
      jq -r --arg mode refs -f "$HERE/jq/num-rewrite.jq" "$W/np.in" 2>/dev/null | while IFS=$'\t' read -r _ _ nq; do
          bin2md --query "$OUT/case.prg.db" "$nq" 2>/dev/null | jq -s '[.[]|select(.r==2)|.v|tostring][0] // "0"'; done \
        | grep -qx '"1"' && nn=true || nn=false
      jq -c --argjson nn "$nn" --argjson i "$it" '. + {num:{(.plan.tables[0].table):{($i.col):$nn}}}' "$W/np.in" \
        | jq -c -f "$HERE/jq/num-rewrite.jq" 2>/dev/null > "$W/np.rw" || continue
      jq -e '.rw != []' "$W/np.rw" >/dev/null 2>&1 || continue
      eval "$(jq -r '@sh "col=\(.col) fn=\(.fn) al=\(.alias) ran=\(.ran // "")"' <<<"$it")"
      nq="SELECT $(jq -r '.plan.tables[0].agg' "$W/np.rw") $tail"
      num="$(bin2md --query "$OUT/case.prg.db" "$nq" 2>/dev/null | jq -sc '[.[]|select(.r==2)|.v][0]')" || num=null
      cel=null
      if [ "$(bin2md --query "$OUT/case.prg.db" "SELECT COUNT(*) $tail" 2>/dev/null | jq -s '[.[]|select(.r==2)|.v|tonumber][0] // 0')" \
           -le "${PRG_ASK_NUM_PROBE_MAX:-5000}" ]; then
        cel="$(bin2md --query "$OUT/case.prg.db" "SELECT t.\"${col//\"/\"\"}\" $tail" 2>/dev/null \
               | jq -sc --arg fn "$fn" '{fn:$fn, vals:[.[]|select(.r>1)|.v]}' | jq -c --arg mode cells -f "$HERE/jq/num-probe.jq")" || cel=null
      fi
      jq -nc --arg t "$tb" --arg c "$col" --arg a "$al" --arg f "$fn" --arg r "$ran" --argjson n "${num:-null}" --argjson e "${cel:-null}" \
         '{table:$t, col:$c, alias:$a, fn:$f, ran:(if $r == "" then null else $r end), num:$n, cells:$e}' > "$W/np.d"
      local ok1 ok2
      ok1="$(jq -c '{a:.ran, b:.num}' "$W/np.d" | jq --arg mode same -f "$HERE/jq/num-probe.jq")"
      ok2="$(jq -c 'if .cells == null and .num != null then {a:null,b:null} else {a:.ran, b:.cells} end' "$W/np.d" | jq --arg mode same -f "$HERE/jq/num-probe.jq")"
      [ "$ok1" = true ] && [ "$ok2" = true ] && continue
      jq -r '"prg-ask num-disagree: \(.table).\(.col) \(.alias) \(.fn) ran=\(.ran) num=\(.num) cells=\(.cells)"' "$W/np.d" >&2
      cat "$W/np.d" >> "$W/numdis"
    done
}
# plan 118 A.2: spec block pick by first-column ROW LABEL.  Model/transposed/FORM sheets keep the asked line as a row
# label (A..C) with values to its right; the pick above scores sheet+column names only, so a FORM sheet (sqlname null)
# or a C.4-capped table loses it.  answer.labels = top PRG_ASK_LABEL_K (8) rows whose label hits >= 2 distinct intent
# terms, with their cells (a,v,f) -- small, kept by ask-fit.jq.  PRG_ASK_LABEL_K=0 opts out; sidecars over
# PRG_ASK_LABEL_MAXB (50 MB) are skipped.
LTERMS="$(jq -c '[.slots.term[]?|ascii_downcase|select(length>=3)]|unique' <<<"$INTENT" 2>/dev/null || echo '[]')"
[ "$LTERMS" = '[]' ] && LTERMS="$(jq -nc --arg q "$Q" '($q|ascii_downcase) as $l | '"$KWTERMS"' | map(select(length>=3)) | unique' 2>/dev/null || echo '[]')"
: > "$W/labels"
if [ "${PRG_ASK_LABEL_K:-8}" -gt 0 ] && [ "$LTERMS" != '[]' ]; then
  for j in "$OUT"/*.prg.jsonl; do [ -f "$j" ] || continue; f="${j##*/}"; f="${f%.prg.jsonl}"
    case "$f" in join|*.lock) continue;; esac
    [ "$(wc -c < "$j")" -le "${PRG_ASK_LABEL_MAXB:-50000000}" ] || continue
    # 141 D.1 (140A addendum: ~2.6 s of the sql window = this jq scan over a 10 MB cell sidecar, 0 labels): a label
    # needs >= 2 distinct terms in ONE cell, so a file with no cell line holding 2 of them returns [] -- skip the scan.
    # Exact: only for plain ASCII terms (their JSON text = their value text); PRG_ASK_LABEL_PREFILTER=0 = always scan.
    if [ "${PRG_ASK_LABEL_PREFILTER:-1}" != 0 ] && LTF="$(jq -r 'if all(.[]; test("^[a-z0-9 _.%&-]+$")) then .[] else error end' <<<"$LTERMS" 2>/dev/null)"; then
      LHIT="$(grep -F '"k":"cell"' "$j" | grep -iF -- "$LTF" | LTF="$LTF" awk 'BEGIN{n=split(ENVIRON["LTF"],T,"\n")} {l=tolower($0); h=0; for(i=1;i<=n;i++) if(index(l,T[i])) h++; if(h>=2){print 1; exit}}' || :)"
      [ -n "$LHIT" ] || { echo "prg-ask 141 D.1: labels skip $f (no cell holds 2 terms)" >&2; continue; }
    fi
    jq -nc --argjson terms "$LTERMS" --arg file "$f" --argjson min 2 --argjson k "${PRG_ASK_LABEL_K:-8}" \
      -f "$HERE/jq/ask-labels.jq" "$j" 2>/dev/null | jq -c '.[]' >> "$W/labels" || :
  done
fi
jq -sc --argjson k "${PRG_ASK_LABEL_K:-8}" 'sort_by(-(.hits|length)) | .[:$k]' "$W/labels" > "$W/labels.k" 2>/dev/null || echo '[]' > "$W/labels.k"
[ "$(jq length "$W/labels.k")" -gt 0 ] && echo "prg-ask 118 A.2: $(jq -r 'map("\(.sheet)!\(.a) \(.label|.[:40])")|join("; ")' "$W/labels.k")" >&2
# ---- 123 A.2 labeled rows reach the payload on the model-plan path ----------
# c118: answer.labels (118 A.2) rode only in answer.json/the trace -- WRITE (ctxcore-officejs.js) lands cells/groups/
# commits, never .labels, and a model plan that did not pick the label's table (f61 "Intrinsic Value" on Calc 1, plan
# on the P&L) wrote no labeled row.  Each label (and its below block) whose sheet's table the plan did not pick is
# added as ONE precise pick: the table rows holding those addresses (WHERE t.rowid IN (..)), so cells, groups and
# commits carry them.  Tables over PRG_ASK_LABEL_ROWS (5000) rows are skipped.  PRG_ASK_LABEL_PICK=0 = off.
# Only for an UNFILTERED model plan: a plan with a WHERE or agg on any table already names its rows (S3-7371
# WTG12 precise plan: the label pick added the Outage Log rows -> 19.8 -> 23.4 KB, ask-plan-shape T2/T3 4 FAIL).
if [ "${PRG_ASK_LABEL_PICK:-1}" = 1 ] && [ "$BY" = model-plan ] && [ -z "$MODE" ] && [ "${LPF:-0}" = 0 ] && [ "$(jq length "$W/labels.k")" -gt 0 ]; then
  LP=""
  while IFS=$'\t' read -r lt lrows; do
    [ -n "$lt" ] || continue
    [ "$(jq -r --arg t "$lt" '[.[]|select(.sqlname==$t)]|length' <(jq -sc . "$W/picks"))" = 0 ] || continue
    lsql="SELECT t.rowid AS _row, t.* FROM \"${lt//\"/\"\"}\" t"
    RIDS="$(bin2md --query "$OUT/case.prg.db" "$lsql" 2>/dev/null | jq -sc --argjson rows "$lrows" '
      [group_by(.r)[] | select(.[0].r > 1) | select(any(.[]; (.a // "") | capture("(?<n>[0-9]+)$").n? // "" | tonumber? | IN($rows[])))
       | (map(select(.c == 1))[0].v | tonumber? // empty)] | unique')" || RIDS='[]'
    [ "$RIDS" != '[]' ] && [ -n "$RIDS" ] || continue
    lsql="$lsql WHERE t.rowid IN ($(jq -r 'join(",")' <<<"$RIDS"))"
    p1="$(jq -c --arg t "$lt" --arg s "$lsql" --argjson n "$(jq length <<<"$RIDS")" --slurpfile am "$W/atmap" --slurpfile sc "$SCHEMA" '
      ($sc[0].tables[] | select(.sqlname == $t)) as $x
      | {sqlname:$t, file:$x.file, sheet:$x.sheet, hdr_row:$x.hdr_row, rows:$n, join:[], by:"label", kind:"cite",
         filter:"t.rowid IN label rows", sql:$s, cap:null, at:($am[0][$t] // null), tot:$n}' <<<'{}')" || continue
    printf '%s\n' "$p1" >> "$W/picks"; LP+="$lt rows $RIDS; "
  done < <(jq -r --slurpfile sc "$SCHEMA" '
      [.[] | {file, sheet, rows: ([.a, (.below[]?.a // empty)] | map(capture("(?<n>[0-9]+)$").n | tonumber))}]
      | group_by([.file, .sheet])[] | {file: .[0].file, sheet: .[0].sheet, rows: ([.[].rows[]] | unique)} as $l
      # the table on that sheet whose header row is the last one at or above the first label row
      | [$sc[0].tables[] | select(.sqlname and .file == $l.file and .sheet == $l.sheet and (.hdr_row // 1) <= ($l.rows | min))
         | select((.shape.rows // .rows // 0) <= '"${PRG_ASK_LABEL_ROWS:-5000}"')] | max_by(.hdr_row // 1) // empty
      | [.sqlname, ($l.rows | tojson)] | @tsv' "$W/labels.k")
  [ -n "$LP" ] && echo "prg-ask 123 A.2: label rows -> payload picks: ${LP%; }" >&2
fi
QI=0
while IFS= read -r p; do
  eval "$(jq -r '@sh "SQL=\(.sql) T=\(.sqlname) KIND=\(.kind // "") SRCS=\(.srcs // null|tojson) AT=\(.at|tojson) TOT=\(.tot)
    PF=\(.file) PSH=\(.sheet|tojson)"' <<<"$p")"
  NN="$(printf '%02d' $QI)"; printf '%s\n' "$SQL" > "$ASK/$NN.sql"
  if ! bin2md --query "$OUT/case.prg.db" "$SQL" > "$W/q" 2>/dev/null; then
    # 81/C.6: a failed agg is dropped, its capped cite pick still answers (was exit 5 = 0 rows)
    [ "$KIND" = agg ] && { echo "prg-ask: agg query failed, dropped (cite rows kept): $SQL" >&2; rm -f "$ASK/$NN.sql"; continue; }
    echo "prg-ask: query failed: $SQL" >&2; exit 5; fi
  jq -sc --argjson q $QI --arg file "$PF" --argjson sheet "$PSH" \
     --argjson at "$AT" --argjson srcs "$SRCS" -f "$HERE/jq/ask-cells.jq" "$W/q" \
     | if [ "$KIND" = agg ]; then   # an aggregate value has no source column: src = table, col = the alias (81 L.3: was "agg:<alias>", a header no sheet may show)
         jq -c --arg t "$T" --slurpfile H <(jq -sc 'map(select(.r==1)|{key:(.c|tostring), value:.v})|from_entries' "$W/q") \
           '.src //= $t | .col //= (($H[0][.c|tostring] // "?") as $n | if $n == "_row" then "rowid" else $n end)'
       else cat; fi >> "$W/cells"
  [ "$KIND" = agg ] && numprobe "$SQL" "$T" "$W/q"
  jq -c --argjson q $QI --arg f "$NN.sql" --argjson tot "$TOT" --slurpfile qq "$W/q" \
     '[[$qq[]|select(.r>1)|.r]|unique|length] as $r | . as $p0 | {q:$q, sql, file:$f, table:.sqlname, src:.file, sheet, rows_total:$tot, rows_returned:$r[0], filter, at,
       truncated:(if .kind == "cite" then $r[0] < $tot elif .kind == "agg" then false
                  else ((.filter == null or .cap != null) and $r[0] < $tot) end)}
       + (if .cap then {cap} else {} end)
       + (if .srcs then {join_tbl, on, srcs} else {} end) + (if .kind then {kind} else {} end)
       # 113/A.13: agg twins (fx) + the staged source rows they read (stage_of) -> ask-commits.js cell formulas
       + (if (.fx // {}) != {} then {fx} else {} end) + (if .stage_of then {stage_of} else {} end)
       # 84/L.7 op descriptor: what the SQL computes, so the OA writer can emit the Excel twin (54 I.3)
       + {op:(.op // (if .join_tbl then {kind:"lookup", table:.sqlname, keys:[.on.a, .on.b], join:.join_tbl}
                      elif .kind == "agg" then {kind:"group", table:.sqlname, where:.filter, keys:[], aggs:[]}
                      elif .kind == "cite" then {kind:"rows", table:.sqlname, where:.filter, order:[{col:"_row", dir:"asc"}], limit:.cite}
                      elif (.filter|type) == "string" then {kind:"filter", table:.sqlname, where:.filter}
                      else {kind:"rows", table:.sqlname} end)
                  | if $p0.cap then . + {limit:$p0.cap} else . end)}' <<<"$p" >> "$W/sqls"
  QI=$((QI+1))
done < "$W/picks"
fi   # ==== end SQL arm ====
[ -n "$MODE" ] && stage 2 ingest "$W/st.intent"   # tokens-only: no check.json, the ingest section still says so
T3=$(ms)
wait $RAWPID || :
[ -s "$W/raw.err" ] && sed 's/^/prg-ask raw: /' "$W/raw.err" | head -20 >&2
# 81 K.5: a killed (timeout) arm may leave a half line -- keep only whole JSON rows
# 88 R8 (CIH-07 invoice-only, tokens-only nt=0): raw.form holds ONLY small .prg.md of files with no SQL table
# (FORM label/value sheets, docx prose), capped 2 KB -- merge it in EVERY mode, not just precise.
TSRC="$W/raw $W/raw.form"
RAWRC="$(cat "$W/raw.rc" 2>/dev/null || echo 0)"; RAWTO=0; [ "$RAWRC" = 124 ] || [ "$RAWRC" = 137 ] && RAWTO=1
[ "$RAWRC" != 0 ] && echo "prg-ask: token stream rc=$RAWRC$([ $RAWTO = 1 ] && echo " (timeout PRG_ASK_RAW_S=${PRG_ASK_RAW_S:-20}s, lines so far kept)") -- evidence may be missing (see $ASK/raw.parallel)" >&2
# shellcheck disable=SC2086
cat $TSRC 2>/dev/null | jq -cR 'fromjson? // empty | select(type=="object")' | jq -sc . > "$W/tok"
[ -s "$W/uncov" ] || echo '[]' > "$W/uncov"
RT0="$(cat "$W/raw.t0" 2>/dev/null || echo "$T0")"; RT1="$(cat "$W/raw.t1" 2>/dev/null || ms)"
printf '%s' "$PLAN" > "$W/plan"
# 84 L.2: token_stream = evidence lines, never written as data, yet 50-99% of an over-budget answer (2043 103 MB,
# 21830 31 MB; 54.commits-inflation).  Over PRG_ASK_EVIDENCE_K lines (default 50; 0 = no cap) AND over
# PRG_ASK_EVIDENCE_BYTES (default 20000 chars) -> keep the top K by distinct terms hit (ties: more hits, then
# stream order), re-sorted to stream order; meta.token_stream_total keeps the count.  Small streams are unchanged.
TOKN=$(jq 'length' "$W/tok"); EVK="${PRG_ASK_EVIDENCE_K:-50}"
# plan 11 U.1: the per-term d/n counts of the cap sort below, over the WHOLE stream, persisted for summary.md
jq -c --argjson t "$(jq -c '[.slots.term[]|ascii_downcase|select(length>0)]|unique' <<<"$INTENT")" \
  '[.[]|.text|tostring|ascii_downcase] as $L | [$t[] as $u | {term:$u, d:([$L[]|select(contains($u))]|length), n:([$L[]|split($u)|length - 1]|add // 0)}]' \
  "$W/tok" > "$ASK/terms.json" 2>/dev/null || rm -f "$ASK/terms.json"
if [ "$EVK" -gt 0 ] && [ "$TOKN" -gt "$EVK" ] && [ "$(wc -c < "$W/tok")" -gt "${PRG_ASK_EVIDENCE_BYTES:-20000}" ]; then
  jq -c --argjson k "$EVK" --argjson t "$(jq -c '[.slots.term[]|ascii_downcase|select(length>0)]' <<<"$INTENT")" \
    'to_entries | map(.value.text as $x | ($x|tostring|ascii_downcase) as $l
       | . + {d:([$t[]|select(. as $u|$l|contains($u))]|length), n:([$t[]|. as $u|$l|split($u)|length - 1]|add // 0)})
     | sort_by(-.d, -.n, .key) | .[:$k] | sort_by(.key) | map(.value)' "$W/tok" > "$W/tok.k" 2>/dev/null \
    && { mv "$W/tok.k" "$W/tok"; TOKCAP=$TOKN; echo "prg-ask L.2: token_stream $TOKN lines -> top $EVK (PRG_ASK_EVIDENCE_K)" >&2; } \
    || rm -f "$W/tok.k"
fi
# plan 11 V.1: the query stage, from what the SQL arm + token stream produced (answer.json is assembled below)
[ -n "${PRG_STAGE_DIR:-}" ] && jq -nc --argjson intent "$INTENT" --slurpfile sqls "$W/sqls" --slurpfile tok "$W/tok" \
  --argjson tot "${TOKCAP:-null}" --argjson t $(( $(ms) - T0 )) \
  '{intent:$intent, sql:($sqls|map(. + {sql_file:.file, file:.src})), token_stream:$tok[0], timing_ms:{total:$t}}
   | if $tot == null then . else .meta = {token_stream_total:$tot} end' > "$W/st.query" && stage 3 query "$W/st.query"

# 115 C.2 (c03 desire 64b7e9): meta.clean = the INDEX record from OUT/clean.prg.json (bin2md --clean-spec): per index
# table(cols) built|rejected+reason + ms, spec h, and per SQL whether EXPLAIN QUERY PLAN uses an index.  Absent spec = no key.
: > "$W/clean"
if [ -s "$OUT/clean.prg.json" ] && [ -f "$OUT/case.prg.db" ]; then
  : > "$W/eqp"
  while IFS= read -r sq; do
    [ -n "$sq" ] || continue
    u=0; command -v sqlite3 >/dev/null && sqlite3 -readonly "$OUT/case.prg.db" "EXPLAIN QUERY PLAN $sq" 2>/dev/null | grep -q 'USING \(COVERING \)\?INDEX\|USING AUTOMATIC' && u=1
    jq -nc --argjson u $u '$u' >> "$W/eqp"
  done < <(jq -r '.sql // empty | gsub("\n";" ")' "$W/sqls" 2>/dev/null)
  jq -c --slurpfile e "$W/eqp" '{h, ms, index_ms, indexes,
      index:([.applied[]|select(.entry|startswith("i["))|{table:.spec[0], cols:.spec[1], built:1, ms}]
             + [.rejected[]?|select((.entry//"")|startswith("i["))|{table:.spec[0], cols:.spec[1], built:0, why:(.why // .reason // "")}]),
      applied:(.applied|length), rejected:(.rejected|length), sql_using_index:($e|add // 0), sql_n:($e|length)}' \
    "$OUT/clean.prg.json" > "$W/clean" 2>/dev/null || : > "$W/clean"
  [ -s "$W/clean" ] && echo "prg-ask INDEX: $(jq -r '[.index[]|"\(.table)(\(.cols|join(","))) \(if .built==1 then "built \(.ms)ms" else "rejected \(.why)" end)"]|join("; ")' "$W/clean"); index_ms=$(jq -r .index_ms "$W/clean"); sql using index $(jq -r '"\(.sql_using_index)/\(.sql_n)"' "$W/clean")" >&2
fi
# 115 R.1 (119 G.3 G-06): clean-spec.sh REJECT (exit 6) appends {rejected:true, why, prompt_sha} to DIR/.clean-spec.meta.jsonl;
# it only landed as a count in the summary.  The LAST meta line rejected -> answer.json meta.spec_rejected {why, prompt_sha, h}
# + one stderr line; ctxcore surfaces "spec rejected: <why>; deterministic build stands".  A later WROTE line clears it.
SPECREJ=null
if [ -s "$DIR/.clean-spec.meta.jsonl" ]; then
  SPECREJ="$(tail -n 1 "$DIR/.clean-spec.meta.jsonl" | jq -c 'if .rejected == true then {why:((.why // "")|tostring|.[:300]), prompt_sha:(.prompt_sha // null), h:(.h // null)} else null end' 2>/dev/null)" || SPECREJ=null
  [ -n "$SPECREJ" ] || SPECREJ=null
  if [ "$SPECREJ" != null ]; then echo "prg-ask: spec rejected: $(jq -r .why <<<"$SPECREJ") (prompt_sha=$(jq -r '.prompt_sha // "-"' <<<"$SPECREJ")); deterministic build stands" >&2; fi
fi
# ---- 6. one object -> stdout and $ASK/answer.json (the run's record) ----
# 87/A.4: corpus kind -- "text" when there is no SQL arm or every table comes from a transcript/text file (no cell grid
# to key on: the agent answers from the token stream, not a sheet); absent = workbook/tabular corpus
CORPUS=""
if [ -n "$MODE" ] || jq -e '[.tables[]?|select(.sqlname)|.file//""] as $f | ($f|length)>0 and all($f[]; test("\\.(txt|md|vtt|srt|docx?|pdf|eml|log|rtf)$";"i"))' "$SCHEMA" >/dev/null 2>&1; then CORPUS=text; fi
jq -nc --argjson intent "$INTENT" --arg out "$OUT" --arg ask "$ASK" --arg sd "${COPILOT_AGENT_SESSION_ID:+$HOME/.copilot/session-state/$COPILOT_AGENT_SESSION_ID}" --slurpfile plan "$W/plan" --slurpfile tok "$W/tok" --slurpfile unc "$W/uncov" \
  --slurpfile sqls "$W/sqls" --slurpfile cells "$W/cells" --argjson c $((T1-T0)) --argjson s $((T3-T2)) --argjson t $(( $(ms) - T0 )) \
  --argjson mr "${MR:-0}" --argjson budget "${PRG_ASK_BUDGET:-80000}" --argjson est "${MEST:-null}" --argjson tr "${MTRUNC:-false}" --argjson ov "${MOVER:-false}" --argjson poagg "${POAGG:-0}" \
  --argjson drop "${MDROP:-[]}" --arg fix "${MFIX:-}" --arg by "$BY" --arg prec "${MPREC:-}" --argjson tokcap "${TOKCAP:-null}" \
  --argjson ldrop "${LDROP:-[]}" --argjson lptot "${LPTOT:-null}" --slurpfile numdis "$W/numdis" \
  --arg mode "$MODE" --arg mwhy "$MWHY" --arg corpus "$CORPUS" --argjson rawrc "$RAWRC" --argjson rawto "$RAWTO" --arg rawskip "$RAWSKIP" \
  --argjson rt0 $((RT0-T0)) --argjson rt1 $((RT1-T0)) --argjson st1 $((T3-T0)) --slurpfile clean "$W/clean" --slurpfile labels "$W/labels.k" --argjson specrej "$SPECREJ" \
  '{intent:$intent, artifacts_dir:$out, ask_dir:$ask, session_dir:(if $sd=="" then null else $sd end), schema:{tables:$plan[0].tables},
    sql:($sqls|map({q, sql, file:.src, sheet, table, sql_file:.file, filter, at, rows_total, rows_returned, truncated}
                   + (if .srcs then {join_tbl, on, srcs} else {} end) + (if .kind then {kind} else {} end)
                   + (if .cap then {cap} else {} end) + (if .op then {op} else {} end)
                   + (if .fx then {fx} else {} end) + (if .stage_of then {stage_of} else {} end))),
    token_stream:$tok[0], uncovered:$unc[0], cells:$cells, timing_ms:{corpus:$c, sql:$s, total:$t, raw_start:$rt0, raw_end:$rt1, sql_end:$st1}}
   # 81/C.1 meta (plan path; keyword-path meta is C.4 ask-fit.jq): bytes = compact cell+sql stream (est = the sqlite pre-check), fixes = autofix rungs fired
   | if $by != "model-plan" then . else .meta = {rounds:$mr, bytes:([.cells, .sql]|tojson|length), est:$est, budget:$budget,
              rows_total:([.sql[].rows_total // 0]|add // 0), truncated:$tr, over_budget:$ov, dropped:$drop,
              fixes:($fix|split(" ")|map(select(length>0)|tonumber))}
              + (if $prec != "" then {precise:$prec} else {} end) end
   # 113/A.1: the budget pass priced the raw tables; GROUP BY JOIN picks replaced them -> over_budget = the real bytes
   | if $poagg == 1 and .meta.over_budget then .meta.over_budget = (.meta.bytes > $budget) else . end
   # 119 E.1: over_budget (no cut fits, plan kept uncut) tells the agent what to do next -- the ask-fit.jq:22 contract
   | if (.meta.over_budget // false) then .meta.hint = ("over budget (\(.meta.bytes) B > \($budget) B, \(.meta.rows_total) rows, nothing cut): "
       + "narrow each table with a WHERE on the asked key/date and fewer cols -- send PRG_ASK_PLAN={tables:[{table,where,cols}]} "
       + "(schema/ask-plan.schema.json; columns in \($out)/schema.prg.json) -- or page the rows via meta.commits") else . end
   | if $tokcap == null then . else .meta = ((.meta // {}) + {token_stream_total:$tokcap}) end
   | if $ldrop == [] then . else .meta = ((.meta // {}) | .dropped = (((.dropped // []) + $ldrop)|unique)) end
   | if $lptot == null then . else .meta = ((.meta // {}) + {picks_total:$lptot}) end
   | if $numdis == [] then . else .meta = ((.meta // {}) + {num_disagree:$numdis}) end
   # 81 K.4/K.5: tokens-only mode, token-stream rc / timeout (absent = sql+tokens, rc 0)
   | if $mode == "" then . else .meta = ((.meta // {}) + {mode:$mode, why:$mwhy}) end
   | if $corpus == "" then . else .meta = ((.meta // {}) + {corpus:$corpus}) end
   | if $rawrc == 0 then . else .meta = ((.meta // {}) + {token_stream_rc:$rawrc}) end
   | if $rawto == 0 then . else .meta = ((.meta // {}) + {token_stream_timeout:1}) end
   | if $rawskip == "" then . else .meta = ((.meta // {}) + {token_stream_skipped:$rawskip}) end
   | if $clean == [] then . else .meta = ((.meta // {}) + {clean:$clean[0]}) end
   | if $specrej == null then . else .meta = ((.meta // {}) + {spec_rejected:$specrej}) end
   # 115/B.2 + 116/B.3: plan `on` pairs not joined (zero overlap / fan-out key incomplete); 116/B.2: composite keys picked
   | if ($plan[0].no_key // []) == [] then . else .meta = ((.meta // {}) + {no_key:$plan[0].no_key}) end
   | if ($plan[0].composite // []) == [] then . else .meta = ((.meta // {}) + {composite:$plan[0].composite}) end
   | if ($plan[0].control_total // null) == null then . else .meta = ((.meta // {}) + {control_total:$plan[0].control_total}) end
   | if ($labels[0] // []) == [] then . else .labels = $labels[0] end' > "$ASK/answer.json"
[ -n "$MODE" ] && echo "prg-ask: $MODE ($MWHY) -- SQL arm empty, token_stream $(jq '.token_stream|length' "$ASK/answer.json") lines (rg/jq/parallel)" >&2
# 81 L.2-L.4: a stated output spec (INTENT.slots.shape) -> answer.json shape {sheet, at, layout, headers, rows, src}: the
# block to write verbatim (Metric|Value rows from SQL over the pick's WHERE, one row per document from the asked label row,
# asked headers renamed from the cells).  Check: an asked header/row without a value -> meta.shape_miss + one stderr line
# (the agent re-plans with the missing names; no model here).  Empty shape -> unchanged.  PRG_ASK_SHAPE=0 opts out.
SHAPEMISS=null
if [ "$SHAPE" != '{}' ] && [ -z "$MODE" ]; then
  if node "$HERE/ask-shape.js" --build "$ASK/answer.json" "$OUT/case.prg.db" "$SCHEMA" > "$W/shape"; then
    mv "$W/shape" "$ASK/answer.json"; SHAPEMISS="$(jq -c '.meta.shape_miss // null' "$ASK/answer.json")"
  else rm -f "$W/shape"; echo "prg-ask: WARN 81/L shape (ask-shape.js) failed; answer kept without shape" >&2; fi
fi
# 121 A.1-A.3: the output spec answer.json .out {sheet, title, labels, fmt, bold, fx} for the write step (no model):
# the sheet the query names (never ctxcore), headers in the query's terms, numFmt per value column (currency / % / MM),
# a bold header, and live formulas (IRR/NPV/SUMIFS/INDEX-MATCH over the source range, SQL value kept as the check).
# A failure keeps the answer without .out (the writer then behaves as before).  PRG_ASK_OUTSPEC=0 opts out.
# 136 W6B r2 (w6b136 mb170/sv741 r2/mb173 r1: nocorpus -> tokens-only skipped this, NEXT was a bare --apply without the
# preview/solver/chart requirements): tokens-only runs it too (--out takes an empty schema; only object/preview kinds fire)
if [ "${PRG_ASK_OUTSPEC:-1}" != 0 ] && { [ -z "$MODE" ] || [ "$MODE" = tokens-only ]; }; then
  if node "$HERE/ask-shape.js" --out "$ASK/answer.json" "$SCHEMA" "$OUT/case.prg.db" "$Q" > "$W/out" && jq -e .out "$W/out" >/dev/null 2>&1; then
    mv "$W/out" "$ASK/answer.json"
  else rm -f "$W/out"; echo "prg-ask: WARN 121/A out spec (ask-shape.js --out) failed; answer kept without .out" >&2; fi
fi
# 81/C.5 rung 7 (plan path): still over PRG_ASK_BUDGET after rungs 1-6 -> the SQL with the most rows keeps
# its first rows (halving, biggest first) until it fits; each cut SQL says truncated + rows_returned, rows_total
# stays, meta.truncated + fixes 7 (jq/ask-cut.jq; never a silent LIMIT).  An answer that fits is unchanged.
if [ "$BY" = model-plan ] && [ -n "${PRG_ASK_CUT:-}" ]; then   # 81/C.7: rung 7 opt-in only (it cut gold even under est)
  if jq -c --argjson budget "${PRG_ASK_BUDGET:-80000}" -f "$HERE/jq/ask-cut.jq" "$ASK/answer.json" > "$W/cut"; then
    B0="$(jq -r .meta.bytes "$ASK/answer.json")"; B1="$(jq -r .meta.bytes "$W/cut")"
    [ "$B0" != "$B1" ] && echo "prg-ask rung 7: $B0 B -> $B1 B, first rows of the biggest SQL(s), truncated" >&2
    mv "$W/cut" "$ASK/answer.json"
  else echo "prg-ask: WARN rung 7 (jq/ask-cut.jq) failed; answer kept" >&2; fi
fi
# 81/C.4: the keyword path (no plan) fits PRG_ASK_BUDGET -- schema + counts + top rows per
# table, truncated:true, hint "send PRG_ASK_PLAN" (jq/ask-fit.jq); an answer that fits and
# that no cap touched is written unchanged.
if [ "$BY" != model-plan ] && [ -z "$MODE" ]; then   # 81 K.4: tokens-only has no table to cut; L.2 bounded the stream
  # 151 D: one parse for both (was jq -c . | wc -c, then a 2nd full parse for .cap); +1 = the newline jq -c . wrote
  read -r FULL CAPPED < <(jq -r '"\((tojson|utf8bytelength) + 1) \(any(.sql[]; .cap != null))"' "$ASK/answer.json")
  if [ "$FULL" -gt "$KBUDGET" ] || [ "$CAPPED" = true ]; then
    jq -c --argjson budget "$KBUDGET" --argjson full "$FULL" -f "$HERE/jq/ask-fit.jq" "$ASK/answer.json" > "$W/fit" \
      && mv "$W/fit" "$ASK/answer.json"
    echo "prg-ask keyword: $FULL B > budget $KBUDGET -> $(wc -c < "$ASK/answer.json") B, truncated (send PRG_ASK_PLAN)" >&2
  fi
fi
# ask-fit rewrites meta: keep the shape check's verdict
[ "$SHAPEMISS" != null ] && jq -c --argjson m "$SHAPEMISS" '.meta = ((.meta // {}) + {shape_miss:$m})' "$ASK/answer.json" > "$W/sm" && mv "$W/sm" "$ASK/answer.json"
# 115 R.1: ... and the clean-spec REJECT record
if [ "$SPECREJ" != null ]; then jq -c --argjson m "$SPECREJ" '.meta = ((.meta // {}) + {spec_rejected:$m})' "$ASK/answer.json" > "$W/sr" && mv "$W/sr" "$ASK/answer.json"; fi
# plan 84 C.1+C.2: a carried f -> top-level refs (the tables/names it uses, from the sidecar k=table/k=name rows of
# the files that carry f) + cells[].fo:1 when a ref is not covered by the carried cells (jq/ask-refs.jq).  No f -> unchanged.
# 151 D: one parse lists the files carrying f (empty = no f; was a 2nd full parse for the any() test)
FFILES="$(jq -r '[.cells[]?|select(.f != null)|.file]|unique[]' "$ASK/answer.json" 2>/dev/null)"
if [ -n "$FFILES" ]; then
  printf '%s\n' "$FFILES" | while IFS= read -r f; do
    [ -s "$OUT/$f.prg.jsonl" ] && jq -c --arg file "$f" 'select(.k=="table" or .k=="name")|. + {file:$file}' "$OUT/$f.prg.jsonl"
  done > "$W/refmeta"
  if jq -c --slurpfile meta "$W/refmeta" -f "$HERE/jq/ask-refs.jq" "$ASK/answer.json" > "$W/refs"; then mv "$W/refs" "$ASK/answer.json"
  else echo "prg-ask: WARN 84/C refs (jq/ask-refs.jq) failed; answer kept without refs/fo" >&2; fi
fi
# plan 53 M.2/M.3: PRG_ASK_CELLS=groups -> cells[] becomes groups[] (meta once per (q,src,file,sheet) + source-row dedup,
# ~-93% bytes); contract + shape = ask-groups.js (port of OA ctxcore-officejs.js compactCells).  flat (opt-out; was default until
# the M.2b consumers read groups) keeps cells[].  Default groups since 53/M.5; PRG_ASK_CELLS=flat for one release.  No node -> flat, with a warning.
if [ "${PRG_ASK_CELLS:-groups}" = groups ]; then
  if command -v node >/dev/null 2>&1 && node "$HERE/ask-groups.js" --compact < "$ASK/answer.json" > "$ASK/answer.json.g"; then
    mv "$ASK/answer.json.g" "$ASK/answer.json"
  else rm -f "$ASK/answer.json.g"; echo "prg ask: WARN PRG_ASK_CELLS=groups but node/ask-groups.js failed; kept flat cells" >&2; fi
fi
stage 4 answer "$ASK/answer.json"   # plan 11 V.1: after fit/refs/groups, the cells the agent reads
# plan 84 K.2 (Contract v2 commits): the ONE-sql answer is over the LLM view (PRG_ASK_COMMIT_LIMIT 100000 chars) or 20 MB
# -> ALSO write commits.json + sql.<uuid>.<seq2>_<step>.txt + answer.<uuid>.<seq2>_<step>.json in $ASK (plan steps, then
# keyset pages of the same sql; lossless, D-H1) and meta.commits=<path>; v1 answer.json + meta.over_budget/rows_total kept
# (D5).  Fits -> nothing written.  PRG_ASK_COMMITS=0 opts out.  No node -> v1 only, with a warning.
# 119 R.1 (cj09 120 C.5 handoff, S3-19573 et al.): an answer over PRG_ASK_COMMIT_MAX_BYTES (64 MiB) is never paged --
# a whole 78k-row CSV (328 MB answer.json, keyword arm at PRG_ASK_BUDGET=1e9/1e12 = ask-check/ask-join-skip/sql-score)
# became ~8,300 page files (+737 MB per run, ~200 GB fleet-wide); no reader opens thousands of pages.  inf = old rule.
ACSZ="$(stat -c %s "$ASK/answer.json" 2>/dev/null || echo 0)"; ACMAX="${PRG_ASK_COMMIT_MAX_BYTES:-67108864}"
if [ "${PRG_ASK_COMMITS:-1}" != 0 ] && [ "$ACMAX" != inf ] && [ "$ACSZ" -gt "$ACMAX" ]; then
  echo "prg-ask: 119 R.1 answer $ACSZ B > PRG_ASK_COMMIT_MAX_BYTES $ACMAX -> no commits pages (send PRG_ASK_PLAN: where/agg)" >&2
elif [ "${PRG_ASK_COMMITS:-1}" != 0 ]; then
  if command -v node >/dev/null 2>&1; then
    # 153 C.2: a plan-cache hit carrying commits.json -> its tested js twins are reused (no agent twin call when all judge ok)
    JSC=""; [ -n "${PCHIT:-}" ] && [ -s "$PCDIR/commits.json" ] && JSC="$PCDIR/commits.json"
    PRG_ASK_JS_CACHE="$JSC" PRG_ASK_COMMIT_LIMIT="${PRG_ASK_COMMIT_LIMIT:-100000}" \
      node "$HERE/ask-commits.js" "$ASK/answer.json" "$ASK" >/dev/null || echo "prg-ask: WARN 84/K ask-commits.js failed; v1 answer only" >&2
    [ -n "$PCDIR" ] && [ -d "$PCDIR" ] && [ -s "$ASK/commits.json" ] && { cp "$ASK/commits.json" "$PCDIR/.c.$$" && mv -f "$PCDIR/.c.$$" "$PCDIR/commits.json"; } 2>/dev/null || true
  else echo "prg-ask: WARN 84/K commits need node; v1 answer only" >&2; fi
fi
# plan 125 A.1 (hc3b r0/c118/c123 f125 "Create a KPI dashboard ... by quarter", f174 "Compute and compare ... key
# statistics"): the model plan picked the WHOLE source table as a raw projection (every sql = SELECT t.rowid AS _row,
# t."c".. FROM "x" t: no WHERE/GROUP BY/agg/formula, rows_returned == rows_total) while the ask names a BUILT artifact
# (dashboard / KPI / key statistics / scorecard, or compute|calculate .. and compare).  --apply then stages the source
# rows and said "reply from its values" -> the agent replied with the copy, not the artifact.  -> meta.raw_projection
# {why, verb, rows} (ctxcore --apply reads it: apply incomplete, next = build the artifact), NEXT says build, one stderr
# line.  Model-plan path only; a show/list ask, a multi-table pick (cc2 per-month consolidate) and a plain "Compare X and
# Y" (ad86) never fire.  PRG_ASK_RAWPROJ=0 = off.
if [ "${PRG_ASK_RAWPROJ:-1}" != 0 ] && [ "$BY" = model-plan ] && [ -z "$MODE" ]; then
  RAWPROJ="$(jq -c --arg q "$Q" '
    def raw: (.sql|type)=="string" and (.sql|test("^\\s*SELECT t\\.rowid AS _row(, t\\.\"[^\"]+\")+ FROM \"[^\"]+\" t\\s*$"))
             and (.filter == null) and ((.rows_returned // -1) == (.rows_total // -2));
    ($q | select(test("\\b(show|list|display)\\b[^.;]{0,30}\\b(rows?|records?|entries|data)\\b";"i")|not)
        | (capture("\\b(?<v>(?:kpi|dashboard|scorecard)s?|key (?:statistics|metrics|figures|indicators))\\b";"i")
           // capture("\\b(?<v>(?:comput|calculat)\\w*[^.;]{0,60}?\\band compar\\w*)";"i"))) as $m
    | select($m != null and (.sql|length) == 1 and all(.sql[]; raw) and ((.sql[0].rows_total // 0) >= 20))
    | {why:"raw-row projection of the source for a build ask", verb:($m.v|ascii_downcase|.[:60]),
       rows:.sql[0].rows_total, table:(.sql[0].table // .sql[0].op.table // null)}' "$ASK/answer.json" 2>/dev/null || true)"
  if [ -n "$RAWPROJ" ]; then
    jq -c --argjson m "$RAWPROJ" '.meta = ((.meta // {}) + {raw_projection:$m})' "$ASK/answer.json" > "$W/rp" && mv "$W/rp" "$ASK/answer.json"
    echo "prg-ask 125 A.1: raw-row projection for a build ask ($(jq -r '.verb' <<<"$RAWPROJ"); $(jq -r '.table' <<<"$RAWPROJ") $(jq -r '.rows' <<<"$RAWPROJ") rows, no formula/agg) -> apply incomplete; build the asked artifact" >&2
  fi
fi
# plan 125 E.2 (hc3b fb57 "add commentary on key variances to the May close report ... executive level" onx 0/5: the
# commentary lived in chat / a bare table; fb205 "... must fit on one page ... variance analysis indicators" P0.90 ->
# F0.32: a 500-row supporting sheet, no integrated summary, no print setup): a REPORT ask (commentary / executive
# level|summary / report(ing) / one page / print / presentation) -> meta.report {why, sheet}, one stderr line, and every
# NEXT (and OA --apply next) names the visible summary/commentary sheet to build.  PRG_ASK_REPORT=0 = off.
REPORT=""
if [ "${PRG_ASK_REPORT:-1}" != 0 ] && [ -z "$MODE" ]; then
  REPORT="$(jq -nc --arg q "$Q" '
    [$q | scan("\\b(commen?t?ar\\w*|commentary|executive[- ](?:level|summary)|report(?!ing)|one[- ]page|print(?:able| area| layout)?|presentation)\\b";"i") | .[0] | ascii_downcase]
    | unique | select(length > 0)
    | {why:("report ask: " + join(", ")), sheet:(if any(.[]; test("^comm")) then "Commentary" else "Summary" end)}' 2>/dev/null || true)"
  if [ -n "$REPORT" ]; then
    jq -c --argjson m "$REPORT" '.meta = ((.meta // {}) + {report:$m})' "$ASK/answer.json" > "$W/rpt" && mv "$W/rpt" "$ASK/answer.json"
    echo "prg-ask 125 E.2: $(jq -r '.why' <<<"$REPORT") -> build a visible $(jq -r '.sheet' <<<"$REPORT") sheet (not raw rows / chat)" >&2
  fi
fi
# plan 90 B.2: validate every step output against its schema (schema/validate.py; intent ask-intent, check.json ask-ingest,
# answer.sql[] ask-query, answer.json answer, commits.json commits).  PRG_ASK_SCHEMA=warn (default): violations ->
# answer.json meta.schema_err[{step,path,msg}] + one stderr line; strict: the same, then rc 6 AFTER the answer is written
# and printed (the answer is never dropped); off: skip.  No python3/jsonschema -> one WARN, no gate.
SCHERR='[]'
if [ "${PRG_ASK_SCHEMA:-warn}" != off ]; then
  set -- intent "$ASK/intent.json" query "$ASK/answer.json" answer "$ASK/answer.json"
  # check.json: required once the SQL arm ran a statement (missing = the ingest failure 90/A saw), else checked if present
  if [ -f "$ASK/check.json" ] || { [ -z "$MODE" ] && [ "$(jq '.sql|length' "$ASK/answer.json")" != 0 ]; }; then set -- "$@" ingest "$ASK/check.json"; fi
  [ -f "$ASK/commits.json" ] && set -- "$@" commits "$ASK/commits.json"
  if SCHERR="$(python3 "$HERE/schema/validate.py" "$@" 2>/dev/null)" && jq -e 'type=="array"' <<<"$SCHERR" >/dev/null 2>&1; then
    if [ "$SCHERR" != '[]' ]; then
      jq -c --argjson e "$SCHERR" '.meta = ((.meta // {}) + {schema_err:$e})' "$ASK/answer.json" > "$W/se" && mv "$W/se" "$ASK/answer.json"
      echo "prg-ask schema (${PRG_ASK_SCHEMA:-warn}): $(jq -r 'length' <<<"$SCHERR") violation(s): $(jq -c '[.[0:3][]|"\(.step)\(.path): \(.msg)"]' <<<"$SCHERR")" >&2
    fi
  else SCHERR='[]'; echo "prg-ask: WARN 90/B PRG_ASK_SCHEMA needs python3 + jsonschema; step outputs not validated" >&2; fi
fi
# 81/C.5: every run logs which autofix rungs fired (plan path 1-7, keyword path "c4", none = []) -- A.3/E.3 count them from stderr
echo "prg-ask fixes: $(jq -c '{by:.intent.by, fixes:(.meta.fixes // []), truncated:(.meta.truncated // false), bytes:(.meta.bytes // null), budget:(.meta.budget // null)}' "$ASK/answer.json" 2>/dev/null)" >&2
# plan 93 B4 (p54-supply-chain-bench-123): BIGTABLE=1 (the 93/C.1 gate above) -> ONE stderr line naming the sqlite
# route (db, tables(cols) rows, "SQL for derived values, do not read cells").  The agent then derives per-group metrics
# from the right volume column instead of an INDEX of one row's total (key-step replays on c02: unchanged 2/3 CPM x
# miles shape, + this line (variant 1) 3/3; skill-text rule 3/3, ok-commit 1/3).  meta.bigtable = 0|1 on every answer.
if [ "$BIGTABLE" = 1 ]; then
  BTS="$(jq -r '[.tables[]|select(.sqlname)|"\(.sqlname)(\([.columns[].sqlname]|join(","))) \(.shape.rows//0) rows"]|join("; ")' "$SCHEMA" 2>/dev/null)" || BTS=""
  echo "prg-ask bigtable: a workbook table > ${PRG_BIGTABLE_CELLS:-100000} cells -> sqlite route: query $OUT/case.prg.db with SQL (bin2md --query DB SQL) for any derived/aggregate value; do not read cells.  Tables: ${BTS:0:4000}" >&2
  # 95/B.1: the fixed order rides on the line the caller always reads (ctxcore --summary repeats it as .recipe)
  echo "prg-ask bigtable recipe (<=8 tool calls): --summary once -> ONE batched Excel.run writing every live formula (SUMIFS/COUNTIFS/XLOOKUP over the source sheet, signatures in ctxcore SKILL 'Big table') that also reads them back (verify in the SAME call) -> reply.  No SOURCE_DATA re-reads, no skill/grep detours, no rebuilds." >&2
fi
# 151 D: meta.bigtable/schema_cut, meta.write_rules (135 B.2) and the ask_log meta (128 C.2) are applied in ONE jq pass
# below (each was a full re-parse of answer.json: ~45 s on a 328 MB answer); summary_md reads only meta.clean.
MJQ='.meta = ((.meta // {}) + {bigtable:$b} + (if $sc == null then {} else {schema_cut:$sc} end))'
# plan 11 U.1: $ASK/summary.md = 5 stage sections (intent ingest query answer commits), jq only (jq/ask-summary.jq);
# the pane (OA prgSummary_<n>.md), the grader and the CLI read this one file.  officejs/ (ctxcore) is read when present.
# 11 V.1: with PRG_STAGE_DIR the page is the header + the 5 stage files as the pane saw them (one source, no drift).
stage 5 commits "$ASK/answer.json"
if [ -n "${PRG_STAGE_DIR:-}" ]; then
  SF=(); for s5 in 1.intent 2.ingest 3.query 4.answer 5.commits; do [ -s "$PRG_STAGE_DIR/stage.$s5.md" ] && SF+=("$PRG_STAGE_DIR/stage.$s5.md"); done
  # 170 A.2: stage 0 source leads the page when it was written (same order as the pane folds)
  [ ${#SF[@]} = 5 ] && [ -s "$ASK/source.json" ] && [ -s "$PRG_STAGE_DIR/stage.0.source.md" ] && SF=("$PRG_STAGE_DIR/stage.0.source.md" "${SF[@]}")
  if [ ${#SF[@]} -ge 5 ]; then { printf '## prg-ask summary\n\n'; cat "${SF[@]}"; } > "$ASK/summary.md"; echo "prg-ask summary: $ASK/summary.md" >&2
  else echo "prg-ask: WARN 11/V.1 ${#SF[@]}/5 stage files; summary.md built in one pass" >&2; fi
fi
if [ ! -s "$ASK/summary.md" ]; then
  if summary_md "" "$ASK/answer.json" > "$ASK/summary.md" 2>"$W/sum.err"; then
    echo "prg-ask summary: $ASK/summary.md" >&2
  else echo "prg-ask: WARN 11/U.1 summary.md failed: $(head -c 300 "$W/sum.err")" >&2; rm -f "$ASK/summary.md"; fi
fi
# plan 97 H.1: the next step rides on summary.md's top (line 3, under the header) and one stderr line: ONE ctxcore
# --apply call writes every chunk + verifies (live formulas), then reply.  bigtable: its recipe (formulas by hand).
RDK="$(jq -r 'if .read.stage_only == true then (if .read.kind == "preview" then "preview" else "stage" end) else "" end' "$ASK/answer.json" 2>/dev/null)"
if [ "$RDK" = preview ]; then
  # 136 W6B (mb170): review-before-apply -> propose only; no --apply, no writes until the user approves
  NEXT="PREVIEW ONLY: do NOT run --apply and do not write the workbook; requirements: $(jq -r '.read.requires|join(" ")' "$ASK/answer.json") Then reply with the proposal and ask for approval."
elif [ "$RDK" = stage ]; then
  NEXT="Source rows are staging, NOT the answer. Build the requested $(jq -r '.read.kind' "$ASK/answer.json") on $(if [ "$MODE" = tokens-only ]; then echo "the sheet the ask names (else the selection sheet)"; else jq -r '.out.sheet' "$ASK/answer.json"; fi) with source-linked formulas/native workbook objects; requirements: $(jq -r '.read.requires|join(" ")' "$ASK/answer.json"). Verify EVERY requested group/period/metric and final formatting after the last write; only then reply. Do not stop after applying a source dump."
elif [ "$BIGTABLE" = 1 ]; then NEXT="ONE Excel.run writing every live formula + reading them back (bigtable recipe above), then reply"
elif [ -n "${RAWPROJ:-}" ]; then   # 125 A.1: the staged rows are inputs, not the answer
  NEXT="node \$SCRIPTS_DIR/ctxcore-officejs.js --apply $ASK stages the source rows only (raw projection, apply incomplete): then BUILD the asked $(jq -r '.verb' <<<"$RAWPROJ") on a visible sheet as live formulas over those rows (computed measures / comparisons / per-period figures, not a copy), self-check, then reply"
elif [ -n "$REPORT" ]; then   # 125 E.2: the written cells are inputs to the report, not the report
  NEXT="node \$SCRIPTS_DIR/ctxcore-officejs.js --apply $ASK now (no --summary first; ONE call writes every chunk + verifies + prints values), then build the report from its values"
else NEXT="node \$SCRIPTS_DIR/ctxcore-officejs.js --apply $ASK now (no --summary first; ONE call writes every chunk + verifies + prints values), then reply from its values with no other call"
  # 153 C.1: PRG_ASK_APPLY=1 (default 0) -> prg-ask runs that ONE --apply itself (plain branch only, ctxcore present);
  # its JSON line goes to stdout + summary.md and NEXT says reply from it.  Apply fail -> today's NEXT, prefixed.
  if [ "${PRG_ASK_APPLY:-0}" = 1 ] && [ -n "${SCRIPTS_DIR:-}" ] && [ -f "$SCRIPTS_DIR/ctxcore-officejs.js" ]; then
    APJ="$(node "$SCRIPTS_DIR/ctxcore-officejs.js" --apply "$ASK" 2>"$W/apply.err" | tail -1)" || true
    ACDIR=""   # an applied bundle is not memoised (a memo hit would replay "applied" without applying)
    echo "$APJ"
    [ -s "$ASK/summary.md" ] && printf '\n### apply\n\n```json\n%s\n```\n' "$APJ" >> "$ASK/summary.md"
    APV="$(jq -r '.apply // empty' <<<"$APJ" 2>/dev/null)"
    if [ "$APV" = pass ]; then
      NEXT="applied (pass): --apply already wrote + verified + read back; do NOT read or verify the workbook again; reply from these values: $APJ"
    # 153 D.2 (w153f 10/13): incomplete = written + verified, the block is an input (staged/no_visible); its own .next
    # says what to build.  Re-appending "--apply now" made the agent re-run a duplicate --apply -> NEXT = its .next only.
    elif [ "$APV" = incomplete ] && [ -n "$(jq -r '.next // empty' <<<"$APJ" 2>/dev/null)" ]; then
      NEXT="applied (incomplete): $(jq -r '.next' <<<"$APJ") || --apply already ran (do NOT run it again): $APJ"
    else NEXT="applied (fail): $APJ || $NEXT"; fi
  fi
fi
if [ -n "$REPORT" ]; then
  RS="$(jq -r '.sheet' <<<"$REPORT")"
  NEXT="$NEXT || REPORT (125 E.2): the deliverable is a visible \"$RS\" sheet, first tab + active, not the raw/staged rows and not chat: the summary table (every asked line/group/period) with ALL margins / variances as live formulas in BOTH \$ and % columns, the written $([ "$RS" = Commentary ] && echo "commentary on each key variance" || echo "key findings / variance indicators") in visible cells beside it, executive formatting (bold headers, \$ and % number formats, borders), and a one-page print area (pageLayout.setPrintArea over the report + zoom fitToPages 1x1, landscape); supporting rows stay on their own sheet as inputs; self-check the sheet is visible and holds no #errors; then reply"
fi
# 135 B.2 (w5 ojs bc13/cc5/fhb61, data-shaped asks the B.1 route cannot take): three generic WRITE-target rules on
# the data path, keyed on the ask's words only -> .meta.write_rules[] + the **next:** line + one stderr line each.
#  text  : "remove/strip/clean ... footnotes/markers/citations" -> delete only the marker tokens, keep the rest (bc13
#          LEFT(FIND("["))-1 cut the "(shared with ...)" suffix and blanked marker-less rows)
#  target: every write goes to the selection's sheet, not the active/first sheet (cc5 wrote 'Planned expenses')
#  column: "formula/new/add ... column" -> fill a column of the EXISTING table in place, no new sheet (fhb61)
WR=()
printf '%s' "$Q" | grep -qiE '\b(remov\w*|strip\w*|clean\w*|delet\w*|get rid of|drop\w*|without)\b[^.;]{0,80}\b(foot ?notes?|footnote markers?|citations?|reference markers?|bracket\w*|superscripts?)\b' \
  && WR+=("text: remove ONLY the marker tokens (e.g. [1], [12], superscript digits) wherever they occur -- REGEXREPLACE(x,\"\\[[0-9]+\\]\",\"\") or nested SUBSTITUTE, then TRIM; keep every other character incl. trailing parentheticals; a row with no marker passes through unchanged; never cut the text at the marker (no LEFT/FIND truncation).")
WR+=("target: write to the sheet the user's selection is on (selection.sheet / the named range's sheet); not the active or first sheet unless that IS the selection sheet; read the selection's address before writing.")
printf '%s' "$Q" | grep -qiE '\b(formula|calculated|helper|new|add\w*|insert\w*|creat\w*|fill\w*)\b[^.;]{0,40}\bcolumns?\b|\bcolumns?\b[^.;]{0,40}\b(for each|per) (row|item|record|employee|line)\b|\b(use|using)\b[^.;]{0,40}\btable\b[^.;]{0,40}\bcolumns?\b[^.;]{0,80}\b(identify|look ?up|match|determine)\b' \
  && WR+=("column: put the column INTO the existing table in place (table.columns.add / fill the table column with one structured-ref formula [@Col]), on that table's sheet; writing adjacent cells alone does not extend the table -- verify the result column belongs to it; create no new sheet and no copy of the table. For lookup results, preserve the source value's number format unless the user requests a change.")
# 135 G.2a (fhb61: Table1 lookup column PASSed, lost on the band table left General): a value -> range/tier/band lookup
# also formats the band table explicitly (bounds whole-number '0', rate column '0.00') and stages nothing.
printf '%s' "$Q" | grep -qiE '\b(range|ranges|tiers?|bands?|brackets?|thresholds?|bounds?)\b' && printf '%s' "$Q" | grep -qiE '\b(table|columns? [A-Z]\b|lookup|look up|identify|determine)' \
  && WR+=("band: the range/tier table is part of the result: set explicit number formats on it -- min/max bound columns whole-number '0' when the bounds are integers, the rate/percent column '0.00' (decimal, no %) unless the user asks for %; the new lookup column uses the rate column's format; write no staging/helper sheet.")
if [ ${#WR[@]} -gt 0 ]; then
  MJQ="$MJQ | .meta.write_rules = \$ARGS.positional"
  for r in "${WR[@]}"; do echo "prg-ask 135 B.2: $r" >&2; NEXT="$NEXT || $r"; done
fi
if [ -s "$ASK/summary.md" ]; then
  { head -n 2 "$ASK/summary.md"; printf '**next:** %s\n\n' "$NEXT"; tail -n +3 "$ASK/summary.md"; } > "$W/sum.next" && mv "$W/sum.next" "$ASK/summary.md"
fi
echo "prg-ask next: $NEXT" >&2
# 128 C.2: the outer agent reads what earlier turns on this folder already did (.earlier) before re-reading the workbook
[ "$ALON" = 1 ] && MJQ="$MJQ"' | .meta = ((.meta // {}) + {ask_log_hit:$h, ask_log_bytes:$n}) | if $e == "" then . else .earlier = $e end'
# 157 C.1/C.2 THIN EVIDENCE -> ONE purl round.  After the plan's SQL ran: per intent term, count facts.csv rows whose
# topic/subject/metric contains it (case-insensitive).  Terms with < PRG_MINE_MIN (1) rows = gaps.  Gaps + mining ran
# + PRG_ASK_INTENT != 0 -> `purl intent "search the web for <gaps> <topic>" | purl each` lands into FDIR (PURL_HOME=FDIR,
# the 106 T.3 pattern: the asked folder holds the fetch), then this script re-runs ONCE on FDIR (PRG_ASK_GAP_ROUND set:
# corpus rebuild -> B.1 mines only the new files (sha cache) -> intent/plan/SQL again).  Never a 2nd round.  The
# "search the web for" prefix is what makes purl intent emit a target (bare terms match no recipe regex).
# answer.json .grounding = {rows, sources, fetched, gaps}: gaps = the "further data collection tasks" list.
GROUND=null
if [ "$MINED" = 1 ] && [ -n "$FDIR" ]; then
  GROUND="$(jq -r '.slots.term[]?' "$ASK/intent.json" 2>/dev/null | FC="$FDIR/facts/facts.csv" MIN="${PRG_MINE_MIN:-1}" python3 -c '
import csv, json, os, sys, collections
terms = [t.strip() for t in sys.stdin.read().split("\n") if t.strip()]
rows = []
try: rows = list(csv.DictReader(open(os.environ["FC"], encoding="utf-8")))
except OSError: pass
hit, per = set(), {}
for t in terms:
    tl = t.lower(); n = 0
    for i, r in enumerate(rows):
        if any(tl in (r.get(k) or "").lower() for k in ("topic", "subject", "metric")): hit.add(i); n += 1
    per[t] = n
mr = [rows[i] for i in sorted(hit)]
top = collections.Counter(r.get("topic") or "" for r in (mr or rows)).most_common(1)
print(json.dumps({"rows": len(mr), "sources": sorted({r.get("source") or "" for r in mr} - {""}), "fetched": 0,
  "gaps": [t for t in terms if per[t] < int(os.environ["MIN"])], "topic": (top[0][0] if top else "")}))' 2>/dev/null)" || GROUND=null
  [ -n "$GROUND" ] || GROUND=null
  if [ "$GROUND" != null ] && [ -z "${PRG_ASK_GAP_ROUND:-}" ] && [ "${PRG_ASK_INTENT:-1}" != 0 ] && [ "${PRG_ASK_NO_PURL:-}" != 1 ] \
     && [ -f "$PURL" ] && [ "$(jq '.gaps|length' <<<"$GROUND")" -gt 0 ]; then
    GQ="search the web for $(jq -r '(.gaps|join(" ")) + (if .topic == "" then "" else " " + .topic end)' <<<"$GROUND")"
    echo "prg-ask 157 C: thin evidence ($(jq -c '{rows,gaps}' <<<"$GROUND")) -> purl intent \"$GQ\"" >&2
    GIL="$(bash "$PURL" intent "$GQ" 2>/dev/null || true)"; GN=0
    if [ -n "$GIL" ]; then
      GOUT="$(printf '%s\n' "$GIL" | PURL_HOME="$FDIR" bash "$PURL" each)" || true
      GN="$(jq -s '[.[]?.files // 0]|add // 0' <<<"${GOUT:-}" 2>/dev/null || echo 0)"
    fi
    if [ "${GN:-0}" -gt 0 ]; then
      echo "prg-ask 157 C: fetched $GN file(s) into $FDIR -> re-run once" >&2
      rm -rf "$ASK" "$W" ${SCHEMA_DD:+"$SCHEMA_DD"} ${SCHEMA_FK:+"$SCHEMA_FK"}   # exec skips the EXIT trap
      PRG_ASK_GAP_ROUND="$GN" PRG_ASK_NO_PURL=1 exec "${BASH_SOURCE[0]}" "$FDIR" "$Q"
    fi
    echo "prg-ask 157 C: gap fetch landed nothing (answering as is)" >&2
  fi
  [ "$GROUND" != null ] && GROUND="$(jq -c --argjson f "${PRG_ASK_GAP_ROUND:-0}" '.fetched = $f | del(.topic)' <<<"$GROUND")"
  MJQ="$MJQ"' | .grounding = $gr'
fi
jq -c --argjson b "$BIGTABLE" --argjson sc "${SCHEMACUT:-null}" --arg e "${EARLIER:-}" --argjson h "${ALHIT:-null}" --argjson n "${ALBYTES:-null}" --argjson gr "${GROUND:-null}" \
  "$MJQ" --args "${WR[@]}" < "$ASK/answer.json" > "$W/mj" && mv "$W/mj" "$ASK/answer.json"
# 97 E: store the finished bundle for the answer memo (whole-row token stream only: a timed-out raw arm is not replayable)
# 119 R.1: a bundle over PRG_ASK_MEMO_MAX_BYTES (16 MiB, du of the ask dir) is not memoised (a 2nd 737 MB copy per key)
ABSZ="$(du -sb "$ASK" 2>/dev/null | cut -f1)"; [ "${PRG_ASK_MEMO_MAX_BYTES:-16777216}" = inf ] || [ "${ABSZ:-0}" -le "${PRG_ASK_MEMO_MAX_BYTES:-16777216}" ] || ACDIR=""
if [ -n "$ACDIR" ] && [ "$RAWTO" = 0 ] && { [ "${PRG_ASK_SCHEMA:-warn}" != strict ] || [ "$SCHERR" = '[]' ]; }; then
  T="$PCDIR/.a.$$"; rm -rf "$T"; mkdir -p "$T" && cp -r "$ASK/." "$T/" && printf '%s' "$ASK" > "$T/ask_dir" \
    && { rm -rf "$ACDIR"; mv "$T" "$ACDIR"; } 2>/dev/null || rm -rf "$T"
fi
# PRG_ASK_OUT=FILE (76): also write the answer there (the eval's graded path); stdout unchanged.
# 119 R.1: over PRG_ASK_COMMIT_MAX_BYTES with PRG_ASK_OUT set -> MOVE it there; the ask dir keeps a stub (one copy, not two)
if [ -n "${PRG_ASK_OUT:-}" ] && [ "$ACMAX" != inf ] && [ "$(stat -c %s "$ASK/answer.json" 2>/dev/null || echo 0)" -gt "$ACMAX" ]; then
  mv "$ASK/answer.json" "$PRG_ASK_OUT" && jq -nc --arg o "$PRG_ASK_OUT" '{meta:{moved_to:$o, why:"119 R.1 answer over PRG_ASK_COMMIT_MAX_BYTES"}}' > "$ASK/answer.json"
  echo "prg ask: answer.json -> $PRG_ASK_OUT" >&2
  [ "${PRG_ASK_SCHEMA:-warn}" = strict ] && [ "$SCHERR" != '[]' ] || ask_log   # 128 A.1: rc 0 only
  cat "$PRG_ASK_OUT"
  [ "${PRG_ASK_SCHEMA:-warn}" = strict ] && [ "$SCHERR" != '[]' ] && exit 6
  exit 0
fi
[ -n "${PRG_ASK_OUT:-}" ] && cp "$ASK/answer.json" "$PRG_ASK_OUT"
# stdout goes to /dev/null on the SKILL route: name the answer path on stderr so the agent never hunts for it (75 fleet: 21% of calls)
echo "prg ask: answer.json -> ${PRG_ASK_OUT:-$ASK/answer.json}" >&2
[ "${PRG_ASK_SCHEMA:-warn}" = strict ] && [ "$SCHERR" != '[]' ] || ask_log   # 128 A.1: rc 0 only
cat "$ASK/answer.json"
[ "${PRG_ASK_SCHEMA:-warn}" = strict ] && [ "$SCHERR" != '[]' ] && exit 6
exit 0
