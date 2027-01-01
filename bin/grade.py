#!/usr/bin/env python3
"""Plan 23 Phase A / plan 21 E.4: one grader entry point over the per-type profiles in data/grader/profiles.json.

    python3 bin/grade.py <item_id> "<answer>" [--rubric gold|<tag>]   # per-point score + evidence (JSON)
    python3 bin/grade.py status                                        # one line per profile: Beijing items, official
                                                                        # answers, gold rubrics, probe %, READY/provisional

A profile is data (data/grader/profiles.json) plus its prompts in data/grader/rubric.zh.json; the tools (rubricgold,
rubricgen, poemgrade, rubricprobe) are the shared core and read the profile by name (--profile=<name>).  READY = the
known-score probe on the grader rubric is within 1 point on >= 80 % of answers AND the full official answer scores
within 1 point of full marks on >= 80 % of items (plan 23 G2); otherwise the profile's scores are provisional.
"""
import glob, json, os, re, subprocess, sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
CFG = json.loads((ROOT / "data/grader/profiles.json").read_text(encoding="utf-8"))
P = CFG["profiles"]
BJ = re.compile(r"^[a-z]+\.(bjgk|hd|xc|cy|dc)[.-]")


def _origin_files(subject):
    """{path: text} of kb/<subject>/items/*.jsonl at origin/main -- the shared kb checkout on c16 lags origin (lab/serve.py
    reads the same way); None when git is unavailable, then the working tree is used"""
    kb = ROOT / "kb"
    try:
        ls = subprocess.run(["git", "-C", str(kb), "ls-tree", "--name-only", f"origin/main:{subject}/items"],
                            capture_output=True, text=True, check=True).stdout.split()
        req = "".join(f"origin/main:{subject}/items/{n}\n" for n in ls if n.endswith(".jsonl"))
        out = subprocess.run(["git", "-C", str(kb), "cat-file", "--batch"], input=req.encode(), capture_output=True, check=True).stdout
    except Exception:
        return None
    res, i = {}, 0
    for n in [n for n in ls if n.endswith(".jsonl")]:
        j = out.index(b"\n", i); size = int(out[i:j].split()[2]); res[n] = out[j + 1:j + 1 + size].decode("utf-8"); i = j + 1 + size + 1
    return res


def items(subject):
    src = None if os.environ.get("GRADE_WORKTREE") else _origin_files(subject)
    texts = src.values() if src is not None else (open(f, encoding="utf-8").read() for f in sorted(glob.glob(str(ROOT / "kb" / subject / "items" / "*.jsonl"))))
    for t in texts:
        for line in t.splitlines():
            if line.strip():
                yield json.loads(line)


def member(name, it):
    p = P[name]
    if it.get("type") not in p["types"]:
        return False
    if p.get("kcode") and p["kcode"] not in json.dumps(it.get("knowledge"), ensure_ascii=False):
        return False
    if p.get("section") and it.get("section") != p["section"]:
        return False
    return True


def profile_of(it):
    """kcode profiles first (poetry / classical are cut by knowledge point), then section profiles, then subject-wide"""
    subj = it["id"].split(".", 1)[0]
    order = sorted((n for n in P if P[n]["subject"] == subj), key=lambda n: (not P[n].get("kcode"), not P[n].get("section")))
    return next((n for n in order if member(n, it)), None)


def probe_numbers(name):
    p = P[name]
    if not p.get("probe"):
        return None
    f = ROOT / p["dir"] / p["probe"]
    if not f.exists():
        return None
    rs = [json.loads(l) for l in f.open(encoding="utf-8") if l.strip()]
    rs = [r for r in rs if r.get("gen") is not None]
    full = [r for r in rs if r["variant"] == "full"]
    w = sum(abs(r["gen"] - r["true"]) <= 1 for r in rs) / max(1, len(rs))
    fa = sum(r["gen"] >= r["total"] - 1 for r in full) / max(1, len(full))
    return len(rs), w, fa


