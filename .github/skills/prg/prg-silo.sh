#!/usr/bin/env bash
# prg-silo.sh — query a WORKBOOK the way prg-corpus queries a document corpus.
#
# The fifth prg SOURCE, beside repo / log / trace / corpus.  Its corpus is a
# single .xlsx (or a list of them), read through `silo`, never through Excel:
#
#   cells   silo --dump-json      {s,r,c,a,t,v,f?}   one row per CELL
#   meta    silo --dump-meta-json {k,s,...}          sheets, tables, charts, af
#
# WHY THIS EXISTS AND PLAIN `silo | jq` DOES NOT DO IT
# silo answers at the CELL level; a question is almost always asked at the
# ROW or the RECTANGLE level.  Two gaps have to be closed every single time:
#   1. a row has no container in the stream  -> jq/select.jq rebuilds it
#   2. a sheet has no stated extent          -> `where` reads the DECLARED one
# Both are already solved and BOTH ARE EASY TO GET WRONG BY HAND (see the
# --pipe ban below, and the meta/cell mixing rule).  This wraps them; it does
# not reimplement them.
#
# DECLARED, NEVER INFERRED.  `where` reports only rectangles the AUTHOR
# declared (a Ctrl+T ListObject, or the sheet autoFilter): silo tags those
# sig=boundary conf=2.  It does NOT guess a table from data shape.  A sheet
# with no declaration yields NOTHING here, and that is the honest answer --
# ~74% of a real corpus is in that state, which is what makes an inferring
# detector a separate, benched piece of work rather than a one-liner.
#
# !! `rows` IS NOT DECOMPOSABLE -- never run it under `parallel --pipe`.  A
# row's cells are adjacent in the stream, so a block boundary can CUT A ROW
# IN HALF; both halves then fail the WHERE and vanish SILENTLY, leaving a
# plausible smaller count.  Shard by FILE -- rows never span workbooks.
#
# Subverbs:
#   sheets  FILE                  -> {sheet, idx, frozen_rows?, frozen_cols?}
#   where   FILE                  -> {sheet, kind, ref, conf}  DECLARED rects
#   rows    FILE [lens args]      -> {r, a?, row:{<header>: value}}  (select.jq)
#   cells   FILE [jqfilter]       -> raw cell stream, optionally filtered
#   meta    FILE [jqfilter]       -> raw meta stream, optionally filtered
#   corpus  DIR                   -> OUT dir holding every bin2md artifact of DIR
#
# Exit: 0 ok · 2 bad args/deps · 4 file absent · 5 silo could not read it.
set -euo pipefail

HERE="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
JQ="$HERE/jq"
SILO="${PRG_SILO:-silo}"

# the index-first resolver, factored out (plan 256 G10.2) so prg-case.sh gets
# the SAME staleness rule instead of a second copy that can drift.
# shellcheck source=prg-source.sh
. "$HERE/prg-source.sh"

usage() {
  # --help is JSON so a model needs no second document, and so a caller can
  # branch on it.  The tool's own contract is machine-readable or it is not
  # a contract.  (The prose header above is for humans reading the source.)
  #
  # silo's own help is an OPTIONAL enrichment, not a dependency: piping
  # `$SILO --help` straight into jq made --help emit NOTHING when silo was
  # missing, so the tool failed its own :test_tool: (`--help | jq -e .`)
  # on exactly the machine where a caller most needs to read it.  Resolve
  # it to `null` instead and keep our half of the contract printable.
  local sh s
  sh="$("$SILO" --help 2>/dev/null || true)"
  if printf '%s' "$sh" | jq -e . >/dev/null 2>&1; then s="$sh"; else s=null; fi
  jq -n --arg silo "$SILO" --argjson s "$s" '{
    name: "prg-silo.sh",
    desc: "query a workbook: rows, declared rectangles, cells, meta. NO LLM.",
    usage: "prg-silo.sh SUB FILE [args]",
    subverbs: {
      sheets: "{sheet,idx,frozen_rows?,frozen_cols?} one row per sheet",
      where:  "{sheet,kind,ref,conf} DECLARED rectangles only (sig=boundary)",
      rows:   "{r,a?,row:{<header>:value}} via jq/select.jq (a = A1 address, absent for address-less formats); takes its --arg knobs",
      cells:  "raw silo --dump-json cells, optional jq filter as $2",
      meta:   "raw silo --dump-meta-json rows, optional jq filter as $2",
      "purge-sessions": "[--dry-run] delete regenerable *.prg*/.built/files/prg/*/ask (not answer.json) from every NON-live session-state/<sid> (live = a process with COPILOT_AGENT_SESSION_ID=<sid>, inuse lock, or mtime < PRG_PURGE_AGE_MIN=120, or listed in a tmux-manifest = cli -r session); logs freed_mb",
      gc:     "DAYS [--dry-run] remove store entries <cache>/<NAME>/ unused for DAYS days (last use = <NAME>.lock mtime or newest file; entry lock held -> busy, kept); rebuilt on the next corpus call; logs freed_mb",
      du:     "one line `box prg_gb=N store_gb=N sessions_gb=N`; rc 1 when prg_gb > PRG_DU_MAX_GB (20)",
      corpus: "DIR -> prints OUT (session run: shared store $PRG_CACHE_HOME|~/.copilot/prg-cache/<slug> + session view files/prg/<slug>/{.built,case.prg.db} links; PRG_CACHE=0: session files/prg/<slug>) holding bin2md --corpus artifacts of DIR; DIR untouched; no rebuild when sources are unchanged; no case.prg.db (no table) is still rc 0, OUT/.built has nodb=1"
    },
    declared_only: ("where reports ONLY author-declared rectangles (conf 2). "
      + "It does not infer a table from data shape; a sheet with no "
      + "declaration yields nothing, which is the honest answer."),
    not_decomposable: ("rows must NOT run under parallel --pipe: a block "
      + "boundary can cut a row in half and both halves fail the WHERE "
      + "silently. Shard by FILE."),
    exit: {"0":"ok","2":"bad args/deps","4":"file absent","5":"silo cannot read it"},
    silo: ({bin: $silo, available: ($s != null)}
      + (if $s == null then {}
         else {boundary: $s.boundary, table: $s.table, af: $s.af, modes: $s.modes}
         end))
  }'
}

