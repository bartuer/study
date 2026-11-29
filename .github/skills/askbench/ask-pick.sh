#!/usr/bin/env bash
# ask-pick.sh -- plan 73 Phase D: pick 1-3 best questions per case (the ONLY LLM stage).
# Thin wrapper; logic and full doc live in ask_pick.py next to this file.
#   ask-pick.sh --cases FILE [--shard i/N] [-j J]  |  ask-pick.sh CASE ...
# -> out/questions.jsonl {id,qid,query,workbook,fids[],why,model,cached}; cache out/qcache/.
exec python3 "$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)/ask_pick.py" "$@"
