#!/usr/bin/env bash
# deprecated (cluster plan 176 D.3): use /chat-hook teams.  One release stub.
exec "$(dirname "$0")/../../chat-hook/bin/chat-hook.sh" teams "$@"
