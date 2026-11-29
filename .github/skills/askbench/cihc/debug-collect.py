#!/usr/bin/env python3
"""debug-collect.py -- copy every cih bench FAIL/ERROR row's run data into
askbench-eval/cihc.debug/<iter>/<case>/ for human debug (user 2026-10-07).

Each box runs it over the rows whose run is local (`run` = <dir>@<host|box>):
  row.json            the ledger row (verdict, why_grade, error, ...)
  <stem>.response.json / .stream.jsonl   the wserver leg(s) for the case
  traces/...          aserver events.jsonl + officeagent.log, frontend files
  final.xlsx          the workbook the agent left (stage dir / z79 final/)
  session.json        53 S.4: {box, session_dir} -- LINK to the ghcp session dir
                      (the debug unit; .ssg_sim.session, else traces.aserver[0]+lane)
  prg/                rsync of <session_dir>/files/prg only (ask/<qid>/NN.sql,
                      officejs/w-NNN.js, answers) -- beats the 1-day ask prune.
                      Nothing is regexed out of events.jsonl (S.4).
  lserver/            87 G.1: the L-server request stems of the leg's session (Tier 2 replay input):
                      <TS>_<id>.json (request) + <TS>_<id>.response.json when L-server wrote one;
                      streamed /v1/responses calls get none from L-server -> a stub <stem>.response.json
                      {model, path, done, output:null, synthesized_from} + <stem>.lserver.jsonl (raw lines).  Matched by the session uuid in the
                      request inside [leg-3h, leg+15m]; corpus = $PRG_LOG_CORPUS or /workspace/L-server.
  MISSING             why something could not be found (no leg / no traces)
92 A: files <= 128M are copied; > 2M ones get an exact-path `git lfs track` in askbench-eval
.gitattributes (small files stay plain git).  Files > 128M are skipped (listed in SKIPPED, `lfs>128M`).

usage: debug-collect.py [--at HOST,BOX] [--iter-prefix cihc.] [--out cihc.debug] [--all] [--case ID] [--dry-run]
       debug-collect.py --backfill h4.debug [--at HOST,BOX] [--jobs 8] [--dry-run]
92 B: --backfill <dir> re-fetches every <dir>/<iter>/<case>/SKIPPED line <= 128M (the old 2M cap) from
its box (session.json box, else the row's run host; rsync over ssh, local copy when the box is --at), into
the path collect() would have used (prg/<rel>, final.xlsx), then LFS-tracks it.  Lines whose source is
pruned become `<path> <size>B gone`; an unreachable box leaves the line as is (rerun later).
82 D.1: --out stream82.debug --iter-prefix stream82. --all  collects EVERY row (PASS too: the
stream82/score.py scoreboard needs each onx leg); <iter> loses the --iter-prefix.
"""
import argparse, datetime as dt, glob, json, os, re, shutil, socket, subprocess, sys
from pathlib import Path

EV = Path(os.environ.get("ASKBENCH_EVAL", "/workspace/askbench-eval"))
OUT = EV / "cihc.debug"
STAGE = Path(os.environ.get("WSERVER_STAGE", "/mnt/c/temp/wserver-leg"))
LFS_MAX = 128 * 1024 * 1024  # 92 A: ADO LFS per-file limit
LFS_MIN = 2 * 1024 * 1024  # 92 A: copied files above this go to LFS by exact path
LSERVER = Path(os.environ.get("PRG_LOG_CORPUS") or "/workspace/L-server")
TS_RE = re.compile(r"^(\d{4}-\d\d-\d\dT\d\d-\d\d-\d\d-\d{3}Z)_([0-9a-f]{8})")


ALL = False
PREFIX = "cihc."


def rows(prefix):
    for f in sorted(glob.glob(str(EV / f"{prefix}*" / "shard.*" / "ledger.jsonl"))):
        if ".raw/" in f or "cihc.debug" in f or f"/{OUT.name}/" in f:
            continue
        for line in open(f, encoding="utf-8"):
            try:
                r = json.loads(line)
            except ValueError:
                continue
            if ALL or r.get("verdict") in ("FAIL", "ERROR"):
                yield r


