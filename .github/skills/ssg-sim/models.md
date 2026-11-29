# Bench-able models

The table `ssg models` prints. **Hand-maintained** — edit a cell when a meter
run produces a number. No generator, no cache, nothing to go stale silently.

- `prov` — `ghcp` metered · `lserv` free (`premiumRequests: 0`) · `ban` refused
- `jobs` — suggested `--jobs` (parallel width). **G** = graded evidence,
  bare number = inherited default, never measured for that model.
- `lat` — median seconds per graded case · `cost` — AIU per case
- `acc` — pass rate over 50 graded cases (5 widths × 10). **Read the
  caveat below before ranking models on it.**
- `-` = not yet metered. Not zero, not a guess.

⚠️ Only fill a row from a **single-model** `report.json`. A bad `--model`
warns, reroutes to the host default and still exits 0 — one such run billed
2 AIU while reporting provider `lserv`. A rerouted run corrupts lat *and*
cost, so it belongs in no row here.

⚠️ `lserv` rows share ONE WSL process. Their `jobs` is a per-model figure;
benching two lserv models at once is unprofiled.

| model                | fam    | prov  | jobs | lat  | cost | acc  |
| -------------------- | ------ | ----- | ---- | ---- | ---- | ---- |
| gpt-5.4              | gpt    | ghcp  | 12 G | 87   | 1.0  | 70%  |
| gpt-5.4-mini         | gpt    | ghcp  | 12 G | 91   | 0.33 | 66%  |
| gpt-5.6-luna         | gpt    | ghcp  | 12 G | 46   | 1.0  | 30%  |
| gpt-5.6-sol          | gpt    | ghcp  | 12 G | 63   | 1.0  | 78%  |
| gpt-5.6-terra        | gpt    | ghcp  | 12 G | 50   | 1.0  | 22%  |
| grok-4.5             | grok   | ghcp  | 12 G | 106  | 1.0  | 88%  |
| grok-4.6             | grok   | ghcp  | 12 G | 161  | 1.0  | 86%  |
| mai-code-1.1-flash   | mai    | ghcp  | 12 G | 106  | 1.0  | 56%  |
| claude-opus-4-5      | claude | lserv | 10   | -    | free | -    |
| claude-opus-4-6      | claude | lserv | 10   | -    | free | -    |
| claude-opus-4-7      | claude | lserv | 10   | -    | free | -    |
| claude-opus-4-8      | claude | lserv | 10   | -    | free | -    |
| claude-opus-5        | claude | lserv | 10 G | 294  | free | -    |
| claude-sonnet-4-5    | claude | lserv | 10 G | -    | free | -    |
| claude-sonnet-4-6    | claude | lserv | 10   | -    | free | -    |
| claude-sonnet-5      | claude | lserv | 10   | -    | free | -    |
| dev-gpt-55-reasoning | dev    | lserv | 10   | -    | free | -    |
| dev-gpt56-sol        | dev    | lserv | 10   | -    | free | -    |
| gpt-54-mini          | gpt    | lserv | 10   | -    | free | -    |
| mai-code-1-flash     | mai    | ban   | -    | -    | -    | -    |

`claude-opus-5` rerouted 2/10 legs at `--jobs 16` but was clean at 10 — which
is why a number here without **G** must not be raised on a hunch.

## ⚠️ `acc` MEASURES THE SKILL, NOT ONLY THE MODEL

Metered 2026-08-19, 8 ghcp models × widths 4/6/8/10/12 × 10 cases = 400 graded
legs, two containers, **zero infra errors and zero reroutes** — so the numbers
are sound, but they do NOT rank raw model capability:

| model         | acc | fails from ONE untaught rule | rest |
|---------------|-----|------------------------------|------|
| grok-4.5      | 88% | 0                            |  6   |
| grok-4.6      | 86% | 0                            |  7   |
| gpt-5.6-sol   | 78% | 5                            |  6   |
| gpt-5.4       | 70% | 8                            |  7   |
| gpt-5.6-luna  | 30% | **23**                       | 12   |

23 of luna's 35 failures are the *same* mistake — `context.sync()` called
before the first `.load()` — and **SKILL.md never states that ordering rule**
(grep: zero matches). The grok family happens to guess it; the gpt family does
not. Teach the rule and luna projects to ~76%, i.e. **above** gpt-5.4-mini.
That projection is UNMEASURED — re-run before believing it.

So a low `acc` here is first a hypothesis about missing skill prose, and only
second a statement about the model. Fix the prose, re-meter, then choose.

Independently: `hero-14-writebackcommit` fails on **every model at every
width**, while `WRITEBACKCOMMIT` appears in 13 corpus files including its own
page — documented but never retrieved, so a **retrieval** defect, not coverage.
A case no model ever passes is a case to inspect, not a score to average in.

Widths: nothing rerouted at 12 on any model, so 12 is the measured-safe ceiling
for every ghcp row (the old 10 was inherited, never measured). `lserv` rows are
still unmetered.
