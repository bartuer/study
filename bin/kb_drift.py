#!/usr/bin/env python3
"""kb_drift -- plan 15: how the real Beijing gaokao papers change along the timeline.

    python3 bin/kb_drift.py profile math    # A.1 -> kb/math/drift/profiles.jsonl (one row per real paper)
    python3 bin/kb_drift.py diff math       # A.2 -> kb/math/drift/diffs.jsonl (adjacent science-line pairs + li/wen
                                            #       pairs of the same year) + lab/drift.html (the year-pair table)

Reads kb/<subject>/items/bjgk-*.jsonl, steps.jsonl, knowledge.jsonl, methods.jsonl, sources.jsonl (read-only; plans
06-11 own them).  Writes only kb/<subject>/drift/ and lab/drift.html.

Definitions (the plan's MEASURED table is reproduced with them, to 2 decimals):
  knowledge L3   an item's E.2 knowledge tags cut to the tree's level 3 (math.K.a.b.c; a tag already at level 1/2 is
                 kept as is).  "leaf" = the tag itself.
  methods        the method ids of solution 0 of every item (steps.jsonl, latest row per item), as written by the
                 step split (not folded through methods.jsonl same_as -- the MEASURED table uses the raw ids; the
                 folded Jaccard is also stored as method_canon_jaccard).
  shares         score-weighted: each item's score split equally over its tags (knowledge) or over its solution-0
                 steps (methods); a paper's shares sum to 1.  "weighted overlap" = sum over keys of min(shareA, shareB)
                 (1 = identical mix, 0 = disjoint).
  line           li (science, 2016-2019), wen (liberal arts, 2016-2019), unified (2020+).  The science line is
                 li 2016-2019 then unified 2020-.
  era            2016-2019 "national exam syllabus (old curriculum)"; 2020+ "curriculum standard 2017/2020 rev." --
                 recorded from the paper header (li / wen / unified) and math/syllabi.jsonl (moe-dagang discontinued
                 after 2019); a pair that crosses the boundary carries era_boundary = true."""
import ast
import html
import json
import os
import sys
from collections import Counter, defaultdict
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
KB = Path(os.environ.get("KB_DIR") or ROOT / "kb")


def jl(p):
    p = Path(p)
    return [json.loads(l) for l in p.read_text(encoding="utf-8").splitlines() if l.strip()] if p.exists() else []


def _list(v):
    if isinstance(v, str):
        try:
            v = ast.literal_eval(v)
        except (ValueError, SyntaxError):
            v = [v]
    return list(v or [])


def l3(k):
    return ".".join(k.split(".")[:4])


def line_of(src):
    p = src.split("-")
    return p[2] if len(p) > 2 else "unified"


def year_of(src):
    return int(src.split("-")[1])


def era_of(year):
    return "national-syllabus-old-curriculum" if year <= 2019 else "curriculum-standard-2017-2020"


def papers(subject):
    P = defaultdict(list)
    for f in sorted((KB / subject / "items").glob("bjgk-*.jsonl")):
        for x in jl(f):
            P[x["source"]].append(x)
    return dict(sorted(P.items(), key=lambda kv: (year_of(kv[0]), line_of(kv[0]))))


def _steps(subject):
    S = {}
    for r in jl(KB / subject / "steps.jsonl"):
        S[r["item"]] = r
    return S


def _qnum(iid):
    return int(iid.split(".")[3][1:])


def _shares(c):
    t = sum(c.values()) or 1.0
    return {k: round(v / t, 5) for k, v in sorted(c.items(), key=lambda kv: -kv[1])}


