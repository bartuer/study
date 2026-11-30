#!/usr/bin/env python3
"""Organise the 3849-word list by human-activity places (owner 2026-11-30T06:31Z, see bin/placegen.py).

    python3 bin/places.py run    [--boxes c00,...]   # chunks of 100 words -> one placegen.py job per odsp box
    python3 bin/places.py report                       # coverage per place -> data/places-words.json + stdout
"""
import argparse
import json
import subprocess
import sys
import time
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
BANK = ROOT / "data/gaokao3500.json"
PLACES = ROOT / "data/places.json"
OUT = ROOT / "data/places-words.json"
RUN = ROOT / "run/places"
ODSP = "c00,c01,c02,c03,c04,c05,c06,c07,c08,c17"


def job(box, chunk_file, out_file):
    gen = (ROOT / "bin/placegen.py").read_text()
    script = f"""cat > /tmp/placegen.py <<'PYEOF'
{gen}
PYEOF
cat > /tmp/placechunk.$$.json <<'CHEOF'
{chunk_file.read_text()}
CHEOF
python3 /tmp/placegen.py /tmp/placechunk.$$.json; rc=$?; rm -f /tmp/placechunk.$$.json; exit $rc
"""
    t0 = time.time()
    p = subprocess.run(["ssh", "-o", "BatchMode=yes", "-o", "ConnectTimeout=15", "-o", "ControlPath=none", f"{box}wsl", "bash", "-s"],
                       input=script, capture_output=True, text=True, timeout=1800)
    if p.returncode == 0 and p.stdout.strip():
        out_file.write_text(p.stdout.strip().splitlines()[-1])
    return {"chunk": chunk_file.name, "box": box, "rc": p.returncode, "wall_s": round(time.time() - t0, 1), "err": p.stderr[-300:]}


def cmd_run(a):
    places = {k: f"{v[0]} | {v[1]}" for k, v in json.loads(PLACES.read_text()).items() if not k.startswith("_")}
    words = [[w["word"], w.get("gloss_zh", "")] for w in json.loads(BANK.read_text())["words"]]
    RUN.mkdir(parents=True, exist_ok=True)
    chunks = []
    for i in range(0, len(words), 100):
        f = RUN / f"chunk_{i // 100:03d}.json"
        f.write_text(json.dumps({"id": f.stem, "places": places, "words": words[i:i + 100]}, ensure_ascii=False))
        if not (RUN / f"{f.stem}.out.json").exists():
            chunks.append(f)
    queue, res, t0 = list(chunks), [], time.time()

    def worker(box):
        while queue:
            try:
                f = queue.pop(0)
            except IndexError:
                return
            r = job(box, f, RUN / f"{f.stem}.out.json"); res.append(r)
            print(json.dumps({k: r[k] for k in ("chunk", "box", "rc", "wall_s")}), flush=True)

    boxes = a.boxes.split(",")
    with ThreadPoolExecutor(len(boxes)) as ex:
        list(ex.map(worker, boxes))
    print(json.dumps({"chunks": len(chunks), "ok": sum(r["rc"] == 0 for r in res), "wall_s": round(time.time() - t0, 1)}))


def cmd_report(a):
    places = {k: v for k, v in json.loads(PLACES.read_text()).items() if not k.startswith("_")}
    got, meta = {}, []
    for f in sorted(RUN.glob("chunk_*.out.json")):
        d = json.loads(f.read_text()); got.update(d["words"]); meta.append(d["_meta"])
    n = len(json.loads(BANK.read_text())["words"])
    by = {k: [] for k in places}
    for w, o in got.items():
        if o["p"] in by:
            by[o["p"]].append({"word": w, "show": o["show"]})
    placed = sum(len(v) for v in by.values())
    doc = {"source": {"places": str(PLACES.relative_to(ROOT)), "rule": "one place per word where a learner meets it; none = no physical scene"},
           "count": {"words": n, "classified": len(got), "in_a_place": placed, "none": len(got) - placed, "coverage": round(placed / n, 3),
                     "llm_calls": sum(m["llm_calls"] for m in meta), "tokens_in": sum(m["tokens_in"] for m in meta), "tokens_out": sum(m["tokens_out"] for m in meta)},
           "places": {k: {"name": places[k][0], "name_zh": places[k][1], "n": len(v), "words": v} for k, v in sorted(by.items(), key=lambda kv: -len(kv[1]))}}
    OUT.write_text(json.dumps(doc, ensure_ascii=False, indent=1))
    print(json.dumps(doc["count"]))
    for k, v in doc["places"].items():
        print(f'{v["n"]:4d} {k:16s} {v["name_zh"]}: ' + ", ".join(x["word"] for x in v["words"][:10]))


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    sub = ap.add_subparsers(dest="cmd", required=True)
    r = sub.add_parser("run"); r.add_argument("--boxes", default=ODSP)
    sub.add_parser("report")
    a = ap.parse_args()
    return {"run": cmd_run, "report": cmd_report}[a.cmd](a)


if __name__ == "__main__":
    sys.exit(main())
