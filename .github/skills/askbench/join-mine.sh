#!/usr/bin/env bash
# join-mine.sh -- plan 73 Phase H: bin2md fk + type -> executed, scored join edges.
# Thin wrapper; the logic (and its full doc) lives in join_mine.py next to this file.
#   join-mine.sh <case|t<task><ver>> ... [--shard i/N] [-j J]  -> out/joins/<id>.jsonl
#   join-mine.sh --all [--shard i/N] [-j J]                     every case + TOTAL line
# stdout: `id edges kept dropped top_score` per case.  Exit: 0 ok, 2 usage/case not found.
exec python3 "$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)/join_mine.py" "$@"