case "${1:-}" in
  ""|-h|--help) usage; [ -z "${1:-}" ] && exit 2 || exit 0;;
esac

command -v jq >/dev/null || { echo "prg-silo: jq required" >&2; exit 2; }

# corpus DIR -> OUT: every bin2md artifact for a FOLDER, built OUTSIDE it (plan 70 C1/C2, E1).
# OUT = <session files>/prg/<basename>-<cksum of abs DIR>; the cksum because
# microcosmo case folders are all named `files`.  Every regular file at ANY
# depth is SYMLINKED in, its path flattened (`a/b.txt` -> `a__b.txt`), because
# `bin2md --corpus` reads one flat folder; plan 70 measured 21 files in subdirs
# of 5 microcosmo cases that `-maxdepth 1` never read.  A flattened name that is
# already taken is REFUSED (stderr), never overwritten: the file stays unlinked,
# so prg-raw.sh sees it has no artifact and searches it raw.  *.prg.* never are
# linked (a linked artifact would be written THROUGH the link into DIR), nor are
# dot-paths.  corpus_find is the ONE walk: the link pass and the rebuild check
# both use it, so the check cannot miss a file the link pass would take.
# ask-link (2026-10-08): `find -L` -- an agent-built folder of SYMLINKS
# (`ln -s $D/x.pdf /tmp/x_docs/`) is a normal way to narrow a case; plain
# `-type f` skipped every link, the corpus came out EMPTY and bin2md exit 5.
# MEASURED h4.28 r2: 10/28 onx cases hit it, 4 of the 8 ERRORs.  -L follows
# links to files AND dirs; a loop is reported by find and skipped, a dangling
# link stays type l and is not taken.
# find -L exits 1 on a loop it skipped; under pipefail that killed the link pass
# half way, so a loop is not fatal -- a missing DIR (cd) still is.
corpus_find() { ( cd "$1" || exit 1; find -L . "${@:2}" ! -name '*.prg.*' ! -name clean.spec.json ! -path '*/.*' -print0 2>/dev/null || true ); }
# 106 R.4: DIR = the session files dir (or $PURL_HOME) -> ONE corpus for the session: only purl's per-source dirs
# <short>_<hex8>/ are read (not prg/, history/, or loose files), OUT = files/prg/all, and files/prg/case.prg.db links to it.
session_root() { local S="${COPILOT_AGENT_SESSION_ID:+$HOME/.copilot/session-state/$COPILOT_AGENT_SESSION_ID/files}" r
  for r in "$S" "${PURL_HOME:-}"; do [ -n "$r" ] && [ -d "$r" ] && [ "$(cd "$r" && pwd)" = "$1" ] && return 0; done
  [[ "$1" =~ /session-state/[^/]+/files$ ]]; }
if [ "${1:-}" = corpus ] && [ -n "${2:-}" ] && D0="$(cd "$2" 2>/dev/null && pwd)" && session_root "$D0"; then
  SESS=1
  corpus_find() { ( cd "$1" || exit 1; find -L . -mindepth 1 -maxdepth 1 -type d -regextype posix-extended -regex '\./[A-Za-z0-9_]*_[0-9a-f]{8}' -print0 \
    | xargs -0 -r -I{} find -L {} "${@:2}" ! -name '*.prg.*' ! -name clean.spec.json ! -path '*/.*' -print0 2>/dev/null || true ); }