def legs(run, iter_, case):
    """-> (list of (response.json Path, traffic dir), note)."""
    rd, arm, rn = Path(run), iter_.split(".")[-2], iter_.split(".")[-1]
    if rd.suffix == ".xlsx":  # z79: <root>/final/<arm>-<rN>/<case>.xlsx
        root = rd.parent.parent.parent
        dirs, cid = [root / "traffic" / rd.parent.name], case.split("/")[-1]
    else:
        dirs, cid = [rd / rn / arm], case.replace("/", "__")
    def find(ds):
        hit = []
        for d in ds:
            for p in sorted(d.glob("*.response.json")):
                try:
                    c = json.loads(p.read_text(encoding="utf-8")).get("ssg_sim", {}).get("case")
                except (OSError, ValueError):
                    continue
                if c == cid:
                    hit.append((p, d))
        return hit
    hit = find(dirs)
    if hit or rd.suffix == ".xlsx":
        return hit, ""
    # 272 R1: onx-only rN reruns wrote under r1/ -- take the latest leg elsewhere
    other = [d for d in sorted(rd.glob(f"r*/{arm}")) if d not in dirs]
    hit = find(other)
    if hit:
        return [max(hit, key=lambda h: h[0].name)], f"fallback: leg found under {hit[-1][1].relative_to(rd)} not {rn}/{arm}"
    return [], ""


def cid_of(p):
    try:
        return json.loads(p.read_text(encoding="utf-8")).get("ssg_sim", {}).get("case")
    except (OSError, ValueError):
        return None


def cp(src, dst, skipped):
    if src.stat().st_size > LFS_MAX:
        skipped.append(f"{src} {src.stat().st_size}B lfs>128M")
        return
    dst.parent.mkdir(parents=True, exist_ok=True)
    shutil.copy2(src, dst)


SESSION_ROOT = {"on": "/root/.officeagent-on/copilot", "off": "/root/.officeagent/copilot"}


def session_of(resp, iter_, at=""):
    """53 S.3/S.4: the leg's ghcp session dir -- the debug unit, LINKED not
    copied.  .ssg_sim.session when the leg wrote it (post S.3); else derived
    from traces.aserver[0] (= copilot session uuid) + the arm's lane root."""
    try:
        sim = json.loads(Path(resp).read_text(encoding="utf-8")).get("ssg_sim") or {}
    except (OSError, ValueError):
        return None
    if sim.get("session"):
        return sim["session"]
    sids = (sim.get("traces") or {}).get("aserver") or []
    if not sids:
        return None
    arm = iter_.split(".")[-2]
    root = SESSION_ROOT["on" if arm in ("on", "onx") else "off"]
    return {"box": at, "session_dir": f"{root}/session-state/{sids[0]}", "derived": True}


def copy_prg(session_dir, d, skipped, miss):
    """rsync <session_dir>/files/prg -> d/prg (beats the 1-day ask prune).
    The sql / officejs / answers live there as files -- nothing is parsed."""
    src = Path(session_dir) / "files" / "prg"
    if not src.is_dir():
        miss.append(f"no {src} (pruned, or other box)")
        return 0
    dst = d / "prg"
    dst.mkdir(parents=True, exist_ok=True)
    big = [f for f in src.rglob("*") if f.is_file() and f.stat().st_size > LFS_MAX]
    skipped += [f"{f} {f.stat().st_size}B lfs>128M" for f in big]
    if shutil.which("rsync"):
        subprocess.run(["rsync", "-a", f"--max-size={LFS_MAX}", f"{src}/", f"{dst}/"], check=False)
    else:
        for f in src.rglob("*"):
            if f.is_file() and f not in big:
                cp(f, dst / f.relative_to(src), [])
    # 92 Z: a 120 A.2 view's case.prg.db is a symlink into the shared store; rsync -a kept the LINK, so the
    # db never reached git (h4.debug held dangling links).  Replace each with the real file (<= LFS_MAX).
    for ln in sorted(dst.glob("*/case.prg.db")):
        if not ln.is_symlink():
            continue
        real = (src / ln.relative_to(dst)).resolve()
        ln.unlink()
        if real.is_file():
            cp(real, ln, skipped)
        else:
            miss.append(f"no {real} (case.prg.db store pruned)")
    # 120 A.2: a session view files/prg/<NAME>/ holds only .built + case.prg.db links into the shared store
    # (~/.copilot/prg-cache/<NAME>); plan-cache/ + the answer memo live in the STORE, so the copy above lost them
    # (MEASURED 119/S audit 18afd3: classifier read "missing plan-cache" as spec-prune).  Copy the store's plan-cache
    # (small json) next to the view and record where it came from.
    for v in sorted(src.glob("*/.built")):
        if not v.is_symlink():
            continue
        store = v.resolve().parent
        pc = store / "plan-cache"
        vd = dst / v.parent.name
        vd.mkdir(parents=True, exist_ok=True)
        (vd / "store.txt").write_text(f"{store}\n{'plan-cache' if pc.is_dir() else 'no plan-cache'}\n", encoding="utf-8")
        if pc.is_dir():
            for f in pc.rglob("*"):
                if f.is_file() and f.stat().st_size <= LFS_MAX:
                    cp(f, vd / "plan-cache" / f.relative_to(pc), [])
    lfs_track([dst])  # 92 Z: pair_bench write_debug calls copy_prg only -- its > 2M dbs must still go to LFS
    return sum(1 for f in dst.rglob("*") if f.is_file())


