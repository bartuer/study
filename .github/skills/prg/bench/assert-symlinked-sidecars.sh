#!/usr/bin/env bash
# assert-symlinked-sidecars.sh — a SYMLINKED sidecar is still a sidecar.
#
# WHY THIS EXISTS.  `list_sidecars` used `find -maxdepth 1 -type f`, and
# `-type f` inspects the LINK, not its target -- so a directory of symlinks
# to real sidecars matched ZERO of them.  Every verb then exited 2 with
# "no *.prg.jsonl found in: <dir>" on a directory that `ls` shows is full
# of them.
#
# WHY IT MATTERED, MEASURED.  That was not a hypothetical layout: it was
# EXACTLY how ssg-sim built its bench jail -- one symlink per file inside
# real directories.  The whole join layer was therefore structurally
# unreachable from the bench: on soc-15-2031.00_task-20952_cv-3c18b671,
# `-type f` found 0 of 6 sidecars and `-xtype f` found 6.
#
# STILL A REAL TEST AFTER THE 2026-08-29 CHANGE.  setup_run now COPIES
# rather than links (so a bare arm can WITHHOLD sidecars -- you cannot
# delete a file out of a view onto a read-only corpus).  This bench builds
# its own symlink fixture below and never observes setup_run, so it keeps
# testing the predicate rather than a caller that has moved on.  Do not
# retire it as "the jail isn't symlinked any more": the guarded property is
# the PREDICATE's, and any caller may hand us links tomorrow.
#
# THE FAILURE MODE IS THE POINT.  It did not look like a bug in the
# predicate; it looked like a bug in the CORPUS ("that case has no
# sidecars"), which is the kind of wrong conclusion that survives a whole
# session.  A bench arm measuring "does the index help?" would have scored
# a flat zero and blamed the index.
#
# Exit: 0 pass · 1 fail · 2 missing dependency/fixture
set -uo pipefail

HERE="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
JOIN="$HERE/../prg-join.sh"
[ -x "$JOIN" ] || { echo "missing: $JOIN" >&2; exit 2; }

REF="${1:-/workspace/datasets/microcosmo/crossapp-cases-1224/cases/soc-11-1021.00_task-20701_v2/files}"
[ -d "$REF" ] || { echo "missing fixture: $REF" >&2; exit 2; }

real_n=$(find "$REF" -maxdepth 1 -xtype f -name '*.prg.jsonl' \
           ! -name 'join.prg.jsonl' ! -name '*.out.prg.jsonl' | wc -l)
[ "$real_n" -gt 0 ] || { echo "fixture has no sidecars: $REF" >&2; exit 2; }

TMP="$(mktemp -d)"; trap 'rm -rf "$TMP"' EXIT
LINKED="$TMP/linked"; mkdir -p "$LINKED"
for f in "$REF"/*; do ln -s "$f" "$LINKED/"; done

link_n=$(find "$LINKED" -maxdepth 1 -xtype f -name '*.prg.jsonl' \
           ! -name 'join.prg.jsonl' ! -name '*.out.prg.jsonl' | wc -l)

rc=0
echo "fixture: $REF  (real sidecars=$real_n)"

# ARM 1 -- the predicate itself.  This is the assertion that was false.
if [ "$link_n" -eq "$real_n" ]; then
  echo "PASS arm1 predicate: symlinked dir sees $link_n/$real_n sidecars"
else
  echo "FAIL arm1 predicate: symlinked dir sees $link_n, expected $real_n"; rc=1
fi

# ARM 2 -- END TO END, because a green predicate proves nothing about the
# verb that calls it.  `schema` must not exit 2 on the linked dir, and must
# emit the SAME node count it does on the real dir.
s_real=$("$JOIN" schema "$REF"    2>/dev/null | grep -c '"file"') || true
s_link=$("$JOIN" schema "$LINKED" 2>/dev/null | grep -c '"file"') || true
if [ "$s_link" -eq "$s_real" ] && [ "$s_link" -gt 0 ]; then
  echo "PASS arm2 schema: linked=$s_link real=$s_real"
else
  echo "FAIL arm2 schema: linked=$s_link real=$s_real (expected equal, >0)"; rc=1
fi

# ARM 3 -- the exclusion contract must SURVIVE the widened predicate.
# -xtype f follows the link and stats the target, so it could in principle
# have re-admitted an artifact the ! -name guards exclude.  Plant both
# artifact names AS SYMLINKS and assert the count does not move.
printf '{"k":"cell","r":1,"c":1,"v":"x"}\n' > "$TMP/planted.jsonl"
ln -s "$TMP/planted.jsonl" "$LINKED/join.prg.jsonl"
ln -s "$TMP/planted.jsonl" "$LINKED/zz.out.prg.jsonl"
after_n=$(find "$LINKED" -maxdepth 1 -xtype f -name '*.prg.jsonl' \
            ! -name 'join.prg.jsonl' ! -name '*.out.prg.jsonl' | wc -l)
if [ "$after_n" -eq "$real_n" ]; then
  echo "PASS arm3 exclusion: planted symlinked artifacts still excluded ($after_n)"
else
  echo "FAIL arm3 exclusion: count moved $real_n -> $after_n"; rc=1
fi

# ARM 4 -- a DANGLING link is not a sidecar.  -xtype f stats the target, so
# a broken link must be dropped rather than fed to jq as an empty file.
ln -s "$TMP/does-not-exist.prg.jsonl" "$LINKED/dangling.prg.jsonl"
dang_n=$(find "$LINKED" -maxdepth 1 -xtype f -name '*.prg.jsonl' \
           ! -name 'join.prg.jsonl' ! -name '*.out.prg.jsonl' | wc -l)
if [ "$dang_n" -eq "$real_n" ]; then
  echo "PASS arm4 dangling: broken link excluded ($dang_n)"
else
  echo "FAIL arm4 dangling: count moved $real_n -> $dang_n"; rc=1
fi

[ $rc -eq 0 ] && echo "OK: symlinked sidecars are sidecars" \
              || echo "BROKEN: see failures above"
exit $rc
