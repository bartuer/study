#!/usr/bin/env bash
# prg-source.sh — resolve WHERE A FILE'S CONTENT COMES FROM.  Sourceable lib.
#
# Not a SOURCE itself: the shared resolver every file-reading prg tool needs.
# Sourcing gives prg_resolve / prg_kind / prg_is_sidecar / prg_sheets.
#
# WHY THIS EXISTS AND A COPY IN EACH TOOL DOES NOT DO IT
# prg-silo.sh grew the index-first resolver first (plan 256 8.13).  prg-case.sh
# needs the SAME three-way decision over a whole folder.  Two copies of a
# staleness rule is two chances to drift, and drift here fails SILENTLY --
# plausible rows, wrong workbook.  One definition, two callers.  Same pattern
# as prg-when.sh, which prg-trace.sh sources for the shared time normalizer.
#
# THE THREE-WAY DECISION — the index is the default, the binary is the
# fallback, a bare text file is read directly:
#
#   index    a FRESH `<FILE>.prg.jsonl` (cells) or `<FILE>.prg.md` (bin2md
#            text) sidecar exists -> read the sidecar, never touch the binary
#   binary   a parseable binary with no fresh sidecar -> parse on demand
#   text     csv/tsv/txt/eml/R/py/sql/json/md -> read it directly
#
# !! A BARE TEXT FILE IS NEVER INDEXED INTO A NEW SIDECAR.  It is already the
# thing a sidecar would contain; writing one would double the corpus to add
# nothing.  `source=text` is a FINAL answer, not a to-do.
#
# STALENESS IS THE WHOLE RISK.  A sidecar older than its source describes a
# file that no longer exists.  A missing mtime degrades to re-parse, never to
# trusting a stale index -- see prg_is_stale, and note that the comparison
# needs a TOLERANCE: a bare `-nt` discarded 116 of 122 valid sidecars on a
# freshly-copied folder.
#
# !! A STALE SIDECAR IS A TO-DO, NOT A VERDICT.  Warning and falling back
# re-parses the SAME file on EVERY subsequent call, forever.  Re-extraction is
# a one-off and it is cheaper than a single fallback: measured, `bin2md
# --batch` rebuilt all 122 sidecars of one folder in 69 ms, while ONE
# fallback parse of ONE xlsx cost 48 ms.  The resolver only REPORTS (it is
# called per file, so exec'ing an extractor here would fork per file -- the
# very defect being fixed); `prg-case.sh refresh` does the batch.
#
# Exit: sourced, so it never exits -- prg_resolve returns 0 always and reports
# via the PRG_SRC / PRG_SIDECAR globals.  Callers own their own exit codes.
set -uo pipefail

