#!/usr/bin/env python3
"""guwen_lib: batch 1 of the classical library (owner Feishu 2026-12-28T09:35Z, translated: "use open-source corpora; first
download the first batch of texts"; 09:36Z "after genre, era and author are fixed, expand the library") -- plan 20 A.2.

    guwen_lib.py build    # data/guwen_range.tsv (39 prose works + 30 poets) -> data/guwen/lib/<kind>/<work>.jsonl from the
                          # local open corpora (Classical-Modern original-text + bilingual folders, chinese-poetry); one row per
                          # piece {id, kind, era, genre, author, work, title, text, chars, modern (translation when the corpus has
                          # it), corpus}; plus data/guwen/lib/index.tsv = found / missing per range row (no fetching here)
    guwen_lib.py report   # the index table

The texts stay local (data/guwen is gitignored); only the index and this script are committed."""
import csv, glob, json, re, sys
from collections import defaultdict
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
G = ROOT / "data/guwen"
LIB = G / "lib"
# range work name -> Classical-Modern book directories (the range uses compound names "A / B")
CM_ALIAS = {"新书 / 汉书·贾谊传": ["贾谊新书", "汉书"], "说苑 / 新序": ["说苑", "新序"], "传习录 / 王文成公全书": ["传习录"],
            "东坡志林 / 东坡全集": ["东坡志林"], "柳河东集 (非国语、封建论)": ["柳河东集", "柳宗元集"], "韩昌黎集": ["韩昌黎集", "韩愈集"],
            "读通鉴论": ["读通鉴论"], "资治通鉴": ["资治通鉴"], "楚辞": []}


def cm_books():
    return {p.name for p in (G / "cm/古文原文").iterdir() if p.is_dir()}


def cm_pieces(book):
    """(title, text, modern) for every piece of a Classical-Modern book; bilingual data supplies the modern translation"""
    out = {}
    for f in sorted(glob.glob(str(G / f"cm/古文原文/{book}/**/text.txt"), recursive=True)):
        rel = Path(f).parent.relative_to(G / f"cm/古文原文/{book}")
        out[str(rel)] = [str(rel), Path(f).read_text(encoding="utf-8").strip(), ""]
    for d in sorted(glob.glob(str(G / f"cm/双语数据/{book}/**/source.txt"), recursive=True)):
        rel = str(Path(d).parent.relative_to(G / f"cm/双语数据/{book}"))
        tgt = Path(d).with_name("target.txt")
        mod = tgt.read_text(encoding="utf-8").strip() if tgt.exists() else ""
        if rel in out:
            out[rel][2] = mod
        else:
            out[rel] = [rel, Path(d).read_text(encoding="utf-8").replace("\n", "").strip(), mod]
    return list(out.values())


def poet_pieces(poet):
    sys.path.insert(0, str(ROOT / "bin"))
    import poets
    global _P
    if "_P" not in globals():
        _P = poets.corpus()
    return [(t, x, "", k) for t, x, _, k in _P.get(poet, [])]


def chuci():
    d = json.loads((G / "cp/楚辞/chuci.json").read_text(encoding="utf-8"))
    return [(f'{p.get("section", "")} {p.get("title", "")}'.strip(), "".join(p.get("content") or []), "") for p in d]


def build():
    rows = list(csv.DictReader(open(ROOT / "data/guwen_range.tsv", encoding="utf-8"), delimiter="\t"))
    books = cm_books()
    LIB.mkdir(parents=True, exist_ok=True)
    idx = []
    for r in rows:
        kind, work, author = r["kind"], (r.get("work") or "").strip(), r["author"].strip()
        pieces, src = [], ""
        if kind == "poetry":
            pieces = [(t, x, m) for t, x, m, k in poet_pieces(author)]; src = "chinese-poetry"
            name = author
        else:
            name = work
            if work == "楚辞":
                pieces, src = chuci(), "chinese-poetry/楚辞"
            else:
                cands = CM_ALIAS.get(work) or [w.strip() for w in re.split(r"/", work)]
                for b in cands:
                    b = re.sub(r"\s*\(.*\)$", "", b).strip()
                    if b in books:
                        pieces += cm_pieces(b); src = (src + "+" if src else "") + "Classical-Modern/" + b
        out = LIB / kind / f"{re.sub(r'[ /()（）]+', '_', name).strip('_')}.jsonl"
        out.parent.mkdir(parents=True, exist_ok=True)
        n = chars = mod = 0
        with out.open("w", encoding="utf-8") as f:
            for i, (t, x, m) in enumerate(pieces):
                if not x:
                    continue
                n += 1; chars += len(x); mod += bool(m)
                f.write(json.dumps({"id": f"{kind}.{name}.{i}", "kind": kind, "era": r.get("era"), "genre": r.get("genre"),
                                    "author": author, "work": work, "title": t, "text": x, "chars": len(x), "modern": m,
                                    "corpus": src}, ensure_ascii=False) + "\n")
        if not n:
            out.unlink()
        idx.append({"kind": kind, "era": r.get("era"), "genre": r.get("genre"), "author": author, "work": work,
                    "status": "found" if n else "missing", "pieces": n, "chars": chars, "with_modern": mod, "source": src or "-",
                    "file": str(out.relative_to(ROOT)) if n else "-"})
    with open(LIB / "index.tsv", "w", encoding="utf-8") as f:
        f.write("\t".join(idx[0]) + "\n" + "".join("\t".join(str(v) for v in x.values()) + "\n" for x in idx))
    import shutil
    shutil.copy(LIB / "index.tsv", ROOT / "data/guwen_lib.index.tsv")      # the committed copy
    s = lambda k: [x for x in idx if x["kind"] == k]
    print(json.dumps({k: {"rows": len(s(k)), "found": sum(x["status"] == "found" for x in s(k)),
                          "pieces": sum(x["pieces"] for x in s(k)), "chars": sum(x["chars"] for x in s(k)),
                          "with_modern": sum(x["with_modern"] for x in s(k)),
                          "missing": [x["work"] or x["author"] for x in s(k) if x["status"] == "missing"]}
                      for k in ("prose", "poetry")}, ensure_ascii=False, indent=1))


if __name__ == "__main__":
    if (sys.argv[1:] or ["report"])[0] == "build":
        build()
    else:
        print((ROOT / "data/guwen_lib.index.tsv").read_text(encoding="utf-8"))
