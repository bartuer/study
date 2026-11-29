#!/usr/bin/env bash
# fleet-token.sh -- THE one place anything on a fleet box gets a token.
#
# git, npm and pip are all THIN ADAPTERS over this script.  User framing
# 2026-09-17: "if there is system credential helper for git, it should have
# similar configure for feed! npm and pip, final solution should like get a
# token from 11434, because it available for both wsl and container".  The
# point is not the port number -- it is that ONE primitive serves every
# consumer on every tier, so there is no second implementation to drift.
#
# ROUTE: HTTP, and the SAME shape on both tiers.
#   WSL distro : http://127.0.0.1:11435/token/ado
#   container  : http://host.docker.internal:11435/token/ado
# The caller never picks; this script probes and uses whichever answers.
#
# :must_not: DO NOT REINTRODUCE THE ssh HOP.  The first cut reached the
# minter over ssh, which required mounting an ssh PRIVATE KEY into the
# container.  That is strictly worse than what it protects -- an ssh key is
# shell access to the WSL box, while the token it fetches is a scoped
# ~1-hour credential.  Trading a large durable secret for a small ephemeral
# one is backwards.  Over HTTP the container presents NOTHING and the broker
# identity never leaves the box that owns it.
#
# :must_not: DO NOT POINT THIS AT L-SERVER (:11434).  User ruling
# 2026-09-17: "do not change lserver, for token purpose".  11435 is a
# SEPARATE process with a separate lifecycle, so a fault here can never take
# down the model proxy this session depends on.  Adjacent port number only
# so the convention reads obviously; zero shared code.
#
# :must_not: DO NOT CACHE THE TOKEN TO DISK.  It is short-lived and every
# consumer calls this fresh; the server holds it in memory only.  A dotfile
# secret outlives the secret -- see bin/ado-auth.sh's ~/.npmrc `_password`
# line, which is exactly the anti-pattern this replaces.
#
# Subverbs:
#   ado            print a raw Azure DevOps access token (default)
#   ado --decode   print the token's claims instead of the token (debug)
#   ado --export   print `export FLEET_ADO_TOKEN=...` for `eval`
#   kusto [--decode|--export]  same, Kusto resource (EvalVNext ingest/query);
#                  --export prints `export KUSTO_ACCESS_TOKEN=...` (the env
#                  eval-vnext's kusto-upload reads before AzureCliCredential)
#   graph [--decode|--export]  same, MS Graph (plan 106 B; purl recipes);
#                  --export prints `export GRAPH_ACCESS_TOKEN=...`
#   powerbi [--decode|--export]  same, Power BI (bin/copilot-quota.sh MyAISpend);
#                  --export prints `export POWERBI_ACCESS_TOKEN=...`
#   probe          print which base URL answered, and nothing else
#
# Usage:
#   bin/fleet-token.sh ado
#   eval "$(bin/fleet-token.sh ado --export)"
#
# Exit: 0 ok · 2 bad args · 3 no token server reachable from this tier ·
#       1 the server returned an error (its message is passed through)

set -uo pipefail

: "${FLEET_TOKEN_PORT:=11435}"
# Explicit override wins; otherwise both candidates below are probed.
: "${FLEET_TOKEN_URL:=}"

verb="${1:-ado}"; shift || true
ROUTE=ado; case "$verb" in kusto|graph|powerbi) ROUTE=$verb ;; esac

