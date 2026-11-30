#!/usr/bin/env python3
"""Trial run of the full card build, distributed over the fleet (owner 2026-11-30T02:18Z, see bin/cardgen.py).

    python3 bin/cardrun.py pick  [--roots 20 --concepts 20]   -> run/cards/<run>/sets/*.json   (inputs)
    python3 bin/cardrun.py run   RUN [--boxes c00,...]         -> run/cards/<run>/out/*.json    (one ssh job per set)
    python3 bin/cardrun.py report RUN                           -> run/cards/<run>/report.json  + a table on stdout

Placement follows cluster R-BENCHPLACE: model-heavy work goes to the odsp island (c00-c08, c17), ONE job at a time per
box (each box's lserver is rate limited), so 40 sets on 10 boxes = 4 waves.  cardgen.py is stdlib-only and travels
over ssh stdin with its input; nothing is installed on the boxes.  Results land back on c16 under run/ (gitignored).
"""
import argparse
import json
import random
import subprocess
import sys
import time
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
TREE = ROOT / "data/stem-tree.json"
TAXO = ROOT / "data/stem-taxonomy.json"
BANK = ROOT / "data/gaokao3500.json"
RUNS = ROOT / "run/cards"
ODSP = "c00,c01,c02,c03,c04,c05,c06,c07,c08,c17"
# concept-type themes (abstract nouns, mind, society) for the 20 concept sets
CONCEPT_THEMES = ["abstract", "feeling", "character", "society", "communication", "science", "art", "work", "school", "money", "health"]


def leaves(n):
    return [n] if "children" not in n else [x for c in n["children"] for x in leaves(c)]


def cmd_pick(a):
    tree = json.loads(TREE.read_text())
    bank = {w["word"]: w for w in json.loads(BANK.read_text())["words"]}
    split = {w["word"]: (w.get("split"), p) for p in json.loads(TAXO.read_text())["piles"] if p["kind"] == "root" for w in p["words"]}
    L = leaves(tree["tree"])
    roots = [l for l in L if l["id"].startswith("r:")]
    concepts = [l for l in L if l["id"].startswith("t:") and l["id"].split(":")[1] in CONCEPT_THEMES]
    rnd = random.Random(a.seed)
    pick = rnd.sample(roots, min(a.roots, len(roots))) + rnd.sample(concepts, min(a.concepts, len(concepts)))
    run = time.strftime("%Y%m%dT%H%M%SZ", time.gmtime())
    d = RUNS / run / "sets"; d.mkdir(parents=True)
    for l in pick:
        words = []
        for w in l["words"]:
            b = bank.get(w, {})
            row = {"word": w, "ipa": b.get("ipa", ""), "gloss_zh": b.get("gloss_zh", "")}
            if l["id"].startswith("r:") and w in split:
                sp, p = split[w]
                row.update(split=sp, root=p["root"], meaning=p.get("root_meaning", ""))
            words.append(row)
        S = {"id": l["id"], "kind": "root" if l["id"].startswith("r:") else "semantic", "name": l["name"], "name_zh": l.get("name_zh") or "", "words": words}
        (d / (l["id"].replace(":", "_") + ".json")).write_text(json.dumps(S, ensure_ascii=False))
    n = sum(len(l["words"]) for l in pick)
    print(json.dumps({"run": run, "sets": len(pick), "root_sets": min(a.roots, len(roots)), "concept_sets": min(a.concepts, len(concepts)), "words": n}))


