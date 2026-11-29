#!/usr/bin/env python3
"""gold.py -- plan 73 Phase C: model-free gold facts pinned to bin2md addresses.

WHAT.  For one microcosmo case, harvest CLAIMS from the interview (transcript
turns, the summary's "what a good answer has to get right" bullets, and the
participant's tool_calls code) and RESOLVE each one against the case's own
bin2md sidecars (files/*.prg.jsonl).  A claim that resolves becomes a gold
fact {fid, claim, kind, addr[], from}; a claim that does not resolve (or
resolves to too many places to mean anything) is DROPPED and counted, never
graded.  No model is called anywhere (G1).

ADDRESSES.  xlsx cells -> {file, sheet, a, v, f?, line}; any other block
(docx/pptx/pdf paragraph or table row) -> {file, line}, where line is the
1-based line of the row in <file>.prg.jsonl (so `sed -n Lp` shows it).

RESOLUTION ORDER (per the plan): formula text first (cell .f, normalised:
no '=', no spaces, upper), then value (numeric equality on t=n cells, exact
text on cells, word-bounded substring on content rows).

OUTPUT.  out/gold/<id>.json (contract: plan 73 * Context, writer C), written
via a mktemp file + rename.  stdout: `id resolved dropped` per case; with
--traps/--all a final `TOTAL cases=N resolved=R dropped=D facts_cases=K`.

USAGE
  gold.py <case-dir-name|id|path> ...
  gold.py --traps [--shard i/N] [-j J]      the "traps captured" cases (160)
  gold.py --all   [--shard i/N] [-j J]      every case
Exit: 0 ok; 2 usage / case not found.
"""
import json, os, re, sys, tempfile, argparse
from concurrent.futures import ProcessPoolExecutor

HERE = os.path.dirname(os.path.abspath(__file__))
CORPUS = os.environ.get("ASKBENCH_CASES",
                        "/workspace/datasets/microcosmo/crossapp-cases-1224/cases")
OUT = os.environ.get("ASKBENCH_OUT", os.path.join(HERE, "out"))
MAX_ADDR = 6          # a token matching more places than this is not a fact

TRAP_WORDS = re.compile(
    r"\b(trap|decoy|wrong|broken|stale|snapshot|old|outdated|not|never|"
    r"instead|mismatch|disagree|empty|error|bug|unrelated|must|don't|do not|"
    r"note this|careful|actually|points at|only|misses|excludes?)\b", re.I)
STALE_WORDS = re.compile(r"\b(stale|snapshot|old|outdated|superseded|as of|audit)\b", re.I)
FORMULA_RE = re.compile(
    r"=?\b(?:[A-Z][A-Z0-9.]{1,}\([^()`\n]{0,80}\)"
    r"|\$?[A-Z]{1,3}\$?\d{1,5}(?:\s*[-+*/]\s*\$?[A-Z]{1,3}\$?\d{1,5})+)")
BACKTICK_RE = re.compile(r"`([^`\n]{2,80})`")
NUM_RE = re.compile(r"(?<![\w.\-/])\$?(\d{1,3}(?:,\d{3})+|\d+)(\.\d+)?\s*([KkMm])?\b(?!-\d)(?![/:])")
FILE_EXT_RE = re.compile(r"\.(xlsx|xlsm|xls|csv|docx|pptx|pdf|txt|md|json)$", re.I)


def short_id(case):
    m = re.search(r"task-(\d+)_(v\d+|cv)", case)
    return "t%s%s" % (m.group(1), m.group(2)) if m else case


def find_case(arg):
    if os.path.isdir(arg):
        return os.path.abspath(arg)
    p = os.path.join(CORPUS, arg)
    if os.path.isdir(p):
        return p
    if re.match(r"^t\d+(v\d+|cv)$", arg):
        task, ver = re.match(r"^t(\d+)(v\d+|cv)$", arg).groups()
        for d in os.listdir(CORPUS):
            if re.search(r"_task-%s_%s" % (task, ver), d) and (ver != "cv" or "_cv-" in d):
                if ver == "cv" or d.endswith("_" + ver):
                    return os.path.join(CORPUS, d)
    return None


