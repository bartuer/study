#!/usr/bin/env bash
# gold.sh -- plan 73 Phase C: model-free gold facts pinned to bin2md addresses.
# Thin wrapper; the logic (and its full doc) lives in gold.py next to this file.
#   gold.sh <case|t<task><ver>> ...      one or more cases -> out/gold/<id>.json
#   gold.sh --traps [--shard i/N] [-j J] the 160 "traps captured" cases + TOTAL line
#   gold.sh --all   [--shard i/N] [-j J] every case
# stdout: `id resolved dropped` per case.  Exit: 0 ok, 2 usage/case not found.
exec python3 "$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)/gold.py" "$@"