def lfs_track(dirs):
    """92 A: exact-path `git lfs track` for every copied file > LFS_MIN under dirs (deduped, once per collect)."""
    ga = EV / ".gitattributes"
    have = set(ga.read_text(encoding="utf-8").splitlines()) if ga.exists() else set()
    new = []
    for d in dirs:
        for f in sorted(Path(d).rglob("*")):
            if f.is_file() and not f.is_symlink() and f.stat().st_size > LFS_MIN and f.is_relative_to(EV):
                rel = str(f.relative_to(EV)).replace(" ", "[[:space:]]")
                line = f"/{rel} filter=lfs diff=lfs merge=lfs -text"
                if line not in have:
                    have.add(line)
                    new.append(line)
    if new:
        with ga.open("a", encoding="utf-8") as fh:
            fh.write("\n".join(new) + "\n")
    return len(new)


def _ssh_host(h):
    """row run host CPC-bazho-XXXXX -> its ~/.ssh/config fqdn alias; short aliases (c06, cj04) pass through."""
    return f"{h.lower()}.internal.cloudapp.net" if h.lower().startswith("cpc-") else h


def _skip_dst(d, sess_dir, path):
    """SKIPPED source path -> where collect() would have put it under d (None = unknown kind)."""
    prg = f"{sess_dir}/files/prg/" if sess_dir else None
    if prg and path.startswith(prg):
        return d / "prg" / path[len(prg):]
    if path.endswith("-final.xlsx"):
        return d / "final.xlsx"
    return None


def backfill(root, at, jobs=8, dry=False):
    """92 B: fetch the SKIPPED (<= LFS_MAX) files of every <root>/*/*/SKIPPED from their box."""
    from concurrent.futures import ThreadPoolExecutor
    work = {}  # host -> [(case dir, src path, size, dst)]
    for sk in sorted(root.glob("*/*/SKIPPED")):
        d = sk.parent
        try:
            sess = json.loads((d / "session.json").read_text(encoding="utf-8"))
        except (OSError, ValueError):
            sess = {}
        run_host = json.loads((d / "row.json").read_text(encoding="utf-8")).get("run", "").rpartition("@")[2]
        for line in sk.read_text(encoding="utf-8").splitlines():
            path, _, tail = line.rpartition(" ")
            if not path or tail in ("lfs>128M", "gone"):
                continue
            size = int(tail.rstrip("B"))
            if size > LFS_MAX:
                continue
            dst = _skip_dst(d, sess.get("session_dir"), path)
            host = (sess.get("box") if "/session-state/" in path else None) or run_host
            work.setdefault(host, []).append((d, path, size, dst))
    n = sum(len(v) for v in work.values())
    print(f"backfill: {n} SKIPPED lines <= {LFS_MAX}B on {len(work)} hosts", file=sys.stderr)
    if dry:
        for h, v in sorted(work.items()):
            print(f"{h}\t{len(v)}")
        return
    res = {}  # (d, path) -> "ok" | "gone" | "down"

    def run_host(host, items):
        local = host in at
        ssh = _ssh_host(host)
        if not local and subprocess.run(["ssh", "-o", "BatchMode=yes", "-o", "ConnectTimeout=10", ssh, "true"],
                                        capture_output=True).returncode != 0:
            return {(d, p): "down" for d, p, _, _ in items}
        out = {}
        for d, p, size, dst in items:
            if dst is None:
                out[(d, p)] = "down"
                continue
            if dst.is_file() and dst.stat().st_size == size:
                out[(d, p)] = "ok"
                continue
            dst.parent.mkdir(parents=True, exist_ok=True)
            if local:
                if Path(p).is_file():
                    shutil.copy2(p, dst)
            else:
                r = subprocess.run(["rsync", "-a", "-s", "-e", "ssh -o BatchMode=yes", f"{ssh}:{p}", str(dst)],
                                   capture_output=True, text=True)
                if r.returncode == 255:
                    out[(d, p)] = "down"
                    continue
            out[(d, p)] = "ok" if dst.is_file() else "gone"
        print(f"backfill: {host}: " + " ".join(f"{k}={list(out.values()).count(k)}" for k in ("ok", "gone", "down")),
              file=sys.stderr)
        return out

    with ThreadPoolExecutor(jobs) as ex:
        for out in ex.map(lambda kv: run_host(*kv), work.items()):
            res.update(out)
    dirs = sorted({d for d, _ in res})
    for d in dirs:
        keep = []
        for line in (d / "SKIPPED").read_text(encoding="utf-8").splitlines():
            path, _, tail = line.rpartition(" ")
            st = res.get((d, path))
            if st == "ok":
                continue
            keep.append(f"{line} gone" if st == "gone" else line)
        if keep:
            (d / "SKIPPED").write_text("\n".join(keep) + "\n", encoding="utf-8")
        else:
            (d / "SKIPPED").unlink()
    c = {k: list(res.values()).count(k) for k in ("ok", "gone", "down")}
    print(f"backfill: {c} ; {lfs_track(dirs)} new lfs track paths (> {LFS_MIN}B)", file=sys.stderr)


