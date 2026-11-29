#!/usr/bin/env bash
# case-bench.sh — FEATURE + PERF + CORRECTNESS bench for prg-case.sh diff.
#
# Per prg tool-authoring rule 3 this carries a NAIVE BASELINE arm: plain
# `jq` over the whole sidecar stream, no rg prefilter, no guards.  A tool
# not compared against the obvious one-liner cannot prove it earns its keep.
#
# THE CLAIM UNDER TEST.  `prg-case.sh diff` says three things a hand-rolled
# jq/join does not:
#   1. it is FASTER, because it rg-prefilters the sidecar before jq parses
#   2. it REFUSES a non-unique key instead of fabricating changes
#   3. it reports a value that splits INSIDE the target file, which an
#      A-vs-B compare cannot see at all
# Each is scored below.  (1) is perf; (2) and (3) are correctness, and both
# were REAL DEFECTS observed on this corpus, not hypotheticals -- see the
# CORRECTNESS section comments for the measured wrong answers.
#
# THE GOLD NUMBER IS DERIVED, NOT TYPED.  32 movers is recomputed here from
# the workbooks by an INDEPENDENT route (group-by over the raw sidecar, no
# prg-case.sh involved) so the bench cannot pass by agreeing with itself.
# Read fix.archive/prg-bench-coverage.md before hand-editing any count.
#
# Exit: 0 all pass · 2 deps/corpus absent · 1 a scored arm FAILED.
set -uo pipefail

HERE="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
TOOL="$HERE/../prg-case.sh"
CASE="${PRG_CASE_CORPUS:-/workspace/datasets/microcosmo/crossapp-cases-1224/cases/soc-15-2051.01_task-16144_cv-be521f30}"
V5="Channel Margin & Mix_FY24_v5_KR.xlsx"
V6="Channel Margin & Mix_FY24_v6_KR.xlsx"
SHEET="SQL Pull"

command -v rg >/dev/null && command -v jq >/dev/null || {
  echo "case-bench: rg + jq required" >&2; exit 2; }
[ -d "$CASE/files" ] || {
  echo "case-bench: corpus absent ($CASE) -- set PRG_CASE_CORPUS" >&2; exit 2; }
S5="$CASE/files/$V5.prg.jsonl"; S6="$CASE/files/$V6.prg.jsonl"
[ -s "$S5" ] && [ -s "$S6" ] || {
  echo "case-bench: sidecars absent; this bench needs the indexed corpus" >&2; exit 2; }

fail=0
ok()   { printf '  PASS  %s\n' "$1"; }
bad()  { printf '  FAIL  %s\n' "$1"; fail=1; }
ms()   { local s=$1 e=$2; echo $(( (e - s) / 1000000 )); }
now()  { date +%s%N; }

# ---- GOLD: recompute the mover set INDEPENDENTLY of the tool ---------------
# Raw sidecar -> (CustID,CustName) -> set of Cust Grp values, per file.
# Deliberately does NOT call prg-case.sh: a bench that scores a tool with
# the tool's own code path measures nothing.
gold_side() {
  rg -N '"c":[234][,}]' "$1" \
    | jq -r --arg sh "$SHEET" 'select(.s==$sh and .r>=2)|"\(.r)\t\(.c)\t\(.v)"' \
    | awk -F'\t' '{d[$1][$2]=$3} END{for(r in d) printf "%s|%s\t%s\n", d[r][2],d[r][3],d[r][4]}' \
    | sort -u
}
gold_side "$S5" > /tmp/cb.g5
gold_side "$S6" > /tmp/cb.g6
GOLD_MOVERS="$(join -t$'\t' /tmp/cb.g5 <(sort -u /tmp/cb.g6) 2>/dev/null \
                | awk -F'\t' '$2!=$3' | cut -f1 | sort -u | wc -l)"
