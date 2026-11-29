#!/usr/bin/env bash
# assert-no-miss.sh -- plan 70 E4.  No content is missed: every planted token
# comes back from prg-raw.sh, and every ledger null is an image or a `.failed`.
#
# CASES (deterministic, no hand curation): every crossapp-cases-1224 case whose
# files/ has a subdir (5 at 70 authoring, 21 files that `-maxdepth 1` never
# read), then cases with a top-level .txt or .eml, ordered by cksum(case id),
# up to N.  Each case is copied (no *.prg.*) to a temp dir; DIR is never the
# dataset, so the dataset is never written.
#
# PLANTS, one unique token each, appended to the temp copy:
#   txt   the first top-level *.txt                     (bin2md text path)
#   eml   the first top-level *.eml                     (bin2md text path)
#   sub   the first text-like file in a subdir, else a NEW sub/<..>.txt
#         (the depth fix: E1 flattens a/b -> a__b)
#   coll  a top-level file named <subdir>__<name> beside a planted sub file:
#         one of the pair is refused by corpus, so it can ONLY come back
#         through arm DIR (the raw arm, E2) -- both tokens must return.
# The bench fails unless txt, eml, sub and coll were each planted >= 1 time.
#
# PER CASE: corpus -> prg-raw.sh DIR OUT <tokens> -> each token hit in the
# file it was planted in (OUT arm: the flattened artifact; DIR arm: the path);
# prg-raw.sh --ledger: one row per DIR file, and every null is an image or has
# a <flat>.prg.md.failed.
# TSV (stdout): case files artifact raw null plants hit ms
# usage: assert-no-miss.sh [N=20]   env: XCASES
set -uo pipefail
export LC_ALL=C
N="${1:-20}"
HERE="$(cd "$(dirname "$0")/.." && pwd)"
X="${XCASES:-/workspace/datasets/microcosmo/crossapp-cases-1224}"
RAW="$HERE/prg-raw.sh"; SILO="$HERE/prg-silo.sh"
for d in jq rg parallel bin2md rsync; do command -v $d >/dev/null || { echo "missing $d" >&2; exit 2; }; done
[ -d "$X/cases" ] || { echo "no dataset at $X" >&2; exit 2; }
T=$(mktemp -d); OUTS=()
# ms from $EPOCHREALTIME: `date +%s%3N` printed nanoseconds on this box (2026-10-03).
now_ms() { local e="${EPOCHREALTIME/./}"; echo $(( e / 1000 )); }
trap 'rm -rf "$T" "${OUTS[@]}"' EXIT
IMG='\.(png|jpe?g|gif|bmp|tiff?|heic|webp|svg|ico)$'

# ---- case list ------------------------------------------------------------
{ for c in "$X"/cases/*/; do
    [ -d "$c/files" ] || continue
    [ -n "$(find "$c/files" -mindepth 1 -maxdepth 1 -type d -print -quit)" ] && printf '0\t%s\n' "$(basename "$c")"
  done
  for c in "$X"/cases/*/; do
    [ -d "$c/files" ] || continue
    [ -n "$(find "$c/files" -mindepth 1 -maxdepth 1 -type d -print -quit)" ] && continue
    compgen -G "$c/files/*.txt" >/dev/null || compgen -G "$c/files/*.eml" >/dev/null || continue
    id=$(basename "$c"); printf '1%s\t%s\n' "$(printf %s "$id" | cksum | cut -d' ' -f1)" "$id"
  done; } | sort -k1,1n -s | head -n "$N" | cut -f2 > "$T/cases"
[ "$(wc -l < "$T/cases")" -eq "$N" ] || { echo "FAIL: only $(wc -l < "$T/cases") cases, need $N" >&2; exit 1; }

plant() {  # file kind -> prints {token, file(rel), kind}
  local f="$1" k="$2" tok
  tok="zqplant$k$(printf %s "$f" | cksum | cut -d' ' -f1)"
  printf '\n%s\n' "$tok" >> "$f"
  jq -nc --arg t "$tok" --arg f "${f#"$D"/}" --arg k "$k" '{token:$t, file:$f, kind:$k}'
}