# ---------------------------------------------------------------- index
def norm_f(s):
    return re.sub(r"\s+", "", s.lstrip("=")).replace("$", "").upper()


def load_index(case_dir):
    """cells: list of addr dicts with ._f/_num/_txt; rows: content blocks."""
    cells, rows, files = [], [], {}
    fdir = os.path.join(case_dir, "files")
    if not os.path.isdir(fdir):
        return cells, rows, files
    for fn in sorted(os.listdir(fdir)):
        if not fn.endswith(".prg.jsonl") or fn == "join.prg.jsonl":
            continue
        src = fn[:-len(".prg.jsonl")]
        with open(os.path.join(fdir, fn), encoding="utf-8", errors="replace") as fh:
            for ln, raw in enumerate(fh, 1):
                try:
                    o = json.loads(raw)
                except ValueError:
                    continue
                k = o.get("k")
                if k == "file":
                    files[src] = ln
                elif k == "cell" and o.get("a"):
                    v = "" if o.get("v") is None else str(o["v"])
                    c = {"file": src, "sheet": o.get("s"), "a": o["a"], "v": v, "line": ln}
                    if o.get("f"):
                        c["f"] = o["f"]
                    num = None
                    if o.get("t") == "n":
                        try:
                            num = float(v)
                        except ValueError:
                            pass
                    cells.append((c, norm_f(o["f"]) if o.get("f") else None, num,
                                  v.strip().lower()))
                elif k is None and o.get("t") in ("p", "h", "r") and isinstance(o.get("v"), str):
                    # table rows of xlsx duplicate cells: keep them only for non-cell files
                    rows.append(({"file": src, "line": ln}, o["v"], o.get("t")))
    xlsx_files = {c[0]["file"] for c in cells}
    rows = [r for r in rows if r[0]["file"] not in xlsx_files]
    return cells, rows, files


def addr_key(a):
    return (a["file"], a.get("sheet"), a.get("a"), a.get("line") if "a" not in a else None)


# ---------------------------------------------------------------- claims
def sentences(text):
    for para in re.split(r"\n\s*\n|\n(?=\s*[-*|#])", text or ""):
        for s in re.split(r"(?<=[.!?])\s+(?=[A-Z*`\"(])", para):
            s = s.strip()
            if s:
                yield s


def tokens_from(sent, trap_ctx):
    """yield (kind_hint, token) from one sentence."""
    seen = set()
    for m in FORMULA_RE.finditer(sent):
        t = m.group(0)
        if "(" not in t and not re.search(r"\d", t):
            continue
        if re.match(r"^=?[A-Z]{2,}\($", t):
            continue
        seen.add(t)
        yield "formula", t
    for m in BACKTICK_RE.finditer(sent):
        t = m.group(1).strip()
        if t in seen or any(t in s or s in t for s in seen):
            continue
        if FILE_EXT_RE.search(t):
            if trap_ctx:
                yield "file", t
            continue
        if NUM_RE.fullmatch(t.strip()):
            yield "number", t
        elif len(t) >= 3 and not t.startswith("##"):
            yield "text", t
    if trap_ctx:
        stripped = BACKTICK_RE.sub(" ", sent)
        for s in seen:
            stripped = stripped.replace(s, " ")
        for m in NUM_RE.finditer(stripped):
            yield "number", m.group(0).strip()


def parse_number(tok):
    m = NUM_RE.search(tok)
    if not m:
        return None, None
    whole, frac, mult = m.groups()
    s = whole.replace(",", "") + (frac or "")
    try:
        x = float(s)
    except ValueError:
        return None, None
    if mult:
        x *= 1e3 if mult.lower() == "k" else 1e6
    # noise filter: years, small bare integers
    if not frac and not mult and "," not in whole:
        if 1900 <= x <= 2100 or x < 10:
            return None, None
    return x, whole + (frac or "")