def profile(subject):
    P = papers(subject); S = _steps(subject)
    canon = {r["id"]: r.get("same_as", r["id"]) for r in jl(KB / subject / "methods.jsonl")}
    src_title = {r["id"]: r.get("title") for r in jl(KB / subject / "sources.jsonl")}
    out = []
    for src, its in P.items():
        kl, k3, mm = Counter(), Counter(), Counter()
        pos = defaultdict(list); tm = Counter(); ts = Counter(); nsteps = 0; with_steps = 0
        nq = max(_qnum(x["id"]) for x in its)
        for x in its:
            sc = float(x.get("score") or 0)
            tags = _list(x.get("knowledge"))
            for k in tags:
                kl[k] += sc / len(tags); k3[l3(k)] += sc / len(tags)
                pos[l3(k)].append(_qnum(x["id"]))
            tm[x.get("type")] += 1; ts[x.get("type")] += sc
            r = S.get(x["id"])
            st = (r or {}).get("solutions", [{}])[0].get("steps", []) if r else []
            if st:
                with_steps += 1; nsteps += len(st)
                for s in st:
                    mm[s["method"]] += sc / len(st)
        y = year_of(src)
        out.append({
            "paper": src, "subject": subject, "year": y, "line": line_of(src), "era": era_of(y),
            "era_src": "paper header (li/wen/unified) + syllabi.jsonl moe-dagang discontinued after 2019",
            "title": src_title.get(src), "items": len(its), "questions": nq, "score": round(sum(float(x.get("score") or 0) for x in its), 2),
            "items_with_steps": with_steps, "steps": nsteps,
            "type_count": dict(tm), "type_score": {k: round(v, 2) for k, v in ts.items()},
            "knowledge_l3": sorted(k3), "knowledge_leaf": sorted(kl), "methods": sorted(mm),
            "methods_canon": sorted({canon.get(m, m) for m in mm}),
            "knowledge_l3_share": _shares(k3), "knowledge_leaf_share": _shares(kl), "method_share": _shares(mm),
            "position_l3": {k: sorted(set(v)) for k, v in sorted(pos.items())},
            "position_l3_mean": {k: round(sum(v) / len(v) / nq, 3) for k, v in sorted(pos.items())},
        })
    d = KB / subject / "drift"; d.mkdir(exist_ok=True)
    (d / "profiles.jsonl").write_text("".join(json.dumps(r, ensure_ascii=False) + "\n" for r in out), encoding="utf-8")
    print(f"A.1 {subject}: {len(out)} profiles -> {(d / 'profiles.jsonl').relative_to(KB.parent)}")
    print(f"  {'paper':<16}{'line':<9}{'era':<6}{'items':>6}{'score':>8}{'L3':>5}{'leaf':>6}{'meth':>6}  types")
    for r in out:
        print(f"  {r['paper']:<16}{r['line']:<9}{r['year'] <= 2019 and 'old' or 'new':<6}{r['items']:>6}{r['score']:>8}"
              f"{len(r['knowledge_l3']):>5}{len(r['knowledge_leaf']):>6}{len(r['methods']):>6}  {r['type_count']}")
    return 0


def _j(a, b):
    a, b = set(a), set(b)
    return round(len(a & b) / len(a | b), 4) if a | b else None


def _w(a, b):
    return round(sum(min(a.get(k, 0), b.get(k, 0)) for k in set(a) | set(b)), 4)


def _pairs(prof):
    by = {r["paper"]: r for r in prof}
    sci = sorted([r for r in prof if r["line"] in ("li", "unified")], key=lambda r: r["year"])
    out = [("science", a["paper"], b["paper"]) for a, b in zip(sci, sci[1:])]
    for y in sorted({r["year"] for r in prof}):
        li, wen = f"bjgk-{y}-li", f"bjgk-{y}-wen"
        if li in by and wen in by:
            out.append(("li-wen", li, wen))
    return out, by


