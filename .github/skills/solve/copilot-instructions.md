# solve — case-folder rules a self-driving run must obey

This file is the per-skill instruction set for a `solve` run. When
`solve` becomes a self-driving plan (see `SKILL.md`'s `mini_plan`), the
generated `plan.org.txt` references THIS file for its invariants, exactly
as a repo's `plan.org.txt` references `.github/copilot-instructions.md`.
It restates nothing the repo rules already cover; it states only what is
true of a `solve` case folder.

## What a case-corpus folder is

A microcosmo case folder is one cross-app task, captured whole:

| entry             | is                                                       |
|-------------------|----------------------------------------------------------|
| `requirement.md`  | the brief: `## Scenario`, `## Prompt`, `## Files` (roles)|
| `files/`          | the inputs (workbooks, csv, email, pdf) + prg sidecars   |
| `summary.md`      | the practitioner's own account of the answer             |
| `transcript.json` | the recorded solve session — the answer key              |
| `meta.json`       | authoritative `case_id` (never trust the dir basename)   |

The corpus lives OUTSIDE the checkout and is **not** version-controlled
(R-CORPUS). A destructive run is unrecoverable; the corpus-protection
protocol below is not optional.

## The final output is `solver/` + `answer/`, nothing else

A finished `solve` run leaves exactly two produced artefacts inside the
case folder, beside `utterance.json`:

- `solver/` — the reproducible symbolic solution. `solve.sh` runs
  `extract.sh` (the reach) then `solve.py` (the compute). PLUS a
  `plan.org.txt` at the case root — every solved case has one, that exact
  name, no other convention.
- `answer/` — the `.xlsx` the run produced, PLUS at most `session.jsonl`
  (the GHCP events of the solve run, kept for distill). No `.csv`, no
  `.md`, no convenience output.

`solve.sh` REGENERATES `answer/` from `files/` alone. If it reads
`answer/` or an exploration scratch file, the case is not eval-grade.

## solve has NO jail

`solve` is the TEACHER. The artefact it produces IS the answer key, so
reading `summary.md`/`transcript.json` is the job, not cheating. **The
first step of every run reads `summary.md`**, understands what the
utterance asks for, then builds the dig-into-`files/` plan by extremely
expanding the lexical search terms for `prg`. The measurement lives on
the candidate (`wpx`) side, behind a different, smaller jail — see 257 G5.

The only thing withheld from `utterance.json` is the `## Files` role
labels (`target`/`reference`/`unrelated`): those are the file-triage
ground truth, and a real user does not have them.

## No questions — decide from the corpus

A `solve` run is unattended (it runs across 1,224 cases). Author **no**
`:interrupt:` gate into a `plan.org.txt`. Every fork a solve hits is
decidable from the corpus: decide it, record the evidence under the work
item, and keep going. A human gate is a deadlock in a batch, not a
safeguard.

## Corpus-protection protocol (mandatory before any unattended batch)

Removing the interrupts removed the last human check on a run that writes
into a non-versioned corpus. Before the first unattended batch:

1. Full copy of inputs + keys to a scratch tree.
2. A per-file sha256 manifest of that copy.
3. **Mutation-test the manifest** — append a byte, confirm the manifest
   FAILS, restore, confirm it passes — before trusting it.

`chmod` is vacuous as root; protection must be a real copy, not a
permission bit. Re-run the manifest after each batch (tripwire).