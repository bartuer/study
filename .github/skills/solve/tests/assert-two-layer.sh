#!/usr/bin/env bash
# assert-two-layer.sh — the :test_tool: for plan 256 item 9.8b.
#
# Lands the :hard-rule: "THE SOLVER HAS TWO LAYERS, AND THE SPLIT IS THE
# POINT" into a gate.  Given a CASE_DIR whose solver/ is implemented (not a
# stub), assert the EXPLORE/CAPTURE/COMPUTE split is real, not cosmetic:
#
#   (a) solver/extract.sh exists            — the CAPTURE layer, by that name
#   (b) extract.sh invokes rg AND jq        — it is a real prg reach
#   (c) solve.py contains NO glob/os.walk/  — COMPUTE does not SEARCH; the
#       listdir call                          shell layer locates evidence
#   (d) STRONGER ARM: stub extract.sh to emit nothing and confirm solve.py
#       FAILS rather than silently answering.  If it still answers, the reach
#       never moved into the shell layer and the split is cosmetic.
#
# WHY (d) is the load-bearing check.  "Two files" is trivially satisfiable by
# a solve.py that walks the directory itself and ignores extract.sh entirely.
# (a)-(c) are necessary but weak; (d) proves the DEPENDENCY — that solve.py's
# answer actually flows THROUGH the capture layer.
#
# :do-not: this gate does NOT require silo or bin2md.  Measured across the
# existing captures the verbs are rg (9) and jq (16); silo/bin2md appear
# zero times.  A reach is whatever got the bytes -- forcing the other two in
# would be gaming the list, not measuring the split.
#
# A STUB solver (solve.sh exits 3 "not implemented") is reported INCOMPLETE
# (exit 4), never PASS: the split is unassessable on a case nobody wrote.
set -uo pipefail

CASE_DIR="${1:-}"
[ -n "$CASE_DIR" ] || { echo "usage: assert-two-layer.sh CASE_DIR" >&2; exit 2; }
[ -d "$CASE_DIR" ] || { echo "not a directory: $CASE_DIR" >&2; exit 2; }

SOLVER_DIR="$CASE_DIR/solver"
SOLVE_SH="$SOLVER_DIR/solve.sh"
[ -x "$SOLVE_SH" ] || { echo "no executable solver/solve.sh in $CASE_DIR" >&2; exit 2; }

fail=0
bad() { printf 'FAIL: %s\n' "$*"; fail=$((fail+1)); }
ok()  { printf 'ok:   %s\n' "$*"; }

# A stub solver cannot be assessed for the split.
if grep -qE '^[[:space:]]*exit 3' "$SOLVE_SH" && grep -q 'not implemented' "$SOLVE_SH"; then
  echo "TWO-LAYER: INCOMPLETE — solver is an unimplemented stub; split unassessable."
  exit 4
fi

# ---- (a) extract.sh exists ----------------------------------------------
EXTRACT="$SOLVER_DIR/extract.sh"
if [ -f "$EXTRACT" ]; then
  ok "(a) solver/extract.sh present"
else
  bad "(a) solver/extract.sh missing — the CAPTURE layer must be a file named extract.sh"
fi

# ---- (b) extract.sh invokes rg AND jq -----------------------------------
if [ -f "$EXTRACT" ]; then
  grep -qwE 'rg' "$EXTRACT" && ok "(b) extract.sh invokes rg" \
    || bad "(b) extract.sh does not invoke rg — not a byte-prefiltered reach"
  grep -qwE 'jq' "$EXTRACT" && ok "(b) extract.sh invokes jq" \
    || bad "(b) extract.sh does not invoke jq — the sidecar is not decoded in the reach"
fi

# ---- (c) solve.py does not SEARCH ---------------------------------------
# Locating WHICH file/sheet matters is the shell layer's job.  A directory
# walk or lexical file match in solve.py means the reach did not move.
SOLVE_PY="$SOLVER_DIR/solve.py"
if [ -f "$SOLVE_PY" ]; then
  hits="$(grep -nE '(^|[^A-Za-z0-9_.])(glob\.glob|glob\.iglob|os\.walk|os\.listdir|\.rglob\(|\.iterdir\()' "$SOLVE_PY" \
          | grep -vE '^[0-9]+:[[:space:]]*#' || true)"
  if [ -n "$hits" ]; then
    bad "(c) solve.py SEARCHES — COMPUTE must not locate evidence:"
    printf '%s\n' "$hits" | sed 's/^/        /'
  else
    ok "(c) solve.py contains no glob/os.walk/listdir — it does not search"
  fi
else
  bad "(c) no solver/solve.py — the COMPUTE layer is missing"
fi

# ---- (d) STRONGER ARM: stub the reach, solve.py must FAIL ----------------
# Run the real solver once (baseline), then again with extract.sh replaced by
# a no-op that emits nothing.  A genuinely two-layer solver loses its input
# and FAILS; a cosmetic split re-derives the reach and answers anyway.
if [ -f "$EXTRACT" ] && [ -f "$SOLVE_PY" ]; then
  T="$(mktemp -d)"; trap 'chmod -R u+rwX "$T" 2>/dev/null; rm -rf "$T"' EXIT
  cp -a "$CASE_DIR" "$T/case"
  # Assemble files/ if the case only carries corpus_dir (real layout).
  if [ ! -d "$T/case/files" ] && [ -f "$T/case/utterance.json" ]; then
    CORPUS="$(python3 -c 'import json,sys;print(json.load(open(sys.argv[1])).get("corpus_dir",""))' \
              "$T/case/utterance.json" 2>/dev/null || true)"
    [ -n "$CORPUS" ] && [ -d "$CORPUS/files" ] && cp -a "$CORPUS/files" "$T/case/files"
  fi

  rm -rf "$T/case/answer"; mkdir -p "$T/case/answer"
  if ( cd "$T/case/solver" && ./solve.sh >"$T/base.log" 2>&1 ); then
    base_xlsx=$(find "$T/case/answer" -name '*.xlsx' 2>/dev/null | wc -l)
    if [ "$base_xlsx" -eq 0 ]; then
      bad "(d) baseline run produced no .xlsx — cannot assess the split"
    else
      printf '#!/usr/bin/env bash\nexit 0\n' > "$T/case/solver/extract.sh"
      chmod +x "$T/case/solver/extract.sh"
      rm -rf "$T/case/answer"; mkdir -p "$T/case/answer"
      if ( cd "$T/case/solver" && ./solve.sh >"$T/stub.log" 2>&1 ); then
        n=$(find "$T/case/answer" -name '*.xlsx' 2>/dev/null | wc -l)
        if [ "$n" -gt 0 ]; then
          bad "(d) solve.py STILL produced an answer with extract.sh neutered — the split is COSMETIC; solve.py re-derives the reach"
        else
          ok "(d) solve.py produced no .xlsx once extract.sh was neutered, exiting 0 — acceptable (no silent answer)"
        fi
      else
        ok "(d) solve.py FAILED once extract.sh emitted nothing — the reach genuinely flows through the capture layer"
      fi
    fi
  else
    bad "(d) real solver failed on the baseline run:"
    sed 's/^/        /' "$T/base.log" | tail -15
  fi
fi

if [ "$fail" -eq 0 ]; then echo "TWO-LAYER: PASS"; exit 0; fi
echo "TWO-LAYER: FAIL ($fail)"
exit 1