fi
if [ "$1" = corpus ]; then
  DIR="$(cd "${2:?prg-silo: corpus needs a DIR}" && pwd)" || exit 4
  S="${COPILOT_AGENT_SESSION_ID:+$HOME/.copilot/session-state/$COPILOT_AGENT_SESSION_ID/files}"
  # 106 R.3: no session -> /workspace/.purl/$USER (disk, shared WSL<->container), never /tmp (tmpfs = RAM)
  NAME="$(basename "$DIR")-$(printf %s "$DIR" | cksum | cut -d' ' -f1)"
  OUT="${S:-${PURL_HOME:-/workspace/.purl/${USER:-$(id -un)}}}/prg/$NAME"
  [ "${SESS:-0}" = 1 ] && OUT="$DIR/prg/all"
  # 120 A.1: a session run (not SESS=1) builds into ONE store per DIR shared by every session, so a new conversation
  # over the same DIR (Excel add-in: new session id per turn) reuses the corpus, plan-cache and answer memo instead of
  # +520 MB/turn.  The store rides ~/.copilot (bind-mounted in officeagent-on: survives turns + container re-create).
  # Session keeps a thin view $S/prg/$NAME/{.built,case.prg.db -> store} (A.2).  PRG_CACHE=0 = per-session OUT (rollback).
  VIEW=; if [ -n "$S" ] && [ "${SESS:-0}" != 1 ] && [ "${PRG_CACHE:-1}" != 0 ]; then
    VIEW="$S/prg/$NAME"; OUT="${PRG_CACHE_HOME:-$HOME/.copilot/prg-cache}/$NAME"; fi
  # 53/S.1: no session -> artifacts land in /workspace/.purl/$USER/prg, outside the debug unit; say so (answer.json .session_dir=null)
  [ -n "$S" ] || echo "prg-silo: WARN COPILOT_AGENT_SESSION_ID unset -> artifacts in ${OUT%/*} (not in a session dir)" >&2
  # 75 W.race: two hc rounds of one set on one box ask the same case at once; the
  # check-rm-link-bin2md below was unlocked, so round B rm -rf'd OUT under round A
  # (voided hc.partner_file.r2).  One exclusive flock per OUT serialises build+check.
  mkdir -p "$(dirname "$OUT")"; exec 9>"$OUT.lock"; flock 9
  # 75 G1: a build killed or raced (pre-flock code) mid-`bin2md --corpus` left case.prg.db
  # with tables missing; "db exists" reused it forever (9 silos on 8 boxes -> 15 false
  # recall-0 FAILs each).  .built is written only after a whole build succeeds.
  # 84 B.4: PRG_RECALC=1 is part of the build key -- .built records it, so a toggle rebuilds.
  RC=0; [ "${PRG_RECALC:-0}" = 1 ] && RC=1; RCH=0; grep -qx recalc=1 "$OUT/.built" 2>/dev/null && RCH=1
  # 115 C.1: <corpus>/clean.spec.json (prg clean-spec.sh) is applied by `bin2md --corpus --clean-spec`; its sha is
  # part of the build key (.built spec=<sha|none>), so a new/changed/removed spec rebuilds.  The spec itself is
  # never linked into OUT (corpus_find excludes it) -- it is metadata about the corpus, not a corpus file.
  SPEC=; SPH=none; [ -s "$DIR/clean.spec.json" ] && SPEC="$DIR/clean.spec.json" && SPH=$(sha256sum "$SPEC" | cut -c1-16)
  SPB=$(sed -n 's/^spec=//p' "$OUT/.built" 2>/dev/null || true); [ -n "$SPB" ] || SPB=none
  # 120 A.1: a .built SYMLINK means OUT is a session view (PRG_CACHE=0 after a store run): no artifacts here -> build.
  if [ ! -f "$OUT/.built" ] || [ -L "$OUT/.built" ] || [ "$RC" != "$RCH" ] || [ "$SPH" != "$SPB" ] || [ -n "$(corpus_find "$DIR" \( -type f -o -type d \) -newer "$OUT/.built" | head -c1)" ]; then
    # 120 A.1 build-aside: a REbuild writes $OUT.tmp.$$ and swaps it in only after .built is written, so a reader of the
    # old OUT never sees it half-built and a killed rebuild leaves the previous OUT intact (was: rm -rf "$OUT" first).
    # A first build (no OUT, or OUT without .built = a killed build) goes in place: no reader can hold it (callers wait
    # on the flock and .built is written last).  Under the flock any *.tmp.*/*.old.* is a dead build's leftover.
    FIN="$OUT"
    # 15 F.2 (bin2md plan 15, lever 1): ONLY the spec changed (none -> sha: .built spec=none, a clean.spec.json now, same
    # recalc, no source newer than .built, a db built here) -> `bin2md --corpus --clean-spec` IN PLACE.  bin2md checks its
    # case.prg.base stamp (sources + sidecars + db unchanged since the no-spec build) and then only applies the spec to a
    # db copy renamed over case.prg.db (an open reader keeps its inode); .prg.rows/.jsonl stay as they are.  The build-aside
    # below re-parsed all sources and its jsonl src rewrite changed the size the .prg.rows header pins (MEASURED 15.E:
    # wide 1M prep 182 s -> ~60 s).  A stale/missing stamp makes bin2md rebuild in place from the same sources.
    # Writing clean.spec.json bumps DIR's own mtime, so DIR itself is not a "newer" source here (-mindepth 1); an added/
    # removed source is caught by the link set (OUT's links == the corpus' files), an edited one by -newer, and bin2md's
    # stamp re-checks every source's dev/ino/size/mtime/ctime.  RC=0 only (recalc replaces links with real files).
    if [ -f "$FIN/.built" ] && [ ! -L "$FIN/.built" ] && [ -n "$SPEC" ] && [ "$SPB" = none ] && [ "$RC" = 0 ] && [ "$RCH" = 0 ] \
       && [ -f "$FIN/case.prg.base" ] && [ -f "$FIN/case.prg.db" ] && grep -qx nodb=0 "$FIN/.built" \
       && [ -z "$(corpus_find "$DIR" -mindepth 1 \( -type f -o -type d \) -newer "$FIN/.built" | head -c1)" ] \
       && [ "$(corpus_find "$DIR" -type f | tr '\0' '\n' | sed 's|^\./||; s|/|__|g' | sort)" = "$(cd "$FIN" && find . -maxdepth 1 -type l | sed 's|^\./||' | sort)" ]; then
      B2M_SCOPE_SEP=__ bin2md --corpus "$FIN" --clean-spec "$SPEC" >/dev/null 2>&1 || { echo "prg-silo: bin2md --corpus --clean-spec failed on '$FIN'" >&2; exit 5; }
      printf 'recalc=%s\nnodb=0\nspec=%s\n' "$RC" "$SPH" > "$FIN/.built"
      echo "prg-silo: spec-only change: applied '$SPEC' in place (spec=$SPH)" >&2
    else
    rm -rf "$FIN".tmp.* "$FIN".old.*
    if [ -f "$FIN/.built" ] && [ ! -L "$FIN/.built" ]; then OUT="$FIN.tmp.$$"; trap 'rm -rf "$OUT"' EXIT; else rm -rf "$FIN"; fi
    mkdir -p "$OUT"
    corpus_find "$DIR" -type f | sort -z | while IFS= read -r -d '' p; do
      p="${p#./}"; f="${p//\//__}"
      if [ -e "$OUT/$f" ] || [ -L "$OUT/$f" ]; then
        echo "prg-silo: corpus: '$p' -> '$f' collides with '$(readlink "$OUT/$f")'; refused, not linked" >&2
      else ln -s "$DIR/$p" "$OUT/$f"; fi
    done
    # 84 B.4 (D9: behind PRG_RECALC=1): an xlsx whose formula cells ALL lack a cached <v>
    # (bin2md X.1 then puts "=FORMULA" text in v) is recalculated ONCE by soffice into OUT,
    # replacing the symlink with a real file -- the source is never written.  f survives
    # (MEASURED S3-7371 Outage_Log copy: 5/5 f, v "=(D7-C7)*24" -> 8.25, 1.2 s).  No
    # soffice, timeout (30 s) or no output -> keep the link, i.e. today's X.1 text.
    if [ "$RC" = 1 ]; then
      if command -v soffice >/dev/null; then
        for x in "$OUT"/*.xlsx; do
          [ -L "$x" ] || continue
          nf=$(bin2md --cells "$x" 2>/dev/null | jq -c 'select(.k=="cell" and has("f")) | (.v|tostring|startswith("="))' 2>/dev/null | sort | uniq -c | tr '\n' ' ')
          case "$nf" in *true*) ;; *) continue;; esac; case "$nf" in *false*) continue;; esac
          T=$(mktemp -d); t0=$(date +%s%N)
          timeout -k 5 30 soffice --headless "-env:UserInstallation=file://$T/lo" --convert-to xlsx --outdir "$T/o" "$x" >/dev/null 2>&1
          b=$(basename "$x")
          if [ -s "$T/o/$b" ]; then rm -f "$x" && mv "$T/o/$b" "$x" && echo "prg-silo: recalc '$b' ($nf) $(( ($(date +%s%N)-t0)/1000000 ))ms" >&2
          else echo "prg-silo: recalc '$b' failed/timeout; kept X.1 text" >&2; fi
          rm -rf "$T"
        done
      else echo "prg-silo: PRG_RECALC=1 but no soffice; kept X.1 text" >&2; fi
    fi
    # ask-link: an empty link pass is its own error, not a bin2md failure -- say so.
    [ -n "$(find "$OUT" -mindepth 1 -maxdepth 1 -print -quit)" ] || { echo "prg-silo: corpus: no regular file under '$DIR' (after following links); nothing to convert" >&2; exit 5; }
    # 81 K.2: a PDF/docx/txt-only corpus -> bin2md rc 0, *.prg.md + *.prg.jsonl, but NO case.prg.db (no
    # table).  That is a corpus, not a failure: .built says nodb=1 and prg-ask runs tokens-only (rg/jq/parallel).
    # exit 5 only when bin2md itself fails or OUT holds no artifact at all.
    # bin2md 13/C.5: OUT is flat (a/b -> a__b); B2M_SCOPE_SEP=__ gives bin2md back the folder scope, so the
    # raw/view join pairs stay inside one source folder (unset: a 1224-folder corpus ran view_pass 27 min / 41.7 GB).
    B2M_SCOPE_SEP=__ bin2md --corpus "$OUT" ${SPEC:+--clean-spec "$SPEC"} >/dev/null 2>&1 || { echo "prg-silo: bin2md --corpus failed on '$OUT'" >&2; exit 5; }
    NODB=0
    if [ ! -f "$OUT/case.prg.db" ]; then
      [ -n "$(find "$OUT" -maxdepth 1 \( -name '*.prg.md' -o -name '*.prg.jsonl' \) -type f -print -quit)" ] \
        || { echo "prg-silo: bin2md --corpus wrote no artifact in '$OUT'" >&2; exit 5; }
      NODB=1; echo "prg-silo: corpus '$DIR': no case.prg.db (no table in any file); token artifacts only (nodb=1)" >&2
    fi
    # bin2md stamps the build path into each <src>.prg.jsonl k=file row ({"k":"file","src":"<OUT>/x"}); after a build-
    # aside point it at the final OUT, so the store names no dead .tmp path (only the jsonl carries it, MEASURED f84).
    # Literal (awk index, jq-escaped JSON prefix), so a DIR name with | & \ " cannot break it.
    if [ "$OUT" != "$FIN" ]; then
      FA=$(jq -rn --arg p "$OUT/" '"{\"k\":\"file\",\"src\":" + ($p|tojson|.[:-1])')
      FB=$(jq -rn --arg p "$FIN/" '"{\"k\":\"file\",\"src\":" + ($p|tojson|.[:-1])')
      find "$OUT" -maxdepth 1 -type f -name '*.prg.jsonl' -print0 | while IFS= read -r -d '' j; do
        grep -qF -m1 -- "$FA" "$j" || continue
        FA="$FA" FB="$FB" awk 'BEGIN{a=ENVIRON["FA"];b=ENVIRON["FB"];n=length(a)} substr($0,1,n)==a{$0=b substr($0,n+1)} {print}' "$j" > "$j.re" && mv "$j.re" "$j"
      done
    fi
    printf 'recalc=%s\nnodb=%s\nspec=%s\n' "$RC" "$NODB" "$SPH" > "$OUT/.built"
    if [ "$OUT" != "$FIN" ]; then mv "$FIN" "$FIN.old.$$" && mv "$OUT" "$FIN" && rm -rf "$FIN.old.$$"; trap - EXIT; OUT="$FIN"; fi
    [ "${SESS:-0}" = 1 ] && [ "$NODB" = 0 ] && ln -sfn all/case.prg.db "$DIR/prg/case.prg.db"
    fi
  fi
  # 120 A.2: the session view -- the bench reads files/prg/*/{.built,case.prg.db} (stat follows links: .built mtime =
  # the store's build time, so fresh/reused is true) and ask/ stays per session.  stdout stays OUT (the store).
  if [ -n "$VIEW" ]; then
    # 120 Z.2: RELATIVE links (ln -r).  The aserver container sees the store as /root/.copilot/prg-cache, the host bench
    # as /root/.officeagent-on/copilot/prg-cache (bind mount); an absolute target dangled host-side (MEASURED c07 120.Z).
    mkdir -p "$VIEW"; ln -sfnr "$OUT/.built" "$VIEW/.built"
    if [ -f "$OUT/case.prg.db" ]; then ln -sfnr "$OUT/case.prg.db" "$VIEW/case.prg.db"; else rm -f "$VIEW/case.prg.db"; fi
  fi
  exec 9>&-; printf '%s\n' "$OUT"; exit 0
fi

# 120 C: the session-state backlog.  Before 120 A every session run built its own OUT under session-state/<sid>/files/prg
# (+520 MB per wide100k turn; c07 60 GB, 63.1 GB of it *.prg*).  Those copies are regenerable and nobody reads them once
# the session is over.  Roots = every copilot home on the box: $HOME/.copilot, the aserver bind mount
# /root/.officeagent-on/copilot and /home/*/.copilot (PRG_COPILOT_ROOTS="A B" overrides, tests).
prg_roots() { local r seen=" "; for r in ${PRG_COPILOT_ROOTS:-$HOME/.copilot /root/.officeagent-on/copilot /home/*/.copilot}; do
    [ -d "$r" ] || continue; r=$(cd "$r" && pwd -P); case "$seen" in *" $r "*) continue;; esac; seen="$seen$r "; echo "$r"; done; }
prg_box() { [ -n "${FLEET_BOX:-}" ] && { echo "$FLEET_BOX"; return; }
  local b; b=$(jq -r --arg h "$(uname -n)" '.regions[].hostnames // {}|to_entries[]|select((.value|ascii_downcase)==($h|ascii_downcase))|.key' \
    "$HERE/../../../bin/fleet-ips.json" 2>/dev/null | head -1); echo "${b:-$(uname -n)}"; }
# what a dead session may lose: *.prg* (corpus artifacts, case.prg.db, the links), .built, and files/prg/*/ask bundles
# EXCEPT answer.json.  Never events.jsonl / session.db / answer.json / the user's own files.
# (+ the corpus' source links in files/prg/*/: symlinks, the user's files stay where they are).
prg_regen() { find "$1" \( \( -path "$1/files/prg/*/ask/*" -type f ! -name answer.json \) -o \( -path "$1/files/prg/*" -type l \) \
    -o \( \( -name '*.prg*' -o -name .built \) \( -type f -o -type l \) ! -name events.jsonl ! -name session.db ! -name answer.json \) \) \
    "${@:2}" 2>/dev/null; }
if [ "${1:-}" = purge-sessions ]; then
  DRY=0; [ "${2:-}" = --dry-run ] && DRY=1
  # one purge at a time per box; a second one says so and exits 0 (the first does the work)
  LK="${PRG_CACHE_HOME:-$HOME/.copilot/prg-cache}"; mkdir -p "$LK"; exec 8>"$LK/.purge-sessions.lock"
  flock -n 8 || { echo "prg-silo: purge-sessions: another purge holds $LK/.purge-sessions.lock" >&2; exit 0; }
  # live = a running process carries COPILOT_AGENT_SESSION_ID=<sid> (host and container pids alike: one kernel),
  #        or holds the session's inuse.<pid>.lock, or anything in the session changed in the last PRG_PURGE_AGE_MIN (120).
  LIVE=" $({ cat /proc/[0-9]*/environ 2>/dev/null || true; } | tr '\0' '\n' | sed -n 's/^COPILOT_AGENT_SESSION_ID=//p' | sort -u | tr '\n' ' ')"
  # + every sid in a tmux-manifest (cli-restore.py save, 60 s): the tmux-managed sessions `cli -r` lists/resumes are
  #   never purged, however idle (an IDLE worker resumes into its old files/prg).
  while IFS= read -r root; do [ -f "$root/tmux-manifest" ] || continue
    LIVE="$LIVE$(awk -F'|' '$3 ~ /^[A-Za-z0-9_.-]+$/ {printf "%s ", $3}' "$root/tmux-manifest" 2>/dev/null || true)"; done < <(prg_roots)
  LIVE="$LIVE "
  AGE="${PRG_PURGE_AGE_MIN:-120}"; n=0; nl=0; nd=0; bytes=0; files=0; skip=0
  while IFS= read -r root; do
    for d in "$root"/session-state/*/; do
      [ -d "$d" ] || continue; d="${d%/}"; sid="${d##*/}"; n=$((n+1)); live=0
      case "$LIVE" in *" $sid "*) live=1;; esac
      if [ $live = 0 ]; then for l in "$d"/inuse.*.lock; do [ -e "$l" ] || continue; p="${l%.lock}"; p="${p##*.}"
        [ -d "/proc/$p" ] && { live=1; break; }; done; fi
      [ $live = 0 ] && [ -n "$(find "$d" ! -type d -mmin -"$AGE" -print -quit 2>/dev/null)" ] && live=1
      [ $live = 1 ] && { nl=$((nl+1)); continue; }
      # an OUT whose corpus lock is held (a build in flight that the age gate missed) is left alone
      busy=0; for l in "$d"/files/prg/*.lock; do [ -e "$l" ] || continue; exec 7>>"$l"
        flock -n 7 || busy=1; exec 7>&-; done
      [ $busy = 1 ] && { skip=$((skip+1)); continue; }
      read -r b f < <(prg_regen "$d" -printf '%s\n' | awk '{s+=$1} END{print s+0, NR+0}')
      [ "$f" -gt 0 ] || continue
      nd=$((nd+1)); bytes=$((bytes+b)); files=$((files+f))
      if [ $DRY = 0 ]; then prg_regen "$d" -delete
        find "$d/files/prg" -mindepth 1 -depth -type d -empty -delete 2>/dev/null || true; fi
    done
  done < <(prg_roots)
  echo "prg-silo: purge-sessions box=$(prg_box) dry_run=$DRY sessions=$n live=$nl busy=$skip purged=$nd files=$files freed_mb=$((bytes/1048576))"
  exit 0
fi
# 120 C.2 upgrade (store > 20 GB on c01/c04, repair 20261123T052848Z-711118): `gc DAYS [--dry-run]` removes a store
# entry <cache>/<NAME>/ not used for DAYS days.  last use = newest of <NAME>.lock mtime (every `corpus` call truncates
# it: exec 9>) and any file under <NAME>/ (ask writes plan-cache/ there); dir mtimes ignored.  Each removal holds the
# entry's own lock (flock -n: a build/check in flight -> busy, kept; opened >> so its mtime is not bumped); a removed
# entry is simply rebuilt by the next `corpus` call.  Dead build leftovers <NAME>.tmp.*/.old.* past DAYS go too.
# One gc per box (flock -n on <cache>/.gc.lock; a second one says so and exits 0).
if [ "${1:-}" = gc ]; then
  DAYS="${2:-}"; DRY=0; [ "${3:-}" = --dry-run ] && DRY=1
  case "$DAYS" in ''|*[!0-9]*) echo "prg-silo: gc DAYS [--dry-run] (DAYS = whole days, >= 1)" >&2; exit 2;; esac
  [ "$DAYS" -ge 1 ] || { echo "prg-silo: gc DAYS must be >= 1" >&2; exit 2; }
  LK="${PRG_CACHE_HOME:-$HOME/.copilot/prg-cache}"; mkdir -p "$LK"; exec 8>"$LK/.gc.lock"
  flock -n 8 || { echo "prg-silo: gc: another gc holds $LK/.gc.lock" >&2; exit 0; }
  CUT=$(( $(date +%s) - DAYS*86400 )); n=0; nk=0; nb=0; nd=0; kb=0; seen=" "
  while IFS= read -r root; do
    for c in "$root/prg-cache" ${PRG_CACHE_HOME:+"$PRG_CACHE_HOME"}; do [ -d "$c" ] || continue; c=$(cd "$c" && pwd -P)
      case "$seen" in *" $c "*) continue;; esac; seen="$seen$c "
      for e in "$c"/*/; do [ -d "$e" ] || continue; e="${e%/}"; n=$((n+1))
        case "$e" in *.tmp.*|*.old.*) L=;; *) L="$e.lock";; esac
        last=$(find "$e" ! -type d -printf '%T@\n' 2>/dev/null | sort -n | tail -1); last=${last%.*}; last=${last:-0}
        if [ -n "$L" ] && [ -e "$L" ]; then lm=$(stat -c %Y "$L" 2>/dev/null || echo 0); [ "$lm" -gt "$last" ] && last=$lm; fi
        [ "$last" -ge "$CUT" ] && { nk=$((nk+1)); continue; }
        if [ -n "$L" ]; then exec 7>>"$L"; flock -n 7 || { exec 7>&-; nb=$((nb+1)); continue; }; fi
        k=$(du -sk "$e" 2>/dev/null | cut -f1); kb=$((kb + ${k:-0})); nd=$((nd+1))
        [ $DRY = 0 ] && rm -rf "$e"
        [ -n "$L" ] && exec 7>&-
      done
    done
  done < <(prg_roots)
  echo "prg-silo: gc box=$(prg_box) days=$DAYS dry_run=$DRY entries=$n kept=$nk busy=$nb removed=$nd freed_mb=$((kb/1024))"
  exit 0
fi
# 120 C.2: one line `box prg_gb=N store_gb=N sessions_gb=N` (disk blocks, 1 decimal); rc 1 when prg_gb > PRG_DU_MAX_GB
# (20).  store = <root>/prg-cache (+ PRG_CACHE_HOME), sessions = what purge-sessions may delete, live sessions included.
# The line is also written to /var/lib/svc-probe/prg-du when writable: svc-probe.sh reads it (`prgdu` signal), so a
# repair's own `du` refreshes the grid cell.
if [ "${1:-}" = du ]; then
  st=0; ss=0; seen=" "
  while IFS= read -r root; do
    for c in "$root/prg-cache" ${PRG_CACHE_HOME:+"$PRG_CACHE_HOME"}; do [ -d "$c" ] || continue; c=$(cd "$c" && pwd -P)
      case "$seen" in *" $c "*) continue;; esac; seen="$seen$c "; st=$((st + $(du -sk "$c" 2>/dev/null | cut -f1))); done
    for d in "$root"/session-state/*/; do [ -d "$d" ] || continue
      ss=$((ss + $(prg_regen "${d%/}" -printf '%b\n' | awk '{s+=$1} END{printf "%d", s/2}'))); done
  done < <(prg_roots)
  MAX="${PRG_DU_MAX_GB:-20}"
  L=$(awk -v b="$(prg_box)" -v st="$st" -v ss="$ss" 'BEGIN{g=1048576; printf "%s prg_gb=%.1f store_gb=%.1f sessions_gb=%.1f", b, (st+ss)/g, st/g, ss/g}')
  echo "$L"
  { mkdir -p /var/lib/svc-probe && printf '%s %s\n' "$L" "max_gb=$MAX" > /var/lib/svc-probe/prg-du.$$ && mv /var/lib/svc-probe/prg-du.$$ /var/lib/svc-probe/prg-du; } 2>/dev/null || true
  awk -v t="$st" -v s="$ss" -v m="$MAX" 'BEGIN{exit !((t+s)/1048576 > m)}' && exit 1; exit 0
