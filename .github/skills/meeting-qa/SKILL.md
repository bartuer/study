---
name: meeting-qa
description: Start, stop or list the meeting-QA worker that answers SPOKEN questions of a live Teams meeting in its chat ([live] posts with @speaker + quote). Use when the owner says "answer questions in this meeting", "start QA for <meeting>", "stop meeting QA", or "is the meeting worker running".
argument-hint: "meeting-qa.sh list | start --join-url URL --chat CHAT --presenter NAME [--facts F] [--room demo-..] | stop ID"
location: project
---

# meeting-qa -- the [live] stream of a meeting (chathook plan 19 Phase O)

Code: chathook `bin/meeting-qa.ts` (worker) + `bin/workiq-rt.mjs` (Work IQ transcript ingest), systemd unit
`chhk-meeting@<id>` on the worker box (`MEETING_QA_BOX`, default helix: 6.1-sol on GHE).  This skill only calls it:
`.github/skills/meeting-qa/bin/meeting-qa.sh VERB ...`.

## Do this, in order

1. **`meeting-qa.sh list`** first -- always.  One JSON row per meeting: id, topic, pid, active, segments, turns,
   answers, idk, handoffs, dups, queue, throttled, last_post.  A meeting already listed active -> **stop**; never a
   second worker per meeting.
2. **`meeting-qa.sh start --join-url URL --chat 19:meeting_..@thread.v2 --presenter "Full Name" --room demo-<date>-<slug>`**
   (`--facts F`: a facts sheet the answers ground on; `--to-session S`: the chat session that takes handoffs).
   Offline rehearsal: `--replay t.json --start ISO --speed N --provider file --fixture chat.jsonl`.
3. **`meeting-qa.sh stop ID`** ends it: the Work IQ subscription is deleted, the send queue drains, the unit stops.
   A live meeting's end (`terminated`) stops the worker by itself.

## The three streams in one meeting chat (plan 19 O.2/O.3)

| label | who | how it posts |
|---|---|---|
| `[live]` | this worker | `@Speaker` (real mention) + quote of the spoken words + title/body + footer |
| `[chat]` | the chat session answering typed lines | `link send ... --stream chat` |
| `[run]` | playbook turn reports | `CHATHOOK_STREAM=run` in the field's env |

- Dedupe (one answer per question across streams): BEFORE answering a typed question the chat session runs
  `meeting-qa.sh dup --room R --asker "<name>" --q "<question>"` -- exit 0 prints the earlier answer (do not answer
  again; at most reply "answered above"); exit 3 -> a spoken HANDOFF that is yours (do the work); exit 1 -> answer, then `meeting-qa.sh note --room R --stream chat --asker
  "<name>" --q "<question>" --msg <posted id>`.
- Handoff: a spoken request that needs work (re-run a turn, query the case data) gets a holding `[live]` post and a
  room line `qa {"verdict":"HANDOFF",...}` to the chat session; its `[chat]` answer starts with the quote
  (`> "<spoken words>"` lines) and edits/replies to the holding post.
- Graph 429: the worker posts through ONE ordered queue (1 post / 2 s, Retry-After honoured, nothing dropped).

## Commands: the demo room (plan 19 K, fix.archive/19.command.plane.md)

`start` creates the ONE demo room `demo-<date>-<slug>` (`--demo SLUG`; `--room R` reuses one).  Members:
`demo.ts member --room R --role field --control F` on the field (the run gets `PLAYBOOK_CONTROL=F`), `--role chat
--chat CHAT` next to the chat session, and the worker itself.  Owner (`DEMO_OWNER="Full Name,alias"`) commands:
halt | resume | skip | abort | run NAME | qa stop|start | status -- typed as a whole chat line, spoken in a short
turn ("pause the demo", "let us go on"), or `room -c R post cmd halt`.  `demo.ts status --room R` = every member's ack.

Chat rules (R-ONEVOICE, R-LABEL, tone): chathook `CLAUDE.md`.  Plan: chathook `.github/REPL/19.meeting.realtime.QA.org.txt`.
