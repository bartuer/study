#!/usr/bin/env bash
# sim_bootstrap.sh — materialise the session-tool sandbox.
#
# Builds /tmp/session-tool-sim/{src_home,dest_home,out}/ with COPIES of the
# live ~/.copilot/ session-state for ONE session, so pack.py / unpack.py
# iterations don't touch the live system until the smoke test is green.
#
# Usage:
#   bash sim_bootstrap.sh [<session-name-or-uuid>]   (default: dc.gt)
#
# Layout produced (idempotent — wipes and recreates):
#   /tmp/session-tool-sim/
#   ├── src_home/.copilot/
#   │   ├── session-state/<uuid>/  ← copy of live session
#   │   └── session-store.db       ← sqlite3 .backup of live store
#   ├── dest_home/.copilot/        ← intentionally empty
#   └── out/                       ← pack.py drops <name>.session.tar.gz here

set -euo pipefail

SESSION_ARG="${1:-dc.gt}"
SIM_ROOT="/tmp/session-tool-sim"
LIVE_HOME="${HOME:-/root}"
LIVE_COPILOT="${LIVE_HOME}/.copilot"

err()  { printf '\033[31m[err ]\033[0m %s\n' "$*" >&2; }
log()  { printf '\033[36m[boot]\033[0m %s\n' "$*"; }
ok()   { printf '\033[32m[ ok ]\033[0m %s\n' "$*"; }

# ---- 1. resolve the session UUID via session_rescue's existing resolver ----
# Reuse the canonical resolver in repair.py so name → UUID logic stays in one
# place. The resolver prints the events.jsonl path on success.
SCRIPT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
REPAIR="${SCRIPT_DIR}/repair.py"

if [[ ! -f "$REPAIR" ]]; then
  err "expected repair.py alongside this script at $REPAIR"
  exit 2
fi

log "resolving session '${SESSION_ARG}' via repair.py …"
SRC_EVENTS=$(SCRIPT_DIR="$SCRIPT_DIR" python3 -c '
import os, sys
sys.path.insert(0, os.environ["SCRIPT_DIR"])
from repair import resolve_events_path
print(resolve_events_path(sys.argv[1]))
' "$SESSION_ARG") || {
  err "could not resolve '${SESSION_ARG}' to an events.jsonl path"
  err "(not a path, not a UUID, and not found in session-store.db / workspace.yaml)"
  exit 3
}

SRC_SESSION_DIR=$(dirname "$SRC_EVENTS")
SRC_UUID=$(basename "$SRC_SESSION_DIR")
ok "resolved ${SESSION_ARG} → uuid ${SRC_UUID}"
log "  source: ${SRC_SESSION_DIR}"

# ---- 2. wipe and recreate the sandbox ------------------------------------
log "wiping ${SIM_ROOT} (if present)"
rm -rf "$SIM_ROOT"
mkdir -p "${SIM_ROOT}/src_home/.copilot/session-state" \
         "${SIM_ROOT}/dest_home/.copilot" \
         "${SIM_ROOT}/out"

# ---- 3. copy the per-session directory -----------------------------------
log "copying session-state/${SRC_UUID} (this may take a few seconds)"
# `cp -a` preserves perms / timestamps / symlinks. We deliberately copy ALL
# files including events.jsonl.bak so the sandbox mirrors disk state — the
# pack.py SKIP list will drop them at pack time, not at copy time.
cp -a "$SRC_SESSION_DIR" "${SIM_ROOT}/src_home/.copilot/session-state/"
ok "copied $(du -sh "${SIM_ROOT}/src_home/.copilot/session-state/${SRC_UUID}" | cut -f1) of session-state"

# ---- 4. snapshot the session-store.db ------------------------------------
LIVE_STORE="${LIVE_COPILOT}/session-store.db"
DST_STORE="${SIM_ROOT}/src_home/.copilot/session-store.db"

if [[ ! -f "$LIVE_STORE" ]]; then
  err "live session-store.db not found at ${LIVE_STORE}"
  exit 4
fi

log "snapshotting session-store.db via sqlite3 .backup (lock-safe)"
# `.backup` is the safe way to copy a SQLite DB while another process may be
# writing it. Falls back to raw cp if sqlite3 is missing or .backup errors —
# the failure modes there (-shm/-wal divergence) are recoverable because the
# sandbox is read-mostly.
if command -v sqlite3 >/dev/null 2>&1 \
   && sqlite3 "$LIVE_STORE" ".backup '$DST_STORE'" 2>/dev/null; then
  ok "sqlite3 .backup OK"
else
  log "sqlite3 .backup unavailable or failed — falling back to cp + -wal/-shm"
  cp -a "$LIVE_STORE"      "$DST_STORE"
  [[ -f "${LIVE_STORE}-wal" ]] && cp -a "${LIVE_STORE}-wal" "${DST_STORE}-wal" || true
  [[ -f "${LIVE_STORE}-shm" ]] && cp -a "${LIVE_STORE}-shm" "${DST_STORE}-shm" || true
fi

# ---- 5. report --------------------------------------------------------------
echo
ok "sandbox ready"
printf '  %-22s %s\n' "session arg"        "${SESSION_ARG}"
printf '  %-22s %s\n' "session uuid"       "${SRC_UUID}"
printf '  %-22s %s\n' "sim root"           "${SIM_ROOT}"
printf '  %-22s %s\n' "src HOME"           "${SIM_ROOT}/src_home"
printf '  %-22s %s\n' "src events.jsonl"   "${SIM_ROOT}/src_home/.copilot/session-state/${SRC_UUID}/events.jsonl"
printf '  %-22s %s\n' "src session-store"  "${SIM_ROOT}/src_home/.copilot/session-store.db"
printf '  %-22s %s\n' "dest HOME (empty)"  "${SIM_ROOT}/dest_home"
printf '  %-22s %s\n' "out dir"            "${SIM_ROOT}/out"
echo
log "next:  HOME=${SIM_ROOT}/src_home python3 ${SCRIPT_DIR}/pack.py ${SESSION_ARG} -o ${SIM_ROOT}/out/${SESSION_ARG}.session.tar.gz"
