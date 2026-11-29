#!/usr/bin/env bash
# External refresher for the ssg-bench status line.
#
# WHY THIS EXISTS — the CLI is NOT a poller.  It runs statusLine.command and
# renders the output, but only re-runs it when its own UI re-renders (a turn,
# a tool call, a keypress).  During a long `ssg bench` the agent is blocked in
# one tool call, so nothing re-renders and the footer FREEZES at whatever
# k/N it showed when the bench began.
#
# THE FIX IS NOT `watch` INSIDE statusline.sh.  The CLI captures that
# command's output only when it EXITS, and kills it after 10s -- a `watch`
# in there never exits, so it is killed and the line renders empty.
# statusline.sh must stay a single-shot, fast, read-only print.  The refresh
# loop belongs OUT here, in a separate process.
#
#   watch -n 1 .github/skills/ssg-sim/bench-watch.sh   # or just run this
#
# TTY vs NOT (measured 2026-08-18, procps watch):  with no TTY, `watch`
# still emits alternate-screen escapes (\e[?1049h), a "Every 1.0s:" banner
# and cursor-addressing -- 190 bytes of soup for a 3-byte payload.  So:
#   - STDOUT IS A TTY  -> exec real `watch` (what the operator asked for:
#                         one self-rewriting pane).
#   - NOT A TTY        -> plain timestamped append loop, no escape codes,
#                         so `... > watch.log &` stays greppable.
# This is the SAME degradation ladder ProgressLine already documents
# (TTY / not-a-TTY / quiet) -- one policy, two renderers.
#
# Exits 0 when the bench goes inactive, so a background copy reaps itself
# instead of spinning forever after the run.
set -uo pipefail

HERE="$(cd -- "$(dirname -- "${BASH_SOURCE[0]}")" && pwd)"
SL="$HERE/statusline.sh"
INTERVAL="${SSG_BENCH_WATCH_INTERVAL:-1}"
PROGRESS_FILE="${SSG_SIM_PROGRESS:-/tmp/ssg-bench-progress.json}"

[ -x "$SL" ] || { echo "bench-watch: not executable: $SL" >&2; exit 2; }

# A TTY gets the real thing -- `watch` owns the screen, so hand it over and
# get out of the way (exec, not fork: no supervisor left behind).
if [ -t 1 ] && [ "${SSG_BENCH_WATCH_PLAIN:-0}" != 1 ]; then
  command -v watch >/dev/null 2>&1 && exec watch -t -n "$INTERVAL" "$SL"
fi

# Headless path: append only when the rendered line CHANGES, so an hour-long
# bench leaves a short readable log instead of 3600 duplicate rows.
prev=""
idle=0
while :; do
  # </dev/null: statusline.sh DRAINS stdin (it is built for the CLI, which
  # pipes it a JSON object).  If we let it inherit ours, and ours is an open
  # pipe that never sees EOF -- exactly what a backgrounded loop inherits from
  # an agent or daemon -- the drain blocks forever and the watcher goes silent
  # while still LOOKING alive (observed: one line logged, process healthy, a
  # 10-case bench unreported).  Give it a stdin that is already at EOF.
  line="$("$SL" </dev/null 2>/dev/null || true)"
  if [ "$line" != "$prev" ]; then
    [ -n "$line" ] && printf '%s  %s\n' "$(date +%H:%M:%S)" "$line"
    prev="$line"
  fi
  # Self-reap: statusline.sh prints BLANK when the bench is absent, stale or
  # finished.  Tolerate a short blank stretch (startup, a slow tick) before
  # concluding the run is over.
  if [ -z "$line" ]; then
    idle=$((idle + 1))
    [ "$idle" -ge "${SSG_BENCH_WATCH_IDLE:-20}" ] && break
  else
    idle=0
  fi
  sleep "$INTERVAL"
done
exit 0
