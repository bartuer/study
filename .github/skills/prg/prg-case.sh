#!/usr/bin/env bash
# prg-case.sh — inventory a CASE FOLDER: what is here, and how do I read it?
#
# The sixth prg SOURCE, beside repo / log / trace / corpus / silo.  Its corpus
# is ONE case folder — a delivery as it actually arrived, mixed formats:
#
#   files/   9 xlsx + 1 pdf + 2 csv + 1 txt + 1 eml + 1 R + 8 sidecars
#
# WHY THIS EXISTS AND PLAIN `ls` DOES NOT DO IT
# `ls` answers "what files", and that is the question NOBODY has.  The real
# question is "what can I READ, and HOW" — and the answer differs per file:
# a workbook with a fresh sidecar is a jsonl read, the same workbook without
# one is a bin2md parse, and a csv beside it is neither.  Three access paths,
# indistinguishable from the filename alone.  This resolves all three in one
# pass and says so per file, so a caller never guesses.
#
# THE MEASURED GAP THIS CLOSES.  RE-MEASURED on the 1,224-case corpus:
# 18,035 source files carry a sidecar and 249 (1.4%) do NOT.  The csv/txt/eml
# that once dominated this gap are now FULLY indexed, so the old "a third of
# every delivery is invisible" claim is dead — do not restore it.
#
# What remains is a real but NARROW residue, and it is still worth routing on:
#   236 of 249  binary media — 119 png, 74 jpg, 39 pdf, 3 jpeg, 1 tif
#    13 of 249  scientific/archive blobs — 5 dta, 2 zip, shp/shx/dbf, kmz, npz
#     1 of 249  a csv, and it is ZERO BYTES (nothing to index; not a gap)
# Binary media stays unindexable, which is the same point the `media:N` note
# makes.  A caller still cannot tell from a filename which of the three access
# paths applies, and that is what this verb resolves.
#
# COUNT INPUTS, NOT ARTIFACTS.  Divide only by real source documents.  Exclude
# `*.prg.md`, `*.prg.jsonl` AND `*.prg.md.failed`: the extractor INGESTED ITS
# OWN `.failed` markers (39 of 41 have sidecars), which inflates the numerator
# and makes coverage look better than it is.  Counting `*.prg.md` as unindexed
# sources instead pushes the answer to 14.7%.  Both directions are wrong.
#
# !! `source` IS NOT `kind`.  `kind` is what the file IS (workbook, table,
# mail); `source` is how you READ it (index, binary, text).  Route on `source`,
# describe with `kind`.  A caller that switches on the extension will get the
# sidecar case wrong every time.
#
# !! A BARE TEXT FILE IS NOT A MISSING INDEX.  `source=text` is final — do not
# "fix" it by generating a sidecar.  See prg-source.sh.
#
# !! A SIDECAR IS A TEXT FILE -- `rg` IT BEFORE YOU `jq` IT.  The sidecar is
# JSONL, so the rg -l PREFILTER rule from SKILL.md applies to its LINES: rg
# cheaply drops the rows that cannot match, jq parses only survivors.  Measured
# on this corpus (37MB sidecar, 42,403 data rows, one column projected):
#     jq over the whole stream ............ 4.99s
#     rg '"c":4' | jq (identical output) ... 0.17s     29x, byte-identical
# The prefilter is LOSSLESS only when the rg pattern CANNOT be narrower than
# the jq predicate -- rg over-selects, jq decides.  `"c":4` is implied by
# `.c==4`, so it is safe; a pattern on `.v` would NOT be.
#
# !! DO NOT QUOTE 29x AS THIS TOOL'S SPEEDUP.  That is the ceiling for ONE
# column on ONE file -- the narrowest possible prefilter.  `diff` projects
# THREE columns across TWO files and then runs its guards, so rg keeps far
# more lines and the end-to-end win is 2.6x (4795ms -> 1835ms, case-bench.sh).
# Still worth having, but the honest number is the one the bench prints, not
# the microbenchmark that motivated the change.  Selectivity IS the speedup:
# the wider the projection, the less the prefilter buys.
#
# !! A FILE THAT FAILED EXTRACTION IS PIXELS, NOT AN EMPTY FILE -- AND THE
# MODEL, NOT OCR, IS THE READER.  `source=vision` means bin2md tried and left
# a `.failed` sidecar (`degraded` carries why).  Measured: 39 of 1,264 corpus
# pdfs (3%) across 30 cases, ALL verified fonts=0/chars=0 -- genuine scans, not
# a parser bug.  Two rules, both learned by measuring:
#
#   1. DO NOT OCR.  A tesseract `-l eng` pass on a corpus page dropped every
#      checkbox: the source shows "[x] Psychological  [ ] Speech-Language",
#      the OCR text lists all five assessments as clean prose.  "Which were
#      proposed?" then has NO answer in the text, and nothing marks it as
#      lossy -- a confident, incomplete result, which is the failure mode this
#      whole tool exists to prevent.  The vision model read the SAME page and
#      preserved checkbox state.  The corpus is full of exactly the glyphs OCR
#      mangles: 918 sidecars carry non-ASCII, dominated by symbols/math/marks
#      (<=, >=, +/-, ->, mu, degree, Sigma, epsilon, Delta).  A single-language
#      OCR sweep over that is invalid by construction.
#   2. RENDER, THEN LOOK.  `render` writes png pages and stops.  The agent
#      already HAS a vision-capable eye; the tool's job is to hand it pixels,
#      not to guess at glyphs with a second-rate transcriber.  Rendering is
#      model-free (pdftoppm) so the tool keeps the no-LLM contract.
#
# `read` on a vision file EXITS 6 rather than printing nothing -- empty output
# with exit 0 is indistinguishable from "this file says nothing".
#
# Subverbs:
#   ls    DIR [--kind K] [--source S]  -> one inventory record per file
#   stat  DIR [--by kind|source|ext]   -> rolled-up counts
#   read  DIR FILE                     -> that file's content on stdout
#   plan  DIR                          -> per-file command a caller would run
#   diff  DIR A B --sheet S --key C[,C] --val C  -> keyed row diff of 2 books
#
# Env: PRG_XTRACE writes a bash execution trace (see prg-source.sh).  Off by
#      default: no cost, no output change.  Use it to decompose ONE tool call
#      into its fork census -- the session stream cannot see inside a
#      subprocess.  Two forms, chosen by SUFFIX:
#
#        *.txt|*.trace|*.log -> ONE file, appended by every prg tool.  Use
#        this to read a whole pipeline in order:
#          PRG_XTRACE=/tmp/trace.txt prg-join.sh model DIR >/dev/null
#          awk '{sub(/^\++[0-9.]+ /,""); print $1}' /tmp/trace.txt \
#            | sort | uniq -c | sort -rn      # which script, how many lines
#
#        anything else -> a DIRECTORY of <tool>.<pid>.trace files.  Use this
#        for a parallel bench, where one file per process avoids interleaving:
#          PRG_XTRACE=/tmp/xt prg-case.sh ls DIR >/dev/null
#          awk '{sub(/^\++[0-9.]+ [^ ]+ /,""); print $1}' /tmp/xt/*.trace \
#            | sort | uniq -c | sort -rn
#
# Exit: 0 ok · 2 bad args/deps · 4 folder absent · 5 unreadable file.
set -euo pipefail

