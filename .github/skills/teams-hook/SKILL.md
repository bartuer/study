---
name: teams-hook
description: DEPRECATED -- use chat-hook (teams|wx|lark). Hook, unhook or list the Teams chats chathook watches (push via Graph change notifications on dl; 48:notes by poll). Use when a human says "hook my chat with X", "stop watching that chat", or "which chats are hooked".
argument-hint: "teams-hook.sh list | hook CHAT [--label L] [--mentions UID] [--forward host,..] [--poll] | unhook CHAT"
location: project
---

# teams-hook -- DEPRECATED: use `/chat-hook teams ...` (cluster plan 176 D.3); this skill forwards to it

# (old) which Teams chats chathook listens to (chathook plan 18 H)

Code: chathook `bin/teams-webhook.mjs` on **dl** (the tunnel + Graph receiver).  This skill only calls it:
`.github/skills/teams-hook/bin/teams-hook.sh VERB ...` (ssh dl; any box).

## Do this, in order

1. **`teams-hook.sh list`** first -- always.  One JSON row per chat: chat, label, mode (push|poll), subscription
   exp, serve pid, mentions, forward hosts, unit.  A row `"(unhooked)"` = a serve someone started by hand.
2. Chat already listed -> **stop**; never start a second serve for a chat (hook adopts a live one anyway).
3. Otherwise **`teams-hook.sh hook CHAT --label NAME`** -- CHAT is the Graph chat id (`19:...@unq.gbl.spaces` or
   `...@thread.v2`); get a 1:1 id with `node src/cli.ts resolve ALIAS` in chathook.  This starts ONE `link serve`
   on dl under systemd `chhk-hook@<hash>` (push, 300 s fallback poll).
4. **`teams-hook.sh unhook CHAT`** stops it; the Graph subscription is deleted at the receiver's next tick (<= 60 s).

## When

- Hook a chat whose replies matter (a person the owner works with, a group where @field lines arrive).
- `--mentions UID`: busy group chats where every action is @-tag driven -- only lines @-mentioning UID ring.
- `--forward host,..`: wake that box's serve of the same chat too (ssh doorbell, ~2 s).
- **48:notes never pushes**: hook it only with `--poll` (one poller fleet-wide; the fields are woken through its
  `--forward`).  Never a second 48:notes poller.

Chat rules (R-ONEVOICE, R-STRICT, tone): chathook `CLAUDE.md`.  Plan: chathook `.github/REPL/18.teams.webhook.push.org.txt`.
