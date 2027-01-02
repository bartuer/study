#!/usr/bin/env python3
"""Plan 34 Phase A: the E2E practice loop with the student (owner Feishu 2027-01-02T04:03Z / 06:06Z).

    python3 bin/loop.py seen <user>              # every bank item id she has already met (scorebook + earlier sheets)
    python3 bin/loop.py next <user> [--n 2]      # next sheet spec: unseen bank items on her top-lost points
                                                 #   -> data/loop/<user>/<sheet>.json (items, points, rubric source)
    python3 bin/loop.py out <user> [<sheet>]     # render the sheet (latest spec by default) through paperout.test:
                                                 #   lab/play/mark/<sheet>.practice.{html,pdf,manifest.json}

    python3 bin/loop.py in <user> <sheet> ANSWERS.json   # answers {code|item: text} (confirmed reads) -> grade.py per
                                                 #   item -> scorebook rows (set = sheet) -> next sheet spec
    python3 bin/loop.py e2e <user> --synthetic   # A.5: known-score answers from the official keys (full / drop one
                                                 #   point / one point) through in(); agreement table, nothing kept  Reuses scorebook.py (lost points, names, CLASSES) and
the kb items; stdlib only, read-only on kb.
"""
import argparse
import collections
import glob
import json
import re
import sys
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "bin"))
import scorebook as sb  # noqa: E402

LOOP = ROOT / "data/loop"
ID = re.compile(r"\b(?:chinese|english|math|physics|chemtry|biology)\.[a-z0-9-]+\.\d{4}\.q[\d.]+\b")


def seen(user):
    """bank ids she has met: scorebook rows (field bank) + every item id printed on an earlier practice sheet + loop
    sheets already sent.  The practice sheets count as seen even if she never returned them (they were handed out)."""
    s = {r["bank"] for r in sb.jl(sb.SB / f"{user}.jsonl") if r.get("bank")}
    for f in glob.glob(str(ROOT / "lab/play/mark/*.practice.html")):
        s |= set(ID.findall(Path(f).read_text(encoding="utf-8")))
    for f in glob.glob(str(LOOP / user / "*.json")):
        s |= {i["id"] for i in json.load(open(f, encoding="utf-8"))["items"]}
    return s


def lost_points(user):
    lost = collections.Counter()
    for r in sb.jl(sb.SB / f"{user}.jsonl"):
        for k in r["knowledge"]:
            lost[k] += (r["max"] - r["score"]) / len(r["knowledge"])
    return +lost


_GRADABLE = None


def gradable(r):
    """an item the loop can mark: a choice item with a one-letter key (exact match), or an open item with a usable gold
    rubric (MEASURED 2027-01-02 on the first e2e: 2023 q11.1/q11.2 gold rows are "no score on the item", 2019 q12 has no
    gold row -- picking them gives a sheet nobody can mark)"""
    global _GRADABLE
    if _GRADABLE is None:
        _GRADABLE = {g["item"] for f in glob.glob(str(ROOT / "kb/*/rubrics/**/gold.jsonl"), recursive=True)
                     for g in sb.jl(f) if g.get("points")}
    if r.get("type") == "choice":
        return bool(re.fullmatch(r"[A-G]", (r.get("answer") or "").strip()))
    return r["id"] in _GRADABLE


def candidates(sub, kid, skip):
    """gradable bank items on this knowledge point she has not seen: Beijing gaokao first, then mocks, newest first"""
    rows = [r for f in sorted((sb.KB / sub / "items").glob("*.jsonl")) for r in sb.jl(f)
            if kid in r.get("knowledge", []) and r["id"] not in skip and gradable(r)]
    rows.sort(key=lambda r: (0 if ".bjgk." in r["id"] else 1, -(r.get("year") or 0), r["id"]))
    return rows


def next_sheet(user, n=2, top=3, write=True):
    skip, lost = seen(user), lost_points(user)
    if not lost:
        print(f"no lost points for {user}")
        return None
    sub = sb.subject(next(iter(lost)))
    nm = sb.names(sub)
    items, taken = [], set()
    for k, v in lost.most_common(top):
        for r in candidates(sub, k, skip | taken)[:n]:
            taken.add(r["id"])
            items.append({"id": r["id"], "point": k, "point_name": nm.get(k, "?"), "lost": round(v, 1),
                          "rubric": "official" if (r.get("answer") or "").strip() else "panel"})
    sheet = {"user": user, "sheet": time.strftime("L%Y%m%d-%H%M", time.gmtime()), "created": time.strftime(
        "%Y-%m-%dT%H:%MZ", time.gmtime()), "seen_excluded": len(skip), "items": items}
    if write and items:
        d = LOOP / user
        d.mkdir(parents=True, exist_ok=True)
        (d / f"{sheet['sheet']}.json").write_text(json.dumps(sheet, ensure_ascii=False, indent=1), encoding="utf-8")
    return sheet