def resolve(kind, tok, idx):
    cells, rows, files = idx
    if kind == "formula":
        nf = norm_f(tok)
        hit = [c for c, f, _, _ in cells if f == nf]
        if not hit:  # also allow the token to be a sub-expression of a cell formula
            hit = [c for c, f, _, _ in cells if f and len(nf) >= 5 and nf in f]
        return hit
    if kind == "file":
        name = tok.strip()
        for src, ln in files.items():
            if src == name or os.path.basename(src) == os.path.basename(name):
                return [{"file": src, "line": ln}]
        return []
    if kind == "number":
        x, lit = parse_number(tok)
        if x is None:
            return None  # not a claim at all (noise)
        hit = [c for c, _, n, _ in cells if n is not None and abs(n - x) < 1e-9 * max(1, abs(x))]
        if not hit and lit:
            pat = re.compile(r"(?<![\d.])" + re.escape(lit) + r"(?![\d])")
            hit = [a for a, v, _ in rows if pat.search(v)]
        return hit
    # text
    low = tok.lower()
    hit = [c for c, _, _, t in cells if t == low]
    # a paragraph substring hit needs an identifier-looking token, so plain
    # words ("target", "and") never become facts
    if not hit and len(tok) >= 4 and re.search(r"[A-Z0-9_\-]", tok):
        pat = re.compile(r"(?<!\w)" + re.escape(tok) + r"(?!\w)", re.I)
        hit = [a for a, v, _ in rows if pat.search(v)]
    return hit


def kind_of(hint, sent):
    if hint == "file":
        return "trap-file"
    if STALE_WORDS.search(sent):
        return "stale"
    if hint == "formula":
        return "error" if TRAP_WORDS.search(sent) else "definition"
    if hint == "text":
        return "error" if re.search(r"\b(trap|decoy|wrong|broken)\b", sent, re.I) else "value"
    return "value"


def harvest(case_dir):
    """yield (from, sentence, trap_ctx_forced)."""
    tr = os.path.join(case_dir, "transcript.json")
    try:
        t = json.load(open(tr, encoding="utf-8"))
    except (OSError, ValueError):
        t = {}
    for turn in t.get("turns", []):
        for s in sentences(turn.get("text", "")):
            yield "turn %s" % turn.get("turn"), s, False
    sm = os.path.join(case_dir, "summary.md")
    if os.path.exists(sm):
        insec = False
        for ln, line in enumerate(open(sm, encoding="utf-8", errors="replace"), 1):
            if line.startswith("## "):
                insec = bool(re.search(r"get right|trap|prompt does not say|miss", line, re.I))
                continue
            if insec and line.strip():
                for s in sentences(line):
                    yield "summary line %d" % ln, s, True
    for tc in t.get("tool_calls", []):
        code = (tc.get("arguments") or {}).get("code")
        if not isinstance(code, str):
            continue
        for m in re.finditer(r"""["']=([^"'\n]{3,120})["']""", code):
            yield "tool_call %s" % tc.get("call"), "=" + m.group(1), "code"


