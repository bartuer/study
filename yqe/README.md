# yqe -- study answer data

Student answer data of the study system, kept inside the public `bartuer/study` repo since 2026-12-27 (owner Feishu
08:00Z, option C: merge as-is).  It was a private ADO repo (Succinct/yqe) until that repo was disabled on 12-01; the
import came from the deduplicated copy (each jsonl deduplicated by id; test users dropped).  Layout as plan 01 defines:

| path                                  | content                                                                 |
|---------------------------------------|-------------------------------------------------------------------------|
| `events/<user>/<yyyy-mm>.jsonl`       | one card/page event per line (lab/who.js -> bin/attempts.py sync)       |
| `attempts/<student>/<yyyy-mm>.jsonl`  | one attempt line per question answered (append only; schema in plan 01) |
| `graded/<attempt_id>.json`            | grader output for agentic grading (PDF photos)                          |
| `raw/<student>/<yyyy-mm>/<sha>.<ext>` | photos, PDFs, audio -- git-lfs (see .gitattributes)                     |

`bin/record.py` writes here (default `YQE_REPO` = this directory), appends a row only once per id, commits only its
own paths and pushes study `main`.  Test users (names starting with `_`) are ignored by `.gitignore`.
`mastery.duckdb` is derived and never committed.