# Sanity: refuse to score against a degenerate gold set (idx-bench.sh lesson --
# an all-empty table with exit 0 is worse than a loud failure).
if [ "${GOLD_MOVERS:-0}" -lt 10 ]; then
  echo "case-bench: gold set degenerate ($GOLD_MOVERS movers) -- refusing to report" >&2
  exit 2
fi
echo "gold: $GOLD_MOVERS movers (derived from sidecars, not typed)"

echo
echo "== FEATURE =="
"$TOOL" diff "$CASE" "$V5" "$V6" --sheet "$SHEET" --key 2,3 --val 4 > /tmp/cb.out 2>/tmp/cb.err
rc=$?
[ $rc -eq 0 ] && ok "diff exits 0" || bad "diff exit=$rc ($(head -1 /tmp/cb.err))"

n_changed="$(jq -r 'select(.status=="changed")|.key[0]' /tmp/cb.out | wc -l)"
[ "$n_changed" -eq "$GOLD_MOVERS" ] \
  && ok "found $n_changed movers == gold" \
  || bad "found $n_changed movers, gold says $GOLD_MOVERS"

# Counts agreeing is NOT the tool agreeing: two different 32-element sets
# would pass the arm above.  Compare the MEMBERS.
join -t$'\t' /tmp/cb.g5 <(sort -u /tmp/cb.g6) 2>/dev/null \
  | awk -F'\t' '$2!=$3' | cut -f1 | sort -u > /tmp/cb.gold.keys
jq -r 'select(.status=="changed")|.key|join("|")' /tmp/cb.out | sort -u > /tmp/cb.tool.keys
if diff -q /tmp/cb.gold.keys /tmp/cb.tool.keys >/dev/null; then
  ok "mover SET is identical to gold (not just the count)"
else
  bad "mover set differs from gold: $(comm -3 /tmp/cb.gold.keys /tmp/cb.tool.keys | tr '\n' ' ')"
fi

# every emitted record must carry the full contract
miss="$(jq -r 'select((.key|type)!="array" or (.status|type)!="string"
                      or (has("split_in_b")|not)) | .key[0]' /tmp/cb.out | wc -l)"
[ "$miss" -eq 0 ] && ok "every record carries key/status/split_in_b" \
                  || bad "$miss records violate the output contract"

# status must partition: nothing may be emitted as "same"
[ "$(jq -r 'select(.status=="same")' /tmp/cb.out | wc -l)" -eq 0 ] \
  && ok "unchanged rows suppressed" || bad "'same' rows leaked into output"

echo
echo "== CORRECTNESS =="
# (2) NON-UNIQUE KEY.  Keying on CustID alone is the natural first attempt and
# it is WRONG here: 77 of 862 ids map to 2+ names, so the join fabricates
# moves.  The tool must REFUSE (exit 5), not emit a plausible larger number.
"$TOOL" diff "$CASE" "$V5" "$V6" --sheet "$SHEET" --key 2 --val 4 >/tmp/cb.dup 2>&1
[ $? -eq 5 ] && ok "refuses non-unique key (exit 5)" \
             || bad "non-unique key not refused -- fabricated $(wc -l </tmp/cb.dup) rows"

# (3) SPLIT-IN-TARGET.  The reclassification is EFFECTIVE-DATED: each mover
# holds its old group for 12 months and NA-01 only in 2024-10, inside the
# same file.  A naive A-vs-B compare cannot represent that.  All movers here
# must be flagged.
n_split="$(jq -r 'select(.status=="changed" and .split_in_b)|.key[0]' /tmp/cb.out | wc -l)"
[ "$n_split" -eq "$GOLD_MOVERS" ] \
  && ok "all $n_split movers flagged split_in_b (effective-dated)" \
  || bad "only $n_split of $GOLD_MOVERS flagged split_in_b"