fi

command -v "$SILO" >/dev/null || { echo "prg-silo: '$SILO' not on PATH (set PRG_SILO)" >&2; exit 2; }

SUB="$1"; shift
# Validate the SUBVERB before the FILE.  Found by negative control: with the
# checks the other way round, `prg-silo.sh bogus f.xlsx` reported exit 4
# ("file absent") for a mistyped subverb -- pointing the caller at the one
# argument that was fine.  Diagnose the error the caller actually made.
case "$SUB" in
  sheets|where|rows|cells|meta) ;;  # corpus handled above
  *) echo "prg-silo: unknown subverb '$SUB'" >&2; usage >&2; exit 2;;
esac
FILE="${1:-}"; shift || true
[ -n "$FILE" ] || { echo "prg-silo: $SUB needs a FILE" >&2; exit 2; }
[ -f "$FILE" ] || { echo "prg-silo: '$FILE' absent" >&2; exit 4; }

# silo exits 0 with a `degraded`/`err` row for a file it cannot parse, so a
# bare exit check is NOT enough -- an unreadable workbook would look like an
# empty sheet.  Materialize once, then refuse explicitly.
# ---- prg index first, binary only as fallback -------------------------
# A `<FILE>.prg.jsonl` sidecar holds the SAME {s,r,c,a,t,v} cell rows and the
# same meta rows silo would emit, so re-parsing the binary is wasted work --
# and on a 42k-row workbook it is 37MB of it.  VERIFIED equal: 4 workbooks,
# 15/15 rects identical (sheet/ref/rung/hdr_row) sidecar vs binary.
# STALENESS IS THE WHOLE RISK: a sidecar older than its binary describes a
# workbook that no longer exists, and it fails SILENTLY -- plausible rows,
# wrong answer.  Compare mtimes and re-parse when the binary is newer.
# `-nt` is false when either file is missing, which is the safe direction.
# The rule itself lives in prg-source.sh -- ONE definition, two callers.
prg_resolve "$FILE"
SIDECAR="$PRG_SIDECAR"
# a workbook resolves to index or binary; `text` is not reachable for .xlsx,
# but guard anyway so an odd extension cannot silently take the index path.
[ "$PRG_SRC" = index ] && [ -n "$SIDECAR" ] || PRG_SRC=binary