probe_base() {
    if [ -n "$FLEET_TOKEN_URL" ]; then
        printf '%s' "$FLEET_TOKEN_URL"; return 0
    fi
    # 127.0.0.1 first: on the WSL tier that is the server's own box, so it is
    # both correct and the fastest.  host.docker.internal second: the docker
    # gateway name bin/container-up.sh deliberately wires in with
    # --add-host (a container gets no such entry by default, which is why
    # that flag is not cosmetic).
    local c
    for c in "http://127.0.0.1:${FLEET_TOKEN_PORT}" \
             "http://host.docker.internal:${FLEET_TOKEN_PORT}"; do
        if curl -fsS --max-time 3 "$c/health" >/dev/null 2>&1; then
            printf '%s' "$c"; return 0
        fi
    done
    # NEIGHBOR FALLBACK (user 2026-10-02: "if block by ADO token resolve it
    # by tserver or use token in neibur tserver").  Every provisioned box
    # runs :11435 bound 0.0.0.0, so when THIS box's broker is down or not
    # signed in, borrow a neighbor's.  Reachability is per island (the 10.x
    # mesh is filtered between blocks -- fleet-ips.json _comment), so try
    # every box from the inventory with a short timeout; first healthy wins.
    # Opt out with FLEET_TOKEN_NO_NEIGHBOR=1.
    [ "${FLEET_TOKEN_NO_NEIGHBOR:-0}" = 1 ] && return 1
    local inv="${FLEET_HOME:-$HOME/.fleet}/fleet-ips.json" self ip
    [ -r "$inv" ] || return 1
    self=" $(hostname -I 2>/dev/null) "
    for ip in $(sed -n 's/^ *"c[j0-9][0-9]*": *"\([0-9.]*\)".*/\1/p' "$inv" | sort -u); do
        case "$self" in *" $ip "*) continue ;; esac
        c="http://$ip:${FLEET_TOKEN_PORT}"
        if curl -fsS --max-time 1 "$c/health" >/dev/null 2>&1; then
            echo "fleet-token: local :${FLEET_TOKEN_PORT} down, using neighbor $c" >&2
            printf '%s' "$c"; return 0
        fi
    done
    return 1
}

# NEIGHBOR FALLBACK (user 2026-10-02: "if block by ADO token resolve it by
# tserver or use token in neighbor tserver").  When the local tserver is down
# or its mint fails (WAM broker asleep, Windows logged off), borrow the token
# from a peer box's tserver over ssh -- NOT plain http: MEASURED from cj00,
# cj01:11435 answers 200 but c05:11435 is 000 (other island, mesh firewalled),
# while ssh reaches all 31.  The ADO token is the same user's, so any peer's
# is valid here.  Peers: FLEET_TOKEN_PEERS (space list of ssh aliases), else
# every `Host cNN[wsl]/cjNN[wsl]` in ~/.ssh/config, shuffled, first
# FLEET_TOKEN_PEER_TRIES (6) tried, each
# on FLEET_TOKEN_PEER_PORT (11435, independent of the local port).  Prints the raw /token/ado body.
peer_fetch() {
    local q="$1" peers h body n=0
    peers="${FLEET_TOKEN_PEERS:-$(awk 'tolower($1)=="host"{for(i=2;i<=NF;i++) if($i~/^cj?[0-9]+wsl$/) print $i}' ~/.ssh/config 2>/dev/null | sort -u | shuf)}"
    for h in $peers; do
        [ "$h" = "${ORCH_SELF:-$(cat /etc/fleet-box 2>/dev/null)}wsl" ] && continue
        n=$((n+1)); [ "$n" -gt "${FLEET_TOKEN_PEER_TRIES:-6}" ] && break
        body="$(timeout 40 ssh -o BatchMode=yes -o ConnectTimeout=5 "$h" \
                "curl -fsS --max-time 30 'http://127.0.0.1:${FLEET_TOKEN_PEER_PORT:-11435}/token/${ROUTE}$q'" 2>/dev/null)" || continue
        case "$body" in *'"access_token"'*|*'"payload"'*|*'"claims"'*)
            echo "fleet-token: local tserver failed; used peer $h" >&2
            printf '%s' "$body"; return 0 ;;
        esac
    done
    echo "fleet-token: no peer tserver answered (tried $((n>0?n:0)))" >&2
    return 1
}