# (3b) ORDER INDEPENDENCE.  An earlier build INDEX()ed to one value per key,
# which keeps the LAST duplicate -- so with values sorted alphabetically the
# OEM-04 -> NA-01 mover silently vanished (31 instead of 32).  Assert every
# distinct source group survives, which is what that bug destroyed.
n_from="$(jq -r 'select(.status=="changed")|.from[]' /tmp/cb.out | sort -u | wc -l)"
[ "$n_from" -ge 3 ] \
  && ok "all $n_from source groups survive (no last-duplicate loss)" \
  || bad "only $n_from source groups survive -- duplicate-key collapse regressed"

# (4) ABSENCE IS NOT CHANGE.  A key seen on one side only must never be
# reported as changed.
leak="$(jq -r 'select(.status=="changed" and ((.from|length)==0 or (.to|length)==0))' /tmp/cb.out | wc -l)"
[ "$leak" -eq 0 ] && ok "absent-on-one-side never scored as changed" \
                  || bad "$leak absent rows mislabelled changed"

# (5) SCOPE.  The overlapping month is generated identically in both files,
# so a like-for-like slice must produce NO changes.  This is the control that
# proves --scope filters rather than silently passing everything through.
"$TOOL" diff "$CASE" "$V5" "$V6" --sheet "$SHEET" --key 2,3 --val 4 \
        --scope 1=2024-09 > /tmp/cb.scope 2>/dev/null
[ ! -s /tmp/cb.scope ] && ok "--scope 1=2024-09 -> no changes (history not restated)" \
                       || bad "--scope leaked $(wc -l </tmp/cb.scope) changes in a stable month"

# (5b) THE ARM ABOVE PASSES ON EMPTY, so it must be paired with a check that
# empty means "compared, found nothing" and not "matched nothing".  A typo'd
# --scope produced exactly the same silence + exit 0 before guard 0 existed.
"$TOOL" diff "$CASE" "$V5" "$V6" --sheet "$SHEET" --key 2,3 --val 4 \
        --scope 1=1999-01 >/dev/null 2>&1
[ $? -eq 5 ] && ok "un-matchable --scope refused (exit 5), not silently empty" \
             || bad "un-matchable --scope returned empty+0 -- indistinguishable from stable"

# ...but a ONE-sided scope is a legitimate question ("what is new in Oct?"),
# and must still answer.  Guards that over-refuse are their own defect.
n_oct="$("$TOOL" diff "$CASE" "$V5" "$V6" --sheet "$SHEET" --key 2,3 --val 4 \
          --scope 1=2024-10 2>/dev/null | jq -rc 'select(.status=="only_b")' | wc -l)"
[ "$n_oct" -gt 100 ] && ok "one-sided scope still answers ($n_oct only_b)" \
                     || bad "one-sided scope over-refused: got $n_oct rows"

echo
echo "== PERF =="
# BASELINE ARM: the obvious hand-rolled move -- jq the whole stream, no rg
# prefilter.  No index build, no setup cost, so the comparison is honest.
i=0
s=$(now)
for f in "$S5" "$S6"; do
  i=$((i+1))
  jq -r --arg sh "$SHEET" 'select(.s==$sh and .r>=2 and (.c==2 or .c==3 or .c==4))
                           |"\(.r)\t\(.c)\t\(.v)"' "$f" \
   | awk -F'\t' '{d[$1][$2]=$3} END{for(r in d) printf "%s|%s\t%s\n", d[r][2],d[r][3],d[r][4]}' \
   | sort -u > "/tmp/cb.base.$$.$i"
done
e=$(now); base_ms=$(ms "$s" "$e")
# The baseline must actually have produced the rows it was timed on, or the
# "speedup" is just measuring a failed pipeline running fast.
for i in 1 2; do
  [ -s "/tmp/cb.base.$$.$i" ] || { bad "baseline arm produced no rows -- timing meaningless"; break; }
done

s=$(now)
"$TOOL" diff "$CASE" "$V5" "$V6" --sheet "$SHEET" --key 2,3 --val 4 >/dev/null 2>&1
e=$(now); tool_ms=$(ms "$s" "$e")
rm -f "/tmp/cb.base.$$."*