# ---------------------------------------------------------------------------
# OPT-IN EXECUTION TRACE.  `PRG_XTRACE=<dir>` makes any tool that sources this
# lib write a bash xtrace to <dir>/<tool>.<pid>.trace.  Unset (the default) it
# costs NOTHING and changes NO output.
#
# WHY HERE.  The session stream shows ONE tool call; it cannot show that the
# call forked 637 processes.  A one-off `bash -x` answered that once and the
# next latency question started from zero.  This lives in the shared lib for
# the same reason prg_resolve does -- one definition, every caller.
#
# WHY IT IS NOT A PROFILER (kiss rung 1).  bash already emits all of this.
# The only work is routing the fd and choosing PS4.  Do not wrap commands,
# do not add a dependency, do not compute what bash gives free:
#   - PS4 expands ${EPOCHREALTIME} and ${LINENO} AT TRACE TIME, so timestamp
#     and call site need no wrapper;
#   - bash repeats PS4's FIRST character by nesting depth, so `+` depth is
#     free -- counting leading `+` yields the subshell depth.
#
# !! TRAP: an EXPORTED PS4 is SILENTLY IGNORED by `bash -x` (verified on bash
# 5.2.15).  The obvious `PS4=... bash -x script` design fails with no error.
# The assignment MUST happen inside the script, which is what this does.
#
# !! TRAP: the trace MUST NOT reach stdout.  Every prg tool emits JSONL that
# jq consumes downstream, so a leaked trace line silently corrupts the
# consumer.  BASH_XTRACEFD sends it to its own descriptor instead of fd 2.
#
# DIR or FILE, decided by the SUFFIX and nothing else.  A path ending in
# `.txt`/`.trace`/`.log` is ONE file; anything else is a directory that fans
# out to `<dir>/<tool>.<pid>.trace`.
#
# !! The disambiguator MUST be the path STRING, not `[ -d ]`.  Testing the
# filesystem makes the meaning depend on whether the dir happens to exist
# yet, so the FIRST run of `PRG_XTRACE=/tmp/xt` writes a FILE named `xt` and
# every later run writes files INSIDE it -- and `case-bench.sh:362` passes
# exactly that shape (`$xt/tr`, not yet created).  Same env var, two
# behaviours, decided by history.  A suffix is stable and greppable.
#
# WHY THE FILE FORM EXISTS.  The dir form is right for a parallel bench (one
# file per process, no interleaving), but wrong for reading ONE pipeline end
# to end: a run that forks prg-join -> prg-case -> prg-silo leaves three
# files to merge by hand.  `PRG_XTRACE=/tmp/trace.txt` puts all three in one
# chronological file, and PS4's `${BASH_SOURCE##*/}` already names the
# emitting script on every line, so the merged file stays readable.
# APPENDED, never truncated, so a pipeline accumulates; `>` it to start clean.
if [ -n "${PRG_XTRACE:-}" ]; then
  case "$PRG_XTRACE" in
    *.txt|*.trace|*.log) __prg_xdest="$PRG_XTRACE" ;;
    *)                   __prg_xdest="${PRG_XTRACE%/}/${0##*/}.$$.trace" ;;
  esac
  # Tracing is a DIAGNOSTIC: if it cannot start, the tool must still run.
  # `mkdir -p` the PARENT, which for the dir form IS the requested dir.
  if mkdir -p "${__prg_xdest%/*}" 2>/dev/null &&
     exec {__prg_xfd}>>"$__prg_xdest" 2>/dev/null; then
    BASH_XTRACEFD=$__prg_xfd
    PS4='+${EPOCHREALTIME} ${BASH_SOURCE##*/}:${LINENO} '
    set -x
  fi
fi

# The ONE extractor. bin2md reads all five binary formats AND csv/md, and emits
# a single cell-stream shape for every one of them -- so the sidecar path and
# the parse-on-demand path return the same rows instead of two dialects a
# caller has to tell apart.  Verified against silo on 44 corpus xlsx: 43 are
# byte-identical on (sheet, A1); the one diff is 4 whitespace-only cells
# (v=" ") that bin2md omits by its documented empty-cells-are-OMITTED rule.
BIN2MD="${PRG_BIN2MD:-bin2md}"

# ---- extension classes ------------------------------------------------------
# `kind` is the SEMANTIC class (what the file is); `source` is the ACCESS path
# (how to read it).  They are independent: a workbook is `binary` without a
# sidecar and `index` with one, but it is a workbook either way.
prg_kind() {
  case "${1,,}" in
    *.xlsx|*.xlsm|*.xlsb|*.xls)  echo workbook ;;
    *.docx|*.doc|*.rtf|*.odt)    echo doc ;;
    *.pptx|*.ppt)                echo slides ;;
    *.pdf)                       echo pdf ;;
    *.csv|*.tsv)                 echo table ;;
    *.eml|*.msg)                 echo mail ;;
    *.r|*.py|*.sql|*.sh|*.js)    echo code ;;
    # A NOTEBOOK IS CODE, NOT A MYSTERY FILE.  Measured: 20 .ipynb in the
    # corpus, 0 with sidecars, every one classified `other`.  That is not
    # cosmetic -- `other` is in the degraded-route arm below that sends a
    # file to VISION, so a JSON notebook could be photographed as pixels
    # instead of read.  A reach diff caught it: the teacher on
    # soc-15-2031.00 calibrates from calib.ipynb and wpx never opened it,
    # reproducibly (n=2).
    *.ipynb)                     echo code ;;
    *.json|*.jsonl|*.yaml|*.yml) echo data ;;
    *.txt|*.md|*.log)            echo text ;;
    *)                           echo other ;;
  esac
}

