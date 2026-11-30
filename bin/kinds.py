#!/usr/bin/env python3
"""How much of the word list is concrete single objects that a model can show AND a place scene can hold.

Owner 2026-11-30T06:41Z (translated from Chinese): "estimate what share of all the required words are nouns for single
physical objects that can be modelled and also organised into one scene -- e.g. a kitchen scene can hold very many
object nouns."

    python3 bin/kinds.py run [--boxes ...]    # 39 chunks -> bin/kindgen.py on the odsp boxes (own LLM each)
    python3 bin/kinds.py report               # -> data/word-kinds.json + the breakdown table
Joins data/places-words.json (bin/places.py) so each word also has its place.
"""
import argparse
import json
import subprocess
import sys
import time
from collections import Counter, defaultdict
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
BANK = ROOT / "data/gaokao3500.json"
PLACES = ROOT / "data/places-words.json"
OUT = ROOT / "data/word-kinds.json"
RUN = ROOT / "run/kinds"
ODSP = "c00,c01,c02,c03,c04,c05,c06,c07,c08,c17"
CONCRETE = {"object", "animal", "plant_food", "person", "body", "vehicle", "place"}


def place_of():
    d = json.loads(PLACES.read_text())
    return {w["word"]: k for k, v in d["places"].items() for w in v["words"]}


def job(box, f, out):
    gen = (ROOT / "bin/kindgen.py").read_text()
    script = f"cat > /tmp/kindgen.py <<'PYEOF'\n{gen}\nPYEOF\ncat > /tmp/kchunk.$$.json <<'CHEOF'\n{f.read_text()}\nCHEOF\n" \
             "python3 /tmp/kindgen.py /tmp/kchunk.$$.json; rc=$?; rm -f /tmp/kchunk.$$.json; exit $rc\n"
    t0 = time.time()
    p = subprocess.run(["ssh", "-o", "BatchMode=yes", "-o", "ConnectTimeout=15", "-o", "ControlPath=none", f"{box}wsl", "bash", "-s"],
                       input=script, capture_output=True, text=True, timeout=1800)
    if p.returncode == 0 and p.stdout.strip():
        out.write_text(p.stdout.strip().splitlines()[-1])
    return {"chunk": f.name, "box": box, "rc": p.returncode, "wall_s": round(time.time() - t0, 1)}


def cmd_run(a):
    pl = place_of()
    models = sorted(json.loads((ROOT / "lab/props/manifest.json").read_text())["models"])
    words = [[w["word"], w.get("gloss_zh", ""), pl.get(w["word"], "none")] for w in json.loads(BANK.read_text())["words"]]
    RUN.mkdir(parents=True, exist_ok=True)
    todo = []
    for i in range(0, len(words), 100):
        f = RUN / f"chunk_{i // 100:03d}.json"
        f.write_text(json.dumps({"id": f.stem, "words": words[i:i + 100], "models": models}, ensure_ascii=False))
        if not (RUN / f"{f.stem}.out.json").exists():
            todo.append(f)
    queue, t0 = list(todo), time.time()

    def worker(box):
        while queue:
            try:
                f = queue.pop(0)
            except IndexError:
                return
            r = job(box, f, RUN / f"{f.stem}.out.json"); print(json.dumps(r), flush=True)

    with ThreadPoolExecutor(len(a.boxes.split(","))) as ex:
        list(ex.map(worker, a.boxes.split(",")))
    print(json.dumps({"chunks": len(todo), "wall_s": round(time.time() - t0, 1)}))


def cmd_report(a):
    pl = place_of()
    got, meta = {}, []
    for f in sorted(RUN.glob("chunk_*.out.json")):
        d = json.loads(f.read_text()); got.update(d["words"]); meta.append(d["_meta"])
    n = len(json.loads(BANK.read_text())["words"])
    kind = Counter(v["kind"] for v in got.values())
    conc = {w: v for w, v in got.items() if v["kind"] in CONCRETE}
    single = {w: v for w, v in conc.items() if v["single"]}
    s_placed = {w: v for w, v in single.items() if pl.get(w)}
    s_model = {w: v for w, v in single.items() if v["model"]}
    s_both = {w: v for w, v in s_placed.items() if v["model"]}
    by_place = defaultdict(lambda: {"words": 0, "single": 0, "single_with_model": 0})
    for w, p in pl.items():
        by_place[p]["words"] += 1
        if w in single:
            by_place[p]["single"] += 1
            by_place[p]["single_with_model"] += bool(single[w]["model"])
    pct = lambda x: round(100 * x / n, 1)
    count = {"words": n, "classified": len(got), "kinds": dict(kind.most_common()),
             "concrete": len(conc), "concrete_pct": pct(len(conc)),
             "single_object": len(single), "single_object_pct": pct(len(single)),
             "single_in_a_place": len(s_placed), "single_in_a_place_pct": pct(len(s_placed)),
             "single_with_library_model": len(s_model), "single_with_library_model_pct": pct(len(s_model)),
             "single_placed_and_modelled_now": len(s_both), "single_placed_and_modelled_now_pct": pct(len(s_both)),
             "in_a_place_any_kind": len(pl), "in_a_place_any_kind_pct": pct(len(pl)),
             "llm_calls": sum(m["llm_calls"] for m in meta), "tokens_in": sum(m["tokens_in"] for m in meta), "tokens_out": sum(m["tokens_out"] for m in meta)}
    doc = {"count": count, "by_place": dict(sorted(by_place.items(), key=lambda kv: -kv[1]["single"])), "words": got}
    OUT.write_text(json.dumps(doc, ensure_ascii=False, indent=1))
    print(json.dumps(count, ensure_ascii=False, indent=1))
    for p, v in list(doc["by_place"].items())[:15]:
        print(f'{p:16s} words {v["words"]:4d}  single objects {v["single"]:4d}  with a model now {v["single_with_model"]:3d}')


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    sub = ap.add_subparsers(dest="cmd", required=True)
    r = sub.add_parser("run"); r.add_argument("--boxes", default=ODSP)
    sub.add_parser("report")
    a = ap.parse_args()
    return {"run": cmd_run, "report": cmd_report}[a.cmd](a)


if __name__ == "__main__":
    sys.exit(main())
