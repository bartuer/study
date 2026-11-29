#!/usr/bin/env bash
# 73 Phase E: questions.jsonl -> out/suite/microcosmo-ask/microcosmo-ask.json
# (CopilotDatasets shape; ssg cd_import.py reads it directly).  See emit.py.
# Usage: emit.sh [--questions F] [--cases LIST] [--out F]
set -euo pipefail
exec python3 "$(dirname "$(readlink -f "$0")")/emit.py" "$@"
