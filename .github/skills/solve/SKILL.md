---
name: solve
description: Turn a microcosmo case folder into a reproducible eval case — utterance.json (the query), solver/ (two-layer symbolic solution -- extract.sh reach + solve.py compute), answer/ (the xlsx, plus session.jsonl). solve is a self-driving plan generator with no jail. Use when scoring prg/table work against real cross-app cases. Say "solve <case dir>", "make an eval case from …", "scaffold the solver for …".
argument-hint: "CASE_DIR — a microcosmo case folder containing requirement.md and files/"
location: project
---

# solve — case folder → eval case

Given one case folder, emit three artefacts:

| artefact         | is                                                        |
|------------------|-----------------------------------------------------------|
| `utterance.json` | the QUERY — corpus dir + scenario + prompt. No answer.    |
| `solver/`        | two-layer symbolic solution + `solve.sh`. Reproducible.   |
| `answer/`        | the `.xlsx` (+ optional `session.jsonl`), written by `solve.sh`. |

The case root also carries `plan.org.txt` — the self-driving plan the run
executed (see `mini_plan` below). Every solved case has one.

## No jail — `solve` is the TEACHER

**`solve` has no jail problem.** It is the teacher: the artefact it
produces IS the answer key, so reading the answer key is the job, not
cheating. The measurement lives on the *candidate* (`wpx`) side, where a
different, smaller jail withholds `answer/` — see 257 G5.

**The first step ALWAYS reads `summary.md`.** Open `summary.md`,
understand what the utterance is asking for, then build the plan to dig
into `files/` by **extremely expanding the lexical search terms for
`prg`** — many synonyms, wide SOURCE/TERM sweeps, throwaway. `summary.md`
and `transcript.json` are the brief, not a forbidden zone.

`solve.sh` still regenerates `answer/` from `files/` alone. If it reads
`answer/`, or a temp file left over from an exploration session, it is
not reproducible and the case is not eval-grade — that reproducibility
rule stands, and it is a *different* concern from the (now repealed) jail.

## `mini_plan` — `solve` is a self-driving plan generator

`solve` no longer stops at a script. Given a case folder it AUTHORS a
`plan.org.txt` at the case root and runs `/exec_plan` on it, unattended,
to completion. The plan's rules live in
[`copilot-instructions.md`](copilot-instructions.md) beside this file;
the plan references it exactly as a repo plan references
`.github/copilot-instructions.md`, and restates nothing.

The generated `plan.org.txt`:

- **references `copilot-instructions.md`** above for its invariants (case
  folder shape, `solver/` + `answer/` output rule, the "no jail"
  statement, the corpus-protection protocol).
- **has NO `:interrupt:` anywhere.** The ruling is explicit: do not ask
  the user any question. Every fork is decidable from the corpus; decide
  it, record the evidence under the work item, keep going. An
  `:interrupt:` in a batch of 20 is a deadlock, not a safeguard.
- has a **fixed goal**: `solver/` + `answer/*.xlsx`. Not negotiable, not
  restated per case.
- takes **all context from the case folder** — `utterance.json`, `files/`
  and their prg sidecars, `summary.md` (read first). Nothing else.
- **references `kiss`**: the laziest reach that reproduces the answer is
  the right reach. Do not over-extract.
- preserves TODO / work-item / work-item-group discipline (the `org.txt`
  template supplies the ordering).

The canonical shape of a solution — the plan's spine — is:

> read `summary.md` → build the prg **SOURCE, TERM, TASK** by extremely
> expanding the lexical search terms → **one simple hop** to the answer →
> run `solve.py` → verify (a clean re-run reproduces `answer/` by cell
> content).

## The two-layer solver — EXPLORE, CAPTURE, COMPUTE

The split is the point, and it is mandatory. A solver has three phases,
and the middle two are separate FILES:

| phase   | is                                                                                                                                 |
|---------|------------------------------------------------------------------------------------------------------------------------------------|
| EXPLORE | interactive prg. Wide, lexically expanded, throwaway. Reads `summary.md` first. NOT an artefact.                                   |
| CAPTURE | `extract.sh` — the prg reaches that WORKED, frozen. `rg`/`jq`/`silo`/`bin2md` only. This is the REACH: which bytes, in what order. |
| COMPUTE | `solve.py` — pure data processing over what `extract.sh` emitted. No exploration, no search.                                       |

`solve.sh` wires them: `extract.sh` (the reach) → `solve.py` (the
compute). The Python layer takes a path or stdin and **never re-derives
the reach** — it does not decide WHICH file matters, it computes over the
evidence the shell layer already located.