printf 'case\tfiles\tartifact\traw\tnull\tplants\thit\tms\n'
bad=0; : > "$T/kinds"
while read -r id; do
  t0=$(now_ms)
  D="$T/$id"; mkdir -p "$D"
  rsync -a --exclude='*.prg.*' "$X/cases/$id/files/" "$D/" \
    || { echo "FAIL $id: copy" >&2; bad=$((bad+1)); continue; }
  chmod -R u+w "$D"
  : > "$T/plants"
  f=$(find "$D" -maxdepth 1 -type f -iname '*.txt' -size +0 | sort | head -1); [ -n "$f" ] && plant "$f" txt >> "$T/plants"
  f=$(find "$D" -maxdepth 1 -type f -iname '*.eml' -size +0 | sort | head -1); [ -n "$f" ] && plant "$f" eml >> "$T/plants"
  sd=$(find "$D" -mindepth 1 -maxdepth 1 -type d ! -name '.*' | sort | head -1)
  if [ -n "$sd" ]; then
    f=$(find "$sd" -type f -regextype posix-extended -iregex '.*\.(txt|eml|md|csv)$' -size +0 | sort | head -1)
    [ -n "$f" ] || { f="$sd/zq planted note.txt"; echo "planted note" > "$f"; }
    plant "$f" sub >> "$T/plants"
    # collision: <subdir>__<name> at top level, same flattened name as $f
    rel="${f#"$D"/}"; cf="$D/${rel//\//__}"
    [ -e "$cf" ] || { cp "$f" "$cf"; plant "$cf" coll >> "$T/plants"; }
  fi
  jq -r .kind "$T/plants" >> "$T/kinds"

  O=$("$SILO" corpus "$D" 2>"$T/silo.err") || { echo "FAIL $id: corpus rc=$? $(head -c 200 "$T/silo.err")" >&2; bad=$((bad+1)); continue; }
  OUTS+=("$O")
  "$RAW" --ledger "$D" "$O" > "$T/ledger" 2>"$T/raw.err" || { echo "FAIL $id: ledger $(head -c 200 "$T/raw.err")" >&2; bad=$((bad+1)); continue; }
  mapfile -t TOKS < <(jq -r .token "$T/plants")
  : > "$T/hits"
  if [ ${#TOKS[@]} -gt 0 ]; then
    "$RAW" "$D" "$O" "${TOKS[@]}" > "$T/hits" 2>"$T/raw.err" || { echo "FAIL $id: prg-raw rc=$? $(head -c 200 "$T/raw.err")" >&2; bad=$((bad+1)); continue; }
  fi

  # ledger: one row per DIR file, nulls only for images / .failed
  nf=$( (cd "$D" && find . -type f ! -name '*.prg.*' ! -path '*/.*') | wc -l)
  nl=$(wc -l < "$T/ledger")
  [ "$nf" -eq "$nl" ] || { echo "FAIL $id: ledger has $nl rows for $nf files" >&2; bad=$((bad+1)); }
  while IFS= read -r p; do
    fl="${p//\//__}"
    if ! printf %s "$p" | grep -Eiq "$IMG" && [ ! -f "$O/$fl.prg.md.failed" ]; then
      echo "FAIL $id: ledger null '$p' is neither an image nor .failed" >&2; bad=$((bad+1))
    fi
  done < <(jq -r 'select(.covered_by==null)|.file' "$T/ledger")

  # every planted token back, from the file it was planted in
  hit=0; np=$(wc -l < "$T/plants")
  while IFS=$'\t' read -r tok pf kind; do
    fl="${pf//\//__}"
    if jq -e --arg t "$tok" --arg pf "$pf" --arg fl "$fl" -s \
         'any(.[]; (.text|ascii_downcase|contains($t)) and
                   ((.arm=="DIR" and .file==$pf) or (.arm=="OUT" and (.file==($fl+".prg.md") or .file==($fl+".prg.jsonl")))))' \
         "$T/hits" >/dev/null; then hit=$((hit+1))
    else echo "FAIL $id: planted $kind token '$tok' in '$pf' not returned" >&2; bad=$((bad+1)); fi
  done < <(jq -r '[.token,.file,.kind]|@tsv' "$T/plants")

  read -r na nr nn < <(jq -rs '[(map(select(.covered_by=="artifact"))|length), (map(select(.covered_by=="raw"))|length), (map(select(.covered_by==null))|length)]|@tsv' "$T/ledger")
  printf '%s\t%s\t%s\t%s\t%s\t%s\t%s\t%s\n' "$id" "$nf" "$na" "$nr" "$nn" "$np" "$hit" "$(( $(now_ms) - t0 ))"
done < "$T/cases"

for k in txt eml sub coll; do
  grep -qx "$k" "$T/kinds" || { echo "FAIL: no '$k' plant in $N cases -- the bench did not test it" >&2; bad=$((bad+1)); }
done
echo "plants: $(sort "$T/kinds" | uniq -c | awk '{printf "%s=%s ", $2, $1}')" >&2
if [ $bad -ne 0 ]; then echo "assert-no-miss: FAIL ($bad)" >&2; exit 1; fi
echo "assert-no-miss: PASS ($N cases)" >&2