def _ts(name):
    m = TS_RE.match(name)
    return (dt.datetime.strptime(m.group(1), "%Y-%m-%dT%H-%M-%S-%fZ"), m.group(2)) if m else (None, None)


def copy_lserver(resp, sess, d, skipped, miss, corpus=None):
    """87 G.1: copy the L-server request stems of the leg's session into d/lserver/.
    -> number of request stems copied.  The session uuid is the last path part of
    session_dir; the agent's system prompt carries it, so a byte search is exact."""
    corpus = Path(corpus or LSERVER)
    uuid = Path((sess or {}).get("session_dir") or "").name
    t0, _ = _ts(Path(resp).name)
    if not corpus.is_dir() or not uuid or not t0:
        miss.append(f"no lserver stems (corpus={corpus} exists={corpus.is_dir()} uuid={uuid!r} leg_ts={t0})")
        return 0
    lo, hi = t0 - dt.timedelta(hours=3), t0 + dt.timedelta(minutes=15)
    key, hits = uuid.encode(), []
    for q in sorted(corpus.glob("*.json")):
        if q.name.endswith(".response.json"):
            continue
        t, rid = _ts(q.name)
        if t is None or not lo <= t <= hi:
            continue
        try:
            if key in q.read_bytes():
                hits.append((q, rid))
        except OSError:
            continue
    if not hits:
        miss.append(f"no lserver request in {corpus} has session {uuid} in [{lo:%H:%M}, {hi:%H:%M}]")
        return 0
    logs = {}
    want = {rid for _, rid in hits}
    for lf in sorted(corpus.glob("server.jsonl*")):
        try:
            for line in open(lf, encoding="utf-8", errors="replace"):
                m = re.search(r'"requestId":"([0-9a-f]{8})"', line)
                if m and m.group(1) in want:
                    logs.setdefault(m.group(1), []).append(line)
        except OSError:
            continue
    out, npair = d / "lserver", 0
    for q, rid in hits:
        cp(q, out / q.name, skipped)
        r = q.with_name(q.name[:-5] + ".response.json")
        if r.exists():
            cp(r, out / r.name, skipped)
            npair += 1
        elif logs.get(rid):
            out.mkdir(parents=True, exist_ok=True)
            lines = sorted(set(logs[rid]))
            (out / (q.name[:-5] + ".lserver.jsonl")).write_text("".join(lines), encoding="utf-8")
            ev = []
            for line in lines:
                try:
                    ev.append(json.loads(line))
                except ValueError:
                    pass
            first = lambda k: next((e[k] for e in ev if e.get(k) is not None), None)
            done = next((e for e in ev if str(e.get("msg", "")).endswith("_DONE")), {})
            stub = {"requestId": rid, "model": first("model"), "path": first("path"), "stream": True,
                    "promptFile": str(q), "ts": done.get("ts"), "success": bool(done) or None,
                    "done": {k: v for k, v in done.items() if k not in ("ts", "level", "requestId")},
                    "output": None, "synthesized_from": "server.jsonl (L-server logs no body for streamed calls)"}
            (out / r.name).write_text(json.dumps(stub, indent=2) + "\n", encoding="utf-8")
    if npair < len(hits):
        miss.append(f"lserver: {len(hits) - npair}/{len(hits)} streamed requests: <stem>.response.json is a "
                    "stub from server.jsonl (model/path/done, output=null); raw lines in <stem>.lserver.jsonl")
    return len(hits)