HERE="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
PRETTY=0
BY=kind
FILTER_KIND=""
FILTER_SOURCE=""
SHEET=""
KEYC=""
VALC=""
SCOPEC=""
# `sheets` is OPT-IN because it is not cheap: MEASURED on the corpus's
# largest folder (143 MB, 16 files), `ls` costs 8586 ms with it and 242 ms
# without -- 97% of the verb, for a field a listing rarely needs.  The cost
# is inherent: prg_sheets must scan the WHOLE sidecar to collect distinct
# sheet names, and two sidecars there are 50.8 MB each.  See plan 264 G4.
WITH_SHEETS=0

command -v jq >/dev/null || { echo "prg-case: jq required" >&2; exit 2; }

# shared three-way resolver: index / binary / text, plus staleness.
# NOT reimplemented here -- prg-silo.sh reads the same rule from the same file.
# shellcheck source=prg-source.sh
. "$HERE/prg-source.sh"

usage() {
  # --help is JSON so a model needs no second document, and so a caller can
  # branch on it.  Same contract as prg-silo.sh --help.
  jq -n '{
    name: "prg-case.sh",
    desc: "inventory a case folder: one record per file, with its access path. NO LLM.",
    ocr_ruling: "source=vision means text extraction FAILED (see .degraded): the content is pixels. RENDER it and LOOK at the pages with your own vision. DO NOT OCR -- measured: tesseract -l eng dropped every checkbox on a corpus page, yielding confident incomplete prose; 918 corpus sidecars carry non-ASCII (math/symbols/marks) that single-language OCR mangles.",
    subverbs: {
      ls:   "DIR [--kind K] [--source S] [--with-sheets] -> {path,ext,kind,source,sidecar,bytes,sheets?,media?,peer?}",
      "  sheets?": "distinct sheet names -- OPT-IN via --with-sheets, null otherwise. Counting them scans the WHOLE sidecar: MEASURED 279 ms -> 9397 ms (33.7x) on a 143 MB folder, same 16 rows. Ask for it when you need to compare near-duplicates; skip it to just list.",
      "  media?": "count of embedded images (figures/scans). A sidecar indexes CELLS; a figure is not a cell, so media>0 means part of this file is UNREADABLE by rows/grep -- go look at it another way or say so.",
      "  peer?":  "size of this file'"'"'s near-duplicate family (v2/- Copy/(1)/rev). FLAG ONLY -- never auto-picks a winner: which member supersedes which is stated in prose, not in the bytes. Compare sheets/bytes, then go read the email or Notes tab.",
      stat: "DIR [--by kind|source|ext]  -> {key, n, bytes}",
      read: "DIR FILE                    -> content on stdout (routes on source)",
      plan: "DIR                         -> {path, source, cmd} the command per file",
      diff: "DIR A B --sheet S --key C[,C] --val C -> {key,from,to,status} keyed row diff",
      render: "DIR FILE -> {dir,pages,total_pages,withheld,files} png pages for a VISION read. Caps at PRG_RENDER_MAX=8 pages @ PRG_RENDER_DPI=200 and reports withheld. No OCR, no model.",
      refresh: "DIR -> {refreshed,cached,failed,join} rebuild missing/stale sidecars in ONE bin2md --batch, then the folder join model if anything changed. bin2md decides staleness and reports it per row as cached; this never computes it -- the shell stat-loop that did cost 2238ms to decide nothing where --batch does the work in 5ms."
    },
    source_values: {
      index:  "fresh .prg.jsonl/.prg.md sidecar exists; read that, never the binary",
      binary: "xlsx/pdf/docx with no fresh sidecar; parse on demand via bin2md (the ONE extractor -- `read` uses it, so this branch and the index branch agree by construction)",
      text:   "csv/tsv/txt/eml/R/py/sql/json/md; read directly. FINAL, not a to-do.",
      vision: "extraction FAILED (.failed sidecar; see .degraded) -- a scan/image-only file. `render` it and READ THE PAGES YOURSELF. Never OCR; never report it as empty."
    },
    skipped: ["~$* lock files", "*.prg.jsonl / *.prg.md sidecars (reported as a field)"],
    exit: {"0":"ok","2":"bad args/deps","3":"unsupported for this verb","4":"folder absent","5":"unreadable file","6":"no text layer -- render and LOOK (vision), do not OCR"}
  }'
}