META="$(mktemp)"; trap 'rm -f "$META" "${CELLS:-}"' EXIT
if [ "$PRG_SRC" = index ]; then
  # META = every row that is NOT a cell.  Defined as the complement of the
  # STRUCTURAL cell test below, so the two partitions cannot drift apart.
  # NOT `has("k")`: that is the silo dialect only.  A bin2md sidecar tags
  # its cells k="cell", so has("k") swept the CELLS into the meta stream.
  jq -c 'select((.r != null and .c != null) | not)' "$SIDECAR" > "$META" 2>/dev/null
  [ -s "$META" ] || { echo "prg-silo: sidecar '$SIDECAR' has no meta rows" >&2; exit 5; }
else
  "$SILO" --dump-meta-json "$FILE" > "$META" 2>/dev/null || { echo "prg-silo: silo failed on '$FILE'" >&2; exit 5; }
fi
if jq -e 'select(.degraded or .err)' "$META" >/dev/null 2>&1; then
  echo "prg-silo: silo could not parse '$FILE' (degraded)" >&2; exit 5
fi

# cell rows: from the index when fresh, else from the binary.  A cell is
# defined STRUCTURALLY -- it has a row and a column -- which is exact on BOTH
# parsers.  The old test was `has("k")|not`, i.e. "a cell is a row with no
# kind": true for silo, INVERTED for bin2md, whose cells are k="cell" (ported
# from ssg prg-silo.sh, plan 261 WI 6.24(a); plan 70 C1).
prg_cells() {
  if [ "$PRG_SRC" = index ]; then
    jq -c 'select(.r != null and .c != null)' "$SIDECAR" 2>/dev/null
  else
    "$SILO" --dump-json "$FILE" 2>/dev/null \
      || { echo "prg-silo: silo --dump-json failed" >&2; return 5; }
  fi
}

