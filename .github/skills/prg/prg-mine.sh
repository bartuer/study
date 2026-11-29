#!/usr/bin/env bash
# prg-mine.sh — plan 157 A.2: mine numeric FACTS out of the prose of a corpus into DIR/facts/facts.csv.
#
#   prg-mine.sh DIR [--files LIST]      -> stdout: path of DIR/facts/facts.csv (rc 0), stderr: one `mine: ...` line
#
# Prose = the bin2md sidecars (*.prg.md) of doc/docx/pdf/md/txt/eml sources; tables (xlsx/csv/...) are skipped,
# they are already rows in case.prg.db.  Sidecars come from `prg-silo.sh corpus DIR` (the same OUT prg-ask
# uses; DIR is never written there), or from PRG_MINE_OUT when the caller already has that OUT.
# Each sidecar body is cut into chunks <= 12 KB (paragraph boundaries) and every chunk is ONE
# `prg-llm.sh - --tool-schema schema/facts.schema.json` call, PRG_MINE_JOBS (default 4) in parallel.
# NO INVENTED NUMBERS: a returned row whose quote is not a verbatim substring of its chunk (whitespace runs
# compared as one space), or is > 200 chars, or whose value is not a number, is dropped.
#
# Output in a VISIBLE dir (bin2md --corpus skips dot-dirs, so the next corpus build indexes facts.csv as a table):
#   DIR/facts/facts.csv     fact_id,source,topic,subject,metric,value,value_hi,unit,period,quote
#                           source = path relative to DIR (garage facts.csv header, source_id -> path)
#   DIR/facts/.mine.json    {built, files:{path:sha256}}   cache key; a file is re-mined only when its sha changed
# Second run with unchanged shas -> stderr `mine: cached`, 0 model calls.
#
#   --files LIST   only these sources (DIR-relative paths, comma or newline separated); rows of other files kept.
#   Without --files a source gone from DIR loses its rows.
#
# Env: PRG_MINE_JOBS (4)  PRG_MINE_CHUNK (12288 bytes)  PRG_MINE_MAXTOK (16384 output tokens per chunk)  PRG_MINE_OUT (sidecar dir; default prg-silo corpus)
#      PRG_LLM_CMD (default: prg-llm.sh beside this script; tests swap in a fake)
# Exit: 0 ok (incl. no model: prg-llm rc 3 -> the file is skipped, not cached, retried next run)
#       2 usage/deps · 4 DIR absent · 5 corpus build failed
set -euo pipefail
HERE="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"

usage() { echo "usage: prg-mine.sh DIR [--files LIST]   (see header of $HERE/prg-mine.sh)" >&2; exit 2; }
[ $# -ge 1 ] || usage
case "$1" in -h|--help) sed -n '2,26p' "${BASH_SOURCE[0]}"; exit 0;; esac
DIR="$1"; shift
FILES=""
while [ $# -gt 0 ]; do
  case "$1" in
    --files) FILES="${2:?prg-mine: --files needs a LIST}"; shift 2;;
    *) usage;;
  esac
done
[ -d "$DIR" ] || { echo "prg-mine: DIR '$DIR' absent" >&2; exit 4; }
DIR="$(cd "$DIR" && pwd)"
command -v python3 >/dev/null || { echo "prg-mine: needs python3" >&2; exit 2; }

if [ -n "${PRG_MINE_OUT:-}" ]; then
  OUT="$PRG_MINE_OUT"
else
  OUT="$("$HERE/prg-silo.sh" corpus "$DIR" 2>/dev/null)" || { echo "prg-mine: prg-silo.sh corpus '$DIR' failed" >&2; exit 5; }
fi
[ -d "$OUT" ] || { echo "prg-mine: sidecar dir '$OUT' absent" >&2; exit 5; }

DIR="$DIR" OUT="$OUT" FILES="$FILES" SCHEMA="$HERE/schema/facts.schema.json" \
LLM="${PRG_LLM_CMD:-$HERE/prg-llm.sh}" JOBS="${PRG_MINE_JOBS:-4}" CHUNK="${PRG_MINE_CHUNK:-12288}" \
exec python3 - <<'PY'
import concurrent.futures as cf, csv, datetime, glob, hashlib, json, os, re, subprocess, sys

DIR, OUT, SCHEMA, LLM = os.environ["DIR"], os.environ["OUT"], os.environ["SCHEMA"], os.environ["LLM"]
JOBS, CHUNK = max(1, int(os.environ["JOBS"])), max(1024, int(os.environ["CHUNK"]))
# 157 Z: prg-llm defaults max_tokens 512 -> a 12 KB chunk's rows JSON is cut at ~1 KB, json.loads fails, file "skipped"
MAXTOK = os.environ.get("PRG_MINE_MAXTOK", "16384")
PROSE = (".doc", ".docx", ".pdf", ".md", ".txt", ".eml", ".html", ".htm")  # 160 B.4: web pages are prose too
COLS = ["fact_id", "source", "topic", "subject", "metric", "value", "value_hi", "unit", "period", "quote"]
FD = os.path.join(DIR, "facts"); CSV = os.path.join(FD, "facts.csv"); KEY = os.path.join(FD, ".mine.json")
want = {f.strip().lstrip("./") for f in re.split(r"[,\n]", os.environ["FILES"]) if f.strip()}

def log(m): print("mine: " + m, file=sys.stderr)