def collect(r, dry):
    run, _, at = r["run"].rpartition("@")
    iter_ = r["iter"]
    d = OUT / iter_.removeprefix(PREFIX) / r["case"].replace("/", "__")
    if dry:
        return d, "dry"
    if d.exists():
        shutil.rmtree(d)
    d.mkdir(parents=True)
    (d / "row.json").write_text(json.dumps(r, indent=2, sort_keys=True) + "\n", encoding="utf-8")
    hit, note = legs(run, iter_, r["case"])
    miss, skipped = [note] if note else [], []
    sess, nprg, nls = None, 0, 0
    if not hit:
        miss.append(f"no leg for {r['case']} under {run} ({r.get('error','')[:120]!r})")
    for p, td in hit:
        cp(p, d / p.name, skipped)
        s = p.with_name(p.name.replace(".response.json", ".stream.jsonl"))
        s.exists() and cp(s, d / s.name, skipped)
        tr = json.loads(p.read_text(encoding="utf-8")).get("ssg_sim", {}).get("traces") or {}
        sess = sess or session_of(p, iter_, at)
        # trace dir = traffic/traces/<staged stem>; match by its aserver conv ids
        for t in sorted((td / "traces").glob("*")):
            conv = [c.name for c in (t / "aserver").glob("*")]
            if set(conv) & set(tr.get("aserver") or []) or (
                    not tr.get("aserver") and t.name.rsplit("-", 1)[0] == cid_of(p)):
                for f in t.rglob("*"):
                    if f.is_file():
                        cp(f, d / "traces" / t.name / f.relative_to(t), skipped)
                # flat wserver-leg stage, or the pair runner's per-trace stage (automode 01 H.1)
                for fin in (STAGE / f"{t.name}-final.xlsx", STAGE / t.name / f"{t.name}-final.xlsx"):
                    if fin.exists():
                        cp(fin, d / "final.xlsx", skipped)
                        break
                break
        else:
            miss.append(f"no traces dir for {p.name} (aserver={tr.get('aserver')})")
    if Path(run).suffix == ".xlsx" and Path(run).exists():
        cp(Path(run), d / "final.xlsx", skipped)
    if sess:
        (d / "session.json").write_text(json.dumps(sess, indent=2) + "\n", encoding="utf-8")
        nprg = copy_prg(sess["session_dir"], d, skipped, miss)
        nls = sum(copy_lserver(p, sess, d, skipped, miss) for p, _ in hit[:1])
    elif hit:
        miss.append("no session (leg saw no aserver conversation)")
    if not (d / "final.xlsx").exists():
        miss.append("no final.xlsx")
    if miss:
        (d / "MISSING").write_text("\n".join(miss) + "\n", encoding="utf-8")
    if skipped:
        (d / "SKIPPED").write_text("\n".join(skipped) + "\n", encoding="utf-8")
    return d, f"legs={len(hit)} session={(sess or {}).get('session_dir')} prg={nprg} lserver={nls} miss={len(miss)}"


