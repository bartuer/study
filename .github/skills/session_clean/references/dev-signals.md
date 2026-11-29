# DEV signals — empirical evidence for the two-signal classifier

Probe date: **2026-08-03**, dev container running
`docker.dev.sh` on a Windows/WSL2 host, `/agent/conversations/` at
393 UUID dirs.

## Filesystem context — where the durable state actually lives

`/agent/conversations/` sits on the container's overlay filesystem
(Docker copy-on-write layer). It is **not** the source of truth for
any dev session — the real session state lives on the bind-mounted
`~/.copilot/`:

```
overlay        on /                            type overlay
/dev/sdd       on /root/.copilot               type ext4  (bind)   ← truth
/dev/sdd       on /agent/logs/ws-capture       type ext4  (bind)
# /agent/conversations                          — NO entry — overlay
```

`/root/.copilot` is a bind of `/root/.officeagent/copilot` on the WSL2
Ubuntu host, so every session-store.db row and events.jsonl line
survives container recreate automatically. The
`/agent/conversations/<uuid>/` folders are just the Claude harness's
scratch workspace — skill scaffolding, systemPrompt.md, empty io
dirs. Nothing there is durable and nothing there needs to be.

That's why this skill has no "archive before reboot" step. The
DEV bucket is worth surfacing so the user can see their live
sessions at a glance, but losing those overlay-side dirs to a
`docker compose down && up` costs the user nothing that isn't
already replicated on `/dev/sdd`.

## Probe methodology

For each UUID dir under `/agent/conversations/*`:

- file count via `find … -type f | wc -l`
- total size via `du -sk`
- mtime span via `find … -printf '%T@\n' | sort -n` then `max - min`
- presence of `workspace/systemPrompt.md`
- content in `workspace/input/`, `workspace/output/`, `.claude/logs/`

## What we found

**Two-shape templates dominate:**

| shape        | files | size  | has `systemPrompt.md` | count observed |
|--------------|-------|-------|-----------------------|----------------|
| SKELETON     | 17    | 248 KB | no                    | ~majority      |
| HARNESS      | 18    | 304 KB or 252 KB | yes         | ~large minority |

Both templates share the same `.claude/skills/**` scaffolding
(pdf-parser, enterprise-fetch, image-read, excel-parser,
conversation_search, image-extract, …) and empty `workspace/input/`
+ `workspace/output/`.

**mtime span is bimodal:**

| bucket                       | span      | interpretation                            |
|------------------------------|-----------|--------------------------------------------|
| pure skeleton                | < 0.1 s   | one-shot init, all files written together |
| harness spawn                | < 60 s    | ran briefly, produced no artefacts        |
| genuine dev session          | ≥ 60 s   | multi-turn, spanning minutes to hours     |

Threshold of **60 s** is deliberately conservative — it means "the
process was alive long enough for a human to type something and
read a response." False positives (a laggy skeleton that took 90 s
to write 17 files) fall into DEV → kept, which is the safe side.

## Content-directory signal

On the 393 dirs sampled 2026-08-03, ZERO had non-empty
`workspace/input/` or `workspace/output/`. That's consistent with the
harness never producing user-visible output on the spawn side —
those subdirs only get populated when the session actually did work.

`.claude/logs/` was likewise empty for all sampled dirs. Included
in S2 to future-proof: if the harness starts leaving logs there,
those sessions still classify DEV.

## Union rule — why "either flags DEV" and not "both"

Both signals are noisy on their own:

- **S1 alone** would miss a genuine dev session that took < 60 s
  (unlikely but possible for a very focused one-shot task with
  output). Union with S2 catches it via the output/ content.
- **S2 alone** would miss a long-running dev session that produced
  no files but did lots of read-only research. Union with S1 catches
  it via the span.

Together they form a safe over-approximation of "keep." The cost is
that a fraction of sessions marked DEV will actually have been
throwaway — but the pruner leaves them alone, so the worst case is
the leaderboard has a few extra rows. Cheap to eyeball, expensive
to reverse.

## What we did NOT use, and why

- **`systemPrompt.md` hash diff** — proposed as a third signal
  ("if the systemPrompt differs from the harness template hash,
  it's DEV"). Rejected for v1: the harness template can drift on
  runtime upgrades, requiring us to maintain a rolling hash allow-list.
  Not worth the maintenance for a marginal improvement.
- **`.claude/agents/enterprise-search.md` mtime specifically** —
  too fragile; a single template refresh would invalidate it.
- **Session-store DB row match** — /agent/conversations is a
  Claude-side artefact, not a GHCP-CLI-side one. No canonical DB
  to cross-reference against. That signal DOES exist for
  `~/.copilot/session-state/*` (see the sibling `copilot_store_prune.py`
  in this skill's scripts/ folder — it's a distinct tool for that
  distinct store).

## Future signal to consider (if v1 needs sharpening)

**Content churn hash** — hash the contents of every file at spawn
time (the harness template is deterministic), then a UUID whose
current content hashes differ from the template is DEV. Robust
across template drifts if the harness ships a manifest of expected
hashes. Track as an open question; land only if the two-signal rule
starts misclassifying in practice.
