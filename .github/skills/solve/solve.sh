#!/usr/bin/env bash
# solve.sh — turn a microcosmo case folder into a reproducible eval case.
#
# Emits, inside CASE_DIR:
#   utterance.json   the QUERY: corpus dir + scenario + prompt.  No answer.
#   solver/          pure symbolic solution + solve.sh (scaffolded empty)
#   answer/          the .xlsx deliverable (+ optional session.jsonl)
#
# NO JAIL (2026-08-26 ruling): solve is the TEACHER, so the solver MAY
# read summary.md/transcript.json — the first exploration step reads
# summary.md.  What survives is REPRODUCIBILITY: solver/solve.sh must
# regenerate answer/ from files/ alone.  See SKILL.md.
#
# THE ROLE LEAK: requirement.md's "## Files" section labels every file
# target/reference/starting material/unrelated.  That is the ground truth
# for file triage -- the work the case exists to measure.  It is NEVER
# emitted.  See SKILL.md.
set -euo pipefail

usage() { echo "usage: solve.sh CASE_DIR [--force] [--out DIR]" >&2; exit 2; }

CASE_DIR="${1:-}"; [ -n "$CASE_DIR" ] || usage
shift
FORCE=0
OUT_DIR=""
while [ $# -gt 0 ]; do
  case "$1" in
    --force) FORCE=1 ;;
    --out)   shift; OUT_DIR="${1:-}"; [ -n "$OUT_DIR" ] || usage ;;
    *) usage ;;
  esac
  shift
done

# --out separates READ location from WRITE location.  Without it the only
# way to avoid writing into the shared corpus is to copy the case first,
# and a copy lands in a scratch dir whose path then gets baked into
# corpus_dir -- a stale pointer the moment the scratch dir is removed.

[ -d "$CASE_DIR" ] || { echo "solve: not a directory: $CASE_DIR" >&2; exit 1; }
REQ="$CASE_DIR/requirement.md"
[ -f "$REQ" ] || { echo "solve: no requirement.md in $CASE_DIR" >&2; exit 1; }
[ -d "$CASE_DIR/files" ] || { echo "solve: no files/ in $CASE_DIR" >&2; exit 1; }

# Refuse to clobber.  An eval case that silently overwrites a solver someone
# spent a session on is worse than one that errors.
DEST="${OUT_DIR:-$CASE_DIR}"
for a in utterance.json solver answer plan.org.txt; do
  if [ -e "$DEST/$a" ] && [ "$FORCE" -eq 0 ]; then
    echo "solve: $DEST/$a exists; refusing to clobber (use --force)" >&2
    exit 1
  fi
done
mkdir -p "$DEST"

# Prefer the id meta.json declares over the directory basename.  The
# basename is only a filesystem accident: copy the case to a scratch dir
# named "case" and the basename silently becomes "case", which then
# poisons corpus_dir for every downstream consumer.  meta.json is the
# authoritative record; fall back to the basename only if it is absent.
CASE_ID="$(python3 -c '
import json, sys
try:
    v = json.load(open(sys.argv[1])).get("case_id") or ""
except Exception:
    v = ""
print(v)' "$CASE_DIR/meta.json" 2>/dev/null || true)"
[ -n "$CASE_ID" ] || CASE_ID="$(basename "$CASE_DIR")"

# --- extract -------------------------------------------------------------
# Parse by heading NAME, never by position: 1 of 1224 cases injects a
# "## Note" section, and 2 lack "## If I were already in Excel" entirely.
UTT_JSON="$(
  CASE_ID="$CASE_ID" CASE_DIR="$CASE_DIR" python3 - "$REQ" <<'PY'
import json, os, re, sys

txt = open(sys.argv[1], encoding="utf-8", errors="replace").read()

# Split into (heading -> body) by NAME.  Anchored at line start so a "## "
# inside a fenced block or prose line cannot open a phantom section.
sections = {}
for m in re.finditer(r"^## (.+?)\n(.*?)(?=^## |\Z)", txt, re.S | re.M):
    sections[m.group(1).strip()] = m.group(2).strip()

def sec(name, required=False):
    v = sections.get(name, "")
    if required and not v:
        sys.exit("solve: requirement.md missing required section: ## %s" % name)
    return v

# NOTE what is absent: "## Files" and "## Starting point".
#   Files -> carries the target/reference/unrelated ground truth (the leak).
#   Starting point -> the venue (BizChat, Excel), not part of the ask.
out = {
    "case_id":    os.environ["CASE_ID"],
    # the case ROOT, not files/: consumers need files/ AND the answer
    # key beside it (the scorer reads transcript.json to grade answer/).
    "corpus_dir": os.path.abspath(os.environ["CASE_DIR"]),
    "scenario":   sec("Scenario", required=True),
    "prompt":     sec("Prompt",   required=True),
    "in_excel":   sec("If I were already in Excel"),   # optional: 2/1224 lack it
}

# Belt and braces: assert the leak did not arrive by another route.  If a
# future edit widens the extraction, this fails loudly rather than quietly
# handing the solver its own answer key.
files_body = sections.get("Files", "")
if files_body:
    for field in ("scenario", "prompt", "in_excel"):
        if files_body[:200] and files_body[:200] in out[field]:
            sys.exit("solve: ## Files content leaked into %s" % field)

json.dump(out, sys.stdout, indent=2, ensure_ascii=False)
PY
)"

printf '%s\n' "$UTT_JSON" > "$DEST/utterance.json"

