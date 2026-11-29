#!/usr/bin/env python3
"""ask-source.py -- plan 170 A.1: stage 0 `source` of prg-ask: WHERE each corpus dir came from, read from disk only.

  ask-source.py SOURCE [RUNS]  -> one JSON object on stdout:
    {source, alias: {case, target} | null, rows: [{dir, how, origin, files}], runs: [{how, origin}]}

SOURCE is the folder prg-ask was asked about, as given (a reuse alias is a symlink: explore/<case>/files ->
$UPLOAD_HOME/<cache case>).  No fetch, no bin2md: provenance already on disk, per top dir of SOURCE (`.` = its
loose files), first match wins:
  purl   DIR/purl.prg.jsonl (SOURCE/purl.prg.jsonl for `.`) rows {src, query, url, file}   -> origin `purl <src> <query>`
         else SOURCE/_run/<dir>.summary.json (scout layout)   -> origin `purl <src> <query>`
  <m>    SOURCE/manifest.jsonl row {s: dir, method: m, src}   (workspace explore-case.sh I.1 landing contract)
  cache  DIR is a symlink                                     -> origin `cache <basename target> <- <target>`
  local  none of the above                                    -> origin = the real path
The SOURCE itself being a symlink adds alias {case, target} and a first row `.` how=cache (its manifest `reuse`
row is the same fact).  RUNS = a TSV file of purl calls prg-ask made this run (`how<TAB>origin`; 106 S.1 / T.3).
Sidecars (*.prg.*, purl.*, case.prg.*, manifest.jsonl, schema/insert/join.prg.*) are not counted as files.
"""
import json, os, sys
from pathlib import Path

SIDE = ("purl.", "manifest.jsonl", ".")


def is_data(name):
    return ".prg." not in name and not name.endswith(".prg") and not name.startswith(SIDE) and name != "_run"


def count(d, deep):
    n = 0
    if not deep:
        return sum(1 for e in os.scandir(d) if e.is_file() and is_data(e.name))
    for root, dirs, files in os.walk(d, followlinks=True):
        dirs[:] = [x for x in dirs if not x.startswith(".")]
        n += sum(1 for f in files if is_data(f))
    return n


def jsonl(p):
    out = []
    try:
        for line in open(p, encoding="utf-8", errors="replace"):
            try:
                r = json.loads(line)
                if isinstance(r, dict):
                    out.append(r)
            except ValueError:
                pass
    except OSError:
        pass
    return out


def purl_origin(rows):
    seen = []
    for r in rows:
        k = f"purl {r.get('src', '?')} {r.get('query', '')}".strip()
        if k not in seen:
            seen.append(k)
    return "; ".join(seen[:3]) + (f" (+{len(seen) - 3})" if len(seen) > 3 else "")


def main():
    if len(sys.argv) < 2:
        sys.exit("usage: ask-source.py SOURCE [RUNS]")
    src = Path(sys.argv[1].rstrip("/") or "/")
    real = src.resolve()
    man, reuse_src = {}, ""
    for r in jsonl(real / "manifest.jsonl"):
        if r.get("method") != "reuse":        # a reuse row is the ALIAS (explore-case appends one per case into the
            man[str(r.get("s", ""))] = r      # cache's manifest), not provenance of the cache's own dirs
        else:
            reuse_src = r.get("src", "")
    rows, alias = [], None
    rp = jsonl(real / "purl.prg.jsonl")     # loose files purl landed straight into SOURCE (106 S.1 / fin DIR)
    if src.is_symlink():
        tgt = Path(os.readlink(src))
        tgt = tgt if tgt.is_absolute() else (src.parent / tgt)
        alias = {"case": real.name, "target": str(real)}
        o = f"cache {real.name} <- {real}" + (f" ({reuse_src})" if reuse_src else "")
        if rp:
            o += " <- " + purl_origin(rp)
        rows.append({"dir": ".", "how": "cache", "origin": o, "files": count(real, False)})
    elif rp:
        rows.append({"dir": ".", "how": "purl", "origin": purl_origin(rp), "files": count(real, False)})
    elif count(real, False):
        rows.append({"dir": ".", "how": "local", "origin": str(real), "files": count(real, False)})
    try:
        tops = sorted((e for e in os.scandir(real) if e.is_dir() and not e.name.startswith(".") and e.name != "_run"),
                      key=lambda e: e.name)
    except OSError:
        tops = []
    for e in tops:
        d = Path(e.path)
        n = count(d, True)
        pr = jsonl(d / "purl.prg.jsonl")
        rs = real / "_run" / f"{e.name}.summary.json"
        if pr:
            how, o = "purl", purl_origin(pr)
        elif rs.is_file():
            try:
                j = json.load(open(rs))
                how, o = "purl", f"purl {j.get('src', e.name)} {j.get('query', '')}".strip()
            except (OSError, ValueError):
                how, o = "purl", f"purl {e.name} (_run summary unreadable)"
        elif e.name in man and man[e.name].get("method"):
            how, o = man[e.name]["method"], str(man[e.name].get("src", ""))
        elif d.is_symlink():
            t = d.resolve()
            how, o = "cache", f"cache {t.name} <- {t}"
        else:
            how, o = "local", str(d.resolve())
        rows.append({"dir": e.name + "/", "how": how, "origin": o, "files": n})
    runs = []
    if len(sys.argv) > 2 and os.path.isfile(sys.argv[2]):
        for line in open(sys.argv[2], encoding="utf-8", errors="replace"):
            p = line.rstrip("\n").split("\t", 1)
            if p[0]:
                runs.append({"how": p[0], "origin": p[1] if len(p) > 1 else ""})
    json.dump({"source": str(src), "alias": alias, "rows": rows, "runs": runs}, sys.stdout, ensure_ascii=False)
    sys.stdout.write("\n")


if __name__ == "__main__":
    main()
