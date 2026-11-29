#!/usr/bin/env bash
# GHCP CLI custom status line — OUR line carries ONLY the ssg-bench payload.
#
# WHY NO folder/branch/AIC (M4, 2026-08-16): the CLI already prints its OWN
# native footer `📁 folder ⎇ branch  Session: N AIC used`.  Our
# statusLine.command output is rendered as a SEPARATE line BELOW it
# (statusLineMessage, measured in app.js v1.0.81-0) — we CANNOT merge into the
# native line.  So to "remove the duplication" we DROP folder/branch/AIC/ctx
# here and carry PURELY the ssg run identity + live progress.  When no bench is
# running this line is BLANK — it exists only during a bench.
#
# CONTRACT (from copilot app.js v1.0.81-0, Hxi/Gxi/YPn):
#   - The CLI runs this with cwd=<project dir>, writes the statusObject JSON to
#     STDIN, renders STDOUT as the line.  10s timeout.
#     ⚠ CORRECTED 2026-08-18 (v1.0.81-0): this comment used to say
#     "refreshInterval controls re-run cadence (set to 1)".  There is NO
#     refreshInterval key in 1.0.81-0 -- the only parsed settings are
#     `statusLine.command` and `statusLine.padding`.  Do not write it.
#     Wiring is done by scripts/env_check.sh --fix (which also sets
#     `footer.showCustom = true`, the gate on rendering a custom line).
#   - THE CLI DOES NOT POLL.  It re-runs this only when its own UI re-renders,
#     so during a long bench the footer FREEZES.  The refresh loop lives
#     OUTSIDE: `watch -n 1 statusline.sh`, or bench-watch.sh in the background.
#     NEVER put `watch` in HERE: output is captured only when the command
#     EXITS, and it is killed after 10s -- so a `watch` renders nothing.
#     This script must stay single-shot and fast.
#   - We IGNORE the statusObject entirely (the native footer already shows
#     model/AIC/ctx); we read only the progress file.
#
# LIVE BENCH PROGRESS: a running `ssg bench` publishes to $SSG_SIM_PROGRESS
# (default /tmp/ssg-bench-progress.json) on every event: active, done/total,
# jobs, skill_dir (generated skill), jail (throwaway corpus jail), model, and
# in-flight tags.  While ACTIVE and FRESH we render:
#
#   <skill> | <jail> | <model> | <N> cases · <done>/<total> · #<case>.<stage> "query…"
#
# skill/jail are shown as BASENAMES only (last path segment) — the common
# parent dirs are noise in a footer.  "<N> cases" is the TOTAL case count (not
# worker jobs); done/total is finished/total cases; the event tag is
# #<case>.<stage> plus a short (≤24-char) form of that case's query.
#
# The last three (model + the cases·k/N·event triple) only show mid-run; each
# field degrades gracefully (a missing field drops its own segment, never the
# whole line).  Blank when the file is absent / stale / active:false.
#
# Zero side effects, read-only, fast (<10ms).  Never raises on empty stdin.
set -euo pipefail

SEP=" | "
PROGRESS_FILE="${SSG_SIM_PROGRESS:-/tmp/ssg-bench-progress.json}"
PROGRESS_STALE_S=15   # a bench that hasn't ticked in this long is treated done

# Drain stdin so the CLI's pipe write never blocks; we don't use the object.
#
# BOUNDED, because a bare `cat` waits for EOF and an inherited-but-never-closed
# stdin (a background loop started from an agent/daemon whose stdin stays open)
# hangs it FOREVER -- measured 2026-08-18: the process stays alive, prints
# nothing, and under the CLI is killed at 10s, rendering a blank line.  The
# drain is a courtesy to the writer, never a dependency: we do not use the
# object, so a 1s cap costs nothing and removes the only unbounded wait here.
timeout 1 cat >/dev/null 2>&1 || true

# No file -> nothing to show -> blank line (our line is bench-only).
[ -f "$PROGRESS_FILE" ] || { printf '\n'; exit 0; }

# Emit the full ssg line, or empty, in one jq pass over the progress file.
# The freshness + active guard lives inside jq so a stale/inactive file -> "".
line="$(
    jq -r --argjson stale "$PROGRESS_STALE_S" --argjson qlen 24 '
        if (.active == true) and ((now - (.ts // 0)) < $stale) then
            # basename only: the common parent dirs are noise in a footer.
            def base: if . == null or . == "" then empty
                      else (sub("/$"; "") | sub(".*/"; "")) end;
            # short-form query: cap to $qlen chars + one-char ellipsis.
            def short: if . == null or . == "" then ""
                       elif (. | length) > $qlen
                       then (.[0:$qlen] + "…") else . end;
            # --- static run identity: skill | jail | model (basenames) -------
            ( [ (.skill_dir | base), (.jail | base), (.model // empty) ]
              | map(select(. != "" and . != null)) | join(" | ") ) as $head
            # --- live triple: N cases · done/total · #case.stage "query…" ----
            | ( "\(.total) cases · \(.done)/\(.total)"
                + ( if (.tags | length) > 0
                    then " · " + ( .tags[0]
                        | "#\(.case).\(.stage // "?")"
                          + ( if (.query // "") != ""
                              then " \"\((.query) | short)\"" else "" end ) )
                    else "" end ) ) as $tail
            | ( [ $head, $tail ] | map(select(. != "")) | join(" | ") )
        else empty end
    ' "$PROGRESS_FILE" 2>/dev/null || true
)"

printf '%s\n' "$line"
