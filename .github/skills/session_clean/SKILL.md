---
name: session_clean
description: Classify and purge harness-spawn skeleton sessions under `/agent/conversations/` so the user's long-running DEV sessions stop drowning in hundreds of one-shot runtime spawns. Use this skill whenever the user says "clean sessions", "tidy /agent/conversations", "prune harness sessions", "clean claude sessions", "too many session folders", "show me long-running dev sessions", "which sessions can I delete", "why do I have so many sessions", or asks anything about separating dev conversations from throwaway harness runs. Also use proactively when the user is trying to find a specific session by scrolling `/agent/conversations` and getting frustrated — offer to classify first. Scope is strictly `/agent/conversations/` (the Claude harness's overlay-side workspace); `~/.copilot/` durable state is out of scope (see `session_rescue`).
---

# session_clean — tidy throwaway sessions (two stores)

There are TWO independent session stores that fill up with one-shot
spawns.  Pick the mode that matches what the user is complaining about:

| Mode | Store | Symptom | Tool |
|---|---|---|---|
| **A** | `/agent/conversations/<uuid>/` | Claude harness spawn folders pile up | `scripts/conv_classify.py` + `scripts/conv_prune.sh` |
| **B** | `~/.copilot/session-state/` + `session-store.db` | GHCP CLI `--resume` list is huge | `copilot_store_prune.py` |

If the user says **"clean the --resume list"**, "so many sessions when I
start copilot", "clean the session database", or "clean ~/.copilot" →
**Mode B**.  If they say "tidy /agent/conversations" or "prune harness
spawns" → **Mode A**.

---

## Mode B — GHCP CLI `--resume` store (`~/.copilot`)

The `--resume` picker is driven by **`session-store.db`** (the index),
while per-turn content lives under `session-state/<uuid>/`.  So shrinking
the `--resume` list REQUIRES deleting the DB rows — cleaning only the
on-disk dirs does nothing to the picker.

**Prune criterion (conservative — keep anything with real signal).** A
session is prunable iff it has ZERO turns AND ZERO checkpoints AND ZERO
session_files AND ZERO session_refs.  In one dev container on 2026-08-03
that was **1562 of 2030** sessions — the rest were sessions that were
opened (often via `--resume`) but never completed a single turn.

**Workflow**

1. **Classify (read-only).**
   ```bash
   python3 copilot_store_prune.py
   ```
   Prints `total / prunable / keep / orphan-dirs` and a sample. No writes.

2. **Apply.** Safe to run WHILE copilot is live — it hot-backs-up the DB
   (sqlite backup API → `/tmp/session-store.backup-<ts>.db`), deletes
   child rows then session rows in ONE transaction (busy_timeout=15s),
   and removes the matching on-disk dirs + true orphan dirs.
   ```bash
   python3 copilot_store_prune.py --apply
   ```

3. **Drop harness / one-shot spawns (opt-in).** The OfficeAgent container
   launches a fresh `copilot` per conversation with
   `cwd=/agent/conversations/<uuid>`, runs one injected Excel
   `document_context` turn, and leaves it in your `--resume` picker.
   Those have a turn (so the union-keep rule keeps them) but you never
   want to resume one interactively.  `--drop-cwd` prunes sessions whose
   `cwd` matches a SQL LIKE pattern — **except any with a checkpoint**
   (a real dev session that happened to run there is always kept):
   ```bash
   python3 copilot_store_prune.py --drop-cwd '/agent/conversations%'          # dry-run
   python3 copilot_store_prune.py --drop-cwd '/agent/conversations%' --apply
   ```
   Repeatable (`--drop-cwd A --drop-cwd B`).  On 2026-08-03 this pruned
   349 harness spawns (467→119) while keeping 3 checkpointed agent
   sessions.

4. **Reclaim file space (optional).** The deleted space goes to the WAL /
   freelist and folds back over time.  To compact the `.db` file now,
   **stop both copilot processes first** (VACUUM needs an exclusive
   lock — the script refuses `--vacuum` if it detects a live copilot):
   ```bash
   python3 copilot_store_prune.py --apply --vacuum
   ```

**Mode-B safety gates (hardwired in `copilot_store_prune.py`)**

- **Dry-run by default.** `--apply` is required to delete.
- **Hot backup first** (unless `--no-backup`), verified via the sqlite
  backup API so it is consistent even with a live writer.
- **Live-writer safe.** Uses `busy_timeout` + a single transaction; never
  VACUUMs while a copilot process is running.
- **Recent-grace.** Sessions updated within `--grace-min` (default 10)
  minutes are kept — a just-opened session that hasn't turned yet.
- **Union-keep criterion.** One turn / checkpoint / file / ref → KEPT
  (unless `--drop-cwd` matches — but even then a checkpoint keeps it).

**Restore.** If anything looks wrong, the backup is a complete DB:
```bash
cp /tmp/session-store.backup-<ts>.db ~/.copilot/session-store.db
```

---

## Mode A — `/agent/conversations/` harness spawns

## Why this exists

The Claude harness spawns a fresh UUID folder under `/agent/conversations/`
for every runtime invocation, even one-shot ones that never produced a
real turn. Over time these skeleton folders accumulate — 393 UUID dirs
observed in one dev container on 2026-08-03, of which ~all were pure
scaffolding. That noise makes it hard for the user to find their actual
long-running dev sessions.

This skill classifies each UUID and offers a safe, dry-run-first purge.

## What this skill is (and isn't) protecting