printf '  %-34s %6s ms\n' "baseline (jq whole stream)" "$base_ms"
printf '  %-34s %6s ms\n' "prg-case.sh diff (rg prefilter)" "$tool_ms"
if [ "$tool_ms" -gt 0 ]; then
  printf '  %-34s %6s x\n' "speedup" "$(awk -v b="$base_ms" -v t="$tool_ms" 'BEGIN{printf "%.1f", b/t}')"
fi
# The prefilter is the whole perf claim; if it ever stops paying, say so
# rather than printing a green table.
[ "$tool_ms" -lt "$base_ms" ] \
  && ok "tool beats the naive baseline" \
  || bad "tool is NOT faster than plain jq -- the prefilter stopped paying"

echo
echo "== DECOY SIGNALS (ls) =="
# Both arms score the SAME failure mode from opposite sides: `ls` used to
# present a decoy and its authoritative twin as identical records, so the
# caller had nothing to go on and picked wrong.  Measured on 16943, where a
# committed answer was 26% low for exactly this reason.
#
# GOLD IS DERIVED, NOT TYPED, in both arms -- unzip and a filename sort,
# neither of which goes through prg-case.sh.
DCASE="${PRG_DECOY_CORPUS:-/workspace/datasets/microcosmo/crossapp-cases-1224/cases/soc-19-3099.01_task-16943_v1}"
if [ ! -d "$DCASE/files" ] || ! command -v unzip >/dev/null; then
  echo "  SKIP  decoy corpus or unzip absent ($DCASE)"
else
  # --with-sheets: `sheets` became OPT-IN in plan 264 G4 (it was 97% of the
  # verb's runtime).  The discriminator arm below reads .sheets, so it must
  # ask for it -- without the flag that arm compares null to null and passes
  # for the wrong reason.
  inv="$("$TOOL" ls "$DCASE/files" --with-sheets 2>/dev/null)"

  # --- media arm ---------------------------------------------------------
  # A sidecar indexes CELLS.  An embedded figure is not a cell, so a file
  # can be fully "indexed" and still be partly unreadable -- silently.
  m_bad=0; m_seen=0
  while IFS=$'\t' read -r f rep; do
    case "${f,,}" in *.xlsx|*.docx|*.pptx) ;; *) continue ;; esac
    m_seen=$((m_seen+1))
    truth=$(unzip -l "$DCASE/files/$f" 2>/dev/null | grep -c '/media/')
    [ "$truth" = 0 ] && truth=""
    [ "$rep" = "$truth" ] || { bad "media mismatch on $f: ls=${rep:-null} unzip=${truth:-null}"; m_bad=1; }
  done < <(printf '%s\n' "$inv" | jq -rc '[.path, (.media//""|tostring)]|@tsv')
  [ "$m_seen" -gt 0 ] && [ "$m_bad" = 0 ] \
    && ok "media:N matches unzip on all $m_seen office files" \
    || { [ "$m_seen" -eq 0 ] && bad "media arm scored nothing -- inventory empty?"; }

  # --- near-duplicate arm ------------------------------------------------
  # The JR pair is the case's real trap: same name, same mtime order, and
  # ONE sheet apart.  `ls` must GROUP them and expose the discriminator; it
  # must NOT pick a winner (filename recency picks the Copy, and loses).
  jr="$(printf '%s\n' "$inv" | jq -rc 'select(.path|test("Maple_Ave_LOS_calcs_v2_JR"))|[.path,(.peer//0),(.sheets//0)]|@tsv')"
  n_jr=$(printf '%s\n' "$jr" | grep -c . )
  n_grp=$(printf '%s\n' "$jr" | awk -F'\t' '$2>1' | wc -l)
  [ "$n_jr" = 2 ] && [ "$n_grp" = 2 ] \
    && ok "near-duplicate pair grouped (peer>1 on both JR files)" \
    || bad "JR pair not grouped: $n_jr found, $n_grp carry peer>1"
  # sheets is the free discriminator that actually separates them.
  sh_hi=$(printf '%s\n' "$jr" | awk -F'\t' '{print $3}' | sort -rn | head -1)
  sh_lo=$(printf '%s\n' "$jr" | awk -F'\t' '{print $3}' | sort -n  | head -1)
  [ -n "$sh_hi" ] && [ "$sh_hi" != "$sh_lo" ] \
    && ok "grouped pair carries a discriminator (sheets $sh_lo vs $sh_hi)" \
    || bad "grouped pair exposes no discriminator -- caller still has nothing"
  # ...and it must stay FLAG-ONLY.  Any field that ranks or elects a member
  # is a regression: which file supersedes which is stated in prose only.
  printf '%s\n' "$inv" | jq -e 'has("supersedes") or has("authoritative") or has("winner")' \
      >/dev/null 2>&1 \
    && bad "ls emits a winner field -- must flag only, never auto-pick" \
    || ok "ls stays flag-only (no supersedes/authoritative/winner field)"

  # A signal that fires on everything is not a signal.  The 4 non-family
  # files in this folder must stay null.
  n_null=$(printf '%s\n' "$inv" | jq -rc 'select(.peer==null)|.path' | grep -c .)
  [ "$n_null" = 4 ] \
    && ok "peer stays null on the 4 non-family files (no blanket flagging)" \
    || bad "expected 4 unflagged files, got $n_null"