# --- scaffold ------------------------------------------------------------
mkdir -p "$DEST/solver" "$DEST/answer"

if [ ! -f "$DEST/solver/solve.sh" ] || [ "$FORCE" -eq 1 ]; then
  cat > "$DEST/solver/solve.sh" <<'STUB'
#!/usr/bin/env bash
# solver/solve.sh — regenerate ../answer/*.xlsx from ../files/ ALONE.
#
# NO JAIL (2026-08-26 ruling): solve is the TEACHER.  The exploration
# session may read ../summary.md and ../transcript.json — that is the
# brief.  But this SCRIPT must stay REPRODUCIBLE: it regenerates
# ../answer/ from ../files/ alone, and must NOT read ../answer/ or a
# scratch file left over from the exploration session.  If a number
# cannot be re-derived from ../files/, that is a FINDING (the case
# underdetermines it) -- record it, do not paper over it with a literal.
set -euo pipefail
HERE="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
CASE_ID="$(basename "$(dirname "$HERE")")"

# FILES resolution, in priority order.  A SIBLING ../files must win over
# the corpus path so a clean re-run from a scratch copy stays hermetic
# (reads the copied inputs, not the pristine corpus).
if   [ -n "${CASE_FILES:-}" ];   then FILES="$CASE_FILES"
elif [ -d "$HERE/../files" ];    then FILES="$HERE/../files"
else FILES="/workspace/datasets/microcosmo/crossapp-cases-1224/cases/$CASE_ID/files"
fi
ANSWER="${ANSWER_DIR:-$HERE/../answer}"
mkdir -p "$ANSWER"

[ -d "$FILES" ] || { echo "solve: no files/ at $FILES" >&2; exit 1; }

# ---------------------------------------------------------------------------
# WIRE YOUR SOLVER HERE.  The solver is TWO layers and this script wires them:
#
#   CAPTURE  extract.sh  -- the prg reaches that WORKED, frozen.  rg/jq (and
#                           silo/bin2md where the bytes need them).  This is
#                           the REACH: which bytes, in what order.
#   COMPUTE  solve.py    -- pure processing over what extract.sh emitted.
#                           NO glob/os.walk/listdir: COMPUTE never SEARCHES.
#
# Uncomment both lines below (and delete the exit 3) once they exist:
#
#   "$HERE/extract.sh" "$FILES" > "$HERE/capture.jsonl"
#   exec python3 "$HERE/solve.py" "$HERE/capture.jsonl" "$ANSWER"
#
# Writing solver/solve.py and stopping is the single most common way to ship an
# empty answer/: this script is what the harness runs, so an unreferenced helper
# is DEAD CODE.  Inlining the reach INTO solve.py is the other failure -- it
# passes "two files exist" while collapsing the split; tests/assert-two-layer.sh
# stubs extract.sh and requires solve.py to FAIL rather than silently answer.
#
# Your solver writes .xlsx into "$ANSWER" -- .xlsx plus at most the one
# permitted sidecar session.jsonl; a stray .csv there is a gate failure.
# Verify by re-running solve.sh from a clean copy and confirming answer/
# reproduces by CELL CONTENT.
# ---------------------------------------------------------------------------
echo "solve: not implemented for this case" >&2
exit 3
STUB
  chmod +x "$DEST/solver/solve.sh"
fi

# --- plan.org.txt --------------------------------------------------------
# 9.8: every solved case carries a plan.org.txt at the case ROOT -- that
# exact name, no other convention.  It is INSTANTIATED from org.txt rather
# than written here: a second copy of the work-item text in this script
# would drift from the template the moment either is edited, and the
# template is the thing a human maintains.
#
# Only the body after the ---8<--- marker is emitted.  The lines above it
# are instructions to the human pasting the template, not plan content.
TEMPLATE="$(dirname "$(readlink -f "$0")")/org.txt"
if [ ! -f "$TEMPLATE" ]; then
  echo "solve: missing template: $TEMPLATE" >&2; exit 1
fi

if [ ! -f "$DEST/plan.org.txt" ] || [ "$FORCE" -eq 1 ]; then
  CASE_ID="$CASE_ID" DEST="$DEST" python3 - "$TEMPLATE" "$DEST/utterance.json" \
      > "$DEST/plan.org.txt" <<'PY'
import json, os, sys

tmpl = open(sys.argv[1], encoding="utf-8").read()
utt  = json.load(open(sys.argv[2], encoding="utf-8"))

# Split on the paste marker; everything before it is human instruction.
marker = "---8<---"
if marker not in tmpl:
    sys.exit("solve: org.txt lost its ---8<--- marker; cannot locate plan body")
body = tmpl.split(marker, 2)[-1].split("\n", 1)[1]

# The prompt is quoted inside an Org string -- a raw " would end it early.
prompt = utt["prompt"].strip().replace('"', "'")

body = body.replace("<PROMPT from utterance.json>", prompt)
body = body.replace("<CASE_DIR>", os.environ["DEST"])

sys.stdout.write(
    "; -*- mode: Org;-*-\n"
    "#+TITLE: %s\n"
    "#+STARTUP: overview\n\n"
    "* Dev process setup\n"
    "  Obey .github/copilot-instructions.md / CLAUDE.md,\n"
    "  .github/skills/solve/SKILL.md and its copilot-instructions.md.\n"
    "  This plan restates no rule; those files are the source of truth.\n"
    % os.environ["CASE_ID"]
)
sys.stdout.write(body)
PY
fi

echo "solve: $CASE_ID -> utterance.json, solver/, answer/, plan.org.txt"
