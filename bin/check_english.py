#!/usr/bin/env python3
"""R-STUDY-ENGLISH / R-ENGLISHPLAN gate: plans, notes and code comments are English only.

Owner 2026-11-30T06:33Z (translated from Chinese): "our plans need to be entirely in English -- has this been added
to our dev process?"  The rules existed (copilot-instructions.md R-STUDY-ENGLISH, R-ENGLISHPLAN) but nothing ran them.

    python3 bin/check_english.py            # whole tree: exit 1 + file:line for every hit
    python3 bin/check_english.py --staged   # only lines added in the staged diff (the pre-commit hook)

Checked: every line of .github/REPL/**/*.org.txt, .github/REPL/fix.archive/*.md, .github/copilot-instructions.md;
comment / docstring lines of *.py, *.js, *.mjs, *.cjs, *.sh outside lab/.  Allowed (user-facing content, not repo
prose): lab/ pages and data, data/, templates/, string literals in code, test fixtures under .github/skills/*/test.
"""
import re
import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
CJK = re.compile(r"[\u3000-\u9fff\uff00-\uffef]")
PROSE = (re.compile(r"^\.github/REPL/.*\.org\.txt$"), re.compile(r"^\.github/REPL/fix\.archive/.*\.md$"), re.compile(r"^\.github/copilot-instructions\.md$"))
CODE = re.compile(r"^(bin|\.github/skills/[^/]+/bin)/.*\.(py|js|mjs|cjs|sh)$")
SKIP = re.compile(r"(^lab/|^data/|^templates/|/test/)")


def comment_part(path, line):
    """the comment text of a code line ('' if none): # ..., // ..., or a docstring-looking line"""
    s = line.strip()
    if path.endswith(".py") or path.endswith(".sh"):
        if s.startswith("#"):
            return s
        m = re.search(r"\s#\s.*$", line)
        return m.group(0) if m and line.count('"') % 2 == 0 and line.count("'") % 2 == 0 else ""
    if s.startswith("//") or s.startswith("*") or s.startswith("/*"):
        return s
    m = re.search(r"\s//\s.*$", line)
    return m.group(0) if m else ""


def hits_for(path, lines):
    out = []
    prose = any(p.search(path) for p in PROSE)
    code = bool(CODE.search(path)) and not SKIP.search(path)
    in_doc = False
    for n, line in lines:
        if prose:
            if CJK.search(line):
                out.append((path, n, line))
            continue
        if not code:
            continue
        doc_line = False
        if path.endswith(".py"):
            q = line.count(chr(34) * 3) + line.count(chr(39) * 3)   # triple quotes open/close a docstring
            doc_line = in_doc or q > 0
            if q % 2 == 1:
                in_doc = not in_doc
        text = line if doc_line else comment_part(path, line)
        if CJK.search(text):
            out.append((path, n, line))
    return out


def tracked():
    files = subprocess.run(["git", "ls-files"], cwd=ROOT, capture_output=True, text=True).stdout.split()
    res = []
    for f in files:
        if any(p.search(f) for p in PROSE) or (CODE.search(f) and not SKIP.search(f)):
            try:
                res += hits_for(f, enumerate((ROOT / f).read_text(encoding="utf-8").splitlines(), 1))
            except (UnicodeDecodeError, FileNotFoundError):
                pass
    return res


def staged():
    diff = subprocess.run(["git", "diff", "--cached", "-U0", "--no-color"], cwd=ROOT, capture_output=True, text=True).stdout
    res, path, n, buf = [], None, 0, {}
    for line in diff.splitlines():
        if line.startswith("+++ "):
            path = line[6:] if line.startswith("+++ b/") else None
        elif line.startswith("@@"):
            n = int(re.search(r"\+(\d+)", line).group(1))
        elif path and line.startswith("+") and not line.startswith("+++"):
            buf.setdefault(path, []).append((n, line[1:])); n += 1
    for p, lines in buf.items():
        res += hits_for(p, lines)
    return res


def main():
    res = staged() if "--staged" in sys.argv else tracked()
    for p, n, line in res:
        print(f"{p}:{n}: {line.strip()[:120]}")
    if res:
        print(f"check_english: {len(res)} non-English line(s) in plans / notes / code comments -- translate them "
              f"(quote a Chinese line as '(translated from Chinese)'); user-facing strings belong in lab/ or data/.", file=sys.stderr)
        return 1
    print("check_english: ok")
    return 0


if __name__ == "__main__":
    sys.exit(main())