def status():
    rule = CFG["_ready_rule"]
    print(f"{'profile':14s} {'beijing':>7s} {'official':>8s} {'gold':>5s} {'probe':>6s} {'full':>6s}  state     plan")
    counted = {}
    for subj in sorted({p["subject"] for p in P.values()}):
        for it in items(subj):
            if not BJ.match(it["id"]):
                continue
            n = profile_of(it)
            if n:
                c = counted.setdefault(n, [0, 0]); c[0] += 1; c[1] += it.get("answer_src") == "official"
    ready = 0
    for n, p in P.items():
        bj, off = counted.get(n, [0, 0])
        gold = 0
        if p.get("dir"):
            g = ROOT / p["dir"] / p["gold"]
            gold = sum(1 for l in g.open(encoding="utf-8") if l.strip() and '"error"' not in l) if g.exists() else 0
        pr = probe_numbers(n)
        if p.get("exact"):
            ex = _exact_probe().get(n)   # plan 23 F.1: bin/exactgrade.py probe -> data/grader/exact.probe.json
            pr = (0, ex["exact"], ex["full"]) if ex else None
            state = "exact-ok" if ex and ex["exact"] >= 0.99 and ex["full"] >= 0.99 else "exact"
        elif pr and pr[1] >= rule["probe_within1"] and pr[2] >= rule["full_answer_within1"]:
            state = "READY"; ready += 1
        elif pr:
            state = "provisional"
        else:
            state = "queued"
        ps = f"{pr[1]:6.1%} {pr[2]:6.1%}" if pr else f"{'-':>6s} {'-':>6s}"
        print(f"{n:14s} {bj:7d} {off:8d} {gold:5d} {ps}  {state:9s} {p.get('plan', '')}")
    print(f"READY {ready} / {sum(not p.get('exact') for p in P.values())} rubric profiles")


def _exact_probe():
    f = ROOT / "data/grader/exact.probe.json"
    return json.loads(f.read_text(encoding="utf-8")) if f.exists() else {}


def grade_one(item_id, answer, rubric=None):
    subj = item_id.split(".", 1)[0]
    it = next((i for i in items(subj) if i["id"] == item_id), None)
    if not it:
        sys.exit(f"no item {item_id}")
    name = profile_of(it)
    p = P.get(name or "", {})
    if p.get("exact"):   # plan 23 F.1: dictation / grammar fill are graded by normalised exact match
        sys.path.insert(0, str(ROOT / "bin"))
        import exactgrade as EG  # noqa: E402
        out = EG.grade_dictation(it, answer) if name == "dictation" else EG.grade_fill(it, answer)
        out.update({"profile": name, "provisional": False})
        print(json.dumps(out, ensure_ascii=False, indent=1))
        return
    if not p.get("grader"):
        sys.exit(f"{item_id}: profile {name} has no grader yet ({p.get('plan', 'not in data/grader/profiles.json')})")
    sys.argv = [sys.argv[0], f"--profile={name}"]   # the core reads the profile at import
    os.environ.setdefault("GRADE_PROMPT", p["grader"].get("grade_prompt", "grade"))
    sys.path.insert(0, str(ROOT / "bin"))
    import poemgrade as PG  # noqa: E402
    tag = rubric or ("gold" if item_id in PG.rubrics("gold") else p["grader"]["rubric"])
    rb = PG.rubrics(tag).get(item_id)
    if not rb:
        sys.exit(f"{item_id}: no {tag} rubric")
    out = PG.grade(it, rb, answer)
    out.update({"profile": name, "rubric": tag, "provisional": not _ready(name)})
    print(json.dumps(out, ensure_ascii=False, indent=1))


def _ready(name):
    pr = probe_numbers(name); rule = CFG["_ready_rule"]
    return bool(pr and pr[1] >= rule["probe_within1"] and pr[2] >= rule["full_answer_within1"])


if __name__ == "__main__":
    a = sys.argv[1:]
    if not a or a[0] in ("-h", "--help"):
        print(__doc__); sys.exit(0)
    if a[0] == "status":
        status()
    else:
        rub = a[a.index("--rubric") + 1] if "--rubric" in a else None
        grade_one(a[0], a[1], rub)
