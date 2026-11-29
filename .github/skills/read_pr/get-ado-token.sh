#!/usr/bin/env bash
# get-ado-token.sh — obtain an Azure DevOps bearer/PAT for REST calls.
#
# WHY THIS EXISTS (read the repo dev-process rules first):
#   - This repo's agent lives INSIDE the `officeagent-dev` container.
#   - `az` is NOT installed in the container; interactive AAD login is not
#     possible here. But the container CAN reach https://dev.azure.com (net OK).
#   - The Windows HOST has `az` logged in + Git Credential Manager. So we mint
#     the bearer ON THE HOST via `ssh host … powershell … az …`, then use it
#     for plain `curl` REST calls FROM THE CONTAINER.
#   (Same split the backup repo uses: "AAD az / bearer → Windows host".)
#
# TOKEN RESOLUTION ORDER (first hit wins):
#   1. $ADO_PR_TOKEN            — a bearer or PAT already exported in the env.
#   2. $ADO_PR_PAT             — a Personal Access Token (Code: Read).
#   3. host `az account get-access-token` for the ADO resource GUID
#      499b84ac-1321-427f-aa17-267ca6975798 (Azure DevOps first-party app).
#
# OUTPUT: prints the raw token to stdout (NOTHING else). Caller captures it:
#     TOK="$(.github/skills/read_pr/get-ado-token.sh)"
#
# CACHING: a freshly minted host bearer is cached mode-0600 at
#   ${ADO_PR_TOKEN_CACHE:-/tmp/ado_pr_token} and reused until it is within
#   120 s of its JWT `exp`. PATs and $ADO_PR_TOKEN are never cached to disk.
#
# NEVER print the token to logs, never commit it, never pass it on argv.
set -euo pipefail

CACHE="${ADO_PR_TOKEN_CACHE:-/tmp/ado_pr_token}"
ADO_RESOURCE="499b84ac-1321-427f-aa17-267ca6975798"
# ssh host target + the host PowerShell path (override via env if your host differs)
SSH_HOST="${ADO_PR_SSH_HOST:-host}"
HOST_PS="${ADO_PR_HOST_PS:-/mnt/c/Windows/System32/WindowsPowerShell/v1.0/powershell.exe}"

# --- 1 & 2: explicit token/PAT in env -----------------------------------------
if [[ -n "${ADO_PR_TOKEN:-}" ]]; then printf '%s' "$ADO_PR_TOKEN"; exit 0; fi
if [[ -n "${ADO_PR_PAT:-}" ]]; then
  # Basic auth: ADO accepts ":PAT" base64 in the Authorization header. But the
  # CLI just wants a value it can send as Bearer *or* Basic. We emit the PAT
  # prefixed so ado_pr.py knows to use Basic. See ado_pr.py _auth_header().
  printf 'PAT %s' "$ADO_PR_PAT"; exit 0
fi

# --- JWT exp helper: echo remaining seconds (or 0 if unparseable) -------------
jwt_ttl() {
  local tok="$1" payload pad json exp now
  payload="$(printf '%s' "$tok" | cut -d. -f2)" || return 0
  # base64url -> base64 + padding
  payload="${payload//-/+}"; payload="${payload//_//}"
  pad=$(( ${#payload} % 4 )); [[ $pad -ne 0 ]] && payload="${payload}$(printf '=%.0s' $(seq $((4-pad))))"
  json="$(printf '%s' "$payload" | base64 -d 2>/dev/null)" || { echo 0; return; }
  exp="$(printf '%s' "$json" | jq -r '.exp // 0' 2>/dev/null)" || exp=0
  now="$(date +%s)"
  echo $(( exp - now ))
}

# --- 3: reuse cached host bearer if still valid -------------------------------
if [[ -f "$CACHE" ]]; then
  CACHED="$(cat "$CACHE" 2>/dev/null || true)"
  if [[ -n "$CACHED" ]] && [[ "$(jwt_ttl "$CACHED")" -gt 120 ]]; then
    printf '%s' "$CACHED"; exit 0
  fi
fi

# --- mint a fresh bearer on the Windows host ----------------------------------
# Set-Location C:\ is required: powershell launched from a \\wsl.localhost UNC
# cwd makes `az` fail ("cannot find path"). Run from a real Windows drive.
TOK="$(ssh "$SSH_HOST" "$HOST_PS -NoProfile -Command \"Set-Location C:\\; az account get-access-token --resource $ADO_RESOURCE --query accessToken -o tsv\"" 2>/dev/null | tr -d '\r\n')"

if [[ -z "$TOK" || "${#TOK}" -lt 100 ]]; then
  echo "get-ado-token.sh: FAILED to mint a bearer on '$SSH_HOST'." >&2
  echo "  - Is 'ssh $SSH_HOST' reachable and is 'az' logged in on the host?" >&2
  echo "  - Try:  ssh $SSH_HOST '$HOST_PS -NoProfile -Command \"Set-Location C:\\; az account show\"'" >&2
  echo "  - Or export a PAT:  export ADO_PR_PAT=<token-with-Code-Read>" >&2
  exit 1
fi

umask 077; printf '%s' "$TOK" > "$CACHE"; chmod 600 "$CACHE"
printf '%s' "$TOK"
