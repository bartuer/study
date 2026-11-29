#!/usr/bin/env python3
"""Plan 04 Z gate: one pile end to end on a synthetic yqe clone (local bare git repo, synthetic student).

round 1: pile_run.py deck -> lab/play/<S>.pile.html; lab/play_pile.cjs opens rootmap.html?deck=<S>.pile, taps a city,
         follows the link, plays every card "knew", downloads <S>.pile.result.json; record.py --result-json -> yqe.
round 2: the next deck must be a different pile; play it with the first card "missed"; record.
round 3: the next deck must stay on that pile with the missed word first.
Then pile_run.py status prints the status line.  Needs the lab server (lab/serve.py) on --base and playwright-core.
usage: python3 lab/check_pile_e2e.py [--base http://127.0.0.1:8088]
"""
import argparse
import json
from pathlib import Path
import subprocess
import sys
import tempfile
import time

ROOT = Path(__file__).resolve().parents[1]
S = "_z_e2e"


def run(*args, **kw):
    return subprocess.run([str(a) for a in args], capture_output=True, text=True, check=True, **kw)


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--base", default="http://127.0.0.1:8088")
    a = ap.parse_args()
    page = ROOT / "lab" / "play" / f"{S}.pile.html"
    out = {}
    with tempfile.TemporaryDirectory(prefix="pile-e2e-") as tmp:
        tmp = Path(tmp); bare, repo = tmp / "origin.git", tmp / "yqe"
        run("git", "init", "--bare", "--initial-branch=master", bare)
        run("git", "clone", bare, repo)
        for k, v in (("user.name", "Synthetic test"), ("user.email", "synthetic@example.invalid")):
            run("git", "-C", repo, "config", k, v)
        (repo / "README").write_text("Synthetic private data repository.\n")
        run("git", "-C", repo, "add", "README"); run("git", "-C", repo, "commit", "-m", "init")
        run("git", "-C", repo, "push", "origin", "master")

        def deck():
            t = time.perf_counter()
            info = json.loads(run(sys.executable, ROOT / "bin/pile_run.py", "deck", S, "--repo", repo).stdout)
            info["deck_s"] = round(time.perf_counter() - t, 3)
            return info

        def play(n, miss=0):
            res = tmp / f"r{n}.result.json"
            p = json.loads(run("node", ROOT / "lab/play_pile.cjs", "--student", S, "--out", res, "--base", a.base,
                               "--miss", miss).stdout)
            rec = run(sys.executable, ROOT / "bin/record.py", "--repo", repo, "--result-json", res).stdout.strip()
            p["record"] = rec.splitlines()[-1] if rec else ""
            return p

        try:
            d1 = deck(); p1 = play(1)
            d2 = deck(); p2 = play(2, miss=1)
            d3 = deck()
            status = json.loads(run(sys.executable, ROOT / "bin/pile_run.py", "status", S, "--repo", repo,
                                    "--phases", "ABCDE").stdout)
            local = run("git", "-C", repo, "rev-parse", "HEAD").stdout.strip()
            remote = run("git", "--git-dir", bare, "rev-parse", "HEAD").stdout.strip()
        finally:
            page.unlink(missing_ok=True)
    checks = {
        "r1_first_pile": d1["pile"], "r1_played": p1["attempts"] == p1["items"] == d1["items"] and p1["pass"],
        "r1_map_clip": p1["map_clips"] > 0, "r1_recorded": f"{p1['attempts']} written" in p1["record"],
        "r2_new_pile": d2["pile"] != d1["pile"], "r2_pile": d2["pile"],
        "r2_recorded": f"{p2['attempts']} written" in p2["record"] and p2["knew"] == p2["attempts"] - 1,
        "r3_same_pile": d3["pile"] == d2["pile"], "r3_missed": d3["missed"] == 1,
        "r3_missed_first": d3["first"] == d2["first"],
        "pushed": local == remote, "deck_s_max": max(d1["deck_s"], d2["deck_s"], d3["deck_s"]),
        "external_requests": p1["external_requests"] + p2["external_requests"],
    }
    checks["pass"] = all(checks[k] for k in ("r1_played", "r1_map_clip", "r1_recorded", "r2_new_pile", "r2_recorded",
                                             "r3_same_pile", "r3_missed", "r3_missed_first", "pushed")) \
        and checks["deck_s_max"] < 2 and checks["external_requests"] == 0
    print(json.dumps({"round1": p1, "round2": p2, "deck3": d3, "status": status, "checks": checks}, ensure_ascii=False))
    return 0 if checks["pass"] else 1


if __name__ == "__main__":
    sys.exit(main())
