#!/usr/bin/env bash
# assert-no-self-ingest.sh — the artifact must not be its own input (6.13).
#
# WHY THIS EXISTS.  `join.prg.jsonl` is named `*.prg.jsonl`, and
# list_sidecars (prg-join.sh:76) globs exactly that.  Writing the DAG
# artifact to the folder ROOT -- which is what 6.1 and the original user
# proposal ask for -- drops it straight into the glob that feeds the NEXT
# run.  The folder then poisons itself: the pipeline reads its own output
# back in as if it were a source sidecar.
#
# WHY TWO ARMS.  Planting the CURRENT model-shaped artifact
# (k:schema|node|edge|reject) is harmless -- but only by LUCK:
# table-schema.jq returns [] for it and colvals_one bails at the
# `[ "$sch" = "[]" ] && return 0` guard (prg-join.sh:121).  Nothing
# declares that, and before this script nothing pinned it.  So a
# model-shaped-only test is GREEN THEATRE: it passes today for a reason
# unrelated to the defect.
#
# The CELL-SHAPED arm is the real one.  That is precisely the shape `run`
# is CONTRACTED to emit (prg-join.sh:304+), and when planted it moves
# every downstream count:
#     schema nodes  3 -> 4    (a phantom node literally named "join")
#     colvals      32 -> 41   (9 phantom column domains)
#     candidates        +85 phantom edges, ALL verdict=="candidate"
# This arm MUST BE RED before the fix and GREEN after.  A test that was
# never red proves nothing -- see R-MEASURE.
#
# USAGE:  assert-no-self-ingest.sh [case-dir]
# Exit 0 = both arms green.  Exit 1 = self-ingest detected.

set -u

SKILL_DIR="$(cd "$(dirname "$0")/.." && pwd)"
JOIN="$SKILL_DIR/prg-join.sh"

CASE="${1:-/workspace/datasets/microcosmo/crossapp-cases-1224/cases/soc-29-2072.00_task-22878_v2/files}"
[ -d "$CASE" ] || { echo "FATAL: no such case dir: $CASE" >&2; exit 2; }

WORK="$(mktemp -d)"
trap 'rm -rf "$WORK"' EXIT
LAB="$WORK/files"
mkdir -p "$LAB"

# Copy the corpus into a scratch lab.  NUL-safe: real filenames contain
# spaces, parentheses and '#'.
find "$CASE" -maxdepth 1 -type f -print0 | while IFS= read -r -d '' f; do
  cp "$f" "$LAB/"
done

# --- measure the three counts the artifact could move -------------------
counts() {
  local n_sch n_cv n_cand
  n_sch=$("$JOIN"  schema  "$LAB" 2>/dev/null | wc -l | tr -d ' ')
  n_cv=$("$JOIN"   colvals "$LAB" 2>/dev/null | wc -l | tr -d ' ')
  n_cand=$("$JOIN" candidates "$LAB" --min-shared 20 --all 2>/dev/null | wc -l | tr -d ' ')
  echo "$n_sch $n_cv $n_cand"
}

BASE="$(counts)"
echo "baseline (no artifact planted): schema=$(echo "$BASE" | cut -d' ' -f1) colvals=$(echo "$BASE" | cut -d' ' -f2) cand=$(echo "$BASE" | cut -d' ' -f3)"

rc=0

# --- ARM 1: model-shaped artifact (passes today, by luck) ---------------
cat > "$LAB/join.prg.jsonl" <<'EOF'
{"k":"schema","v":1,"of":"prg-join model"}
{"k":"node","id":0,"n":"a.xlsx","c":"Sheet1","hdr":"Acct #"}
{"k":"edge","l":{"n":0,"c":0,"hdr":"Acct #"},"r":{"n":1,"c":0,"hdr":"ACCT"},"n_shared":21}
EOF
A1="$(counts)"
rm -f "$LAB/join.prg.jsonl"
if [ "$A1" = "$BASE" ]; then
  echo "PASS arm1 model-shaped: counts unchanged ($A1)"
else
  echo "FAIL arm1 model-shaped: $BASE -> $A1"; rc=1
fi

# --- ARM 2: cell-shaped artifact (the shape `run` emits) ----------------
# Take 40 real cell rows from an actual sidecar so the plant is
# indistinguishable from pipeline output.
SRC="$(find "$LAB" -maxdepth 1 -type f -name '*.prg.jsonl' -print0 \
       | sort -z | tr '\0' '\n' | head -1)"
head -40 "$SRC" > "$LAB/join.prg.jsonl"
A2="$(counts)"
rm -f "$LAB/join.prg.jsonl"
if [ "$A2" = "$BASE" ]; then
  echo "PASS arm2 cell-shaped: counts unchanged ($A2)"
else
  echo "FAIL arm2 cell-shaped: $BASE -> $A2   <- SELF-INGEST"; rc=1
fi

# --- ARM 3: the OTHER reserved name, so the exclusion list is a contract
head -40 "$SRC" > "$LAB/x.out.prg.jsonl"
A3="$(counts)"
rm -f "$LAB/x.out.prg.jsonl"
if [ "$A3" = "$BASE" ]; then
  echo "PASS arm3 *.out.prg.jsonl: counts unchanged ($A3)"
else
  echo "FAIL arm3 *.out.prg.jsonl: $BASE -> $A3   <- SELF-INGEST"; rc=1
fi

[ $rc -eq 0 ] && echo "OK: artifact is not its own input" \
              || echo "FAILED: folder self-poisons"
exit $rc
