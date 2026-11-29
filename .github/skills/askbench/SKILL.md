---
name: askbench
description: Bench prg ask against hidden gold over 1079 crossapp cases (3148 questions). Run shards (eval-run.sh), keep one ledger row per question (ledger.sh), classify misses (triage.sh, prg-ask-why.sh), diff iterations (loop-report.sh). Say "askbench", "eval prg ask", "hill-climb prg ask", "why did prg ask fail <case/q>".
location: project
---

# askbench

Model-free benchmark of `prg ask` (`.github/skills/prg/prg-ask.sh`). Plans 73 (grader), 74 (loop:
rings, ledger, roles), 75 (hill-climb). Room formats live in plan 75 Context; this file holds pointers only.

**Spend gate (plan 99 A).** Every model-calling bench (eval-run.sh, gold-bench.sh, h4-wide.sh) runs
`bin/bench-gate.sh <kind> <tag>` first: exit 3 unless `<askbench-eval>/tags/<tag>.md` has
`expected_delta: N` above noise (gold +-14 rows, h4 +-2 cases), a grader change has a replay/ record,
a model swap has an archive/q97 planbench row, and e1224 is one `--release` per stack sha
(`EVAL_RELEASE=1`). Override `BENCH_GATE_FORCE=<reason>` (logged). `EVAL_BASE=<iter>` aborts a run whose
250-row prefix is below base - noise. Spend: `bin/bench-spend.sh`.

## Hill-climb pack (plan 75 B) -- read before you touch prg ask

**The game.** Each case is a folder of office files plus questions; the gold cells are hidden in
`<case>/jgold.json`. prg-ask answers with addressed cells, and `.github/skills/askbench/grade-l2.sh`
grades them without a model. Rules are checked in order (grade-l2.sh l.102-110), first failure wins:
`challenge` (no join gold) -> `single-source` (per-join-file recall 0) -> `unrelated` (cells from a
file the gold marks unrelated; must be 0) -> `no cells` -> `refs=0`/`starting=0` -> `replay` -> `miss`
-> PASS. So recall=1 can still FAIL: one cell from an unrelated file is enough.

**Ledger row** (`.github/skills/askbench/ledger.sh`, one per question): `iter case q class verdict
recall why why_grade run prg_sha grade_sha box`. `run` is `<dir>@<box>`, and the run dir stays on the
box that ran it. `class` = question type (agg join multi-file negative norm-join xtype).
`why` = triage class (`.github/skills/askbench/triage.sh` over `.github/skills/prg/prg-ask-why.sh`):
| why            | meaning                                                   | iter1 rows |
| pick-miss      | no gold table read, or over-pick (grade says `unrelated`) | 1103 (959 over-pick) |
| join-miss      | gold tables read but never JOINed / `single-source`       | 1346 (256 single-src) |
| filter-miss    | every gold table read and joined, recall < 1              | 98   |
| grader-suspect | the grade is doubtful: sub wrong-gold/verdict/score(ERROR)| 53   |
`.sub` and evidence are in `<run>/why.json`. Taxonomy: `.github/REPL/fix.archive/askbench-iter1-class-taxonomy.json`.

**Where the data lives** (plan 75 Context, Phase A turns it into one git repo):
- questions: `/workspace/askbench-eval/e1224/shard.<i>/questions.jsonl` (12 shards, 3148 q)
- join gold: `/workspace/askbench-eval/e1224/shard.<i>/jgold/`
- iter1 merged + triaged ledger: `/workspace/askbench-eval/iter1/ledger.jsonl` (full tree on cj09)
- run dir: `/workspace/askbench-eval/iter1/shard.<i>/<id>/<qid>/run.<ts>/` holds `answer.json`
  `grade.l2.json` `why.json` `prg-ask.err` `l2.err` `ask/` (`intent.json`, `NN.sql`, `raw.rg`, `raw.jq`)
- case staging: `/workspace/askbench-eval/iter1/shard.<i>/<id>/` holds `questions.jsonl` `jgold.json`
  `case.dir`; case.dir points into `/workspace/datasets/microcosmo/crossapp-cases-1224/cases`
- converter: `/workspace/bin2md` (bin2md bugs are routed to its owner, plan 75 R3)

