#!/usr/bin/env python3
"""vllm-regrade.py --zip <Chi DSF eval zip> [--case C] [--workers N] [--shard i/N] -- AL plan 06 B: regrade every VLLM_Check
execution of an oatest run zip with the AL evnlocal PROSE runner (box wserver office.js screenshots, never the
zip's cached xlwings tiles).  0 agent calls; 1 judge call per row.
Prints TSV: case chi ours chi_blank/tiles our_tiles why  and a last line
  VLLM n=.. chi_pass=.. ours_pass=.. NOVIS=.. ERR=.. BLANKREASON=..
BLANKREASON = judge message that blames the snapshots (blank/empty/not show)."""
import argparse, io, json, os, re, subprocess, sys, tempfile, zipfile
from concurrent.futures import ThreadPoolExecutor, as_completed
from pathlib import Path

AL = os.environ.get("AL", "/workspace/augloop-workflows")
sys.path.insert(0, f"{AL}/utils/eval-vnext/src/eval-packages/excel-cihc-grader/lib/evnlocal")
import evnlocal as E  # noqa: E402

BLANK = re.compile(r"snapshot|screenshot|image", re.I)
BLAME = re.compile(r"blank|empty|not (show|visible|display|contain any)|do(es)? not (show|display)|unable to see|no (visible )?data", re.I)


def ncolors(b):
    from PIL import Image
    im = Image.open(io.BytesIO(b)).convert("RGB"); w, h = im.size
    return len(set(im.crop((0, int(h * .05), w, h)).get_flattened_data()))


def text_of(z, R):
    for l in z.read(R + "agent-conversation/logs/trace.jsonl").decode("utf8", "replace").splitlines():
        try: j = json.loads(l)
        except Exception: continue
        if j.get("kind") == "query.finalized":
            return j.get("content") or ""
    return ""


def one(zf, R, e, work):
    try: return _one(zf, R, e, work)
    except Exception as x:  # a row with no input/output xlsx in the zip must not kill the shard
        return dict(case=e["caseName"], chi="pass" if e.get("verdict") else "fail", ours="SKIP", chi_blank="-",
                    tiles=0, why=f"{type(x).__name__}: {x}".replace("\t", " ")[:160])


def _one(zf, R, e, work):
    z = zipfile.ZipFile(zf); c = e["caseName"]; R = R + e["outputPath"] + "/"
    cfg = json.loads(z.read(R + "effective-config.json"))
    wb = next(n[len(R) + 6:] for n in z.namelist() if n.startswith(R + "input-") and n.endswith(".xlsx"))
    stem = Path(wb).stem
    shots = [n for n in z.namelist() if n.startswith(f"{R}screenshots/{stem}/") and n.endswith(".png")]
    blank = sum(ncolors(z.read(n)) < 200 for n in shots)
    D = Path(work) / c; (D / "in/artifacts").mkdir(parents=True, exist_ok=True)
    (D / "in/artifacts/original.xlsx").write_bytes(z.read(R + "input-" + wb))
    (D / "in/artifacts/prediction.xlsx").write_bytes(z.read(R + wb))
    q = cfg["query"]; n = int(e.get("queryIndex") or 0)
    json.dump({"identifier": f"query_result[query{n}]",
               "problem": {"utterance": q, "selection": None, "workbook": "artifacts/original.xlsx",
                           "grader": cfg["grader"], "expected_workbook": None, "ground_truth_extension": None,
                           "grading_plan": None},
               "workbook": "artifacts/prediction.xlsx",
               "chat_log": [{"role": "user", "content": q}, {"role": "assistant", "content": text_of(z, R)}],
               "useVLLM": False, "officejs_check": None, "query_index": n, "text_analysis_type": None,
               "gr_recipe": None}, open(D / f"in/query_result[query{n}].json", "w"), ensure_ascii=False)
    p = subprocess.run(["timeout", str(E.TIMEOUT), E.PWSH, "-NoProfile", "-File", str(E.RUNNER), "-SourceDir",
                        str(D / "in"), "-OutputDir", str(D / "out"), "-VenvPath", E.EVN_VENV],
                       env=E.env(), capture_output=True, text=True)
    (D / "run.log").write_text(p.stdout + p.stderr)
    v = E.verdict(D / "out" / "in_results.json")
    why = ""
    try:
        r = json.load(open(D / "out" / "in_results.json")); r = r[list(r)[0]]
        why = json.dumps([x.get("value") for x in r if x["name"] == "details"])
        m = re.search(r'"message":\s*"((?:[^"\\]|\\.)*)"', why); why = m.group(1) if m else why
    except Exception:
        why = v.get("msg") or v.get("err") or ""
    ours_tiles = len(list((D / "in/artifacts/screenshots/prediction").glob("*.png"))) if (D / "in/artifacts/screenshots/prediction").is_dir() else 0
    return dict(case=c, chi="pass" if e.get("verdict") else "fail", ours=v["evn"], chi_blank=f"{blank}/{len(shots)}",
                tiles=ours_tiles, why=why.replace("\t", " ").replace("\n", " ")[:160])


def main():
    ap = argparse.ArgumentParser(); ap.add_argument("--zip", required=True); ap.add_argument("--case")
    ap.add_argument("--workers", type=int, default=2); ap.add_argument("--work", default=None)
    ap.add_argument("--shard", default=None, help="i/N: grade rows i, i+N, ... (0-based) for a fleet split")
    ap.add_argument("--skip", default=None, help="TSV from an earlier run: skip its case names (resume)"); a = ap.parse_args()
    why = E.preflight("officejs")
    if why: sys.exit(f"preflight: {why}")
    z = zipfile.ZipFile(a.zip); R = sorted(z.namelist())[0].split("/")[0] + "/"
    ex = [e for e in json.loads(z.read(R + "pass-rate.json"))["executions"]
          if "VLLM_Check" in e.get("assertionTypes", []) and (not a.case or e["caseName"] == a.case)]
    if a.shard:
        i, n = map(int, a.shard.split("/")); ex = sorted(ex, key=lambda e: e["caseName"])[i::n]
    if a.skip:
        done = {l.split("\t")[0] for l in open(a.skip) if "\t" in l}; ex = [e for e in ex if e["caseName"] not in done]
    work = a.work or tempfile.mkdtemp(prefix="vllmrg.")
    print(f"# {len(ex)} VLLM rows, work {work}", file=sys.stderr)
    rows = []
    with ThreadPoolExecutor(a.workers) as P:
        for f in as_completed([P.submit(one, a.zip, R, e, work) for e in ex]):
            r = f.result()
            rows.append(r); print("\t".join(str(r[k]) for k in ("case", "chi", "ours", "chi_blank", "tiles", "why")), flush=True)
    br = sum(bool(BLANK.search(r["why"]) and BLAME.search(r["why"])) for r in rows)
    print(f"VLLM n={len(rows)} chi_pass={sum(r['chi'] == 'pass' for r in rows)} ours_pass={sum(r['ours'] == 'pass' for r in rows)} "
          f"NOVIS={sum(r['ours'] == 'NOVIS' for r in rows)} ERR={sum(r['ours'] in ('ERR', 'NONE') for r in rows)} SKIP={sum(r['ours'] == 'SKIP' for r in rows)} BLANKREASON={br}")


if __name__ == "__main__":
    main()
