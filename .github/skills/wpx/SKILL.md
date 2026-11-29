---
name: wpx
description: Attack a microcosmo case folder end-to-end and emit BOTH a two-layer solution (extract.sh + solve.py) and a loose csv answer. The candidate skill — measures what the toolset can already reach on a case nobody tuned it for. Say "wpx <case dir>", "try to solve this case", "what can we get on …".
argument-hint: "CASE_DIR — a microcosmo case folder containing summary.md, utterance.json and files/"
location: project
---

# wpx — solve a case folder from the brief

`solve` builds the ground truth by hand. **wpx is the candidate that has
to earn it.** Its job is not to be right; its job is to measure honestly
what the *existing* toolset reaches when nobody tuned it for this case.

| skill     | role                                                       |
|-----------|------------------------------------------------------------|
| `solve`   | ground truth, by hand, exact, `.xlsx` in `answer/`         |
| **wpx**   | candidate: same two-layer shape, loose `csv` in `wpx-out/` |
| `distill` | reads both, extracts the reusable pattern                  |

You are self-contained — there is no helper script. The bench builds
your working directory and logs your traffic. Everything below is what *you*
do inside it.

## The contract

| | |
|---|---|
| **INPUT** | `summary.md`, `utterance.json`, `files/` (+ `transcript.json` for verification) |
| **OUTPUT** | `wpx-out/*.csv` **and** the two-layer pair `extract.sh` + `solve.py` |
| **FORBIDDEN** | `answer/` — and nothing else |

`answer/` is the key the grader compares against. It is the *only*
withheld channel; the bench removes it from your working directory, so
you cannot reach it by accident. If you find yourself assembling a path
toward it, stop — that is the leak, and you would be the one opening it.

Everything else in the case root — `summary.md`, `transcript.json`,
`requirement.md`, `meta.json`, `solver/` — is visible **on purpose**.

> ⚠️ **What that costs, stated plainly.** `summary.md` carries the same
> file-role labels `requirement.md` does (measured on
> `soc-15-2099.01_task-17709_v3`: 18 labelled files) *and* a section
> titled "What she already believes the answer is", which names the
> target workbook and the exact filter. So a wpx score is **no longer a
> measure of file triage**. The honest reading is: *given a colleague's
> brief, can the toolset execute?* Do not quote a score as evidence of
> anything wider, and do not compare scores taken before this change.

## The method — the ruling prescribes the sequence

1. **Read `summary.md` FIRST.** It is the brief, not a leak. It tells
   you what the practitioner was doing and what they believed. Before
   this, do not open a single data file.
2. **Read `utterance.json`** — `prompt` and `scenario` are what the user
   actually said. Parse them into prg's front-door slots: **SOURCE /
   TERM / TASK**.
3. **Expand the terms — extremely.** This is the step that used to be
   implicit and is now the point. A practitioner writes "movers"; the
   file says `delta`, `LFC`, `fold_change`, `Δ`. One term reaches one
   file; twenty terms reach the corpus. Expand before you search, not
   after a search comes back empty.
4. **Inventory before reading.** `prg-case.sh ls files/` gives one
   record per file with its access path (`source=index|binary|text`) in
   ~0.1 s. Route on `source`, never on the extension.
5. **Extract, then compute.** Sidecars are JSONL — `rg` the lines before
   you `jq` them (measured 29× on one column; ~2.6× realistic).
6. **Emit both outputs** (next section).

`transcript.json` is a **verification** source: use it to confirm a
reading, not to shortcut the work. Measured shape: an object with two
keys — `.turns[]` = `{speaker, text, turn}` and `.tool_calls[]` =
`{after_turn, arguments, by, call, result, result_truncated, tool}`.
Its `.tool_calls[].arguments` field is *prose-bearing* — grepping for a
tool name there matches English sentences describing the tool.
Corroborate before you believe a hit.