**prg artifact set per corpus.** `prg-silo.sh corpus <case>/files` prints OUT, under the session's
`~/.copilot/session-state/<sid>/files/prg/files-<hash>/`. That folder is the investigation source:
`<f>.prg.md` (what bin2md read), `<f>.prg.jsonl` (cells with A1 address), `schema.prg.sql` /
`schema.prg.json` (tables, columns, fk), `insert.prg.sql`, `case.prg.db` (for `bin2md --query`),
`join.prg.jsonl` (join edges), `ask/<cksum>/` (the program of each ask). Next to each case file are
`<f>.prg.md`/`<f>.prg.jsonl` copies.

**prg-ask.sh stage map** (`.github/skills/prg/prg-ask.sh`, 265 lines at 039a670; header l.5-20):
| stage       | line  | does                                                                       |
| 1 intent    | l.64  | slots.term = question words (PRG_ASK_NO_MODEL=1: keyword only)             |
| 2 corpus    | l.46  | prg-silo.sh corpus -> OUT, SCHEMA=schema.prg.json (l.48), dup-file drop l.61 |
| 4 pick      | l.93  | NAMED/FIDS pins l.100-106; score = term hits on sheet+column names l.129; |
|             | l.136 | pick = every table at the top score (<=8) + one xlsx; SELECT has NO WHERE |
| 3 tokens    | l.156 | prg-raw.sh arm OUT + arm DIR -> ask/raw.rg, raw.jq                         |
| 4/5 cells   | l.166 | bin2md --query each SQL -> addressed cells                                 |
| 4b partner  | l.188 | join partner by shared ID-like keys (70/T3), JOIN SQL _row_a/_row_b        |
| 6 assemble  | l.258 | one jq -n -> stdout + answer.json                                          |

**Tools.**
- `.github/skills/askbench/eval-run.sh` ITER --shard i/N | --merge (EVAL_SRC= a set file)
- `.github/skills/askbench/ae-sync.sh` push "MSG" PATH... | pull -- results sync through git (plan 75 D2). The askbench-eval repo, cloned on every box, is the one sync point. Each eval-run shard commits and pushes its own `iter*/shard.<i>/ledger.jsonl` (the files are disjoint, so a concurrent push rebases cleanly, with 5 tries). `--merge` pulls first and rsyncs only shards missing from git. Run dirs never enter git; the ledger `run` path@box locates them.
- `.github/skills/askbench/loop-report.sh` ITER [PREV] [--flips]: verdict/why/class table, per-qid diff
- `.github/skills/askbench/triage.sh` ITER: fill `why`, one issue per class
- `.github/skills/prg/prg-ask-why.sh` RUN_DIR: class + gold_tbl/picked_tbl + evidence for one run
- `cli eval` live eval progress; `cli loop core` the room
- `hc-set.sh` NAME FILTER N (plan 75 C1, under this dir once landed): stratified small sets

**Worked example (R2 fact chain): an over-pick row.**
1. ledger: `jq -c 'select(.case=="t1000cv" and .q=="c1")' /workspace/askbench-eval/iter1/ledger.jsonl`
   gives verdict FAIL, recall 1, why pick-miss, why_grade `unrelated: 17617 cells, first FY25 Headcount
   Forecast_MASTER_v4_JT.xlsx!By Dept DETAIL!G2`, class negative, run `/workspace/askbench-eval/iter1/shard.1/t1000cv/c1/run.20261003T175911Z` on box cj09.
2. question: "Is cost center 300-99 on Doug's board page lined up with anything on my dept detail?"
   and `ask/intent.json` terms: 300 anything board center cost dept detail doug lined page.
3. why.json: gold_tbl = board_approved + forecast_v3 by_dept_detail, while picked_tbl adds
   MASTER_v4 by_dept_detail, both rosters and the pptx slide.
4. answer.json cells per table: roster_1_31_25 16344, roster_12_31_24 13632, MASTER_v4 dept
   1273 vs gold board 860 + v3 dept 954, so all gold is read and buried. `sql[]`: 15 statements, none with WHERE.
   `rg -l 300-99 OUT/*.prg.jsonl` finds nothing: the ID is in no file (negative question), so the
   right answer is the two lists being compared (47 gold cells), not a row lookup.
5. stage: 4 pick (l.129/l.136): "cost", "center", "dept" hit the columns of every sibling workbook
   (MASTER_v4 vs v3, roster home_cost_center), so all of them tie at the top score. The question ID is not
   used to tell them apart (FIDS l.106 only pins file NAMES), and 4b (l.188) adds partners on cost_ctr.
   Route: layer=prg, topic overpick (plan 75 D): artifacts are right (the gold cells are in the
   answer with A1 addresses), the pick is too wide. Not bin2md, and not the grader (unrelated==0 rule).