def latest(user):
    fs = sorted((LOOP / user).glob("L*.json"))
    return fs[-1].stem if fs else None


def out(user, sheet=None):
    """A.3: the picked items -> paperout's sheet (question codes, passages, answer space, keys at the end, PDF).  The
    loop sheet id is the paperout set name, so lookup / handgrade map a photo back to the spec."""
    import paperout
    sheet = sheet or latest(user)
    if not sheet:
        print(f"no sheet spec for {user}: run next first")
        return 1
    spec = json.load(open(LOOP / user / f"{sheet}.json", encoding="utf-8"))
    rc = paperout.test(user, sheet, [i["id"] for i in spec["items"]])
    spec["out"] = {"pdf": f"lab/play/mark/{sheet}.practice.pdf", "at": time.strftime("%Y-%m-%dT%H:%MZ", time.gmtime())}
    (LOOP / user / f"{sheet}.json").write_text(json.dumps(spec, ensure_ascii=False, indent=1), encoding="utf-8")
    return rc


def bank_item(item_id):
    return next((r for f in sorted((sb.KB / item_id.split(".")[0] / "items").glob("*.jsonl")) for r in sb.jl(f)
                 if r["id"] == item_id), {})


def grade_item(item_id, answer):
    """choice items: exact letter match against the bank key (as handgrade.py grade); everything else through grade.py,
    the one grader entry point (profiles, exact-match types, gold vs panel rubric), which prints JSON"""
    it = bank_item(item_id)
    if it.get("type") == "choice":
        k, mx = (it.get("answer") or "").strip(), float(it.get("score") or 3)
        got = mx if re.sub(r"\s", "", answer).upper()[:1] == k else 0.0
        return {"score": got, "total": mx, "profile": "choice", "rubric": "key", "provisional": False,
                "points": [{"id": "key", "pts": mx, "score": got, "why": f"key {k}"}]}
    import subprocess
    r = subprocess.run([sys.executable, str(ROOT / "bin/grade.py"), item_id, answer], capture_output=True, text=True,
                       timeout=600, env=dict(__import__("os").environ, GRADE_WORKTREE="1"))
    try:
        return json.loads(r.stdout)
    except ValueError:
        return {"error": (r.stderr or r.stdout).strip()[-300:]}


def grade_sheet(user, sheet, answers, write=True):
    """A.4: every answered item of the sheet -> grade.py -> a scorebook row; unanswered items are skipped (not zero)"""
    spec = json.load(open(LOOP / user / f"{sheet}.json", encoding="utf-8"))
    man = {}
    mf = ROOT / f"lab/play/mark/{sheet}.practice.manifest.json"
    if mf.exists():
        man = {m["code"]: m["item"] for m in json.load(open(mf, encoding="utf-8"))["items"]}
    rows = []
    for key, ans in answers.items():
        item = man.get(key, key)
        it = next((i for i in spec["items"] if i["id"] == item), None)
        if it is None or not str(ans).strip():
            continue
        g = grade_item(item, str(ans))
        if "error" in g:
            rows.append({"set": sheet, "item": item, "error": g["error"]})
            continue
        lost = [p for p in g.get("points", []) if p["score"] < p["pts"]]
        rows.append({"set": sheet, "item": item, "bank": item, "kind": "choice" if g["profile"] == "choice" else "open", "score": g["score"], "max": g["total"],
                     "picked": str(ans)[:400], "knowledge": [it["point"]], "methods": [],
                     "rubric": g.get("rubric"), "profile": g.get("profile"), "provisional": g.get("provisional"),
                     "lost_points": [{"id": p["id"], "why": p.get("why", "")[:200]} for p in lost],
                     "source": f"loop sheet {sheet}", "ts": time.strftime("%Y-%m-%dT%H:%MZ", time.gmtime())})
    if write:
        with open(sb.SB / f"{user}.jsonl", "a", encoding="utf-8") as fh:
            for r in rows:
                if "error" not in r:
                    fh.write(json.dumps(r, ensure_ascii=False) + "\n")
    return rows


def gold_rubric(item):
    """the official (gold) rubric of a bank item, from whichever profile directory holds it"""
    for f in sorted(glob.glob(str(ROOT / "kb/*/rubrics/**/gold.jsonl"), recursive=True)):
        for r in sb.jl(f):
            if r.get("item") == item:
                return r
    return None


