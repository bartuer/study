#!/usr/bin/env bash
# chathook plan 19 O.1: start / stop / list the meeting-QA worker (systemd chhk-meeting@<id>) from any box.
# The worker box = MEETING_QA_BOX (default helix: its lserver routes gpt-6.1-sol to GHE, plan 19 MEASURED 11:15Z).
# Verbs other than start/stop/list (dup, note) are the O.2 shared-room helpers; they run on the worker box too.
set -euo pipefail
box=${MEETING_QA_BOX:-helix}
case "${1:-}" in start|stop|list|dup|note) ;; *) echo "usage: meeting-qa.sh start (--join-url U|--join-id ID [--passcode P]|--replay F --start ISO) --chat CHAT --presenter NAME [--facts F] [--room demo-..] | stop ID | list | dup --room R --asker A --q Q | note --room R --stream chat --asker A --q Q [--msg ID]" >&2; exit 2;; esac
q=$(printf ' %q' "$@")
cmd="cd /workspace/chathook && git pull -q --ff-only >/dev/null 2>&1; node bin/meeting-qa.ts$q"
if [ "$box" = "local" ] || [ "$box" = "$(hostname)" ]; then exec bash -c "$cmd"; fi
exec ssh -o BatchMode=yes -o ConnectTimeout=10 "$box" "$cmd"
