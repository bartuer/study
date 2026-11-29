#!/usr/bin/env bash
# prg-raw.sh — search TWO folders in one pass, so no content is missed (plan 70 E2/E3).
#
#   OUT  the bin2md artifacts `prg-silo.sh corpus DIR` built: what bin2md PARSED.
#   DIR  the original folder: what it did NOT parse (an empty or absent
#        <f>.prg.md -- a `.failed` file, a name-collision refusal, ...).
#
# usage:  prg-raw.sh DIR OUT TERM...     -> JSONL {arm:"OUT"|"DIR", file, line, text}
#         prg-raw.sh --ledger DIR OUT    -> JSONL {file, covered_by:"artifact"|"raw"|null, why?}
#
# MODEL-FREE.  The search is ONE `parallel` line over two `rg --json` arms,
# post-processed by ONE jq program.  All three are GENERATED, written to
# $PRG_ASK_DIR as raw.rg / raw.parallel / raw.jq, then run from those files
# -- so what is on disk is exactly what ran, and `bash raw.parallel` replays it.
#   arm OUT  rg -i -F over OUT/*.prg.md (token lines) + rg -i over OUT/*.prg.jsonl
#            (cell text: the term must sit inside the "v":"..." string, then jq keeps
#            only .v of content/cell rows, so a term that matches a JSON key or a
#            meta value -- "k":"cell" -- is not a hit; 70/Y: 50 s -> 0.5 s).  rg does not follow OUT's
#            symlinks, so the linked originals are not searched twice.
#   arm DIR  rg -a -i -F over every DIR file (any depth) whose flattened OUT
#            link has NO non-empty .prg.md.  -a: a text file bin2md refused is
#            still text; a binary one yields what bytes it has.
#
# THE LEDGER (E3) is the no-silent-drop contract: ONE row per DIR file.
#   artifact  OUT/<flat>.prg.md is non-empty AND OUT/<flat> links to THIS file
#             (a collision-refused file's flattened name belongs to another).
#   raw       no artifact, but the file is non-empty text (no NUL) -> arm DIR reads it.
#   null      neither arm can read it: binary or empty.  why = the .failed
#             reason (bin2md's `degraded`) when there is one.
# The walk is the same one prg-silo.sh corpus links from (any depth, no
# *.prg.*, no dot-paths), and `a/b.txt` flattens to `a__b.txt` the same way.
#
# Exit: 0 ok (no hit is still 0) · 2 usage/deps · 4 DIR/OUT absent · 5 a search failed.
set -euo pipefail

usage() {
  jq -n '{name:"prg-raw.sh", desc:"two-arm raw search (bin2md artifacts OUT + original DIR) and a coverage ledger. NO model.",
    usage:["prg-raw.sh DIR OUT TERM...", "prg-raw.sh --ledger DIR OUT"],
    output:{search:"JSONL {arm:\"OUT\"|\"DIR\", file, line, text}; OUT file = artifact name in OUT, DIR file = path relative to DIR",
            ledger:"JSONL {file, covered_by:\"artifact\"|\"raw\"|null, why?} one row per regular file under DIR (any depth)"},
    env:{PRG_ASK_DIR:"dir that receives the generated raw.rg, raw.jq, raw.parallel (default: a temp dir, removed)",
         PRG_RAW_MAX:"N = rg -m N: at most N hit lines per file per arm (122 U.1; unset = all)"},
    replay:"bash $PRG_ASK_DIR/raw.parallel",
    exit:{"0":"ok","2":"usage/deps","4":"DIR or OUT absent","5":"a search arm failed"}}'
}
case "${1:-}" in -h|--help) usage; exit 0;; "") usage >&2; exit 2;; esac
for c in jq rg parallel; do command -v $c >/dev/null || { echo "prg-raw: $c required" >&2; exit 2; }; done

