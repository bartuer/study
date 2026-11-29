#!/usr/bin/env bash
# cluster plan 176 D.1: /chat-hook PLATFORM list|hook|unhook [ID ..] from any box.  One connector box per platform,
# chosen by the platform's NETWORK PROPERTY (the cluster side is ssh = push; each chat platform is HTTP):
#   teams -> dl  : Graph change-notification WEBHOOK through the devtunnel (bin/teams-webhook.mjs); 48:notes = 1 poller
#   wx    -> c07 : iLink getupdates LONG-POLL (bin/clawbot.mjs listen)          via chathook bin/connector.sh
#   lark  -> c16 : 15 s poll (websocket optional, plan 176 L)                  via chathook bin/connector.sh
set -euo pipefail
P=${1:-}; shift || true
case "$P" in teams|wx|lark) ;; *) echo "usage: chat-hook.sh teams|wx|lark list|hook|unhook [ID] [teams: --label L --mentions UID --forward h,.. --poll]" >&2; exit 2;; esac
case "${1:-}" in list|hook|unhook) ;; *) echo "chat-hook: verb must be list|hook|unhook" >&2; exit 2;; esac
q=$(printf ' %q' "$@")
case "$P" in
  teams) box=${CHAT_HOOK_TEAMS:-dl};  cmd="cd /workspace/chathook && git pull -q --ff-only >/dev/null 2>&1; node bin/teams-webhook.mjs$q";;
  wx)    box=${CHAT_HOOK_WX:-c07wsl};  cmd="cd /workspace/chathook && git pull -q --ff-only >/dev/null 2>&1; bash bin/connector.sh wx$q";;
  lark)  box=${CHAT_HOOK_LARK:-c16wsl}; cmd="cd /workspace/chathook && git pull -q --ff-only >/dev/null 2>&1; bash bin/connector.sh lark$q";;
esac
exec ssh -o BatchMode=yes -o ConnectTimeout=10 "$box" "$cmd"