# Files that are NOT inventory records in their own right.
#   ~$foo.xlsx      Excel lock file -- an artifact of a program being OPEN,
#                   not a deliverable.  Counting it inflates every total and
#                   it disappears the moment the author closes the book.
#   *.prg.jsonl     our own sidecars.  A sidecar is an ACCESS PATH to its
#   *.prg.md        source file, already reported as that file's `sidecar`
#                   field.  Listing it separately double-counts the corpus.
#   *.prg.md.failed A FAILED sidecar is still a sidecar -- it belongs to its
#                   source file and is reported as that file's `degraded`
#                   field.  Listing it as a record of its own invented a
#                   phantom file with ext=failed / kind=other / source=text,
#                   and `plan` then told the caller to `cat` a provenance
#                   stub as if it were delivery content.
prg_is_sidecar() {
  # ${1##*/} not basename: this runs once PER FILE in every walk, and a fork
  # here cost 367 spawns / ~943 ms on a 122-file folder.  Tool-authoring
  # rule 2 -- keep forks out of loops.  The two are equivalent for the
  # suffix/prefix tests below (no trailing-slash or bare-dir input reaches
  # this; callers pass regular file paths from `find -type f`).
  case "${1##*/}" in
    '~$'*)                              return 0 ;;
    *.prg.jsonl|*.prg.md)               return 0 ;;
    *.prg.jsonl.failed|*.prg.md.failed) return 0 ;;
    *)                                  return 1 ;;
  esac
}

# ---- why an extraction failed ----------------------------------------------
# Echoes the bin2md `degraded` reason for FILE, or "" when it extracted fine.
# A failed sidecar is not noise: it is the ONLY record that this file was seen
# and could not be turned into text.  Without it a scanned PDF is
# indistinguishable from one nobody tried, and the caller silently answers
# from the files that happened to parse.
prg_degraded() {
  local f
  for f in "$1.prg.md.failed" "$1.prg.jsonl.failed"; do
    [ -s "$f" ] || continue
    jq -r '.degraded // empty' -- "$f" 2>/dev/null && return 0
  done
  return 0
}

