---
name: distill
description: Read N solve sessions and M wpx run logs, count what the teacher actually reached for, and emit candidate improvements that each carry their evidence and their sample size. The postmortem at scale. Say "distill these sessions", "what did the solvers reach for", "why did wpx miss this case".
argument-hint: "UNITS — session ids, session dirs, or events.jsonl paths (a wpx run dir works too)"
location: project
---

# distill — learn from the teacher, with the receipts attached

`solve` produces ground truth. `wpx` tries to earn it. **distill reads
both and asks why they diverged** — then turns the answer into something
that runs.

| skill     | role                                                    |
|-----------|---------------------------------------------------------|
| `solve`   | ground truth, by hand                                   |
| `wpx`     | candidate, measured by the bench                        |
| **distill** | postmortem at scale: reach diff → guard or bench arm |

## The division of labour

**The mechanical half counts. The model judges.**

`distill.sh` is deterministic, parallel and cheap. It answers *what was
reached for, how often, and where is the proof*. It never decides what a
finding means — that is your job, and it is the part that cannot be
scripted.

```bash
distill.sh reach <unit>            # one unit -> reach profile
distill.sh merge <profile.json>... # N profiles -> merged candidates
distill.sh run [-j N] <unit>...    # both, fanned out
```

A unit is a session id, a session dir, or an `events.jsonl` path.

## Output contract — a guard, a bench arm, or nothing

This is the hard one. A distillation that ends in a paragraph of advice
has produced nothing: nobody reads it, nothing enforces it, and it cannot
regress. Every finding must land as one of:

| landing | what it looks like |
|---|---|
| **a guard** | a runtime assert in the tool, so the mistake becomes impossible |
| **a bench arm** | a case + expectation, so the mistake becomes *measured* |
| **nothing** | the honest outcome when the evidence is too thin |

"Nothing" is a legitimate and frequent verdict. Prefer it to a rule you
cannot defend.

## Hard rules

### 1. Report sample size on every claim

With n=2 real solvers, *"the pattern is X"* is unsupportable. *"2/2
solvers did X"* is honest and lets the reader discount it. Every
candidate `distill.sh` emits carries `n_units` and a unit-keyed
`evidence` map for exactly this reason — do not strip it when you write
the finding up.

**Laundering two data points into a confident rule is the primary failure
mode of this entire activity.**

### 2. Diff the reach, not the arithmetic

The interesting divergence is *what the solver thought to look at* —
which file, which lens, which probe — not whether it later summed a
column correctly. Arithmetic differences are downstream symptoms; the
reach is the cause.

### 3. The join must be deterministic and merging

Under fan-out, two workers surfacing the same pattern must merge to ONE
candidate carrying n=2, never two lines a reader scans as independent
corroboration. `merge_candidates.py` sorts by candidate KEY (never by
arrival), de-dupes by unit, and keys evidence by unit so that passing the
same unit twice cannot manufacture corroboration.

Gated by `tests/assert-distill-deterministic.sh`.

### 4. Watch for laundering

A rule derived from the *answer* is not a rule, it is a leak. Every
candidate must be re-derivable from `files/` alone, and should be encoded
as a runtime assert rather than as prose in a prompt.

### 5. A claimed improvement without a before/after bench number does not count

And grade over repeats before believing a delta — a single run moves for
reasons that have nothing to do with your change.

## The counting trap — measured, not theoretical

Counting verbs by grepping raw session text **matches prose**. The events
file contains assistant narrative and tool *results*, both of which quote
commands back. Measured on session `9f68022d`:

| verb | naive `rg` | structured extraction | inflation |
|---|---|---|---|
| `prg-case.sh ls` | 262 | **60** | 4.4x |
| `prg-silo.sh cells` | 150 | **18** | 8.3x |

`jq/session-reach.jq` therefore reads `.data.arguments.command` off real
`tool.execution_start` events only. If you find yourself about to quote a
usage count from a `grep`, don't.

**And the trap survives one level down, inside the commands themselves.**
`git commit -F - <<'MSG'` is a *genuine* bash command that carries English
prose. On the same session a line break fell between `prg-case.sh` and
`ls`, and a `\s+` in the verb regex welded them into a 61st use of a verb
that was used 60 times. A verb is script + subcommand **on one line** —
hence `[ \t]+`, never `\s+`. Fixing it removed 32 phantom verbs across the
gate corpus (215 → 183 candidates). Arm F of the gate is the regression.

Corroborate surprising counts by dumping the raw commands before quoting
them. A `prg-case.sh frobnicate` count of 2 on that session looked like
prose contamination and turned out to be genuine error-handling probes —
checking cost one command.

## Two corpora, and the cheap one comes first

| corpus | what it shows |
|---|---|
| capture scripts (`extract.sh`) | the distilled reach — **what survived** |
| sessions (`events.jsonl`) | the full exploration — **including every dead end** |

Start with the capture scripts: ~30 lines each, already committed,
already parseable. Read sessions second — **not never**. The dead ends
are not noise: a reach the teacher *tried and abandoned* is exactly the
kind of thing wpx will waste its turns on, and it appears nowhere in the
final script.

## Gotchas that cost real debugging time

- **Never pipe into `python3 - <<'PY'`.** The heredoc becomes stdin and
  the piped input is silently discarded — you get `n_bash: 0`, which
  reads exactly like a session where nothing happened. Both helpers here
  are real files for this reason.
- **A green determinism gate can still be vacuous.** This gate's first
  version passed all arms while a `sorted()` mutant survived, because
  unit selection had picked the five *smallest* sessions and four of them
  contributed zero keys. Arm E now asserts the corpus is non-trivial.
  When you write a gate, mutate it before you trust it.
- **A malformed fixture makes an arm pass for the wrong reason.** Arm F
  was first written with raw newlines inside its JSON fixture. The record
  was unparseable, `reach_profile.py`'s `except: continue` swallowed it,
  and the arm went green over an empty input — it survived its own
  mutant. Build fixtures with `json.dumps`, and assert the fixture was
  *consumed* (`n_bash == 2`), not merely that the answer looked right.
  Two vacuous gates in one sitting: assume yours is vacuous until a
  mutant proves otherwise.
