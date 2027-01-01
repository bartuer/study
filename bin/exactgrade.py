#!/usr/bin/env python3
"""Plan 23 F.1: exact-match graders for dictation (Chinese) and grammar fill (English).

    python3 bin/exactgrade.py <item_id> "<answer>"        # score JSON
    python3 bin/exactgrade.py probe [dictation|grammar-fill]  # known-score probe over Beijing official items

dictation: the official answer is cut into blocks (circled numbers / newlines) and each block into clauses; a block may
list alternatives ("/", "or"); a clause is right when its normalised text occurs in the normalised student answer.
Normalisation: traditional -> simplified (data/grader/t2s.json), drop punctuation, spaces, numbering and "example:".
A wrong or missing character (homophones included) makes the clause wrong.  Score = total * right / clauses, rounded
down to 0.5.  Items whose key is only an example of an open choice ("example: ...") are flagged open (exact match
cannot grade another valid choice) and left out of READY.
grammar fill: lower case, straight apostrophes, collapsed spaces, outer punctuation dropped; alternatives split on "/"
or " or "; all-or-nothing.
"""
import glob, json, math, re, sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
_M = json.loads((ROOT / "data/grader/t2s.json").read_text(encoding="utf-8"))["map"]
T2S = {_M[i]: _M[i + 1] for i in range(0, len(_M), 2)}
BJ = re.compile(r"^[a-z]+\.(bjgk|hd|xc|cy|dc)[.-]")
CIRC = r"\$?\\textcircled\{\d+\}\$?|[①②③④⑤⑥⑦⑧⑨⑩]\s*\.?|○\s*\d+"
OPEN = re.compile(r"示例|例如|答案不唯一|任选|其一即可")
ALT = re.compile(r"[／/]|或")


def zh_norm(s):
    s = "".join(T2S.get(c, c) for c in s or "")
    s = re.sub(CIRC, "", s)
    return re.sub(r"[^\u4e00-\u9fff]", "", s)


def blocks(ans):
    ans = re.sub(r"[（(]\s*或[：:]?", "／", ans or "")                 # "(or: X)" keeps X as an alternative
    ans = re.sub(r"\n\s*或[：:]?", "／", ans)                           # a line "or: X" continues the block above
    parts = [p for p in re.split(CIRC + r"|\n", ans) if zh_norm(p)]
    out = []
    for p in parts:
        p = re.sub(r"[（(][^）)]*[）)]", "", p)                      # editorial notes in brackets
        alts = [a for a in ALT.split(p) if zh_norm(a)]
        out.append([[zh_norm(c) for c in re.split(r"[\s，,。；;、？?！!：:“”\"']+", a) if zh_norm(c)] for a in alts])
    return [b for b in out if b and b[0]]


def grade_dictation(it, answer):
    bs, a = blocks(it["answer"]), zh_norm(answer)
    n = sum(len(b[0]) for b in bs)
    # a block counts as many clauses as its first form; an alternative form earns the same share of them
    right = sum(max(round(len(b[0]) * sum(c in a for c in alt) / len(alt)) for alt in b) for b in bs)
    total = float(it.get("score") or n)
    score = math.floor(2 * total * right / max(n, 1)) / 2
    return {"item": it["id"], "total": total, "score": score, "clauses": n, "right": right,
            "open": bool(OPEN.search(it["answer"] or ""))}


def en_norm(s):
    s = (s or "").lower().replace("’", "'").replace("‘", "'")
    s = re.sub(r"\s+", " ", s).strip()
    return s.strip(" .,;:!?\"")


def grade_fill(it, answer):
    keys = [en_norm(k) for k in re.split(r"/| or |；|;", it["answer"] or "") if en_norm(k)]
    total = float(it.get("score") or 1)
    ok = en_norm(answer) in keys
    return {"item": it["id"], "total": total, "score": total if ok else 0.0, "keys": keys}


def items(subject, section):
    for f in sorted(glob.glob(str(ROOT / "kb" / subject / "items" / "*.jsonl"))):
        for l in open(f, encoding="utf-8"):
            r = json.loads(l)
            if r.get("section") == section and r.get("answer_src") == "official" and BJ.match(r["id"]) and r.get("answer"):
                yield r