# ---- staleness, with a tolerance -------------------------------------------
# True when SOURCE is newer than SIDECAR by more than PRG_STALE_SLACK seconds.
#
# !! A BARE `-nt` IS WRONG HERE AND FAILS IN THE COMMON CASE.  `-nt` compares
# mtimes with no tolerance, so ANY positive skew makes a perfectly good sidecar
# look stale.  Copying a case folder writes the source AFTER its sidecar (cp
# walks in readdir order), which is exactly that skew.  Measured on one jail:
# sources landed 4-20 ms after their sidecars and 116 of 122 sidecars were
# discarded -- `ls` reported 40 binary / 76 text when all 122 had a sidecar
# sitting right beside them, correct and unread.
#
# The slack is SECONDS-scale because the thing it must tolerate is copy skew
# (milliseconds), while a real edit-then-forget-to-re-extract is minutes or
# more.  A file genuinely rewritten within 1s of its sidecar is a race no
# mtime test can resolve; re-extract is cheap, so the tie goes to STALE.
#
# THREE forks per file (2 stat + 1 awk) is the naive shape, and it is the
# single most expensive thing in `prg-case.sh ls` -- measured 1.548 s over 122
# files, because this runs for EVERY file, not just suspicious ones.  Two
# lazy wins, in order:
#   1. an optional caller-populated PRG_MTIME map kills both stats.  A caller
#      that is about to test N files can fill it with ONE `find -printf`;
#      an unset/missing key just falls through to stat, so every existing
#      caller keeps working unchanged.
#   2. `%.3Y` always yields exactly 3 decimals, so deleting the dot gives
#      integer MILLISECONDS -- and bash can compare those itself.  awk is
#      kept only for a non-integer PRG_STALE_SLACK, which bash cannot do.
prg_is_stale() {
  # a/b MUST be initialised to "" -- callers run under `set -u`, and with a
  # bare `local a b` the [ -n "$a" ] below is an UNBOUND VARIABLE error on
  # every caller that does NOT pre-fill PRG_MTIME.  The jail path always
  # fills it, so this hid until the bench (which does not) ran.
  local src="$1" sc="$2" a="" b="" s="${PRG_STALE_SLACK:-1}"
  if declare -p PRG_MTIME >/dev/null 2>&1; then
    a="${PRG_MTIME["$src"]:-}"; b="${PRG_MTIME["$sc"]:-}"
  fi
  [ -n "$a" ] || a="$(stat -Lc '%.3Y' -- "$src" 2>/dev/null)" || return 1
  [ -n "$b" ] || b="$(stat -Lc '%.3Y' -- "$sc"  2>/dev/null)" || return 1
  case "$s" in
    *[!0-9]*|'') awk -v a="$a" -v b="$b" -v s="$s" 'BEGIN{ exit !(a - b > s) }' ;;
    *)           [ $(( ${a/./} - ${b/./} )) -gt $(( s * 1000 )) ] ;;
  esac
}

# ---- the resolver -----------------------------------------------------------
# Sets PRG_SRC (index|binary|text) and PRG_SIDECAR (path, or empty).
# Warns on stderr when a sidecar is stale, then falls back to the binary.
prg_resolve() {
  local file="$1" kind sc
  kind="$(prg_kind "$file")"
  PRG_SRC=""; PRG_SIDECAR=""

  # 1. a fresh sidecar wins over everything, whatever the kind.
  for sc in "${file}.prg.jsonl" "${file}.prg.md"; do
    [ -s "$sc" ] || continue
    if prg_is_stale "$file" "$sc"; then
      echo "prg-source: sidecar STALE (source newer), ignoring '$sc'" >&2
      echo "prg-source: refresh it -- prg-case.sh refresh \"$(dirname -- "$file")\"" >&2
      continue
    fi
    PRG_SIDECAR="$sc"; PRG_SRC=index; return 0
  done

  # 2. EXTRACTION WAS TRIED AND FAILED -> the content is PIXELS, not text.
  # A scanned pdf has no text layer, so `binary` is a lie: it routes the
  # caller to prg-silo.sh, which exits 5.  `vision` says the only way in is
  # to LOOK at it.  Measured: 39 of 1,264 corpus pdfs (3%), across 30 cases.
  #
  # !! ROUTE ON THE *REASON*, NOT MERELY ON "IT FAILED".  Only EmptyDocument
  # (and a genuinely broken render) means pixels.  UnsupportedFormat does NOT:
  # the corpus .kmz/.npz that carry it are ZIP CONTAINERS, and calling them
  # "vision" would repeat the very lie this branch exists to fix -- sending a
  # caller to render an archive that has no pages.  They stay `binary`, which
  # is honest: unwrap them (unzip -> doc.kml / .npy), do not photograph them.
  case "$(prg_degraded "$file")" in
    "") ;;
    EmptyDocument*|ExtractionFailed*)
      case "$kind" in
        pdf|slides|doc|other) PRG_SRC=vision; return 0 ;;
      esac ;;
  esac

  # 3. no fresh sidecar: a binary must be parsed, text is read as-is.
  case "$kind" in
    workbook|doc|slides|pdf)  PRG_SRC=binary ;;
    table|mail|code|data|text) PRG_SRC=text ;;
    *)
      # Unknown extension: ASK, don't assume.  grep -I calls a file binary
      # when it contains NUL; that is the same test `rg` uses to skip files,
      # so an unknown-but-readable file stays readable instead of being
      # silently dropped or silently parsed as a workbook.
      if grep -qI . -- "$file" 2>/dev/null; then PRG_SRC=text; else PRG_SRC=binary; fi
      ;;
  esac
  return 0
}