> The shared jq recipe and silo sidecar for `transcript.json` are built
> **once**, by 256 G10 item 10.4b, alongside the rest of the
> SOURCE/TERM/TASK plumbing. **Not landed yet.** Until it is, use
> `summary.md` (plain markdown, prg reads it today) and query the
> transcript ad hoc. Do **not** write a second case-folder reader here —
> forking the parser is exactly the divergence 10.2's "one resolver"
> rule exists to prevent.

## Two outputs, two purposes

### 1. The two-layer pair — what wpx is actually learning

Same shape as the teacher's, defined once in `solve/SKILL.md`:

| phase   | is                                                              |
|---------|-----------------------------------------------------------------|
| EXPLORE | interactive prg. Wide, term-expanded, throwaway. NOT an artefact. |
| CAPTURE | `extract.sh` — the reaches that WORKED, frozen. This is *which bytes, in what order*. |
| COMPUTE | `solve.py` — pure data processing over what `extract.sh` emitted. No search. |

`solve.py` must contain **no** `glob` / `os.walk` / `listdir`: locating
evidence is the shell layer's job. If `extract.sh` emits nothing and
`solve.py` still answers, the reach never moved and the split is
cosmetic.

Why this and not just a csv: the user's ruling is that *"the wpx really
want to learn is the overall pipeline/pattern and pure data process
express in py"*. If wpx only ever emits an answer, the thing it is
supposed to be learning is never observed — and `distill` has nothing
flat to read.

### 2. The csv — what gets GRADED

`wpx-out/*.csv`, loose. Not `.xlsx`: a model will not reproduce
byte-stable structure, and `grade_table.py` bridges the format.

**The script pair is NOT graded against the teacher's.** There are many
correct pipelines; diffing them would score style and call it
capability. `distill` reads the pair to find divergences in the *reach*
("wpx never opened the `.sql` file"), never in the arithmetic.

## prg first — a preference now, not a fence

Reach for `.github/skills/prg/` first, and **expanding prg is the
preferred fix** when it falls short — that is where tuning belongs and
where it benefits every future case.

But you **may use any skill or tool available**. Hand-rolling is no
longer a halt condition.

What survives from the old prohibition is the **reporting duty**: when
prg cannot do the job, write one line to `fix.archive/wpx-gaps.md`
naming the missing capability *before* reaching for something else. The
gap log was always the valuable output; the prohibition was just a crude
way of guaranteeing it got written.

## The trap that has already cost a session

**`source=text` files are invisible to `prg-silo.sh`, and 32 % of corpus
files have no sidecar** (csv/txt/eml/R). A run that reaches only for
silo returns a *confident, incomplete* answer — in one measured case the
`.sql` file holding the actual root cause was never opened (42 silo
reaches vs 18 raw `rg`).

`prg/SKILL.md`: **one tool for every extraction is the smell.** If your
reach list shows a single verb repeated, you are probably already wrong.

## Right answer, wrong mechanism

A matching answer set does **not** mean the method was sound — a prior
run produced the correct movers via a compare that could not have shown
the real mechanism. If your route cannot explain *why*, say so in
`wpx-gaps.md` rather than banking the win. That note is exactly what
`distill` looks for, and it is the reason a green bench means "wpx's
output matched", never "wpx works".

## When you cannot finish

Emit what you have plus a `wpx-gaps.md` line naming the missing
capability. **Partial is the expected outcome**, and a partial answer
with an honest gap list is the successful case — not the failure mode.

### Say so in a cell, not only in prose

When a requested figure cannot be derived from the inputs, write the
bare token **`NOT-DECIDABLE`** into the cell where the value would have
gone (use `NO-ANSWER` if the question itself is unanswerable). Keep the
explanation in `wpx-gaps.md` — the token is the machine-readable half.

Why a token and not a sentence: the grader must tell *"I checked and the
files do not determine this"* apart from *"I guessed"*, and it will not
sniff prose to do it. `grade_table.py` scores an agreed refusal as
**correct** (`NOT-DECIDABLE-FROM-FILES`) and scores an invented number
against a refusal key as **`MISMATCH`**. On a case that genuinely has no
derivable answer, writing the token *wins* and fabricating a plausible
value *loses*. Omitting it also loses — a missing cell reads as a missed
value, not as a considered refusal.