def synthetic(item):
    """known-score answers built from the official rubric points (as bin/rubricprobe.py variants): full key, drop the
    first point, keep only the first point -- the true score is the sum of the kept points"""
    it = bank_item(item)
    if it.get("type") == "choice":
        k = (it.get("answer") or "").strip()
        wrong = next(c for c in "ABCD" if c != k)
        return [("key", k, float(it.get("score") or 3)), ("wrong", wrong, 0)]
    g = gold_rubric(item)
    if not g or not g.get("points"):
        return []
    pts = g["points"]
    keep = {"full": list(range(len(pts))), "drop1": list(range(1, len(pts))), "only1": [0]}
    return [(v, "".join(pts[i]["text"].rstrip("。") + "。" for i in ix), sum(pts[i]["pts"] for i in ix))
            for v, ix in keep.items() if ix]


def e2e(user, n=2):
    """A.5: pick (next) -> sheet (out) -> known-score answers -> grade_sheet (no scorebook write) -> agreement.  The
    synthetic sheet and its spec are removed at the end so nothing counts as seen."""
    sh = next_sheet(user, n)
    if not sh:
        return 1
    steps = {"next": bool(sh["items"])}
    try:
        steps["out"] = out(user, sh["sheet"]) == 0
        rows, tab = [], []
        for it in sh["items"]:
            for v, ans, true in synthetic(it["id"]):
                r = grade_sheet(user, sh["sheet"], {it["id"]: ans}, write=False)
                if r and "error" not in r[0]:
                    tab.append((it["id"], v, true, r[0]["score"], r[0]["profile"], r[0]["rubric"]))
                else:
                    tab.append((it["id"], v, true, None, None, (r[0]["error"][:60] if r else "no rubric")))
        steps["in"] = any(t[3] is not None for t in tab)
        ok = [t for t in tab if t[3] is not None and abs(t[3] - t[2]) <= 1]
        graded = [t for t in tab if t[3] is not None]
        print("step  " + "  ".join(f"{k}={'ok' if v else 'FAIL'}" for k, v in steps.items()))
        for t in tab:
            print(f"  {t[0]:28s} {t[1]:6s} true {t[2]:g}  got {'-' if t[3] is None else format(t[3], 'g')}  {t[4] or ''} {t[5] or ''}")
        pct = 100 * len(ok) / len(graded) if graded else 0
        print(f"within 1 point: {len(ok)}/{len(graded)} = {pct:.1f} %  (gate >= 90 %)")
        return 0 if all(steps.values()) and pct >= 90 else 1
    finally:
        for f in [LOOP / user / f"{sh['sheet']}.json", *glob.glob(str(ROOT / f"lab/play/mark/{sh['sheet']}.practice.*"))]:
            Path(f).unlink(missing_ok=True)


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("cmd", choices=["seen", "next", "out", "in", "e2e"])
    ap.add_argument("user")
    ap.add_argument("sheet", nargs="?")
    ap.add_argument("answers", nargs="?")
    ap.add_argument("--synthetic", action="store_true")
    ap.add_argument("--n", type=int, default=2, help="items per top-lost point")
    ap.add_argument("--dry", action="store_true", help="next: print, do not write the sheet spec")
    a = ap.parse_args()
    if a.cmd == "seen":
        s = seen(a.user)
        print(f"{a.user}: {len(s)} bank items seen")
        for i in sorted(s):
            print(" ", i)
        return 0
    if a.cmd == "in":
        rows = grade_sheet(a.user, a.sheet, json.load(open(a.answers, encoding="utf-8")))
        for r in rows:
            print(f"  {r['item']:28s} " + (f"{r['score']:g}/{r['max']:g} {r['profile']} rubric={r['rubric']}" if "error" not in r
                                           else "ERROR " + r["error"][:80]))
        nx = next_sheet(a.user, a.n)
        print(f"next sheet: {nx['sheet'] if nx else '-'}")
        return 0
    if a.cmd == "e2e":
        return e2e(a.user, a.n)
    if a.cmd == "out":
        return out(a.user, a.sheet)
    sh = next_sheet(a.user, a.n, write=not a.dry)
    if not sh:
        return 1
    print(f"{sh['sheet']}  ({sh['seen_excluded']} seen items excluded){'  [dry]' if a.dry else ''}")
    for i in sh["items"]:
        print(f"  {i['id']:28s} {i['point']}  {i['point_name']}  lost {i['lost']}  rubric={i['rubric']}")
    return 0 if sh["items"] else 1


if __name__ == "__main__":
    sys.exit(main())
