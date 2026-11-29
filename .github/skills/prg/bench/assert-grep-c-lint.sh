#!/usr/bin/env bash
# assert-grep-c-lint.sh -- 264/3.2.  Ban `grep -c ... || echo N`.
#
# THE BUG.  grep -c PRINTS its count and THEN exits 1 when the count is zero.
# So the `|| echo` fallback fires ON TOP OF grep's own output:
#
#   $ n=$(grep -c '' empty.txt || echo 0);  printf '[%s]' "$n"
#   [0
#   0]
#
# That is not an off-by-one.  The capture is a two-line string, and the next
# `[ "$n" -ne 0 ]` dies with "integer expression expected".  Found live at
# prg-corpus.sh:96, inside the manifest CORRUPTION check -- i.e. the guard
# that exists to catch bad data was itself what broke on an empty manifest.
#
# WHY A LINT AND NOT ANOTHER COMMENT.  This trap was already written down in
# the repo's notes and got re-introduced anyway (264/3.2 :measured:).  A note
# you must remember to read is not a guard.
#
# THE CORRECT FORMS, and why `|| true` is fine:
#   n=$(wc -l < "$f" 2>/dev/null || echo 0)        # counting lines in a FILE
#   n=$(printf '%s' "$x" | grep -c . || true)      # `|| true` prints NOTHING,
#                                                  # so there is no extra line
# Only `|| echo` is banned -- it is the echo that corrupts the capture.
#
# :kiss: a grep for a known string pattern, not a shell parser.
set -uo pipefail

ROOT="$(cd "$(dirname "$0")/.." && pwd)"
cd "$ROOT" || exit 2

# grep -c on the same line as a `|| echo` fallback.  Deliberately narrow: it
# does not chase multi-line pipelines, and it would rather miss an exotic
# spelling than cry wolf on every bench in the tree.
PAT='grep[[:space:]]+-[a-zA-Z]*c[a-zA-Z]*([[:space:]]|$).*\|\|[[:space:]]*echo'

# Skip COMMENT lines.  Caught on the first run: the lint flagged the comment
# at prg-corpus.sh:96 that documents this very bug, i.e. correctly fixed code
# could never go green while explaining WHY it was fixed.  A lint that
# punishes the fix is worse than no lint.  `#` after optional indent only --
# a trailing `# ...` on a real code line still counts as code.
hits="$(grep -rnE --include='*.sh' "$PAT" . 2>/dev/null \
  | grep -v '/bench/assert-grep-c-lint.sh:' \
  | grep -vE '^[^:]+:[0-9]+:[[:space:]]*#')"

fail=0
if [ -n "$hits" ]; then
  echo "FAIL  \`grep -c ... || echo\` found -- prints the count AND the fallback:"
  printf '%s\n' "$hits" | sed 's/^/        /'
  echo "        fix: wc -l < FILE, or \`|| true\` (which prints nothing)."
  fail=1
else
  echo "PASS  no \`grep -c ... || echo\` in $(find . -name '*.sh' | wc -l) shell files"
fi

# RED CONTROL.  A grep that matches nothing looks exactly like a clean tree,
# so plant the bug in a scratch file and require the pattern to catch it.
# Without this, a typo in PAT is a permanently green lint.
tmp="$(mktemp -d)"; trap 'rm -rf "$tmp"' EXIT
printf '%s\n' '#!/usr/bin/env bash' 'n=$(grep -c "" "$f" 2>/dev/null || echo 0)' > "$tmp/bad.sh"
if grep -qE "$PAT" "$tmp/bad.sh"; then
  echo "PASS  RED CONTROL 1 fired (planted antipattern is detected)"
else
  echo "FAIL  RED CONTROL 1 did not fire -- this lint cannot catch the bug"
  fail=1
fi

# RED CONTROL 2 -- it must not flag the CORRECT forms, or it gets muted.
printf '%s\n' '#!/usr/bin/env bash' \
  'a=$(wc -l < "$f" 2>/dev/null || echo 0)' \
  'b=$(printf %s "$x" | grep -c . || true)' > "$tmp/good.sh"
if grep -qE "$PAT" "$tmp/good.sh"; then
  echo "FAIL  RED CONTROL 2: lint flags the CORRECT forms (false positive)"
  fail=1
else
  echo "PASS  RED CONTROL 2 (wc -l and \`|| true\` are not flagged)"
fi

echo
[ "$fail" = 0 ] && { echo "OK"; exit 0; }
echo "FAILED"; exit 1
