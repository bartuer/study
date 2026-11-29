#!/bin/bash
d="$1"
[ -f "$d/join.prg.jsonl" ] || { printf '%s\t0\t0\t0\t0\n' "$d"; exit 0; }
jq -rs --arg d "$d" '[.[]|select(.k==null)] as $r
| [$r[]|select(.verdict=="candidate")] as $c
| [$r[]|select(.verdict=="weak")] as $w
| [$r[]|select(.verdict=="reject")] as $x
| [$d, ($r|length), ($c|length), ($w|length), ($x|length)]|@tsv' "$d/join.prg.jsonl" 2>/dev/null \
  || printf '%s\t0\t0\t0\t0\n' "$d"