def diff(subject):
    prof = jl(KB / subject / "drift" / "profiles.jsonl")
    if not prof:
        profile(subject); prof = jl(KB / subject / "drift" / "profiles.jsonl")
    K = {r["id"]: r for r in jl(KB / subject / "knowledge.jsonl")}
    M = {r["id"]: r for r in jl(KB / subject / "methods.jsonl")}
    pairs, by = _pairs(prof)
    out = []
    for kind, a_, b_ in pairs:
        a, b = by[a_], by[b_]
        shift = {k: round(b["position_l3_mean"][k] - a["position_l3_mean"][k], 3)
                 for k in set(a["position_l3_mean"]) & set(b["position_l3_mean"])}
        big = sorted(shift.items(), key=lambda kv: -abs(kv[1]))[:5]
        tA = {k: v / a["score"] for k, v in a["type_score"].items()}; tB = {k: v / b["score"] for k, v in b["type_score"].items()}
        out.append({
            "kind": kind, "a": a_, "b": b_, "year_a": a["year"], "year_b": b["year"], "line_a": a["line"], "line_b": b["line"],
            "era_boundary": a["era"] != b["era"],
            "knowledge_l3_jaccard": _j(a["knowledge_l3"], b["knowledge_l3"]),
            "knowledge_leaf_jaccard": _j(a["knowledge_leaf"], b["knowledge_leaf"]),
            "method_jaccard": _j(a["methods"], b["methods"]),
            "method_canon_jaccard": _j(a["methods_canon"], b["methods_canon"]),
            "knowledge_l3_weighted": _w(a["knowledge_l3_share"], b["knowledge_l3_share"]),
            "knowledge_leaf_weighted": _w(a["knowledge_leaf_share"], b["knowledge_leaf_share"]),
            "method_weighted": _w(a["method_share"], b["method_share"]),
            "l3_enter": sorted(set(b["knowledge_l3"]) - set(a["knowledge_l3"])),
            "l3_leave": sorted(set(a["knowledge_l3"]) - set(b["knowledge_l3"])),
            "leaf_enter": sorted(set(b["knowledge_leaf"]) - set(a["knowledge_leaf"])),
            "leaf_leave": sorted(set(a["knowledge_leaf"]) - set(b["knowledge_leaf"])),
            "method_enter": sorted(set(b["methods"]) - set(a["methods"])),
            "method_leave": sorted(set(a["methods"]) - set(b["methods"])),
            "type_score_share_delta": {k: round(tB.get(k, 0) - tA.get(k, 0), 4) for k in sorted(set(tA) | set(tB))},
            "position_shift_top": [{"l3": k, "delta": v} for k, v in big],
        })
    d = KB / subject / "drift"
    (d / "diffs.jsonl").write_text("".join(json.dumps(r, ensure_ascii=False) + "\n" for r in out), encoding="utf-8")
    nsci = sum(r["kind"] == "science" for r in out); nlw = sum(r["kind"] == "li-wen" for r in out)
    print(f"A.2 {subject}: {nsci} science-line pairs + {nlw} li/wen pairs -> {(d / 'diffs.jsonl').relative_to(KB.parent)}")
    print(f"  {'pair':<22}{'era':<5}{'K L3':>6}{'K leaf':>8}{'method':>8}{'m canon':>9}{'K L3 w':>8}{'meth w':>8}  +L3 -L3 +meth -meth")
    for r in out:
        nm = f"{r['a'][5:]}-{r['b'][5:]}"
        print(f"  {nm:<22}{'|' if r['era_boundary'] else '':<5}{r['knowledge_l3_jaccard']:>6.2f}{r['knowledge_leaf_jaccard']:>8.2f}"
              f"{r['method_jaccard']:>8.2f}{r['method_canon_jaccard']:>9.2f}{r['knowledge_l3_weighted']:>8.2f}{r['method_weighted']:>8.2f}"
              f"  {len(r['l3_enter']):>3} {len(r['l3_leave']):>3} {len(r['method_enter']):>5} {len(r['method_leave']):>5}")
    errs = check(subject, prof, out)
    page(subject, prof, out, K, M)
    print(f"  schema: {errs} error(s); page lab/drift.html")
    return 1 if errs else 0


PROF_REQ = {"paper": str, "year": int, "line": str, "era": str, "items": int, "score": float, "knowledge_l3": list,
            "knowledge_leaf": list, "methods": list, "knowledge_l3_share": dict, "method_share": dict, "type_count": dict}
DIFF_REQ = {"kind": str, "a": str, "b": str, "era_boundary": bool, "knowledge_l3_jaccard": float, "method_jaccard": float,
            "knowledge_l3_weighted": float, "method_weighted": float, "l3_enter": list, "l3_leave": list,
            "method_enter": list, "method_leave": list}


def check(subject, prof, diffs):
    n = 0
    for rows, req in ((prof, PROF_REQ), (diffs, DIFF_REQ)):
        for r in rows:
            for k, t in req.items():
                v = r.get(k)
                if v is None or not (isinstance(v, t) or (t is float and isinstance(v, int) and not isinstance(v, bool))):
                    print(f"  schema: {r.get('paper') or r.get('a')}: {k} missing or not {t.__name__}"); n += 1
    for r in prof:
        for f in ("knowledge_l3_share", "knowledge_leaf_share", "method_share"):
            s = sum(r[f].values())
            if r[f] and abs(s - 1) > 0.01:
                print(f"  schema: {r['paper']}: {f} sums to {s:.3f}"); n += 1
    return n