def gold_case(case_dir):
    cid = short_id(os.path.basename(case_dir))
    idx = load_index(case_dir)
    facts, seen_addr, dropped = [], {}, []
    for frm, sent, forced in harvest(case_dir):
        if forced == "code":
            toks = [("formula", sent)] if FORMULA_RE.search(sent) else []
            trap_ctx = False
        else:
            trap_ctx = forced or bool(TRAP_WORDS.search(sent))
            toks = list(tokens_from(sent, trap_ctx))
        for hint, tok in toks:
            hit = resolve(hint, tok, idx)
            if hit is None:
                continue
            claim = tok if forced == "code" else "%s :: %s" % (tok, sent[:240])
            if not hit or len(hit) > MAX_ADDR:
                dropped.append({"tok": tok, "from": frm,
                                "why": "unresolved" if not hit else "ambiguous:%d" % len(hit)})
                continue
            key = tuple(sorted(addr_key(a) for a in hit))
            if key in seen_addr:          # same fact, another mention
                f = seen_addr[key]
                if frm not in f["also"]:
                    f["also"].append(frm)
                continue
            kind = "definition" if forced == "code" else kind_of(hint, sent)
            f = {"fid": "", "claim": claim, "kind": kind, "addr": hit, "from": frm,
                 "tok": tok, "also": []}
            seen_addr[key] = f
            facts.append(f)
    # code-only formulas are definitions; a formula also named in talk is the fact
    for i, f in enumerate(facts, 1):
        f["fid"] = "f%d" % i
        if not f["also"]:
            del f["also"]
    outdir = os.path.join(OUT, "gold")
    os.makedirs(outdir, exist_ok=True)
    fd, tmp = tempfile.mkstemp(prefix=".%s." % cid, dir=outdir)
    with os.fdopen(fd, "w") as fh:
        json.dump(facts, fh, indent=1, ensure_ascii=False)
        fh.write("\n")
    os.replace(tmp, os.path.join(outdir, cid + ".json"))
    dfd, dtmp = tempfile.mkstemp(prefix=".%s." % cid, dir=outdir)
    with os.fdopen(dfd, "w") as fh:
        json.dump(dropped, fh, indent=1, ensure_ascii=False)
        fh.write("\n")
    os.makedirs(os.path.join(outdir, "dropped"), exist_ok=True)
    os.replace(dtmp, os.path.join(outdir, "dropped", cid + ".json"))
    return cid, len(facts), len(dropped)


def trap_cases():
    """cases whose transcript says "traps captured" (plan 73 MEASURED: 160)."""
    out = []
    for d in sorted(os.listdir(CORPUS)):
        try:
            with open(os.path.join(CORPUS, d, "transcript.json"), encoding="utf-8",
                      errors="replace") as fh:
                if re.search(r"traps captured", fh.read(), re.I):
                    out.append(os.path.join(CORPUS, d))
        except OSError:
            continue
    return out


def main():
    ap = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    ap.add_argument("cases", nargs="*")
    ap.add_argument("--traps", action="store_true")
    ap.add_argument("--all", action="store_true")
    ap.add_argument("--shard", default="1/1")
    ap.add_argument("-j", type=int, default=os.cpu_count() or 2)
    a = ap.parse_args()
    if a.traps:
        dirs = trap_cases()
    elif a.all:
        dirs = [os.path.join(CORPUS, d) for d in sorted(os.listdir(CORPUS))
                if os.path.isdir(os.path.join(CORPUS, d))]
    else:
        dirs = []
        for c in a.cases:
            d = find_case(c)
            if not d:
                print("gold: no such case: %s" % c, file=sys.stderr)
                return 2
            dirs.append(d)
    if not dirs:
        ap.print_usage(sys.stderr)
        return 2
    i, n = (int(x) for x in a.shard.split("/"))
    dirs = [d for k, d in enumerate(dirs) if k % n == i - 1]
    tot_r = tot_d = with_f = 0
    with ProcessPoolExecutor(max_workers=max(1, a.j)) as ex:
        for cid, r, d in ex.map(gold_case, dirs):
            print("%s %d %d" % (cid, r, d))
            tot_r += r; tot_d += d; with_f += r > 0
    if a.traps or a.all:
        print("TOTAL cases=%d resolved=%d dropped=%d facts_cases=%d shard=%s"
              % (len(dirs), tot_r, tot_d, with_f, a.shard))
    return 0


if __name__ == "__main__":
    sys.exit(main())
