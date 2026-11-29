#!/usr/bin/env bash
# askbench A.2: pick.sh --n N --seed S [--no-traps] -> out/sample.tsv + coverage table
exec python3 "$(dirname "$0")/askbench_pick.py" "$@"