args=(); while [ $# -gt 0 ]; do case "$1" in
  --pretty) PRETTY=1; shift;;
  --by)     BY="${2:?--by needs kind|source|ext}"; shift 2;;
  --kind)   FILTER_KIND="${2:?--kind needs a value}"; shift 2;;
  --source) FILTER_SOURCE="${2:?--source needs a value}"; shift 2;;
  --sheet)  SHEET="${2:?--sheet needs a name}"; shift 2;;
  # NOT --sheets: `--sheet NAME` (diff) already exists and takes a value, so
  # a plural bare flag one letter away is a trap for both humans and models.
  --with-sheets) WITH_SHEETS=1; shift;;
  --key)    KEYC="${2:?--key needs col number(s)}"; shift 2;;
  --val)    VALC="${2:?--val needs a col number}"; shift 2;;
  --scope)  SCOPEC="${2:?--scope needs a col number}"; shift 2;;
  -h|--help) usage; exit 0;;
  *) args+=("$1"); shift;;
esac; done
set -- "${args[@]:-}"
SUB="${1:-}"; shift || true

# Validate the SUBVERB before the folder: a mistyped subverb must not report
# "folder absent", which sends the caller looking at the wrong thing.
case "$SUB" in
  ls|stat|read|plan|diff|render|refresh) ;;
  ""|-h|--help) usage; exit 0;;
  *) echo "prg-case: unknown subverb '$SUB'" >&2; usage >&2; exit 2;;
esac

DIR="${1:-}"; shift || true
[ -n "$DIR" ] || { echo "prg-case: $SUB needs a DIR" >&2; exit 2; }
[ -d "$DIR" ] || { echo "prg-case: '$DIR' absent" >&2; exit 4; }

# A case folder may BE the case root (with files/ inside) or the files/ dir
# itself.  Callers have both shapes in hand; accept either rather than making
# them remember which.  files/ wins when present.
#
# THE TWO START-POINT FILES ARE SOURCES (256 item 10.4b, 2026-08-26 ruling).
# `summary.md` and `transcript.json` live at the case ROOT, NOT in files/ --
# so descending into files/ turned them into unindexed strays: the delivery's
# own decision record (summary.md) and the interview it came from
# (transcript.json) were invisible to the inventory.  Unlike utterance.json /
# solver/ / answer/ (20 seeded cases only), these two exist for ALL 1,224
# cases -- the single largest source in the corpus.  Keep the case ROOT so the
# inventory can list them as first-class entries beside files/.
CASEROOT=""
if [ -d "$DIR/files" ]; then CASEROOT="$DIR"; DIR="$DIR/files"; fi

