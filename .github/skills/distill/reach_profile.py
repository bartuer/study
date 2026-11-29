#!/usr/bin/env python3
"""Fold a stream of {"cmd": ...} records into one reach profile.

Kept as a FILE rather than a heredoc inside distill.sh on purpose: a
`python3 - <<'PY'` in a pipeline consumes the *heredoc* as stdin, so the
piped jq output is silently discarded and the profile reports n_bash=0
with an empty verb map.  That failure is quiet and plausible -- a real
session looks like a session in which nothing happened -- which is the
worst possible shape for a counting tool.  Reading stdin properly is the
whole reason this file exists.

usage: reach_profile.py <unit-id> <source-path>   (records on stdin)
"""
import json
import re
import sys
from collections import Counter

# Subcommand form: `prg-case.sh ls`.  This is the granularity the precedent
# operates at -- "42 silo vs 18 raw rg" is a claim about VERBS, not scripts.
#
# [ \t]+ and NOT \s+, because \s crosses newlines: a `git commit -F - <<MSG`
# heredoc is a REAL bash command carrying English prose, and on session
# 9f68022d a line break landed between `prg-case.sh` and `ls`, inflating that
# verb 60 -> 61.  The prose trap this tool exists to defeat reappears one
# level down, INSIDE the commands themselves.  A verb is script+subcommand
# on ONE line.
VERB = re.compile(r"\b(prg-[a-z0-9-]+\.sh)[ \t]+([a-z][a-z0-9_-]*)")

# Bare tools, only in command position (start, after a pipe/;/&&, or inside
# $( ).  Matching them anywhere would count `--output-format json` as a `jq`.
BARE = re.compile(
    r"(?:^|[|;&]\s*|\$\(\s*)\s*"
    r"(rg|jq|python3|bin2md\.py|sqlite3|unzip|pdftotext|grep|sed|awk)\b"
)


def main() -> int:
    unit, src = sys.argv[1], sys.argv[2]
    verbs: Counter = Counter()
    tools: Counter = Counter()
    n_cmd = 0

    for line in sys.stdin:
        line = line.strip()
        if not line:
            continue
        try:
            cmd = json.loads(line).get("cmd", "")
        except Exception:
            continue
        if not cmd:
            continue
        n_cmd += 1
        for m in VERB.finditer(cmd):
            verbs[f"{m.group(1)} {m.group(2)}"] += 1
        for m in BARE.finditer(cmd):
            tools[m.group(1)] += 1

    # sort_keys everywhere: two runs over the same input must be BYTE-identical,
    # which is what makes the determinism gate (257 G3 3.2) meaningful.
    json.dump(
        {
            "unit": unit,
            "source": src,
            "n_bash": n_cmd,
            "verbs": dict(sorted(verbs.items())),
            "tools": dict(sorted(tools.items())),
        },
        sys.stdout,
        sort_keys=True,
    )
    sys.stdout.write("\n")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
