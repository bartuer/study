84 K.5 commits fixture (seam to OA 54 H / 82 B).  Built by prg-ask.sh (PRG_ASK_NO_MODEL=1, PRG_ASK_CELLS=groups)
on the bench/assert-commits.sh db (sales.csv 4,800 rows, seed 84) with plan.json and PRG_ASK_COMMIT_LIMIT=8000
so the files stay small; production limit is 100000 chars.
  commits.json            the log (schema/commits.schema.json): 2 keyset pages, parent [], last sheet null
  answer.<uuid>.NN_*.json each commit's answer (schema/answer.schema.json, + id/sql_id/step/seq/parent)
  sql.<uuid>.NN_*.txt     each commit's replayable SQL (SELECT * FROM (<base sql>) p WHERE p._row BETWEEN a AND b)
  answer.json             the v1 single answer (meta.commits -> commits.json; token_stream emptied for size)
check: jq -r '.[]|"\(.sha)  \(.answer)"' commits.json | sha256sum -c
