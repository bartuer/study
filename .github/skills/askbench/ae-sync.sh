#!/usr/bin/env bash
# ae-sync.sh -- plan 75 A/D2: results ride git, not rsync.  The askbench-eval repo
# (ADO ardincubation/Succinct/askbench-eval, cloned at $ASKBENCH_EVAL on every box) is
# the one sync point: a box commits only the whitelisted files it produced and pushes;
# every other box pulls.  Shards write disjoint files (iter*/shard.<i>/ledger.jsonl),
# so concurrent pushes rebase cleanly.
# usage: ae-sync.sh push "MSG" PATH...   commit PATH(s) (relative to the repo) + fetch/rebase + push, $AE_SYNC_TRIES (12) tries
#        ae-sync.sh pull                  ado-repo-alive + pull --rebase --autostash (never drops a local commit)
# Exit 0 = pushed (or nothing to commit) / pulled; 1 = push/pull failed (local commit kept); 2 = usage.
set -uo pipefail
EV="${ASKBENCH_EVAL:-/workspace/askbench-eval}"; CL="$(cd "$(dirname "$0")/../../.." && pwd)"
alive() { [ "${AE_ALIVE:-1}" = 0 ] || bash "$CL/bin/ado-repo-alive.sh" ardincubation Succinct askbench-eval >/dev/null 2>&1 || true; }
g() { GIT_TERMINAL_PROMPT=0 timeout 300 git -C "$EV" "$@"; }
[ -d "$EV/.git" ] || { echo "ae-sync: $EV is not a git clone" >&2; exit 2; }
# 96 J.3: 28 shards write the SAME <iter>/meta.json -> register the meta merge driver in this clone's
# LOCAL config (.git/info/attributes is never committed, so every box self-installs on first push).
MD="bash $CL/.github/skills/askbench/ae-meta-merge.sh %O %A %B"
[ "$(g config --get merge.aemeta.driver)" = "$MD" ] || { g config merge.aemeta.name "askbench meta.json union" && g config merge.aemeta.driver "$MD"; }
IA="$EV/.git/info/attributes"; grep -qx '\*/meta.json merge=aemeta' "$IA" 2>/dev/null \
  || { mkdir -p "$EV/.git/info"; echo '*/meta.json merge=aemeta' >>"$IA"; }
# repair fba59c (c15 2026-11-26 p182): pair_bench write_debug appends LFS track lines to the ONE root
# .gitattributes on every box -> adjacent appends conflict, rebase aborted 12/12, c15 results stranded.
# Line-set file -> git's builtin union driver keeps both sides' lines.
grep -qx '/.gitattributes merge=union' "$IA" 2>/dev/null || echo '/.gitattributes merge=union' >>"$IA"
# one git writer per tree: ae-pull.sh (timer/login/fan-out) takes the same lock; without it a concurrent
# `fetch origin` rewrote FETCH_HEAD under our `pull --rebase` ("Cannot rebase onto multiple branches", 11w).
exec 9>"$EV/.git/ae-pull.lock"; flock -w 300 9 || echo "ae-sync: ae-pull.lock busy 300s, going on" >&2
case "${1:-}" in
  pull) alive; g pull -q --rebase --autostash origin main && echo "ae-sync pull $(g rev-parse --short HEAD)"; exit $? ;;
  push) [ $# -ge 3 ] || { sed -n '7,9p' "$0" >&2; exit 2; }; MSG=$2; shift 2 ;;
  *) sed -n '7,9p' "$0" >&2; exit 2 ;;
esac
# whitelist (.gitignore, 75 D2) keeps debug/run dirs untracked: a named ignored path is skipped, not fatal
for p in "$@"; do g add -- "$p" 2>/dev/null || { g check-ignore -q -- "$p" && echo "ae-sync: skip ignored $p" >&2; } || exit 1; done
g diff --cached --quiet || g commit -q -m "$MSG @$(hostname -s 2>/dev/null || uname -n)" || exit 1
g fetch -q origin main 2>/dev/null
[ "$(g rev-list --count origin/main..HEAD 2>/dev/null)" = 0 ] && { echo "ae-sync push: nothing to push"; exit 0; }
alive
# 75 Y2: every shard adds the same <iter>/meta.json (equal meta_id) -> add/add conflict.  The aemeta driver
# merges it (96 J.3); if it cannot (bad JSON), keep upstream's copy; any other conflict aborts the rebase so the
# box is never left mid-rebase (11/12 iter2 shards were).
rebase() {
  # repair df3044 (c04 2026-10-30 w7z4): a rebase killed on index.lock ("could not reset --hard") left
  # .git/rebase-merge holding ONLY `autostash` (no head-name) -> every later rebase "already a rebase-merge
  # directory", 12/12 tries x every case, results stranded.  Orphan = no head-name: keep its autostash in
  # `git stash list` (never lost) and drop the dir.  A live rebase always has head-name, so it is untouched.
  local rm="$EV/.git/rebase-merge"
  if [ -d "$rm" ] && [ ! -f "$rm/head-name" ]; then
    [ -s "$rm/autostash" ] && g stash store -m "ae-sync: orphan rebase autostash" "$(cat "$rm/autostash")"
    rm -rf "$rm"; echo "ae-sync: cleared orphan .git/rebase-merge (autostash kept in stash list)" >&2
  fi
  # --autostash: a grader scratch write into a tracked file (cj05 /workspace/.cihc79 -> askbench-eval/cihc.z79.raw,
  # 96 J.7 96j7ra/rb "cannot rebase: You have unstaged changes" x24) must not lose a shard push.
  g fetch -q origin main && g rebase -q --autostash origin/main && return 0
  while [ -d "$EV/.git/rebase-merge" ] || [ -d "$EV/.git/rebase-apply" ]; do
    u=$(g diff --name-only --diff-filter=U)
    if [ -n "$u" ] && ! grep -qv '^[^/]*/meta\.json$' <<<"$u"; then
      g checkout --ours -- $u && g add -- $u && GIT_EDITOR=true g rebase --continue >/dev/null 2>&1 && continue
    fi
    g rebase --abort; return 1
  done
}
N=${AE_SYNC_TRIES:-12}
for t in $(seq 1 "$N"); do
  rebase && g push -q origin HEAD:main && {
    echo "ae-sync push $(g rev-parse --short HEAD) try=$t"
    # fan the push out to the bench boxes (one muxed sweep, backgrounded: never
    # delays the pusher).  AE_FANOUT=0 opts out; boxes: AE_BENCH_BOXES.
    [ "${AE_FANOUT:-1}" = 1 ] && [ -x "$CL/bin/ae-pull.sh" ] \
      && (setsid "$CL/bin/ae-pull.sh" --fanout </dev/null >/dev/null 2>&1 9>&- &)
    exit 0; }
  # lost the race (non-fast-forward): jittered backoff, capped, so 28 shards spread out instead of re-colliding
  s=$((t < 5 ? t * 2 : 10)); sleep "$((s + RANDOM % (s + 3))).$((RANDOM % 10))"
done
echo "ae-sync push FAILED after $N tries; commit kept locally, rerun ae-sync.sh push (it pushes unpushed commits)" >&2; exit 1
