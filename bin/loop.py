#!/usr/bin/env python3
"""Plan 34 Phase A: the E2E practice loop with the student (owner Feishu 2027-01-02T04:03Z / 06:06Z).

    python3 bin/loop.py seen <user>              # every bank item id she has already met (scorebook + earlier sheets)
    python3 bin/loop.py next <user> [--n 2]      # next sheet spec: unseen bank items on her top-lost points
                                                 #   -> data/loop/<user>/<sheet>.json (items, points, rubric source)
    python3 bin/loop.py out <user> [<sheet>]     # render the sheet (latest spec by default) through paperout.test:
                                                 #   lab/play/mark/<sheet>.practice.{html,pdf,manifest.json}

in / e2e follow (plan 34 A.4-A.5).  Reuses scorebook.py (lost points, names, CLASSES) and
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


def candidates(sub, kid, skip):
    """bank items on this knowledge point she has not seen: Beijing gaokao first, then district mocks, newest first"""
    rows = [r for f in sorted((sb.KB / sub / "items").glob("*.jsonl")) for r in sb.jl(f)
            if kid in r.get("knowledge", []) and r["id"] not in skip]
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


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("cmd", choices=["seen", "next", "out"])
    ap.add_argument("user")
    ap.add_argument("sheet", nargs="?")
    ap.add_argument("--n", type=int, default=2, help="items per top-lost point")
    ap.add_argument("--dry", action="store_true", help="next: print, do not write the sheet spec")
    a = ap.parse_args()
    if a.cmd == "seen":
        s = seen(a.user)
        print(f"{a.user}: {len(s)} bank items seen")
        for i in sorted(s):
            print(" ", i)
        return 0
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
