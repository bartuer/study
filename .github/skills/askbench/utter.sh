#!/usr/bin/env bash
# 73/B: microcosmo cases -> out/utter.tsv (id utterance workbook src negatives). Model-free.
set -euo pipefail
here=$(cd "$(dirname "$0")" && pwd)
mkdir -p "$here/out"
exec python3 "$here/utter.py" "${1:-$here/out/utter.tsv}"