**The capture script is `extract.sh`.** That exact name — distill globs
for it, and a glob that needs three patterns is a convention that failed.
(`extract_cells.sh` / `parse_csv.py` are legacy odd-ones-out; regenerate
to `extract.sh`.)

Why the split earns its keep — three distinct reasons:

1. **Distill can READ it.** A capture script is a flat list of reaches; a
   12 KB `solve.py` with the reach inlined is prose to any analyser. 257
   G3 depends on this shape existing.
2. **It is what `wpx` must LEARN** — the pipeline and the pattern, not the
   arithmetic.
3. **It preserves the BYTE PREFILTER.** `rg` discards most of a sidecar
   before any JSON parser starts; an inline Python reader `json.loads` the
   whole file instead.

Do **not** force `silo` or `bin2md` into a capture script that does not
need them. Measured across the existing captures, the verbs used are `rg`
(9) and `jq` (16); `silo`/`bin2md` appear zero times. The ruling names
four tools; that is a menu, not a checklist. A reach is whatever got the
bytes.

**The boundary is not the file, it is the SEARCH.** Splitting into two
files is trivially satisfiable by a `solve.py` that walks the directory
itself. The invariant that matters, and the one the gate checks: `solve.py`
contains NO `glob`/`os.walk`/`listdir` — locating evidence is the shell
layer's job. And the stronger arm: stub `extract.sh` to emit nothing and
`solve.py` must FAIL, not silently answer; if it still answers, the reach
never moved and the split is cosmetic.

## The role leak

`requirement.md` has a `## Files` section listing every file as
`name - role` (`target` / `reference` / `starting material` /
`unrelated`). Those labels are GROUND TRUTH — the file-triage answer.

A real user does not have them. `solve.sh` therefore **never emits the
`## Files` section**, in any form. Working out which files matter is
the task, not the input.

Measured: across 1,224 cases, `## Files` carries 5,208 `unrelated` /
4,292 `reference` / 1,910 `starting material` / 895 `target` labels.

## Usage

```bash
solve.sh CASE_DIR [--force] [--out DIR]
```

Creates `utterance.json`, `solver/`, `answer/` inside `CASE_DIR`.
Refuses to clobber an existing artefact without `--force`.

**`--force` regenerates the STUB solver.** Never point it at a case
whose solver is already written — it replaces real work with a
placeholder, and the corpus is not under version control, so there is
nothing to recover. When running over a list, skip finished cases
explicitly rather than forcing the batch.

`--out DIR` separates the READ location from the WRITE location: parse
`CASE_DIR`, emit the artefacts into `DIR`. Use it to keep the shared
corpus read-only. Without it the only way to avoid writing into the
corpus is to copy the case first — and a copy lands in a scratch dir
whose path then gets baked into `corpus_dir`, leaving a dangling pointer
the moment that dir is cleaned up.

`case_id` comes from `meta.json`, not the directory basename. The
basename is a filesystem accident: copy a case to `/tmp/x/case` and the
basename silently becomes `case`, poisoning `corpus_dir` for every
downstream consumer. `corpus_dir` names the case ROOT (not `files/`) so
the scorer and the jail test can reach the answer key beside it.

`utterance.json` fields: `case_id`, `corpus_dir`, `scenario`,
`prompt`, `in_excel`.

## Planning a solve — `org.txt`

[`org.txt`](org.txt) is the plan template for this skill. Paste it plus
the utterance into `org_plan` to get a working plan doc; it carries the
ordering (understand → scan → solve → falsify → wire → gate) and the
traps that cost real runs.

Keep the generated plan at the **case root**, not in `solver/`. The jail
greps `solver/` for answer-key references, and a plan that *warns* about
`summary.md` trips that check on its own warning text — the leak
detector cannot tell prose from code. `solver/` is executable code only.

Do **not** author `:interrupt:` gates into a solve plan. Every fork a
solve run hits is decidable from the corpus — decide it, record the
evidence under the work item, and keep going. A human gate buys nothing
here and costs a stall.

## Read the sidecar, not the `.xlsx`

Bulk cells come off `.prg.jsonl` via `rg` → `jq` → `awk`. Measured on a
32 MB sidecar (939k cells, 60k rows):

| path                                | time       |
|-------------------------------------|------------|
| `openpyxl` over the 3.3 MB `.xlsx`  | 3.98 s     |
| `json.loads` over the sidecar       | 2.24 s     |
| `rg` prefilter → `jq` → `awk` pivot | **1.37 s** |