def index(prefix):
    """cihc.debug/index.md: one line per FAIL/ERROR ledger row -> its debug dir + session link."""
    out = [f"# {OUT.name} -- every {PREFIX.rstrip('.')} bench {'' if ALL else 'FAIL/ERROR '}row's run data",
           "", "Built by cluster/.github/skills/askbench/cihc/debug-collect.py (per box, then --index).",
           "Per dir: row.json (verdict/why), *.response.json + *.stream.jsonl (leg), traces/ (aserver",
           "events.jsonl + officeagent.log), final.xlsx, session.json, prg/ (copy of <session_dir>/files/prg), lserver/ (L-server request stems, Tier 2), MISSING.",
           "`session` = box:session_dir -- the ghcp session dir on that box (53 S.4); ssh there for the full state.", "",
           "| iter | case | verdict | box | session | files | prg sql | prg js | missing |",
           "|---|---|---|---|---|---|---|---|---|"]
    n = got = 0
    for r in sorted(rows(prefix), key=lambda r: (r["iter"], r["case"])):
        n += 1
        rel = f"{r['iter'].removeprefix(PREFIX)}/{r['case'].replace('/', '__')}"
        d = OUT / rel
        box = (r.get("run") or "").rpartition("@")[2]
        if not (d / "row.json").exists():
            out.append(f"| {r['iter']} | {r['case']} | {r['verdict']} | {box} | | NOT COLLECTED | | | |")
            continue
        got += 1
        sess = None
        if (d / "session.json").exists():
            try:
                sess = json.loads((d / "session.json").read_text(encoding="utf-8"))
            except ValueError:
                pass
        for resp in sorted(d.glob("*.response.json")):
            sess = sess or session_of(resp, r["iter"], box)
        link = f"`{sess.get('box') or box}:{sess['session_dir']}`" if sess else "-"
        files = sum(1 for f in d.rglob("*") if f.is_file())
        sq = len(list((d / "prg").rglob("*.sql")))
        js = len(list((d / "prg").rglob("*.js")))
        miss = (d / "MISSING").read_text(encoding="utf-8").strip().replace("\n", "; ").replace("|", "/")[:80] \
            if (d / "MISSING").exists() else ""
        out.append(f"| {r['iter']} | {r['case']} | {r['verdict']} | {box} | {link} | [{files}]({rel}/) | {sq} | {js} | {miss} |")
    out[2:2] = [f"**{got}/{n} rows collected.**", ""]
    (OUT / "index.md").write_text("\n".join(out) + "\n", encoding="utf-8")
    print(f"index.md: {got}/{n}")


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--at", default=f"{socket.gethostname().split('.')[0]},{os.environ.get('BOX','')}")
    ap.add_argument("--iter-prefix", default="cihc.")
    ap.add_argument("--out", default="cihc.debug", help="dir under askbench-eval")
    ap.add_argument("--all", action="store_true", help="every row, not only FAIL/ERROR")
    ap.add_argument("--case", action="append", help="only this case (repeatable; S1/CIH-04 or S1__CIH-04)")
    ap.add_argument("--iter", action="append", help="only this exact ledger iter (repeatable; 98 A.1)")
    ap.add_argument("--dry-run", action="store_true")
    ap.add_argument("--index", action="store_true", help="only (re)write <out>/index.md")
    ap.add_argument("--backfill", metavar="DIR", help="92 B: fetch <= 128M SKIPPED files under DIR (e.g. h4.debug) from their box")
    ap.add_argument("--jobs", type=int, default=8, help="--backfill: hosts in parallel")
    a = ap.parse_args()
    global OUT, ALL, PREFIX
    OUT, ALL, PREFIX = EV / a.out, a.all, a.iter_prefix
    if a.backfill:
        return backfill(EV / a.backfill, {x for x in a.at.split(",") if x}, a.jobs, a.dry_run)
    if a.index:
        return index(a.iter_prefix)
    at = {x for x in a.at.split(",") if x}
    n, done = 0, []
    for r in rows(a.iter_prefix):
        if (r.get("run") or "").rpartition("@")[2] not in at:
            continue
        if a.iter and r.get("iter") not in a.iter:
            continue
        if a.case and r["case"] not in a.case and r["case"].replace("/", "__") not in a.case:
            continue
        d, msg = collect(r, a.dry_run)
        n += 1
        done.append(d)
        print(f"{d.relative_to(EV)}\t{r['verdict']}\t{msg}")
    if done and not a.dry_run:
        print(f"debug-collect: {lfs_track(done)} new lfs track paths (> {LFS_MIN}B)", file=sys.stderr)
    print(f"debug-collect: {n} rows at {sorted(at)}", file=sys.stderr)


if __name__ == "__main__":
    main()