BASE="$(probe_base)" || BASE=""
case "$verb" in ado|kusto|graph|powerbi|git-credential) peer_ok=1 ;; *) peer_ok=0 ;; esac
[ -n "$BASE" ] || [ "$peer_ok" = 0 ] || command -v ssh >/dev/null || BASE=none
[ -n "$BASE" ] || [ "$peer_ok" = 1 ] || {
    echo "fleet-token: no token server reachable on port ${FLEET_TOKEN_PORT}." >&2
    echo "  Tried 127.0.0.1 (wsl tier) and host.docker.internal (container tier)." >&2
    echo "  Start it on the WSL box that owns the Windows WAM broker:" >&2
    echo "      node bin/fleet-token-server.mjs &" >&2
    echo "  Or point at one explicitly:  FLEET_TOKEN_URL=http://host:11435" >&2
    exit 3
}
[ "$BASE" != none ] || { echo "fleet-token: no token server and no ssh for a peer" >&2; exit 3; }

fetch() {
    local url="$1" body
    # No local server, or it errors -> a neighbor's (see peer_fetch).
    [ -n "$BASE" ] || { peer_fetch "${url#*/token/$ROUTE}"; return; }
    body="$(fetch_local "$url")" && { printf '%s' "$body"; return 0; }
    [ "${FLEET_TOKEN_NO_PEER:-0}" = 1 ] && return 1
    peer_fetch "${url#*/token/$ROUTE}"
}

fetch_local() {
    local url="$1" body
    # --max-time is generous: a COLD mint shells out to Windows and can take
    # a few seconds; a warm one is served from the server's memory cache.
    body="$(curl -fsS --max-time 130 "$url" 2>&1)" || {
        echo "fleet-token: request failed: $body" >&2
        return 1
    }
    # Surface the server's own error text rather than a bare parse failure.
    case "$body" in
        *'"error"'*)
            echo "fleet-token: $(printf '%s' "$body" |
                sed -n 's/.*"error":"\([^"]*\)".*/\1/p')" >&2
            return 1
            ;;
    esac
    printf '%s' "$body"
}

case "$verb" in
    probe)
        echo "base=$BASE port=$FLEET_TOKEN_PORT"
        ;;
    ado|kusto|graph|powerbi)
        want_export=0; want_decode=0
        for a in "$@"; do
            case "$a" in
                --export) want_export=1 ;;
                --decode) want_decode=1 ;;
            esac
        done

        if [ "$want_decode" = 1 ]; then
            fetch "$BASE/token/$ROUTE?decode=1" || exit 1
            echo
            exit 0
        fi

        body="$(fetch "$BASE/token/$ROUTE")" || exit 1
        tok="$(printf '%s' "$body" | sed -n 's/.*"access_token":"\([^"]*\)".*/\1/p')"
        [ -n "$tok" ] || {
            echo "fleet-token: server returned no access_token" >&2; exit 1; }

        if [ "$want_export" = 1 ]; then
            # Single-quoted so nothing in the token can be re-expanded.
            case "$ROUTE" in kusto) var=KUSTO_ACCESS_TOKEN ;; graph) var=GRAPH_ACCESS_TOKEN ;; powerbi) var=POWERBI_ACCESS_TOKEN ;; *) var=FLEET_ADO_TOKEN ;; esac
            printf "export %s='%s'\n" "$var" "$tok"
        else
            printf '%s\n' "$tok"
        fi
        ;;
    git-credential)
        # git credential helper (fallback after GCM): ADO takes the AAD
        # token as a Basic password, exactly what GCM itself hands git.
        #   git config --global --add credential.https://dev.azure.com.helper \
        #       '!/workspace/cluster/bin/fleet-token.sh git-credential'
        # Only `get` answers, only for dev.azure.com / *.visualstudio.com.
        [ "${1:-}" = get ] || exit 0
        host=""; while IFS='=' read -r k v; do [ -z "$k" ] && break
            [ "$k" = host ] && host="$v"; done
        case "$host" in dev.azure.com|*.visualstudio.com) ;; *) exit 0 ;; esac
        body="$(fetch "$BASE/token/ado")" || exit 0
        tok="$(printf '%s' "$body" | sed -n 's/.*"access_token":"\([^"]*\)".*/\1/p')"
        [ -n "$tok" ] && printf 'username=fleet-token\npassword=%s\n' "$tok"
        ;;
    *)
        echo "usage: $0 {ado|kusto|graph|powerbi [--decode] [--export] | git-credential get | probe}" >&2
        exit 2
        ;;
esac