LEDGER=0; [ "$1" = --ledger ] && { LEDGER=1; shift; }
[ $# -ge 2 ] || { usage >&2; exit 2; }
DIR="$(cd "$1" 2>/dev/null && pwd)" || { echo "prg-raw: DIR '$1' absent" >&2; exit 4; }
OUT="$(cd "$2" 2>/dev/null && pwd)" || { echo "prg-raw: OUT '$2' absent" >&2; exit 4; }
shift 2
[ $LEDGER = 1 ] || [ $# -ge 1 ] || { echo "prg-raw: need at least one TERM" >&2; exit 2; }

# ledger rows, one per DIR file -- the same walk as prg-silo.sh corpus_find.
ledger() {
  # 81 K.3: `find -L` like corpus_find -- a linked file gets its ledger row (a loop = find rc 1, not fatal).
  # 106 R.4: OUT = DIR/prg/all = the session corpus -> walk only purl's <short>_<hex8>/ dirs (as prg-silo.sh does)
  if [ "$OUT" = "$DIR/prg/all" ]; then
    ( cd "$DIR" && find -L . -mindepth 1 -maxdepth 1 -type d -regextype posix-extended -regex '\./[A-Za-z0-9_]*_[0-9a-f]{8}' -print0 \
      | xargs -0 -r -I{} find -L {} -type f ! -name '*.prg.*' ! -path '*/.*' -print0 2>/dev/null || true )
  else ( cd "$DIR" && { find -L . -type f ! -name '*.prg.*' ! -path '*/.*' -print0 2>/dev/null || true; } ); fi | sort -z |
  while IFS= read -r -d '' p; do
    p="${p#./}"; f="${p//\//__}"; L="$OUT/$f"
    if [ "$(readlink "$L" 2>/dev/null)" = "$DIR/$p" ] && [ -s "$L.prg.md" ]; then
      jq -nc --arg f "$p" --arg o "$f.prg.md" '{file:$f, covered_by:"artifact", artifact:$o}'
    elif [ -s "$DIR/$p" ] && LC_ALL=C grep -Iq '[^[:space:]]' "$DIR/$p"; then
      jq -nc --arg f "$p" '{file:$f, covered_by:"raw"}'
    else
      why=""
      [ "$(readlink "$L" 2>/dev/null)" = "$DIR/$p" ] && [ -f "$L.prg.md.failed" ] \
        && why="$(jq -r '.degraded // empty' "$L.prg.md.failed" 2>/dev/null || true)"
      if [ -z "$why" ]; then
        if [ "$(readlink "$L" 2>/dev/null)" != "$DIR/$p" ]; then why="not linked into OUT (flattened-name collision or stale OUT)"
        elif [ ! -s "$DIR/$p" ]; then why="empty file"
        else why="binary, no artifact"; fi
      fi
      jq -nc --arg f "$p" --arg w "$why" '{file:$f, covered_by:null, why:$w}'
    fi
  done
}

if [ $LEDGER = 1 ]; then ledger; exit 0; fi

if [ -n "${PRG_ASK_DIR:-}" ]; then W="$PRG_ASK_DIR"; mkdir -p "$W"; W="$(cd "$W" && pwd)"
else W="$(mktemp -d)"; trap 'rm -rf "$W"' EXIT; fi

# ---- generate the program -------------------------------------------------
E=""; for t in "$@"; do E+=" -e $(printf %q "$t")"; done
# 122 U.1: PRG_RAW_MAX=N -> `rg -m N` on every arm (hit lines per FILE; a ranking caller that only needs
# "is this file hit, by which terms" stops reading a 4 GB cell file after N lines).  Unset = uncapped.
M=""; [ -n "${PRG_RAW_MAX:-}" ] && M=" -m $(printf %d "$PRG_RAW_MAX")"
VRE="$(printf '%s\n' "$@" | sed 's/[][\\.|$(){}?+*^]/\\&/g' | paste -sd'|')"
# rg exits 1 on "no match": that is an answer, not a failure; 2 is a failure.
OK='; s=$?; [ $s -le 1 ]'
{
  printf 'OUT\trg --json --sort path -i -F --no-ignore --hidden%s -g %q%s -- %q%s\n' "$M" '*.prg.md' "$E" "$OUT" "$OK"
  # cell text: anchor the term INSIDE the "v":"..." string, so a term that is
  # also a key or a meta value ("k":"cell", "conf", ...) does not hit every row.
  # 70/Y measured: term `cell` -> 178k of 186k rg lines from one csv, 50 s in jq.
  printf 'OUT\trg --json --sort path -i --no-ignore --hidden%s -g %q -e %q -- %q%s\n' "$M" \
    '*.prg.jsonl' "\"v\":\"(?:[^\"\\\\]|\\\\.)*?(?:$VRE)" "$OUT" "$OK"
  mapfile -d '' RAW < <(ledger | jq -j --arg d "$DIR/" 'select(.covered_by != "artifact") | $d + .file + "\u0000"')
  if [ ${#RAW[@]} -gt 0 ]; then
    printf 'DIR\trg --json --sort path -a -i -F --no-ignore%s%s --' "$M" "$E"
    printf ' %q' "${RAW[@]}"; printf '%s\n' "$OK"
  fi
} > "$W/raw.rg"

cat > "$W/raw.jq" <<'JQ'
# input: `ARM<TAB>rg --json row` lines (parallel --tagstring).  output: {arm,file,line,text}.
# $dir = abs DIR (DIR-arm paths are made relative to it); $ARGS.positional = the TERMs.
def str: .text // (.bytes | @base64d);
($ARGS.positional | map(ascii_downcase)) as $terms
| capture("^(?<arm>[^\t]*)\t(?<j>.*)$") | .arm as $arm | (.j | fromjson)
| select(.type == "match") | .data
| (.path | str) as $p | (.lines | str | rtrimstr("\n") | rtrimstr("\r")) as $t
| if $arm == "DIR" then {arm: $arm, file: ($p | ltrimstr($dir + "/")), line: .line_number, text: $t[:500]}
  elif ($p | endswith(".prg.jsonl")) then
    # cell text only: drop meta rows (schema/file/table/...), keep .v of content and k=cell rows
    ($t | fromjson? // null) as $r
    | select($r != null and ($r.k == null or $r.k == "cell") and $r.v != null)
    | ($r.v | tostring) as $v
    | select(($v | ascii_downcase) as $lv | any($terms[]; . as $x | $lv | contains($x)))
    | {arm: $arm, file: ($p | split("/") | last), line: .line_number, text: $v[:500]}
  # line 1 of a .prg.md is bin2md's provenance header ({"source":<abs path>,...}): a term
  # that matches the PATH would hit every file, so it is not content.
  elif .line_number == 1 and ($t | startswith("{\"source\":")) then empty
  else {arm: $arm, file: ($p | split("/") | last), line: .line_number, text: $t[:500]} end
JQ

{
  printf 'parallel --will-cite -k -j3 --colsep %q --tagstring {1} eval {2} :::: %q' '\t' "$W/raw.rg"
  printf ' | jq -cR --arg dir %q -f %q --args' "$DIR" "$W/raw.jq"
  printf ' %q' "$@"; printf '\n'
} > "$W/raw.parallel"

# ---- run exactly what was written -----------------------------------------
bash -o pipefail "$W/raw.parallel" || { echo "prg-raw: a search arm failed (see $W/raw.parallel)" >&2; exit 5; }