The `.xlsx` is 10x *smaller* on disk and still slowest — it is zipped
XML, so every row costs inflate + parse. The sidecar is already flat, so
`rg` discards ~80% of it as bytes before any JSON parser starts. Use
`openpyxl` to **write** the answer, not to read the corpus.

Three traps, all paid for:

- **Don't `group_by` in `jq`** over the survivors — that one call can
  cost more than the rest of the pipeline combined. Emit flat
  `[.s,.r,.c,.v]` and pivot in `awk`.
- **The sidecar is sparse** — a blank cell emits no record. Key the
  pivot on `(sheet,row)`, never on a value column; keying on a name
  column silently drops real rows whose name is blank.
- **Meta rows carry `k`, cell rows do not.** Filter `.k==null` before
  any row rebuild, or meta collapses into a phantom row.

## Prose decides SOURCE and TERM

Which file was delivered, and what "significant" means, are usually
stated in a `source=text` file (email, README, manifest) that no cell
query can see. That file **decides** it — open it and quote it into
`answer/`'s provenance.

Never infer those from workbook structure. "The delivered copy is the
one with a README tab" is a heuristic that is right until it is silently
wrong, and it leaves the answer unfalsifiable. Assert instead: fail
loudly if the record does not say what you relied on.

## What the parser can rely on

Surveyed over all 1,224 corpus cases:

| heading                     | cases  | note                          |
|-----------------------------|--------|-------------------------------|
| `## Scenario`               | 1224   | required                      |
| `## Starting point`         | 1224   | not emitted (venue, not query)|
| `## Files`                  | 1224   | **never emitted** — see above |
| `## Prompt`                 | 1224   | required                      |
| `## If I were already in Excel` | 1222 | **optional** — 2 cases lack it |

Parse by heading NAME, not position: one case injects a `## Note`
between `## Files` and `## Prompt`.

## Reproducibility, not a jail

The solve jail was **repealed** (2026-08-26 ruling): the solver is the
teacher and may read `summary.md`/`transcript.json`. The only invariant
that survives is REPRODUCIBILITY — `solve.sh` must regenerate `answer/`
from `files/` alone, without reaching into `answer/` or an exploration
scratch file. That is checked as part of "a solver is not done until
`solve.sh` RUNS it" below (a clean re-run reproduces `answer/` by cell
content). The old `assert-solver-jailed.sh` gate was deleted with the
rule it enforced.

## A solver is not done until `solve.sh` RUNS it and `answer/*.xlsx` exists

A completeness check passes **vacuously** on a case nobody finished, so
"no error found" was being read as "done". Observed failure: a complete,
correct 24KB `solver/solve.py` sat next to the scaffolded stub `solve.sh`
that still `exit 3`ed and **never referenced it**. `answer/` did not exist.
The gate printed `PASS`, exit 0 — green on an empty solver folder, which
is the single worst signal this skill can emit.

Three things make that unrepresentable now:

- **The scaffold is a template, not a dead end.** It ships the commented
  `exec python3 "$HERE/solve.py" "$FILES" "$ANSWER"` hand-off right above
  the `exit 3`, so the wiring step is visible at the point of editing.
  It also emits the real `CASE_FILES`→`../files`→corpus resolver, because
  the naive `FILES="$HERE/../files"` cannot satisfy a clean re-run.
- **`exit 3` is `INCOMPLETE` (exit 4), never `PASS`.** Distinct from a
  hard error (exit 1) so a batch runner tells "unwritten" from "wrong".
- **Orphan + artefact checks.** Every `solver/*.py|*.sh` must be named by
  `solve.sh`, and `answer/` must hold ≥1 `.xlsx`. Note git does not track
  empty directories: a scaffolded `answer/` vanishes on commit, so its
  absence is normal and only the *produced* workbook proves the run.

`answer/` holds the `.xlsx` deliverable **plus one permitted sidecar,
`session.jsonl`** (the GHCP events of the solve run, kept for distill's
corpus — see 257). Nothing else. Do **not** emit convenience outputs (a
paste-ready `.csv`, a `.md` summary) beside `answer/` unless the utterance
actually asks for that format. They are unrequested scope: nothing reads
them and they clutter the case root. If the utterance *does* ask for a
second format, write it into `answer/` as a second sheet, or guard the
write with `try/except OSError`.

## Do not lexically scan for role words

"is the word `target` in the output?" is an unsound leak test: 72
cases use *target* in prose (the retailer Target, a sales target), 35
use *reference*. The check is STRUCTURAL — assert the `## Files`
section never reaches `utterance.json`.
