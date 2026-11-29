#!/usr/bin/env bash
# join-gold.sh -- plan 73 Phase I: strong model (claude-opus-5) PROPOSES question + join SQL,
# `bin2md --query` DECIDES the gold; rows -> file!sheet!A1 (prg-addr.sh, ordinal) or pdf {tbl,r,c}.
# Thin wrapper; logic and full doc live in join_gold.py next to this file.
#   join-gold.sh CASE [--joins FILE] [--model M]  |  join-gold.sh --cases FILE [--shard i/N] [-j J]
# -> out/jgold/<id>.json [{qid,query,why,sql,files[],tables[],rows,model,cached,addr[],edge}];
#    cache out/jgold-cache/ (rerun = 0 model calls, cached=1).
exec python3 "$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)/join_gold.py" "$@"