fi

# ---------------------------------------------------------------------------
# WI 6.24 REGRESSION ARMS -- three bugs that all returned a PLAUSIBLE WRONG
# NUMBER with rc=0.  None of them raised an error, so only an assertion
# against INDEPENDENTLY DERIVED ground truth can catch them.
# ---------------------------------------------------------------------------
echo
echo "== 6.24 regression arms =="

CASE_SH="${CASE_SH:-$(dirname "$0")/../prg-case.sh}"
SRC_SH="${SRC_SH:-$(dirname "$0")/../prg-source.sh}"

# ARM 1 -- staleness slack.  `cp` writes a source 4-20 ms AFTER its sidecar in
# readdir order; with a bare `-nt` test that discarded 116 of 122 sidecars and
# forced a full re-parse.  A sidecar written milliseconds BEFORE its source is
# still FRESH.
arm_tmp="$(mktemp -d)"; trap 'rm -rf "$arm_tmp"' EXIT
printf '%s\n' 'a,b' '1,2' > "$arm_tmp/t.csv"
printf '%s\n' '{"k":"schema","s":{"doc":"x"}}' '{"k":"cell","r":1,"c":1,"v":"a"}' \
  > "$arm_tmp/t.csv.prg.jsonl"
# ONE clock sample for BOTH stamps.  Calling `date +%s` separately per touch
# made this arm FLAKY: when the second ticked between two calls, the source
# landed 1.020 s newer than the sidecar -- just outside the 1 s slack -- and
# the arm reported "staleness slack regressed" with nothing regressed.  The
# skew under test is 20 ms, so it must be built from a single instant.
arm_t0=$(( $(date +%s) - 10 ))
touch -d "@$arm_t0"      "$arm_tmp/t.csv.prg.jsonl"   # sidecar older
# SOURCE 20 ms newer than the sidecar -- inside the default 1 s slack
touch -d "@$arm_t0.020"  "$arm_tmp/t.csv"
src_row="$(bash "$CASE_SH" ls "$arm_tmp" 2>/dev/null | jq -r 'select(.path|endswith("t.csv"))|.source')"
[ "$src_row" = "index" ] \
  && ok "sidecar written ms before its source still resolves source:index" \
  || bad "staleness slack regressed: source=$src_row (expected index)"