case "$SUB" in
  sheets)
    jq -c 'select(.k=="sheet") | {sheet:.s, idx:.i}
           + (if .fr then {frozen_rows:.fr} else {} end)
           + (if .fc then {frozen_cols:.fc} else {} end)' "$META"
    ;;
  where)
    # sig=boundary is silo's own contract for "this row names a rectangle and
    # therefore HAS both .s and .ref" -- keying off it (rather than listing
    # k=table,k=af) means a future declared kind is picked up for free.
    jq -c 'select(.sig=="boundary") | {sheet:.s, kind:.k, ref:.ref, conf:.conf}' "$META"
    ;;
  meta)
    if [ $# -gt 0 ] && [ -n "${1:-}" ]; then jq -c "$1" "$META"; else jq -c . "$META"; fi
    ;;
  cells)
    CELLS="$(mktemp)"
    prg_cells > "$CELLS" || exit 5
    if [ $# -gt 0 ] && [ -n "${1:-}" ]; then jq -c "$1" "$CELLS"; else jq -c . "$CELLS"; fi
    ;;
  rows)
    # jq -s: grouping needs the whole sheet (see § in SKILL.md).  Remaining
    # args pass THROUGH to select.jq, so every knob it documents works here
    # unchanged -- no second argument vocabulary to learn or keep in sync.
    CELLS="$(mktemp)"
    prg_cells > "$CELLS" || exit 5
    jq -s -c -f "$JQ/select.jq" "$@" "$CELLS"
    ;;
esac