# ---- cheap sheet count ------------------------------------------------------
# Sheet names are meta rows, and meta rows LEAD the sidecar (verified: 8/8
# sidecars in the Delgado case, last meta row at line <=7 of up to 469,647).
# `jq select` costs 1.25s on a 32MB sidecar because it parses every cell row;
# grep costs 0.029s -- 43x -- because it never leaves the first page.  This is
# a COUNT, so it does not need the parse; `prg-silo.sh sheets` still does.
prg_sheets() {
  # Count the sheets/sections a sidecar covers, across BOTH sidecar dialects,
  # in ONE awk pass -- 1 fork per file, not 4.
  #
  # This is not a rare path: it runs for every jsonl sidecar in `ls`.  The
  # original grep+jq+sort+wc chain cost 4 spawns/file (1.54 s over 122) and
  # the grep was pure waste on a bin2md corpus, where it always returns 0 so
  # the fallback always runs anyway.
  #
  # TWO DIALECTS.  The k="sheet" meta row is a SILO artifact; bin2md emits
  # none, so a bin2md sidecar scored 0 sheets for a workbook that visibly has
  # 6 -- a WRONG answer, not a missing one.  Recipe I rung 1 reads this
  # inventory to tell a delivered workbook from an intermediate, and a
  # hand-added "READ ME" / "DO NOT USE" tab is exactly the signal it wants.
  # So: prefer the silo count, else count DISTINCT .s values, which means the
  # same thing on both dialects.
  #
  # !! SKIP LINE 1 WHEN IT IS THE SCHEMA ROW.  bin2md's provenance row
  # DOCUMENTS the cell keys, so it literally contains
  # '"s":"section: sheet name / slide label; absent if none"'.  A plain regex
  # counts that prose as a sheet and reports 2 for a 1-sheet workbook.  The
  # old jq never saw it because `.s` on the schema row is an OBJECT, not a
  # string -- so this hazard arrived WITH the awk rewrite.
  #
  # Returns 0 rather than awk's status: an unreadable sidecar must yield the
  # string "0", not an empty capture.  The caller feeds this straight to
  # `jq --argjson`, which rejects "" with "invalid JSON text" -- and because
  # that happens inside a $(...), `ls` still exits 0 and a broken inventory
  # reads as an empty one.
  # VERIFIED equivalent to the old chain on all 122 jail sidecars: 0 diffs.
  # !! awk HAS NO `--` CONVENTION.  `awk 'prog' -- file` treats "--" as a
  # FILENAME and dies "cannot open file `--`".  With 2>/dev/null and `|| n=0`
  # around it that fatal became a silent "0 sheets" for EVERY file -- and it
  # survived an A/B because both sides were equally broken.  Guard a leading
  # "-" by path instead, which is what awk actually supports.
  local n f="$1"
  case "$f" in -*) f="./$f" ;; esac
  n="$(awk '
    NR==1 && /"k":"schema"/ { next }
    /"k":"sheet"/ { silo++ }
    match($0, /"s":"([^"]*)"/) {
      v = substr($0, RSTART+5, RLENGTH-6)
      if (!(v in seen)) { seen[v]=1; distinct++ }
    }
    END { print (silo+0) ? silo+0 : distinct+0 }' "$f" 2>/dev/null)" || n=0
  n="${n%%$'\n'*}"
  printf '%s\n' "${n:-0}"
}

# `return` succeeds only in a sourced context.  This file has no CLI.
(return 0 2>/dev/null) || {
  echo "prg-source.sh is a library; source it, don't run it" >&2; exit 2
}