def ssh_job(box, set_file, out_file, gen_name="cardgen.py"):
    """bin/<gen_name> + its input over ONE ssh stdin; the box runs it with its own python and lserver."""
    gen = (ROOT / "bin" / gen_name).read_text()
    script = f"""cat > /tmp/cardgen.py <<'PYEOF'
{gen}
PYEOF
cat > /tmp/cardset.$$.json <<'SETEOF'
{set_file.read_text()}
SETEOF
/usr/bin/time -f '%e %U %S %M' -o /tmp/cardtime.$$ python3 /tmp/cardgen.py /tmp/cardset.$$.json; rc=$?
echo "__TIME__ $(cat /tmp/cardtime.$$)" >&2; rm -f /tmp/cardset.$$.json /tmp/cardtime.$$; exit $rc
"""
    t0 = time.time()
    p = subprocess.run(["ssh", "-o", "BatchMode=yes", "-o", "ConnectTimeout=15", "-o", "ControlPath=none", f"{box}wsl", "bash", "-s"],
                       input=script, capture_output=True, text=True, timeout=2400)
    wall = time.time() - t0
    out = {"set": set_file.name, "box": box, "rc": p.returncode, "wall_s": round(wall, 1), "stderr": p.stderr[-600:]}
    tl = [l for l in p.stderr.splitlines() if l.startswith("__TIME__")]
    if tl:
        e, u, s, m = (tl[-1].split()[1:] + ["0"] * 4)[:4]
        out["proc"] = {"elapsed_s": float(e), "user_s": float(u), "sys_s": float(s), "max_rss_mb": round(int(m) / 1024, 1)}
    if p.returncode == 0 and p.stdout.strip():
        res = json.loads(p.stdout.strip().splitlines()[-1]); res["_run"] = out
        out_file.write_text(json.dumps(res, ensure_ascii=False, indent=1))
    else:
        out_file.with_suffix(".err").write_text(json.dumps(out, ensure_ascii=False, indent=1))
    return out


def cmd_run(a):
    base = RUNS / a.run
    sets = sorted((base / "sets").glob("*.json"))
    outd = base / "out"; outd.mkdir(exist_ok=True)
    todo = [s for s in sets if not (outd / s.name).exists()]
    boxes = a.boxes.split(",")
    queue = list(todo)
    t0 = time.time()

    def worker(box):                                   # one job at a time per box (R-BENCHPLACE: one shard per box)
        done = []
        while queue:
            try:
                s = queue.pop(0)
            except IndexError:
                break
            r = ssh_job(box, s, outd / s.name)
            done.append(r)
            print(json.dumps({k: r[k] for k in ("set", "box", "rc", "wall_s")}), flush=True)
        return done

    with ThreadPoolExecutor(len(boxes)) as ex:
        res = [x for xs in ex.map(worker, boxes) for x in xs]
    (base / "run.json").write_text(json.dumps({"boxes": boxes, "wall_s": round(time.time() - t0, 1), "jobs": res}, ensure_ascii=False, indent=1))
    print(json.dumps({"run": a.run, "jobs": len(res), "ok": sum(r["rc"] == 0 for r in res), "wall_s": round(time.time() - t0, 1)}))


