---
name: chat-hook
description: List, hook or unhook the chats each chat platform's connector watches -- Teams (dl, webhook push), WeChat/wx (c07, long-poll), Lark (c16, poll). Use for "hook my chat with X", "stop watching that group", "which chats are hooked".
argument-hint: "chat-hook.sh teams|wx|lark list | hook ID [--label L] | unhook ID"
location: project
---

# chat-hook -- one connector per chat platform (cluster plan 176)

`.github/skills/chat-hook/bin/chat-hook.sh PLATFORM VERB [ID ..]` -- any box; it ssh-es to the platform's connector box.

| platform | box | how a new line arrives (network property) | ID |
|---|---|---|---|
| `teams` | dl  | Graph webhook via devtunnel, ~2 s; 48:notes = poll on helix only | Graph chat id `19:..@unq.gbl.spaces` / `..@thread.v2` |
| `wx`    | c07 | iLink long-poll, ~0.4 s | clawbot account name (owner always on) |
| `lark`  | c16 | 15 s poll | Feishu group `oc_..` (owner p2p always on) |

The cluster side needs no hook: the room is a jsonl read over ssh (`tail -F`) -- already push.

## Do this, in order

1. **`list` first** -- always.  One JSON row per chat.  Already listed -> stop (never a second serve per chat).
2. **`hook ID`** -- teams: `--label NAME` (get a 1:1 id with chathook `node src/cli.ts resolve ALIAS`),
   `--mentions UID` for busy groups, `--forward host,..` to ring another serve.  wx: the person must have scanned
   the QR once (`node bin/clawbot.mjs login --as NAME` on c07).  lark: the bot must be in the group.
3. **`unhook ID`** stops it (teams: subscription deleted within 60 s).

48:notes never pushes: never hook it a second time; the helix poller rings the fields.
Chat rules (R-ONEVOICE, tone): chathook `CLAUDE.md`.  Plan: cluster `.github/REPL/176.*`.