# ---- the inventory ----------------------------------------------------------
# One record per readable file.  find -print0 because a real delivery has
# spaces AND parentheses in filenames ("gene list for fig 2 (SR).xlsx"), and
# word-splitting them silently drops files.
inventory() {
  local f base ext kind bytes sheets media degraded _sz _pt
  # SIZE PREPASS -- one `find -printf` instead of one `stat` fork per file.
  # Measured on the 122-file jail: 122 stat spawns cost ~305 ms; this prepass
  # costs ~5 ms and answers for every file at once.  NUL-delimited on BOTH
  # fields so a path containing a tab or newline cannot desync the pairs.
  # The same pass also fills PRG_MTIME, which prg_is_stale reads INSTEAD of
  # forking 2 stat + 1 awk per file (measured 1.548 s over 122 files).  It
  # must be declared -g: prg_is_stale is called from prg_resolve, a different
  # function, and a plain `declare -A` here would be local to inventory.
  local _mt
  declare -A SZ=()
  declare -gA PRG_MTIME=()
  while IFS= read -r -d '' _sz && IFS= read -r -d '' _mt && IFS= read -r -d '' _pt; do
    # !! TRUNCATE TO 3 DECIMALS.  `find -printf %T@` emits TEN decimal places
    # (1788147427.8520571020) where `stat -Lc %.3Y` emits three
    # (1788147427.852).  prg_is_stale compares them as integers with the dot
    # removed, so a 10-decimal value from here against a 3-decimal value from
    # a stat fallback compares 17 digits to 13 -- every file would read as
    # ~10000x newer than its sidecar, i.e. UNIVERSALLY STALE, silently.
    # Pad-then-cut, so it is exact for ANY number of decimals: a coarse
    # filesystem can emit "1788147427" or "1788147427.8", and a plain
    # cut-after-3 returns EMPTY for those, silently reverting every file to
    # the stat fallback this prepass exists to remove.
    # A value with NO dot must get ".000", not "${_mt#*.}" -- that expansion
    # returns the WHOLE string when the pattern is absent, so "1788147427"
    # became "1788147427.178": a fabricated sub-second field, and the
    # comparison silently shifts by up to a second.
    case "$_mt" in *.*) _mt="${_mt%.*}.${_mt#*.}000" ;; *) _mt="$_mt.000" ;; esac
    SZ["$_pt"]="$_sz"; PRG_MTIME["$_pt"]="${_mt%"${_mt#*.???}"}"
  done < <(find -L "$DIR" -maxdepth 1 -type f -printf '%s\0%T@\0%p\0' 2>/dev/null)
  while IFS= read -r -d '' f; do
    prg_is_sidecar "$f" && continue
    base="${f##*/}"                 # not basename: 1 fork x N files, see below
    ext="${base##*.}"; [ "$ext" = "$base" ] && ext=""
    kind="$(prg_kind "$f")"
    prg_resolve "$f"
    [ -n "$FILTER_KIND" ]   && [ "$kind" != "$FILTER_KIND" ]     && continue
    [ -n "$FILTER_SOURCE" ] && [ "$PRG_SRC" != "$FILTER_SOURCE" ] && continue
    # -L: DEREFERENCE.  `find -L` above already means $f can be a symlink, and
    # bare `stat` would then report the LINK's size (~137B) instead of the
    # file's.  Recipe I compares `bytes` to tell a delivered workbook from its
    # near-duplicate decoy, so link-sized bytes make every candidate look
    # identical -- a wrong answer, not a missing one.
    # Prepass hit for anything under $DIR; the two spliced CASEROOT sources
    # sit one level up and are not in it, so they still pay one stat each.
    bytes="${SZ["$f"]:-}"
    [ -n "$bytes" ] || bytes="$(stat -Lc %s -- "$f" 2>/dev/null || echo 0)"
    # sheets only where it is meaningful (a jsonl sidecar) AND asked for.
    # It was neither cheap nor default until plan 264 G4; see WITH_SHEETS.
    sheets=null
    if [ "$WITH_SHEETS" = 1 ]; then
      case "$PRG_SIDECAR" in
        *.prg.jsonl) sheets="$(prg_sheets "$PRG_SIDECAR")" ;;
      esac
    fi
    # !! A SIDECAR IS A CELL INDEX; A FIGURE IS NOT A CELL.  For a workbook,
    # `source=index` silently means "the cells, and nothing else" -- an
    # embedded image is invisible to rg/jq over the sidecar no matter how
    # the query is written.  Measured on the 16943 case: the link-ID ->
    # segment mapping the whole task turns on exists ONLY in
    # xl/media/image1.png, and `rg -c 'image|media|png|drawing'` over the
    # sidecar returns ZERO.  Rare (4 of 6,667 corpus xlsx) but SILENT, which
    # is the whole reason it is worth 3 lines here.  Emitted only when N>0,
    # so output is byte-identical for the 99.9% that carry none.
    media=null
    # kiss: this probe stays 2 forks per zip container; do not "optimise" it.
    # MEASURED: 44 probes = 316 ms of a ~1,550 ms `ls`.  A `grep -qa media/`
    # prefilter over the raw bytes (skip unzip when the name cannot be there)
    # took it to 222 ms -- 94 ms, ~6% of the verb -- while introducing a
    # FALSE-NEGATIVE path: the prefilter reads the compressed stream, so a
    # container that stores its names differently would report media=null.
    # This field exists precisely to catch a SILENT blindness (a figure is
    # not a cell, so rg/jq over the sidecar can never see it); trading a
    # correctness guarantee for 6% on the exact signal whose only value is
    # being trustworthy is a bad deal.  Rarity is not the argument for
    # skipping it: 0 of 401 sampled corpus xlsx carry media, which is exactly
    # why the few that do would otherwise slip past unnoticed.
    case "${ext,,}" in
      xlsx|xlsm|docx|pptx)
        media="$(unzip -l -- "$f" 2>/dev/null | grep -c '/media/' || true)"
        [ "${media:-0}" -eq 0 ] && media=null ;;
    esac
    # WHY extraction failed, carried on the record that owns it.  Emitted
    # only when non-empty, so output is byte-identical for files that parsed.
    degraded="$(prg_degraded "$f")"
    # ONE `jq -nc` per file was 124 forks and 1,029 ms of a 2,362 ms `ls`
    # on the 246-file corpus folder -- 45% of the verb spent building JSON
    # that printf writes in 15 ms.  But jq was NOT waste: it ESCAPES.  A
    # filename may legally contain `"` or `\`, and a hand-rolled printf
    # would emit INVALID JSON for it -- silent corruption, the worst class
    # of bug here.  So: printf for strings that need no escaping, jq for
    # the rest.  Same bytes either way; only the cost differs.
    # ext/kind/source are internal enums and bytes/sheets/media are
    # numbers, so only path/sidecar/degraded can carry hostile characters.
    # The guard must itself be FORK-FREE, or it costs what it saves: a first
    # cut used `tr -d '\000-\037'` in a command substitution and made `ls`
    # SLOWER (2,362 -> 3,431 ms), trading 124 jq forks for 123 tr forks plus
    # a subshell each.  Bash pattern matching runs in-process, so the whole
    # test is free.  MEASURE THE GUARD, not just the fast path.
    scb="${PRG_SIDECAR##*/}"
    if [[ "${base}${scb}${degraded}" != *['"\\'$'\001'-$'\037']* ]]; then
      # Built as a plain variable, NOT `$(...)`: a command substitution forks a
      # subshell per record, which is the cost this fast path exists to avoid.
      if [ -z "$PRG_SIDECAR" ]; then scb_j=null; else scb_j="\"$scb\""; fi
      { printf '{"path":"%s","ext":"%s","kind":"%s","source":"%s","sidecar":%s,"bytes":%s' \
          "$base" "${ext,,}" "$kind" "$PRG_SRC" "$scb_j" "$bytes"
        [ "$sheets"   = null ] || printf ',"sheets":%s'   "$sheets"
        [ "$media"    = null ] || printf ',"media":%s'    "$media"
        [ -z "$degraded" ]     || printf ',"degraded":"%s"' "$degraded"
        printf '}\n'; }
    else
    jq -nc --arg p "$base" --arg e "${ext,,}" --arg k "$kind" \
           --arg s "$PRG_SRC" --arg sc "$PRG_SIDECAR" \
           --argjson b "$bytes" --argjson sh "$sheets" \
           --argjson md "$media" --arg dg "$degraded" '
      {path:$p, ext:$e, kind:$k, source:$s,
       sidecar: (if $sc == "" then null else ($sc|split("/")|last) end),
       bytes:$b}
      | if $sh == null then . else . + {sheets:$sh} end
      | if $md == null then . else . + {media:$md} end
      | if $dg == ""   then . else . + {degraded:$dg} end'
    fi
  # find -L, not find: -type f does NOT match a symlink, so a corpus of
  # symlinks (how wpx jails a case without copying 2.2MB per run) inventoried
  # as ZERO FILES while exiting 0 -- a silent empty result that reads as
  # "empty case" rather than "I cannot see these".  -L follows the link and
  # tests the target, which is what every downstream consumer already assumes.
  #
  # The two start-point SOURCES (summary.md, transcript.json) sit at the case
  # ROOT, one level up from files/.  Splice them into the SAME NUL stream so
  # they get the identical source-resolution and record shape as everything in
  # files/ -- listed by their bare name, so `read`/`plan` find them there too.
  # Only these two: requirement.md / meta.json / sampling.json / utterance.json
  # are harness scaffolding, not the delivery's own sources, and are left out.
  done < <({ find -L "$DIR" -maxdepth 1 -type f -print0
             if [ -n "$CASEROOT" ]; then
               for s in summary.md transcript.json; do
                 [ -f "$CASEROOT/$s" ] && printf '%s\0' "$CASEROOT/$s"
               done
             fi; } | sort -z)
}