def cmd_report(a):
    base = RUNS / a.run
    outs = [json.loads(f.read_text()) for f in sorted((base / "out").glob("*.json"))]
    run = json.loads((base / "run.json").read_text()) if (base / "run.json").exists() else {}
    sets = len(list((base / "sets").glob("*.json")))
    m = [o["_meta"] for o in outs]
    words_in = sum(x["words_in"] for x in m); cards = sum(x["cards_out"] for x in m)
    secs = sorted(x["seconds"] for x in m)
    rep = {"run": a.run, "sets": sets, "sets_ok": len(outs), "words_in": words_in, "cards_out": cards,
           "llm_calls": sum(x["llm_calls"] for x in m), "tokens_in": sum(x["tokens_in"] for x in m), "tokens_out": sum(x["tokens_out"] for x in m),
           "set_seconds_p50": secs[len(secs) // 2] if secs else None, "set_seconds_max": secs[-1] if secs else None,
           "llm_seconds_sum": round(sum(secs), 1), "wall_s": run.get("wall_s"), "boxes": run.get("boxes"),
           "cpu_s_sum": round(sum(j.get("proc", {}).get("user_s", 0) + j.get("proc", {}).get("sys_s", 0) for j in run.get("jobs", [])), 2),
           "max_rss_mb": max((j.get("proc", {}).get("max_rss_mb", 0) for j in run.get("jobs", [])), default=0),
           "per_box": {}}
    for j in run.get("jobs", []):
        b = rep["per_box"].setdefault(j["box"], {"jobs": 0, "wall_s": 0.0, "fail": 0})
        b["jobs"] += 1; b["wall_s"] = round(b["wall_s"] + j["wall_s"], 1); b["fail"] += j["rc"] != 0
    (base / "report.json").write_text(json.dumps(rep, ensure_ascii=False, indent=1))
    print(json.dumps(rep, ensure_ascii=False, indent=1))


def cmd_scenes(a):
    """owner 03:19Z 'sample quality': bin/scenegen.py per concept set of lab/bank/trial -> lab/bank/trial/<file>.scenes.json"""
    trial = ROOT / "lab/bank/trial"
    MODELS = sorted(json.loads((ROOT / "lab/props/manifest.json").read_text())["models"])
    sets = sorted(f for f in trial.glob("t_*.json") if not f.name.endswith(".scenes.json"))
    if a.redo:
        for f in trial.glob("t_*.scenes.json"):
            f.rename(f.with_suffix(".prev"))
    todo = [f for f in sets if not (trial / (f.stem + ".scenes.json")).exists()]
    queue, t0, res = list(todo), time.time(), []

    def worker(box):
        while queue:
            try:
                f = queue.pop(0)
            except IndexError:
                break
            tmp = Path(f"/tmp/scn-{f.name}"); d = json.loads(f.read_text()); d["_models"] = MODELS
            tmp.write_text(json.dumps(d, ensure_ascii=False))
            r = ssh_job(box, tmp, trial / (f.stem + ".scenes.json"), "scenegen.py"); r["set"] = f.name; res.append(r)
            print(json.dumps({k: r[k] for k in ("set", "box", "rc", "wall_s")}), flush=True)

    boxes = a.boxes.split(",")
    with ThreadPoolExecutor(len(boxes)) as ex:
        list(ex.map(worker, boxes))
    for f in trial.glob("*.scenes.json"):                     # keep only what the page needs: scenes + run metrics
        d = json.loads(f.read_text()); d.pop("_run", None); f.write_text(json.dumps(d, ensure_ascii=False))
    m = [json.loads(f.read_text())["_meta"] for f in trial.glob("t_*.scenes.json")]
    print(json.dumps({"sets": len(m), "cards": sum(x["cards"] for x in m), "scenes": sum(x["scenes"] for x in m),
                      "llm_calls": sum(x["llm_calls"] for x in m), "tokens_in": sum(x["tokens_in"] for x in m),
                      "tokens_out": sum(x["tokens_out"] for x in m), "set_s_max": max(x["seconds"] for x in m) if m else 0,
                      "wall_s": round(time.time() - t0, 1), "jobs": len(res), "fail": sum(r["rc"] != 0 for r in res)}))


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    sub = ap.add_subparsers(dest="cmd", required=True)
    p = sub.add_parser("pick"); p.add_argument("--roots", type=int, default=20); p.add_argument("--concepts", type=int, default=20); p.add_argument("--seed", type=int, default=7)
    r = sub.add_parser("run"); r.add_argument("run"); r.add_argument("--boxes", default=ODSP)
    q = sub.add_parser("report"); q.add_argument("run")
    sc = sub.add_parser("scenes"); sc.add_argument("--boxes", default=ODSP); sc.add_argument("--redo", action="store_true")
    a = ap.parse_args()
    return {"pick": cmd_pick, "run": cmd_run, "report": cmd_report, "scenes": cmd_scenes}[a.cmd](a)


if __name__ == "__main__":
    sys.exit(main())