`/agent/conversations/` lives on the container's **overlay** filesystem
(Docker copy-on-write layer), NOT on a bind mount. It gets wiped on
every container recreate — and that's fine, because real dev-session
state lives elsewhere:

- **`~/.copilot/`** (session-store.db + session-state/) is bind-mounted
  from `/root/.officeagent/copilot` on the WSL2 Ubuntu host. Every
  turn, checkpoint, and event log survives reboot automatically.
- `/agent/conversations/<uuid>/` is just the Claude harness's
  scratch workspace — skill scaffolding, systemPrompt.md, an empty
  `workspace/input/output` pair. Losing it costs nothing.

So this skill's job is narrow: **strip the noise from the overlay
between reboots** so a `ls /agent/conversations` output stays
readable and the user can spot their live sessions at a glance.
No pre-reboot dance needed — the durable state is already safe on
the bind mount.

## The two-signal DEV classifier (union rule — either flags DEV)

A UUID is DEV (must keep) if EITHER holds:

- **S1 — mtime span ≥ 60 s.** `max(mtime) − min(mtime)` across every
  file in the UUID dir. A one-shot harness spawn writes all its
  scaffolding within a few dozen milliseconds; a real dev session
  touches files over minutes-to-hours.

- **S2 — non-empty content directory.** Any of
  `workspace/input/`, `workspace/output/`, or `.claude/logs/`
  contains at least one file. Harness spawns leave these empty.

Otherwise the UUID is:

- **SKELETON** — 17 files, ~248 KB, no `workspace/systemPrompt.md`,
  the default one-shot init template.
- **HARNESS** — 18 files, ~304 KB (or 252 KB), same scaffolding plus
  `workspace/systemPrompt.md`. Still a one-shot spawn (span < 60 s,
  empty io).

The union rule is deliberately **conservative toward keeping**. If a
session is ambiguous (e.g. aborted mid-dev with a 200 s span but no
output), it stays DEV. Deletion mistakes are worse than a slightly
bloated leader board.

## Workflow — always dry-run first

The routine loop:

1. **Classify.** Run `scripts/conv_classify.py`. It writes
   `/tmp/conv_classify.tsv` and prints a histogram + top-10 DEV
   leaderboard (sorted by mtime span, descending — the sessions
   most likely to be "the long-running dev work").

2. **Human eyeball.** The user looks at the leaderboard. If any DEV
   entry looks like it shouldn't be there, stop and investigate
   before pruning. The whole point of the two-signal rule is to
   keep this step trustworthy.

3. **Dry-run prune.** Run `scripts/conv_prune.sh` (no flags). It
   reads the TSV, lists what WOULD be deleted, prints a size total,
   and exits without touching the filesystem.

4. **Real prune.** Once the user says "ok prune" (or equivalent),
   run `scripts/conv_prune.sh --yes`. It applies the same safety
   gates AGAIN at runtime and then removes SKELETON+HARNESS dirs.

5. **Verify.** Re-run the classifier. Every remaining UUID must
   classify DEV. Report pre/post counts and disk freed.

## Safety gates (runtime, non-negotiable)

These are hardwired into `conv_prune.sh`:

- **Live-cwd refusal.** If any process on the box has its cwd
  under `/agent/conversations/<uuid>/`, the prune aborts for THAT
  uuid (probe via `/proc/*/cwd` readlink scan — no `lsof` needed).
- **Recent-mtime refusal.** Any UUID whose newest file was touched
  within the last 5 minutes stays. New spawns get a grace window.
- **DEV never deleted.** The pruner only reads UUIDs marked
  SKELETON or HARNESS in the TSV. A missing/damaged TSV → refuse
  to run.
- **Single confirmation.** `--yes` is required for real deletion.
  There is no `--force`, no way to bypass the two safety probes.

## When NOT to use this skill

- **Bulk disk cleanup** — `/tmp`, docker volumes, sweep dirs. Use
  ordinary shell tools; both classifiers are specific to their
  session layouts.
- **Recovering a corrupt session** — that's `session_rescue`
  (`repair.py` synthesizes missing `tool.execution_complete` events).
  session_clean DELETES throwaway sessions; session_rescue REPAIRS a
  broken-but-wanted one.  A Mode-B prune never touches a session that
  has any turn/checkpoint, so it will not delete a session you'd want
  session_rescue to fix.

## Files in this skill

- `SKILL.md` — this file.
- **Mode A** (`/agent/conversations/`):
  - `scripts/conv_classify.py` — the read-only two-signal classifier.
  - `scripts/conv_prune.sh` — the dry-run/real pruner with safety
    gates. Reads `/tmp/conv_classify.tsv`.
  - `references/dev-signals.md` — the empirical evidence behind the
    two-signal rule (probe data from 2026-08-03).
- **Mode B** (`~/.copilot` `--resume` store):
  - `copilot_store_prune.py` — dry-run-by-default pruner for
    `session-store.db` + `session-state/`. Deletes ONLY sessions with
    zero turns/checkpoints/files/refs; hot-backs-up the DB first;
    live-writer safe; `--vacuum` refused while copilot runs.

## Trigger recap

When the user says any of:

- "clean sessions" / "tidy /agent/conversations" / "prune harness"
- "which sessions can I delete" / "too many session folders"
- "show me my long-running dev sessions"
- "why do I have so many claude sessions"

→ run `scripts/conv_classify.py` first, ALWAYS. Never skip
straight to the pruner — the leaderboard is the whole UX.