emit() { if [ "$PRETTY" = 1 ]; then jq -s .; else cat; fi; }

# ---- near-duplicate grouping ------------------------------------------------
# !! THE DECOY IS THE COMMON CASE, NOT THE EXCEPTION.  Measured over this
# corpus: 1,136 of 1,224 cases (93%) label at least one delivered file
# "unrelated", and 891 of those 5,210 decoy lines match a version-or-copy
# token.  Until now `ls` presented all of them as equals -- on the 16943 case
# it emitted an identical record shape for the real target, a stale v1 with an
# unfunded road widening coded in, and a " - Copy" that is missing a sheet.
#
# !! FLAG ONLY.  NEVER AUTO-PICK.  Which member supersedes which is stated
# ONLY in prose (a Notes tab, an email body) -- it is not in the bytes. On
# 16943 every mechanical heuristic loses: filename recency picks "v2 ... -
# Copy", mtime picks the copy too, and largest-file picks v1.  So this
# reports the GROUP and the discriminators already free in the inventory
# (sheets, bytes) and stops there.  Separating the pair is enough:
#   Maple_Ave_LOS_calcs_v2_JR.xlsx         14 sheets  <- real target
#   Maple_Ave_LOS_calcs_v2_JR - Copy.xlsx  13 sheets  <- missing Maple-Pine PM
# A caller that sees "peer" knows to go read the prose. That is the win.
peers() {
  jq -sc '
    def stem:
      ascii_downcase
      | sub("\\.[a-z0-9]+$"; "")
      | gsub("[ _-]*(- *)?copy"; "")
      | gsub(" *\\([1-9][0-9]?\\)"; "")
      | gsub("[ _-]v ?[0-9]+"; "")
      | gsub("[ _-]+(old|bak|backup|prior|previous|rev|final|draft)"; "")
      | gsub("[ _-]+[a-z]{2,3}$"; "")
      | gsub("[^a-z0-9]+"; "");
    # key includes ext: a photo and its .txt transcription share a stem but
    # are not rival versions of each other (IMG_4471.JPG / IMG_4471.txt).
    [ .[] | . + {_g: ((.path|stem) + "\u0000" + (.ext // ""))} ]
    | group_by(._g)
    | map( length as $n
           | map( . + (if $n > 1 then {peer: $n} else {} end) ) )
    | flatten
    | map(del(._g))
    | sort_by(.path) | .[]'
}

case "$SUB" in
  ls)
    inventory | peers | emit
    ;;

  stat)
    case "$BY" in kind|source|ext) ;; *)
      echo "prg-case: --by must be kind|source|ext" >&2; exit 2;; esac
    inventory | jq -sc --arg by "$BY" '
      group_by(.[$by]) | map({key: .[0][$by], n: length,
                              bytes: (map(.bytes) | add)})
      | sort_by(-.n) | .[]' | emit
    ;;

  plan)
    # The routing table, made explicit.  A caller reads `cmd` instead of
    # re-deriving it -- and re-deriving it is exactly where the sidecar case
    # gets dropped.  Paths are relative to DIR, which is echoed once.
    # The two start-point sources live at the case ROOT, so their cmd must
    # point there, not into files/ -- otherwise `plan` prints a path that does
    # not exist for exactly the two files this ruling just made visible.
    inventory | jq -c --arg d "$DIR" --arg root "${CASEROOT:-$DIR}" '
      (if (.path=="summary.md" or .path=="transcript.json") then $root else $d end) as $base
      | . + {cmd: (
        if .source == "index"  then "prg-silo.sh rows \($base)/\(.path)"
        elif .source == "binary" then "prg-silo.sh rows \($base)/\(.path)   # parses the binary"
        elif .source == "vision" then "prg-case.sh render \($base) \(.path)   # -> png pages; READ THEM YOURSELF, no OCR"
        # transcript.json is source=text but cat is the WRONG verb for it:
        # it is 35 turns of nested JSON, and the thing a caller wants is the
        # TURN a statement was made in.  Route to the sidecar recipe, and say
        # the trap in the cmd itself -- an unscoped grep over this file scores
        # 16 hits of which 9 are the OWN generated code of the agent, not the
        # practitioner (MEASURED, 17709).  Scope to k == turn.
        # !! NO APOSTROPHES IN THIS BLOCK -- the jq program is bash
        # single-quoted, so one apostrophe ends the quote and the script
        # dies with a syntax error at the next elif.
        elif .path == "transcript.json"
          then "jq -c -f bench/transcript-silo.jq \($base)/\(.path)   # -> sidecar; then select(.k==\"turn\") — NEVER grep it unscoped"
        else "cat \($base)/\(.path)"
        end)}' | emit
    ;;

  diff)
    # WHY A SUBVERB AND NOT A ONE-LINER.  "which rows changed between last
    # month's copy and this month's" is THE recurring case-folder question,
    # and it has exactly three ways to go silently wrong.  All three are
    # mechanical, so the tool owns them instead of the caller re-deriving:
    #
    #  1. THE KEY IS NOT UNIQUE.  Joining on a single id column when the id
    #     repeats fabricates changes.  Measured here: 77 of 862 CustIDs map
    #     to 2+ names, so a CustID-only join invents moves that never
    #     happened.  --key takes a COMPOSITE (--key 2,3) for this reason,
    #     and the tool REFUSES to run when the key is not unique in the
    #     reference side (exit 5) rather than emitting plausible garbage.
    #
    #  2. KEY-SCOPE MISMATCH.  Diffing a 13-month file against a 1-month
    #     slice compares different populations and yields a big, wrong,
    #     entirely plausible number.  --scope pins both sides to the same
    #     slice so the comparison is like-for-like.
    #
    #  3. ABSENCE IS NOT A VALUE.  A key missing from one side did not
    #     "change" -- it was not observed.  Those rows are emitted with an
    #     explicit status (only_a / only_b), NEVER folded into changed and
    #     never silently dropped.  A caller that wants only real changes
    #     filters status=="changed"; it cannot get that by accident.
    #
    # Output is one JSON record per key, status ∈ changed|only_a|only_b.
    A="${1:-}"; B="${2:-}"
    [ -n "$A" ] && [ -n "$B" ] || { echo "prg-case: diff needs FILE_A FILE_B" >&2; exit 2; }
    [ -n "$SHEET" ] || { echo "prg-case: diff needs --sheet" >&2; exit 2; }
    [ -n "$KEYC" ]  || { echo "prg-case: diff needs --key" >&2; exit 2; }
    [ -n "$VALC" ]  || { echo "prg-case: diff needs --val" >&2; exit 2; }

    # project ONE side to "key<TAB>value", via the rg prefilter documented in
    # the header.  The rg alternation is built from the very columns jq will
    # test, so it cannot be narrower than the predicate.
    _side() {
      local file="$1" cols pat
      [ -f "$file" ] || file="$DIR/$file"
      [ -f "$file" ] || { echo "prg-case: '$1' absent" >&2; exit 4; }
      prg_resolve "$file"
      [ "$PRG_SRC" = index ] || { echo "prg-case: diff needs an indexed workbook, '$1' is $PRG_SRC" >&2; exit 5; }

      local scol="" sval=""
      if [ -n "$SCOPEC" ]; then
        case "$SCOPEC" in
          *=*) scol="${SCOPEC%%=*}"; sval="${SCOPEC#*=}" ;;
          *) echo "prg-case: --scope must be COL=VALUE (e.g. --scope 1=2024-10)" >&2; exit 2 ;;
        esac
      fi
      cols="$KEYC,$VALC"; [ -n "$scol" ] && cols="$cols,$scol"
      pat="$(printf '%s' "$cols" | tr ',' '\n' | sort -un | sed 's/.*/"c":&[,}]/' | paste -sd'|')"

      rg -N "$pat" "$PRG_SIDECAR" \
        | jq -r --arg sh "$SHEET" 'select(.s==$sh and .r>=2)|"\(.r)\t\(.c)\t\(.v)"' \
        | awk -F'\t' -v kc="$KEYC" -v vc="$VALC" -v sc="$scol" -v sv="$sval" '
            BEGIN { SEP = sprintf("%c", 29) }   # GS; a literal \x1d in a -v
                                                # value is NOT unescaped here.
            { d[$1][$2] = $3 }
            END {
              nk = split(kc, K, ",")
              for (r in d) {
                if (sc != "" && d[r][sc] != sv) continue
                k = ""
                for (i = 1; i <= nk; i++) k = k (i > 1 ? SEP : "") d[r][K[i]]
                print k "\t" d[r][vc]
              }
            }' | sort -u
    }

    ta="$(mktemp)"; tb="$(mktemp)"
    trap 'rm -f "$ta" "$tb"' EXIT
    _side "$A" > "$ta"
    _side "$B" > "$tb"

    # GUARD 0: an EMPTY projection is not "no differences".  A --scope that
    # matches nothing (typo'd value, wrong column) yields two empty sides,
    # which the differ below renders as silence + exit 0 -- indistinguishable
    # from a genuinely stable slice, and wrong in the more dangerous
    # direction.  "No changes" and "I looked at nothing" are different
    # answers, so say which.  (Same reasoning as prg-corpus.sh's exit-5 on an
    # unparseable manifest: absent and broken must not share an exit code.)
    # Only BOTH sides empty is the refusal.  ONE empty side is a legitimate
    # and common query -- scoping to a month only the target has is how you
    # ask "what is new here", and every row correctly comes back only_b.
    # Refusing that would break the question the scope flag exists to answer;
    # it earns a stderr note (so an empty-looking run is explained) and a
    # normal exit.
    if [ ! -s "$ta" ] && [ ! -s "$tb" ]; then
      echo "prg-case: projection is empty on BOTH sides${SCOPEC:+ (--scope $SCOPEC)}; nothing was compared" >&2
      exit 5
    fi
    if [ ! -s "$ta" ] || [ ! -s "$tb" ]; then
      _side_empty=A; [ -s "$ta" ] && _side_empty=B
      echo "prg-case: note: side $_side_empty is empty${SCOPEC:+ under --scope $SCOPEC}; all output will be one-sided" >&2
    fi

    # GUARD 1: the key must be unique on the reference side.  A duplicate key
    # here means the projection cannot represent the row, so every downstream
    # count is unsound -- refuse instead of reporting it.
    dup_a="$(cut -f1 "$ta" | uniq -d | wc -l)"
    if [ "$dup_a" -gt 0 ]; then
      echo "prg-case: --key is not unique in A ($dup_a duplicated keys); add a column to --key" >&2
      exit 5
    fi
    # A duplicate key on the TARGET side is not an error -- it is the signal
    # that the value changed WITHIN that file (a mid-file reclassification,
    # e.g. effective-dated only from a certain month).  Report it as such;
    # this is invisible to a plain A-vs-B compare and is exactly the shape
    # that makes "the numbers look wrong" while every total still ties.
    cut -f1 "$tb" | uniq -d > "$tb.dup" || true

    # A key may hold SEVERAL values on a side (guard 1 forbids that for A, but
    # it is legal and meaningful for B).  Group to a LIST per key rather than
    # INDEX()ing to one: INDEX keeps the LAST duplicate, so with values sorted
    # alphabetically it silently returned "OEM-04" over "NA-01" for one
    # customer and that real reclassification vanished from the diff.  A
    # single-valued key is just a one-element list, so nothing else changes.
    jq -c -n --rawfile a "$ta" --rawfile b "$tb" '
      def bykey($t): $t | split("\n") | map(select(length>0) | split("\t"))
                        | group_by(.[0])
                        | map({key: .[0][0], vs: (map(.[1]) | unique)})
                        | INDEX(.key);
      bykey($a) as $A | bykey($b) as $B
      | ( ($A|keys_unsorted) + ($B|keys_unsorted) | unique )[]
      | . as $k
      | ($A[$k].vs) as $fv | ($B[$k].vs) as $tv
      | {key: ($k | split("\u001d")),
         from: ($fv // null), to: ($tv // null)}
      | . + {status: (if   .from == null then "only_b"
                      elif .to   == null then "only_a"
                      elif (.to - .from) != [] then "changed"
                      else "same" end),
             # true when the key carries >1 value INSIDE the target file --
             # a mid-file (effective-dated) change, not a clean A->B move.
             split_in_b: (($tv // []) | length > 1)}
      | select(.status != "same")' | emit
    rm -f "$tb.dup"
    ;;

  render)
    # PIXELS IN, PNG PAGES OUT.  The ONLY job here is to put something on
    # disk that a VISION-CAPABLE MODEL CAN LOOK AT.  It deliberately does
    # NOT transcribe: see the OCR ruling in the header.  Model-free, like
    # every prg tool except prg-llm.sh -- rendering is pdftoppm, and the
    # LOOKING is the caller's (the agent already has an image-capable eye).
    F="${1:-}"; [ -n "$F" ] || { echo "prg-case: render needs a FILE" >&2; exit 2; }
    [ -f "$F" ] || { [ -f "$DIR/$F" ] && F="$DIR/$F"; } || \
      { [ -n "$CASEROOT" ] && [ -f "$CASEROOT/$F" ] && F="$CASEROOT/$F"; }
    [ -f "$F" ] || { echo "prg-case: '$F' absent" >&2; exit 4; }
    command -v pdftoppm >/dev/null || { echo "prg-case: pdftoppm required" >&2; exit 2; }

    # CAP THE PAGE COUNT.  Corpus max is 63 pages; rendering all of them at
    # 300dpi is ~1.4MB each and every one costs a vision call.  Render a
    # bounded prefix by default and SAY how many were withheld, so a caller
    # never mistakes a truncated render for the whole document.
    RMAX="${PRG_RENDER_MAX:-8}"
    RDPI="${PRG_RENDER_DPI:-200}"
    out="$(mktemp -d "${TMPDIR:-/tmp}/prg-render.XXXXXX")"
    base="$(basename -- "$F")"
    case "${base,,}" in
      *.pdf)
        pages="$(pdfinfo -- "$F" 2>/dev/null | awk '/^Pages:/{print $2}')"
        pages="${pages:-0}"
        pdftoppm -r "$RDPI" -png -f 1 -l "$RMAX" -- "$F" "$out/pg" 2>/dev/null \
          || { echo "prg-case: pdftoppm failed on '$base'" >&2; exit 5; }
        ;;
      *) echo "prg-case: render only handles pdf (got '$base')" >&2; exit 3 ;;
    esac
    # One JSON record: the pages written, and what was NOT written.
    find "$out" -name 'pg*.png' -print0 | sort -z \
      | jq -Rs --arg d "$out" --argjson tot "${pages:-0}" --argjson cap "$RMAX" '
          (. | split("\u0000") | map(select(length>0))) as $f
          | {dir:$d, pages:($f|length), total_pages:$tot,
             withheld: (if $tot > $cap then ($tot - $cap) else 0 end),
             files:$f,
             note:"READ these png files yourself (vision). Do NOT OCR them: OCR silently drops non-ASCII glyphs (checkboxes, math, accents) and returns confident, incomplete text."}'
    ;;

  read)
    F="${1:-}"; [ -n "$F" ] || { echo "prg-case: read needs a FILE" >&2; exit 2; }
    # Accept a bare name or a path; the caller has the name from `ls`.
    # files/ first, then the case ROOT: the two start-point sources
    # (summary.md, transcript.json) `ls` reports live at the root, so `read`
    # must find them there too -- a name `ls` shows that `read` cannot open is
    # an inconsistent tool.
    [ -f "$F" ] || { [ -f "$DIR/$F" ] && F="$DIR/$F"; } || \
      { [ -n "$CASEROOT" ] && [ -f "$CASEROOT/$F" ] && F="$CASEROOT/$F"; }
    [ -f "$F" ] || { echo "prg-case: '$F' absent" >&2; exit 4; }
    prg_resolve "$F"
    case "$PRG_SRC" in
      index)
        case "$PRG_SIDECAR" in
          # !! CELL ROWS ARE `.r != null and .c != null` -- NOT `has("k")|not`.
          # This selector was written for a silo sidecar, where .k==null does
          # mean cells.  On a bin2md sidecar the sense is INVERTED (its own
          # --help says so): .k==null is the MARKDOWN BLOCK stream and cells
          # carry k="cell".  So the old test returned block rows with no
          # .r/.c, silently, with rc=0 -- measured 19 markdown rows where the
          # file holds 118 cells.  The structural test is exact on BOTH
          # parsers, which is why jq/select.jq and jq/silo-schema.jq use it.
          *.prg.jsonl) jq -c 'select(.r != null and .c != null)' "$PRG_SIDECAR" ;;
          # bin2md sidecar: line 1 is provenance JSON, text starts line 2.
          *.prg.md)    tail -n +2 "$PRG_SIDECAR" ;;
        esac
        ;;
      binary)
        # bin2md, not silo: ONE extractor for all five formats, and the same
        # row shape the sidecar holds -- so this branch and the index branch
        # above agree by construction instead of by coincidence.
        "$BIN2MD" --cells -- "$F" 2>/dev/null | jq -c 'select(.k=="cell")' \
          || { echo "prg-case: cannot read binary '$F'" >&2; exit 5; }
        ;;
      # !! NEVER return "" FOR PIXELS.  Text extraction already failed on this
      # file; emitting empty output with exit 0 is the silent-empty bug that
      # reads as "this file says nothing" instead of "I cannot read this way".
      # Exit 6 is distinct from 5 (unreadable) because this file IS readable --
      # just not as text.  The caller is told the verb that works.
      vision)
        echo "prg-case: '$(basename -- "$F")' has no text layer ($(prg_degraded "$F"))." >&2
        echo "prg-case: it is PIXELS -- run: prg-case.sh render \"$DIR\" \"$(basename -- "$F")\"" >&2
        echo "prg-case: then READ the png pages yourself (vision).  Do NOT OCR." >&2
        exit 6
        ;;
      # A DELIMITED table is CELLS, so read it as cells -- `cat` hands the
      # caller a wall of text and makes it re-implement CSV splitting (and
      # quoting, and embedded commas) in jq.  bin2md already does that, and
      # it INFERS types the raw bytes do not declare: measured on one corpus
      # csv, 98 cells of which 23 are tagged numeric (tc:1 marks the tag as
      # inferred, so a caller can still restrict itself to declared facts).
      # Prose text (txt/eml/code) has no cell structure and is still `cat`.
      text)
        case "$(prg_kind "$F")" in
          table) "$BIN2MD" --cells -- "$F" 2>/dev/null | jq -c 'select(.k=="cell")' \
                   || { echo "prg-case: cannot read table '$F'" >&2; exit 5; } ;;
          *)     cat -- "$F" ;;
        esac
        ;;
    esac
    ;;

  refresh)
    # Re-extract sidecars that are MISSING or genuinely STALE, in ONE batch.
    #
    # WHY THIS IS A SUBVERB AND NOT PART OF THE RESOLVER.  prg_resolve runs
    # once PER FILE; exec'ing an extractor there would fork bin2md per file.
    # `--batch` is one process for N files -- 122 files in 69 ms, versus 48 ms
    # to fall back on a single one.  Same rule as tool-authoring rule 2: keep
    # forks out of loops, let the binary do the work.
    # DO NOT PRE-FILTER FOR STALENESS.  bin2md already implements exactly
    # this rule (`--help .reindex`: "sidecar older than its source (mtime)
    # => stale, rebuilt; newer => skipped") and reports the decision per row
    # as `cached`.  A shell loop that re-derives it is pure loss -- measured
    # on the 122-file jail with every sidecar already fresh:
    #     unconditional `--batch` (does the work)         5 ms
    #     the stat-per-file loop (decides NOTHING)    2 238 ms
    # ~450x to reach the same answer.  Hand the whole list over and READ the
    # verdict back; never compute it.
    LIST="$(mktemp)"; IDX="$(mktemp)"; trap 'rm -f "$LIST" "$IDX"' EXIT
    while IFS= read -r f; do
      prg_is_sidecar "$f" && continue
      case "$(prg_kind "$f")" in
        workbook|doc|slides|pdf|table) ;;
        *) continue ;;               # prose has no sidecar to refresh
      esac
      printf '%s\n' "$f"
    done < <(find -L "$DIR" -maxdepth 1 -type f -print) > "$LIST"

    n=$(wc -l < "$LIST")
    if [ "$n" -eq 0 ]; then
      jq -nc '{refreshed:0, cached:0, failed:0, join:null,
               note:"no extractable file in this folder"}' | emit
      exit 0
    fi
    "$BIN2MD" --batch "$LIST" - --cells >"$IDX" 2>/dev/null \
      || { echo "prg-case: bin2md --batch failed on $n file(s)" >&2; exit 5; }

    # `cached:true` = bin2md judged the sidecar fresh and skipped it; the key
    # is ABSENT when it rebuilt.  So refreshed = rows without it.
    counts="$(jq -rs '[ .[] | select(.path) ] as $r
      | [ ($r | map(select(.ok and (.cached | not))) | length),
          ($r | map(select(.cached == true))         | length),
          ($r | map(select(.ok | not))               | length) ]
      | @tsv' "$IDX" 2>/dev/null)" || counts=""
    IFS=$'\t' read -r n_refreshed n_cached n_failed <<<"$counts"
    : "${n_refreshed:=0}" "${n_cached:=0}" "${n_failed:=0}"

    # The folder's join model is DERIVED FROM the sidecars, so refreshing them
    # invalidates it.  Rebuild it in the same breath or the next `prg-join.sh`
    # read silently answers off the old one.
    # ...but only when something actually changed.  An all-cached refresh has
    # nothing to invalidate, and rebuilding the model anyway is the expensive
    # half of this subverb.
    JOIN=""
    if [ "$n_refreshed" -gt 0 ] && [ -f "$HERE/prg-join.sh" ]; then
      if bash "$HERE/prg-join.sh" model "$DIR" > "$DIR/join.prg.jsonl" 2>/dev/null; then
        JOIN="$DIR/join.prg.jsonl"
      else
        rm -f "$DIR/join.prg.jsonl"
        echo "prg-case: sidecars refreshed but 'prg-join.sh model' failed" >&2
      fi
    elif [ -s "$DIR/join.prg.jsonl" ]; then
      JOIN="$DIR/join.prg.jsonl"          # still valid; nothing was rebuilt
    fi
    jq -nc --argjson r "$n_refreshed" --argjson c "$n_cached" \
           --argjson f "$n_failed" --arg j "$JOIN" \
      '{refreshed:$r, cached:$c, failed:$f,
        join:(if $j=="" then null else $j end)}' | emit
    ;;
esac
