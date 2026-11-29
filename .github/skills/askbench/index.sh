#!/usr/bin/env bash
# askbench A.1: case index -> out/cases.tsv, out/traps.txt, out/cases.by-id/ (model-free)
exec python3 "$(dirname "$0")/askbench_index.py" "$@"