def s2t_one(s):
    inv = {v: k for k, v in T2S.items()}
    return "".join(inv.get(c, c) for c in s)


def probe_dictation():
    rows = []
    for it in items("chinese", "dictation"):
        g = grade_dictation(it, it["answer"])
        if g["open"]:
            rows.append({"item": it["id"], "variant": "open"}); continue
        bs, total, n = blocks(it["answer"]), g["total"], g["clauses"]
        first = [b[0] for b in bs]
        flat = [c for alt in first for c in alt]
        plain = "".join(flat)
        clean = "\n".join(f"{i + 1}. " + "，".join(alt) for i, alt in enumerate(first))   # what a student writes
        cases = {"full": (clean, total),
                 "trad": (s2t_one(clean), total),
                 "nopunct": (plain, total),
                 "spaced": ("  ".join(f"({i + 1}) {c}，" for i, c in enumerate(flat)), total)}
        if n > 1:
            k = len(flat) // 2; c = flat[k]; j = len(c) // 2
            wrong = c[:j] + chr(ord(c[j]) + 1) + c[j + 1:]              # one wrong character (typo / homophone)
            cases["typo1"] = ("，".join(flat[:k] + [wrong] + flat[k + 1:]), math.floor(2 * total * (n - 1) / n) / 2)
            cases["drop1"] = ("，".join(flat[:k] + flat[k + 1:]), math.floor(2 * total * (n - 1) / n) / 2)
        cases["empty"] = ("", 0.0)
        for v, (ans, true) in cases.items():
            rows.append({"item": it["id"], "variant": v, "true": true, "got": grade_dictation(it, ans)["score"]})
    return rows


def probe_fill():
    rows = []
    for it in items("english", "grammar-fill"):
        k = re.split(r"/| or ", it["answer"])[0].strip()
        total = float(it.get("score") or 1)
        cases = {"full": (k, total), "case": (k.upper(), total), "space": (f"  {k} .", total),
                 "curly": (k.replace("'", "’"), total), "wrong": (k + "s" if not k.endswith("s") else k[:-1], 0.0),
                 "empty": ("", 0.0)}
        for v, (ans, true) in cases.items():
            rows.append({"item": it["id"], "variant": v, "true": true, "got": grade_fill(it, ans)["score"]})
    return rows


def report(name, rows):
    ok = [r for r in rows if r["variant"] != "open"]
    items_ = {r["item"] for r in rows}; opens = {r["item"] for r in rows if r["variant"] == "open"}
    ex = sum(r["got"] == r["true"] for r in ok) / max(1, len(ok))
    full = [r for r in ok if r["variant"] == "full"]
    fa = sum(r["got"] == r["true"] for r in full) / max(1, len(full))
    print(f"{name}: items {len(items_)} (open {len(opens)}), probe rows {len(ok)}, exact {ex:.1%}, official answer full {fa:.1%}")
    for v in sorted({r['variant'] for r in ok}):
        rs = [r for r in ok if r["variant"] == v]
        print(f"  {v:8s} n={len(rs):4d} exact {sum(r['got'] == r['true'] for r in rs) / len(rs):6.1%}")
    bad = [r for r in ok if r["got"] != r["true"]][:8]
    for r in bad:
        print("  miss", r)
    return {"items": len(items_), "open": len(opens), "exact": ex, "full": fa}


def main():
    if sys.argv[1:2] == ["probe"]:
        which = sys.argv[2:3] or ["dictation", "grammar-fill"]
        out = {}
        if "dictation" in which:
            out["dictation"] = report("dictation", probe_dictation())
        if "grammar-fill" in which:
            out["grammar-fill"] = report("grammar-fill", probe_fill())
        (ROOT / "data/grader/exact.probe.json").write_text(json.dumps(out, indent=1), encoding="utf-8")
        return
    iid, ans = sys.argv[1], sys.argv[2]
    subj = iid.split(".", 1)[0]
    sec = "dictation" if subj == "chinese" else "grammar-fill"
    it = next(r for r in items(subj, sec) if r["id"] == iid)
    print(json.dumps(grade_dictation(it, ans) if subj == "chinese" else grade_fill(it, ans), ensure_ascii=False))


if __name__ == "__main__":
    main()
