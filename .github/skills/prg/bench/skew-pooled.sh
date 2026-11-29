#!/usr/bin/env bash
# skew-pooled.sh — does blowup GROW as the corpus pools? (6.12 gate)
#
# WHY PER-CASE SKEW IS THE WRONG FRAME.  skew-scaling.sh measures each
# case in isolation, and every case is small, so every case looks cheap.
# But 6.12's own justification is conditional: sort-merge "is justified
# only if stage 3 must scale to the full 6 703-workbook tree."  A tree is
# not 1 224 independent small problems -- it is ONE corpus.  The cost
# term sum(postings^2) is superlinear in corpus size precisely because a
# value like "0" or "Notes" accumulates postings from EVERY case it
# appears in.  Pooling is therefore the only honest model of the full
# tree, and the derivative -- not the value -- is the decision.
#
# METHOD.  Cache colvals per case once, then pool an increasing number of
# cases and recompute the aggregate at each size.  If blowup is flat, the
# quadratic is a constant factor and 6.12 closes unbuilt.  If blowup
# climbs with corpus size, the quadratic is existential at tree scale and
# the sweep must be built.
#
# Emits:  n_cases  n_cols  distinct  sum_p  sum_p2  blowup  worst_val_postings
set -u
SKILL_DIR="$(cd "$(dirname "$0")/.." && pwd)"
JOIN="$SKILL_DIR/prg-join.sh"
CACHE="${CACHE:-/tmp/cvcache}"
mkdir -p "$CACHE"

# ---- stage 1: cache colvals per case (skip ones already cached) --------
cache_one() {
  local f="$1" key
  key=$(printf '%s' "$f" | tr -c 'A-Za-z0-9' '_')
  [ -s "$CACHE/$key" ] && return 0
  timeout 120 "$JOIN" colvals "$f" 2>/dev/null | jq -r '.vals[]? // empty' \
    2>/dev/null | sort -u > "$CACHE/$key.tmp" || { rm -f "$CACHE/$key.tmp"; return 0; }
  mv "$CACHE/$key.tmp" "$CACHE/$key" 2>/dev/null
}

if [ "${1:-}" = "--cache" ]; then
  shift
  while read -r f; do cache_one "$f"; done
  exit 0
fi

# ---- stage 2: pooled curve --------------------------------------------
# NOTE: each cached file holds the DISTINCT values of one case, so a value
# appearing in k cases contributes k postings at pool level -- exactly the
# cross-case accumulation that makes the full tree different from a case.
printf 'n_cases\tn_files\tdistinct\tsum_p\tsum_p2\tblowup\tworst\n'
files=$(ls "$CACHE" | grep -v '\.tmp$' | sort)
total=$(printf '%s\n' "$files" | grep -c . || true)
for n in 1 2 4 8 16 32 64 128 256 512 1024; do
  [ "$n" -gt "$total" ] && break
  printf '%s\n' "$files" | head -"$n" | sed "s|^|$CACHE/|" | tr '\n' '\0' \
  | xargs -0 cat 2>/dev/null | sort | uniq -c \
  | awk -v n="$n" '
      { d++; p+=$1; p2+=$1*$1; if ($1>w) w=$1 }
      END { if (d) printf "%d\t%d\t%d\t%d\t%d\t%.1f\t%d\n", n, n, d, p, p2, p2/p, w }'
done