# ARM 2 -- prg_sheets over the TWO dialects, against ground truth.
# Guards the k=schema prose trap (line 1 documents the cell keys, so it
# literally contains a "s":"section: sheet name..." string) and the awk `--`
# trap (awk has no end-of-options convention; `awk 'p' -- f` dies, and under
# 2>/dev/null it silently became 0 for every file).
if [ -f "$SRC_SH" ]; then
  # shellcheck disable=SC1090
  . "$SRC_SH"
  d="$arm_tmp/dialect"; mkdir -p "$d"
  # bin2md dialect: schema prose row + 2 real sections, NO k="sheet" row.
  { printf '%s\n' '{"k":"schema","s":"section: sheet name / slide label; absent if none"}'
    printf '%s\n' '{"k":"cell","r":1,"c":1,"s":"One","v":"x"}'
    printf '%s\n' '{"k":"cell","r":2,"c":1,"s":"Two","v":"y"}'; } > "$d/b.prg.jsonl"
  # silo dialect: k="sheet" rows win over distinct-.s counting.
  { printf '%s\n' '{"k":"sheet","s":"Alpha"}' '{"k":"sheet","s":"Beta"}' \
      '{"k":"sheet","s":"Gamma"}' '{"r":1,"c":1,"s":"Alpha","v":"x"}'; } > "$d/s.prg.jsonl"
  : > "$d/empty.prg.jsonl"
  n_b="$(prg_sheets "$d/b.prg.jsonl")"
  n_s="$(prg_sheets "$d/s.prg.jsonl")"
  n_e="$(prg_sheets "$d/empty.prg.jsonl")"
  n_m="$(prg_sheets "$d/nope.prg.jsonl")"
  [ "$n_b" = 2 ] \
    && ok "prg_sheets skips the k=schema prose row (bin2md dialect = 2)" \
    || bad "k=schema prose counted as a sheet: got $n_b, expected 2"
  [ "$n_s" = 3 ] \
    && ok "prg_sheets prefers k=sheet rows (silo dialect = 3)" \
    || bad "silo dialect miscounted: got $n_s, expected 3"
  [ "$n_e" = 0 ] && [ "$n_m" = 0 ] \
    && ok "prg_sheets returns 0 for empty and missing sidecars" \
    || bad "empty/missing sidecar not 0: empty=$n_e missing=$n_m"
else
  bad "prg-source.sh not found at $SRC_SH -- cannot run dialect arm"
fi

# ARM 3 -- `read` on a bin2md sidecar must return CELLS, not block rows.
# `select(has("k")|not)` returns the markdown blocks on a bin2md stream (they
# carry no .r/.c), so a downstream group_by(.r) collapses to one phantom
# r:null bucket -- a plausible wrong answer at rc=0.  The structural test
# select(.r != null and .c != null) is exact on BOTH parsers.
# Uses the bench's OWN corpus ($CASE), not an ambient $CORPUS -- an arm gated
# on a variable nobody sets is an arm that never runs and always "passes".
# argv is `SUB DIR FILE` and DIR must be the case root (or files/); `read`
# resolves a BARE NAME against files/ then the root, so the probe has to come
# from files/ -- a sidecar in answer/ is unreachable by name and `read`
# correctly reports it absent.
if [ -d "${CASE:-}/files" ]; then
  probe="$(find "$CASE/files" -name '*.prg.jsonl' ! -name 'join.prg.jsonl' \
             ! -name '*.out.prg.jsonl' 2>/dev/null | head -1)"
  if [ -n "$probe" ]; then
    truth=$(jq -c 'select(.r != null and .c != null)' "$probe" | wc -l)
    naive=$(jq -c 'select(has("k")|not)' "$probe" | wc -l)
    [ "$truth" -gt 0 ] && [ "$truth" != "$naive" ] \
      && ok "structural cell test ($truth) differs from has(k)|not ($naive) -- trap live"
    pname="$(basename "${probe%.prg.jsonl}")"
    got=$(bash "$CASE_SH" read "$CASE" "$pname" 2>/dev/null \
            | jq -c 'select(.r != null and .c != null)' | wc -l)
    [ "$got" = "$truth" ] \
      && ok "read returns $truth cells (structural test), not block rows" \
      || bad "read returned $got cells, ground truth is $truth"
  fi