# -- sidecars -> {rel source path: (sha, body)}
side = {}
for p in sorted(glob.glob(os.path.join(OUT, "*.prg.md"))):
    src = p[:-len(".prg.md")]
    if not src.lower().endswith(PROSE):
        continue
    with open(p, encoding="utf-8", errors="replace") as fh:
        head, _, body = fh.read().partition("\n")
    try:
        h = json.loads(head)
    except ValueError:
        continue
    s = h.get("source") or os.path.realpath(src)
    rel = os.path.relpath(s, DIR)
    if rel.startswith("..") or rel.split(os.sep)[0] == "facts":
        continue
    side[rel] = (h.get("sha256") or hashlib.sha256(body.encode()).hexdigest(), body)

try:
    with open(KEY) as fh:
        cache = json.load(fh).get("files", {})
except (OSError, ValueError):
    cache = {}
scope = {r: v for r, v in side.items() if not want or r in want}
todo = {r: v for r, v in scope.items() if cache.get(r) != v[0] or not os.path.exists(CSV)}
gone = set() if want else set(cache) - set(side)
if not todo and not gone:
    log("cached")
    print(CSV) if os.path.exists(CSV) else None
    sys.exit(0)

def chunks(body):
    out, cur = [], ""
    for para in re.split(r"(\n\s*\n)", body):
        while len(para.encode()) > CHUNK:          # one huge paragraph: hard cut
            cut = para.encode()[:CHUNK].decode("utf-8", "ignore")
            if cur: out.append(cur); cur = ""
            out.append(cut); para = para[len(cut):]
        if len((cur + para).encode()) > CHUNK and cur:
            out.append(cur); cur = ""
        cur += para
    if cur.strip():
        out.append(cur)
    return out

PROMPT = """Extract every NUMERIC fact stated in the text below (counts, ratios, percentages, prices, areas).  One row per
measured number; a year or date is the period of a fact, never a fact by itself.  quote MUST be copied VERBATIM from the text (<= 200 chars) and
contain the number; never compute, convert or invent a number.  value = the number as written (a range a-b ->
value=a, value_hi=b).  Leave unit/period empty when the text does not state them.  Source file: {src}

TEXT:
{text}"""

def call(job):
    rel, i, text = job
    p = subprocess.run([LLM, "-", "--tool-schema", SCHEMA, "--tool-name", "facts", "--max-tokens", MAXTOK],
                       input=PROMPT.format(src=rel, text=text), capture_output=True, text=True)
    return rel, i, text, p.returncode, p.stdout

ws = lambda s: re.sub(r"\s+", " ", s).strip()
def keep(row, text):
    q = row.get("quote")
    if not isinstance(q, str) or not q.strip() or len(q) > 200 or ws(q) not in ws(text):
        return False
    v = row.get("value")
    return isinstance(v, (int, float)) and not isinstance(v, bool)

jobs = [(r, i, c) for r, (_, b) in sorted(todo.items()) for i, c in enumerate(chunks(b))]
new, bad, ok_files, dropped = {}, set(), set(todo), 0
with cf.ThreadPoolExecutor(JOBS) as ex:
    for rel, i, text, rc, so in ex.map(call, jobs):
        if rc != 0:
            bad.add(rel)
            if rc != 3:
                print(f"prg-mine: prg-llm rc {rc} on {rel} chunk {i}; file skipped", file=sys.stderr)
            continue
        try:
            rows = json.loads(so).get("rows", [])
        except (ValueError, AttributeError):
            bad.add(rel); continue
        for r in rows if isinstance(rows, list) else []:
            if not isinstance(r, dict) or not keep(r, text):
                dropped += 1; continue
            r = {k: r.get(k) for k in COLS}
            r["source"] = rel
            for k in ("value_hi", "unit", "period", "topic", "subject", "metric"):
                r[k] = "" if r[k] is None else r[k]
            r["fact_id"] = hashlib.sha1("|".join(str(r[k]) for k in ("source", "metric", "value", "quote")).encode()).hexdigest()[:12]
            new.setdefault(rel, []).append(r)
ok_files -= bad
if bad and not ok_files:
    log(f"skipped (no model / call failed on {len(bad)} files)")
    sys.exit(0)

# -- merge: old rows of files not re-mined (and not gone) survive
rows = []
if os.path.exists(CSV):
    with open(CSV, newline="", encoding="utf-8") as fh:
        rows = [r for r in csv.DictReader(fh) if r["source"] not in ok_files and r["source"] not in gone]
seen = {r["fact_id"] for r in rows}
for rel in sorted(new):
    if rel in ok_files:
        for r in new[rel]:
            if r["fact_id"] not in seen:
                seen.add(r["fact_id"]); rows.append(r)
os.makedirs(FD, exist_ok=True)
tmp = CSV + ".tmp"
with open(tmp, "w", newline="", encoding="utf-8") as fh:
    w = csv.DictWriter(fh, COLS); w.writeheader(); w.writerows(rows)
os.replace(tmp, CSV)
files = {r: s for r, s in cache.items() if r not in gone and r not in bad}
files.update({r: todo[r][0] for r in ok_files})
with open(KEY + ".tmp", "w") as fh:
    json.dump({"built": datetime.datetime.now(datetime.timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ"), "files": files}, fh, sort_keys=True)
os.replace(KEY + ".tmp", KEY)
log(f"{sum(len(new.get(r, [])) for r in ok_files)} rows ({len(ok_files)} new files, {dropped} dropped unquoted, {len(bad)} skipped)")
print(CSV)
PY
