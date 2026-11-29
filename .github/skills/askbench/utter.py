#!/usr/bin/env python3
"""73/B utter: per case -> id, utterance, workbook, src, negatives  (model-free).

utterance = longest quoted (>=15 chars) span of meta.in_app_phrasing,
            else requirement.md `## Prompt`, else meta.query.  Never the title.
workbook  = the xlsx the utterance/phrasing names (stem, or >=2 shared name tokens),
            else target xlsx (role or meta.target_file), else starting xlsx
            (role or meta.starting_material), else reference xlsx, else the
            sole undeclared xlsx; present in files/, never a `~$` lock file.
negatives = files in files/ with role "unrelated" (;-separated, no `~$`).
Backtick defect (`name.xlsx`) is stripped from every filename.
"""
import json, os, re, sys

ROOT = os.environ.get("ASKBENCH_CORPUS",
                      "/workspace/datasets/microcosmo/crossapp-cases-1224/cases")
XL = (".xlsx", ".xlsm", ".xls")
QUOTE = re.compile(r'"([^"]*)"|\u201c([^\u201d]*)\u201d')


def clean(name):
    return (name or "").strip().strip("`").strip()


def one_line(s):
    return re.sub(r"\s+", " ", s or "").strip()


def short_id(case):
    m = re.search(r"_task-(\d+)_(v\d+|cv)", case)
    if not m:
        sys.exit(f"utter: cannot derive id from {case}")
    return f"t{m.group(1)}{m.group(2)}"


def prompt_section(path):
    try:
        r = open(path, encoding="utf-8").read()
    except OSError:
        return ""
    m = re.search(r"^## Prompt[ \t]*\n(.*?)(?=^## |\Z)", r, re.S | re.M)
    return one_line(m.group(1)) if m else ""


def utterance(meta, case_dir):
    quotes = [one_line(a or b) for a, b in QUOTE.findall(meta.get("in_app_phrasing") or "")]
    quotes = [q for q in quotes if len(q) >= 15]
    if quotes:
        return max(quotes, key=len), "phrasing-quote"
    p = prompt_section(os.path.join(case_dir, "requirement.md"))
    if p:
        return p, "prompt"
    return one_line(meta.get("query")), "query"


STOP = {"xlsx", "xlsm", "xls", "copy", "final", "draft", "working", "rev",
        "the", "and", "for", "of", "with", "edits", "review", "updated", "new"}


def toks(s):
    return {t for t in re.findall(r"[a-z0-9]+", s.lower())
            if len(t) >= 3 and t not in STOP and not re.fullmatch(r"v\d+", t)}


def on_disk(name, present):
    """meta filename -> real file in files/ (strip backticks, ' - note' suffix)."""
    n = clean(name)
    if n in present:
        return n
    pre = [p for p in present if n.startswith(p)]
    return max(pre, key=len) if pre else ""


ROLE_RANK = {"target": 0, "starting material": 1, "reference": 2, "undeclared": 3}


def roles(meta, present):
    """on-disk name -> role.  A declared role beats `undeclared`: the backtick
    defect lists `X.xlsx` (declared, present=false) beside X.xlsx (undeclared)."""
    out = {}
    for f in meta.get("files", []):
        n = on_disk(f["filename"], present)
        r = f.get("role")
        if n and not n.startswith("~$") and (n not in out or out[n] == "undeclared"):
            out[n] = r
    return out


def workbook(meta, case_dir, text):
    present = set(os.listdir(os.path.join(case_dir, "files")))
    cand = [(n, r) for n, r in roles(meta, present).items()
            if n.lower().endswith(XL) and r in ROLE_RANK]
    if not cand:
        return ""
    words = toks(text)
    low = text.lower()

    def score(c):
        n, r = c
        stem = os.path.splitext(n)[0].lower()
        named = 100 if (stem in low) else len(toks(stem) & words)
        return (-named, ROLE_RANK[r], n)
    best = min(cand, key=score)
    if -score(best)[0] >= 2:
        return best[0]
    for role, key in (("target", "target_file"),
                      ("starting material", "starting_material")):
        hit = sorted(n for n, r in cand if r == role)
        if hit:
            return hit[0]
        # meta field may name a file the files[] list only has as undeclared
        # (backtick defect truncates it: "`Bergen 12.31.23 FS FINAL")
        v = clean(meta.get(key) if isinstance(meta.get(key), str) else "")
        hit = sorted(n for n, r in cand if v and len(v) >= 8 and n.startswith(v))
        if hit:
            return hit[0]
    hit = sorted(n for n, r in cand if r == "reference")
    if hit:
        return hit[0]
    und = [n for n, r in cand if r == "undeclared"]
    return und[0] if len(und) == 1 else ""


def row(case):
    d = os.path.join(ROOT, case)
    meta = json.load(open(os.path.join(d, "meta.json"), encoding="utf-8"))
    u, src = utterance(meta, d)
    title = one_line(meta.get("title"))
    if not u or u == title:
        sys.exit(f"utter: {case}: empty or title utterance")
    wb = workbook(meta, d, u + " " + (meta.get("in_app_phrasing") or ""))
    present = set(os.listdir(os.path.join(d, "files")))
    neg = ";".join(sorted(n for n, r in roles(meta, present).items()
                          if r == "unrelated"))
    return [short_id(case), u, wb, src, neg]


def main():
    out = sys.argv[1] if len(sys.argv) > 1 else "-"
    rows = [row(c) for c in sorted(os.listdir(ROOT))
            if os.path.isfile(os.path.join(ROOT, c, "meta.json"))]
    ids = [r[0] for r in rows]
    if len(ids) != len(set(ids)):
        sys.exit("utter: duplicate short ids")
    lines = ["id\tutterance\tworkbook\tsrc\tnegatives"]
    lines += ["\t".join(c.replace("\t", " ") for c in r) for r in rows]
    data = "\n".join(lines) + "\n"
    if out == "-":
        sys.stdout.write(data)
    else:
        tmp = out + ".tmp"
        open(tmp, "w", encoding="utf-8").write(data)
        os.replace(tmp, out)
    src = {}
    for r in rows:
        src[r[3]] = src.get(r[3], 0) + 1
    print(f"utter: {len(rows)} rows; src " +
          " ".join(f"{k}={v}" for k, v in sorted(src.items())) +
          f"; no-workbook={sum(1 for r in rows if not r[2])}", file=sys.stderr)


if __name__ == "__main__":
    main()
