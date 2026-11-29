#!/usr/bin/env bash
# make-resume.sh [OUT]  -- write OUT (default /tmp/resume.sh) that resumes THIS
# copilot session with a fresh env.  Run it from a shell tool inside the session.
# The user then /exit's and runs OUT in the same pane: it re-reads ~/.bashrc
# (+ ~/.bashrc.d) and re-execs copilot with the same argv, pinned to this id.
set -eu
OUT=${1:-/tmp/resume.sh}
SID=${COPILOT_AGENT_SESSION_ID:-}
# walk up to the copilot launcher (npm-loader.js or the SEA binary) for argv + cwd
p=$PPID ARGS="" CWD=$PWD
while [ "${p:-1}" -gt 1 ]; do
  cmd=$(tr '\0' '\n' </proc/$p/cmdline 2>/dev/null || true)
  first=$(printf '%s\n' "$cmd" | head -1); second=$(printf '%s\n' "$cmd" | sed -n 2p)
  if [[ $second == */npm-loader.js || $first == copilot || $first == */bin/copilot ]]; then
    skip=1; [[ $second == */npm-loader.js ]] && skip=2
    ARGS=$(printf '%s\n' "$cmd" | tail -n +$((skip+1)) | grep -vE '^(--resume|-r|--continue|--allow-all|--allow-all-tools|--allow-all-paths|--yolo)(=.*)?$' || true)
    CWD=$(readlink /proc/$p/cwd); [ -z "$SID" ] && SID=$(printf '%s\n' "$cmd" | sed -n 's/^--resume=//p' | head -1)
  fi
  p=$(awk '/^PPid/{print $2}' /proc/$p/status 2>/dev/null || echo 1)
done
[ -n "$SID" ] || { echo "no session id (COPILOT_AGENT_SESSION_ID unset)" >&2; exit 1; }
# BYOK refuses `copilot --resume` without --model (G4 cj04 2026-11-10): pin the session's last model
if ! grep -qE '^--model(=|$)' <<<"$ARGS"; then
  M=$(grep -oE '"(selectedModel|newModel)":"[^"]+"' ~/.copilot/session-state/"$SID"/events.jsonl 2>/dev/null | tail -1 | cut -d'"' -f4 || true)
  M=${M:-${COPILOT_MODEL:-}}
  [ -n "$M" ] && ARGS=$(printf -- '--model\n%s\n%s' "$M" "$ARGS")
fi
{
  echo '#!/usr/bin/env bash'
  echo "# resume copilot session $SID with a fresh env ($(date -u +%FT%TZ), session_resume skill)"
  echo '# run AFTER /exit, in the same tmux pane.  Extra args are appended.'
  echo 'PS1=${PS1:-resume} ; set +u'
  echo '[ -f ~/.bashrc ] && . ~/.bashrc   # PS1 set: get past the [ -z "$PS1" ] && return guard'
  printf 'cd %q\n' "$CWD"
  printf 'exec copilot'; while IFS= read -r a; do [ -n "$a" ] && printf ' %q' "$a"; done <<<"$ARGS"
  printf ' $(/workspace/cluster/bin/copilot-allow-args.sh)'   # plan 165 B.1: allow.list, not --allow-all
  printf ' --resume=%q "$@"\n' "$SID"
} >"$OUT"
chmod +x "$OUT"; bash -n "$OUT"; cat "$OUT"