fi

# --- 6.23 OPT-IN EXECUTION TRACE ------------------------------------------
# The contract is that tracing changes NOTHING a caller can see.  The RED
# CONTROL is the whole point: a trace that leaks onto stdout silently corrupts
# every downstream jq consumer, and the leak would look like ordinary output.
# So assert stdout is BYTE-IDENTICAL between a traced and an untraced run --
# not merely that both are non-empty.
if [ -d "${CASE:-}/files" ]; then
  xt="$(mktemp -d)"
  bash "$CASE_SH" ls "$CASE/files" > "$xt/off.jsonl" 2>/dev/null
  PRG_XTRACE="$xt/tr" bash "$CASE_SH" ls "$CASE/files" > "$xt/on.jsonl" 2>/dev/null
  if [ -s "$xt/off.jsonl" ]; then
    cmp -s "$xt/off.jsonl" "$xt/on.jsonl" \
      && ok "PRG_XTRACE leaves stdout byte-identical ($(wc -l < "$xt/off.jsonl") rows)" \
      || bad "PRG_XTRACE changed stdout -- trace is leaking into the data stream"
  fi
  # Off by default must mean NO artifact, not just a quiet one.
  [ -e "$xt/tr_unset" ] && bad "trace dir appeared with PRG_XTRACE unset"
  n=$(cat "$xt"/tr/*.trace 2>/dev/null | wc -l)
  [ "$n" -gt 0 ] \
    && ok "PRG_XTRACE wrote a $n-line trace" \
    || bad "PRG_XTRACE set but no trace written"
  # DIR form must stay a DIR even though it did not exist beforehand (`$xt/tr`
  # above is created by the run).  Regression arm: an earlier cut chose
  # dir-vs-file with `[ -d ]`, which made the FIRST run write a plain file
  # named `tr` and every later run write inside it -- same var, two meanings,
  # decided by whether a previous run happened to leave the dir behind.
  [ -d "$xt/tr" ] \
    && ok "PRG_XTRACE=<no suffix> is a directory even on first use" \
    || bad "PRG_XTRACE dir form collapsed to a file -- suffix rule regressed"

  # FILE form: one path, one file, and MULTIPLE tools appending to it.  This
  # is the read-one-pipeline-end-to-end case; the dir form cannot serve it.
  PRG_XTRACE="$xt/trace.txt" bash "$CASE_SH" ls "$CASE/files" > "$xt/on2.jsonl" 2>/dev/null
  if [ -s "$xt/off.jsonl" ]; then
    cmp -s "$xt/off.jsonl" "$xt/on2.jsonl" \
      && ok "PRG_XTRACE=<file> leaves stdout byte-identical" \
      || bad "PRG_XTRACE=<file> changed stdout -- trace is leaking into the data stream"
  fi
  [ -f "$xt/trace.txt" ] \
    && ok "PRG_XTRACE=*.txt wrote a single file ($(wc -l < "$xt/trace.txt") lines)" \
    || bad "PRG_XTRACE=*.txt did not produce a file"
  # APPEND, not truncate: a second tool must add to the same file, so a
  # pipeline accumulates instead of each script erasing its predecessor.
  before=$(wc -l < "$xt/trace.txt")
  PRG_XTRACE="$xt/trace.txt" bash "$CASE_SH" ls "$CASE/files" >/dev/null 2>&1
  [ "$(wc -l < "$xt/trace.txt")" -gt "$before" ] \
    && ok "PRG_XTRACE=<file> appends across runs (no truncation)" \
    || bad "PRG_XTRACE=<file> truncated -- earlier scripts in a pipeline are lost"
  rm -rf "$xt"
fi

echo
[ "$fail" -eq 0 ] && echo "case-bench: ALL PASS" || echo "case-bench: FAILURES above"
exit "$fail"