def page(subject, prof, diffs, K, M):
    T = json.loads((ROOT / "data" / "drift.zh.json").read_text(encoding="utf-8"))   # user-facing strings live in data/

    def kn(k):
        return html.escape(K.get(k, {}).get("name") or k)

    def mn(m):
        return html.escape(M.get(m, {}).get("name") or m)

    def tag(ids, f, cls):
        return " ".join(f'<span class="{cls}">{f(i)}</span>' for i in ids) or "-"
    rows = ""
    for r in diffs:
        nm = f"{r['a'][5:]} → {r['b'][5:]}"
        rows += (f'<tr class="{r["kind"]}{" era" if r["era_boundary"] else ""}"><td>{html.escape(nm)}</td>'
                 f'<td>{r["knowledge_l3_jaccard"]:.2f}</td><td>{r["knowledge_leaf_jaccard"]:.2f}</td><td>{r["method_jaccard"]:.2f}</td>'
                 f'<td>{r["knowledge_l3_weighted"]:.2f}</td><td>{r["method_weighted"]:.2f}</td></tr>')
    det = ""
    for r in diffs:
        nm = f"{r['a'][5:]} → {r['b'][5:]}"
        det += (f'<details><summary>{html.escape(nm)}{T["boundary"] if r["era_boundary"] else ""}</summary>'
                f'<p><b>{T["l3_enter"]}</b> {tag(r["l3_enter"], kn, "in")}</p><p><b>{T["l3_leave"]}</b> {tag(r["l3_leave"], kn, "out")}</p>'
                f'<p><b>{T["m_enter"]}</b> {tag(r["method_enter"], mn, "in")}</p><p><b>{T["m_leave"]}</b> {tag(r["method_leave"], mn, "out")}</p></details>')
    prow = "".join(f'<tr><td>{p["paper"][5:]}</td><td>{T["line"][p["line"]]}</td><td>{p["items"]}</td><td>{p["score"]:g}</td>'
                   f'<td>{len(p["knowledge_l3"])}</td><td>{len(p["knowledge_leaf"])}</td><td>{len(p["methods"])}</td></tr>' for p in prof)
    (ROOT / "lab" / "drift.html").write_text(f"""<!doctype html><html lang="zh-CN"><head><meta charset="utf-8">
<meta name="viewport" content="width=device-width,initial-scale=1"><title>{T["title"]}</title>
<meta property="og:title" content="{T["title"]}"><meta property="og:description" content="{T["og"]}">
<style>body{{font:15px/1.6 system-ui,sans-serif;max-width:900px;margin:auto;padding:10px}}h1{{font-size:20px}}h2{{font-size:17px;margin-top:22px}}
.tw{{overflow-x:auto}}table{{border-collapse:collapse;font-size:14px}}td,th{{border:1px solid #ccc;padding:4px 8px;text-align:center;white-space:nowrap}}
th{{background:#f4f4f4}}tr.li-wen td{{background:#fafaf0}}tr.era td{{border-top:3px solid #c33}}.hint{{color:#555;font-size:14px}}
span.in,span.out{{display:inline-block;margin:2px;padding:1px 6px;border-radius:10px;font-size:13px}}span.in{{background:#e6f4ea}}span.out{{background:#fdecea}}
details{{margin:6px 0;border-bottom:1px solid #eee;padding:4px 0}}summary{{cursor:pointer;padding:4px 0}}</style></head><body>
<h1>{T["h1"]}</h1><p class="hint">{T["intro"]}</p>
<h2>{T["h_pairs"]}</h2><div class="tw"><table><tr><th>{T["c_pair"]}</th><th>{T["c_k3"]}</th><th>{T["c_kleaf"]}</th><th>{T["c_m"]}</th><th>{T["c_k3w"]}</th><th>{T["c_mw"]}</th></tr>
{rows}</table></div><p class="hint">{T["legend"]}</p>
<h2>{T["h_detail"]}</h2>{det}
<h2>{T["h_papers"]}</h2><div class="tw"><table><tr><th>{T["c_paper"]}</th><th>{T["c_line"]}</th><th>{T["c_items"]}</th><th>{T["c_score"]}</th><th>{T["c_nk3"]}</th><th>{T["c_nleaf"]}</th><th>{T["c_nm"]}</th></tr>
{prow}</table></div></body></html>""", encoding="utf-8")


if __name__ == "__main__":
    import argparse
    ap = argparse.ArgumentParser()
    ap.add_argument("cmd", choices=["profile", "diff"])
    ap.add_argument("subject")
    a = ap.parse_args()
    sys.exit(profile(a.subject) if a.cmd == "profile" else diff(a.subject))
