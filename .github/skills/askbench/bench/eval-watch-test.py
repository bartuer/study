#!/usr/bin/env python3
"""eval-watch-test.py -- plan 77 C/D fixtures for `fleet.py eval-watch`, offline (stub ssh).
  python3 eval-watch-test.py           # C: live fan-in, dedup, history, DISCONNECTED, --once parity
  python3 eval-watch-test.py --curve   # + D: curves, eval-progress.sh --history, cli eval --iter
A stub `ssh` on PATH runs the remote command locally (`tail -F` kept only when STUB_FOLLOW=1, so
a fixture source without `done` hits EOF = a dropped stream).  No network, no model."""
import calendar, json, os, re, subprocess, sys, tempfile, time
from pathlib import Path

ROOT = Path(__file__).resolve().parents[4]
FLEET = ROOT / "bin/fleet.py"
T = Path(tempfile.mkdtemp(prefix="evwatch."))
PASS = FAIL = 0


def check(name, cond):
    global PASS, FAIL
    if cond:
        PASS += 1
        print("PASS", name)
    else:
        FAIL += 1
        print("FAIL", name)


(T / "bin").mkdir()
(T / "bin/ssh").write_text('#!/usr/bin/env bash\nwhile [ "${1#-}" != "$1" ]; do [ "$1" = -o ] && shift; shift; done\n'
                           'shift; c="$*"; [ "${STUB_FOLLOW:-0}" = 1 ] || c=${c/ -F / }\nexec bash -c "$c"\n')
os.chmod(T / "bin/ssh", 0o755)
ENV = dict(os.environ, PATH=f"{T}/bin:{os.environ['PATH']}", ASKBENCH_EVAL=str(T / "ev"))


def ev(box, shard, seq, event, ts, verdict=None, calls=1, total=None):
    e = {"schema": 1, "ts": ts, "iter": "it", "shard": shard, "box": box, "seq": seq, "event": event,
         "case": None if event != "question" else f"c{seq}", "qid": None if event != "question" else "c1",
         "verdict": verdict, "wall_ms": 100, "calls": calls if event == "question" else 0}
    if event == "start":
        e["total"] = total
    return e


def shard_log(path, box, shard, n, done, t0=0, step=20, base="2026-10-04T00:00:00"):
    """n question events (odd seq PASS) at t0+k*step seconds; optional done."""
    s0 = calendar.timegm(time.strptime(base, "%Y-%m-%dT%H:%M:%S"))
    ts = lambda k: time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime(s0 + t0 + k * step))
    rows = [ev(box, shard, 1, "start", ts(0), total=n + (0 if done else 2))]
    for k in range(1, n + 1):
        rows.append(ev(box, shard, k + 1, "question", ts(k), "PASS" if k % 2 else ("ERROR" if k == 4 else "FAIL")))
    if done:
        rows.append(ev(box, shard, n + 2, "done", ts(n)))
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text("".join(json.dumps(r) + "\n" for r in rows))
    return rows


def watch(*args, env=None):
    return subprocess.run([sys.executable, str(FLEET), "eval-watch", *args], env=env or ENV,
                          capture_output=True, text=True)


def total_line(out):
    return [l for l in out.splitlines() if l.startswith("TOTAL")][-1]


def counters(line):   # TOTAL STATE n/tot PASS FAIL ERROR (q/min, calls) -- drop LAST
    return line.split()[:6] + line.split()[7:8]


# ---- C: three sources: box A shard 1 DONE, box A shard 2 dropped mid-run, box C silent ------
P1 = shard_log(T / "rA/s1.jsonl", "ba", 1, 5, True)
P2 = shard_log(T / "rA/s2.jsonl", "ba", 2, 3, False)
SRC = ["--source", f"ba:{T}/rA/s1.jsonl", "--source", f"ba:{T}/rA/s2.jsonl", "--source", f"bc:{T}/none.jsonl"]
r = watch("it", *SRC)
H = T / "ev/it/history.jsonl"
hist = [json.loads(l) for l in H.read_text().splitlines()] if H.exists() else []
check(f"C1 live run exits 1 when a source dropped (rc={r.returncode})", r.returncode == 1)
check("C1 every source streamed: history holds all 7+4 events", len(hist) == 11)
last = r.stdout.split("BOX/SHARD")[-1]
check("C2 shard 1 DONE 5/5 PASS 3 FAIL 1 ERROR 1 calls 5",
      re.search(r"ba/1\s+DONE\s+5/5\s+3\s+1\s+1\s+[\d.]+\s+5\s", last) is not None)
check("C4 dropped shard 2 = DISCONNECTED with its 3 emitted counts kept",
      re.search(r"ba/2\s+DISCONNECTED\s+3/5\s+2\s+1\s+0\s", last) is not None)
check("C4 silent source distinct: 'DISCONNECTED (no events)'", f"bc:{T}/none.jsonl DISCONNECTED (no events)" in last)
check("C2 TOTAL 8/10 PASS 5 calls 8, state DISCONNECTED",
      re.search(r"TOTAL\s+DISCONNECTED\s+8/10\s+5\s+2\s+1\s+[\d.]+\s+8\s", last) is not None)
renders = r.stdout.count("BOX/SHARD")
check(f"C4 renders only on events: {renders} renders = 11 events + 2 EOF renders", renders == 13)
# C3 reconnect: rerun the same sources -> nothing new in history, same counters
before = H.read_text()
r2 = watch("it", *SRC)
check("C3 reconnect/replay appends no duplicate history rows", H.read_text() == before)
check("C3 reconnect re-renders only at EOF (no event is new)", r2.stdout.count("BOX/SHARD") == 2)
check("C3 reconnect counters unchanged", counters(total_line(r2.stdout)) == counters(total_line(r.stdout)))
# C5 --once replay = live final counters; and no ssh used
r3 = watch("it", "--once", env=dict(ENV, PATH="/usr/bin:/bin"))
check(f"C5 --once rc 0 without ssh (rc={r3.returncode})", r3.returncode == 0)
c5 = [l for l in r3.stdout.splitlines() if l.startswith("ba/")]
c5_live = [l for l in last.splitlines() if l.startswith("ba/")]
check("C5 --once shard counters = live (state from events: shard 2 RUN in replay)",
      [x.split()[2:6] for x in c5] == [x.split()[2:6] for x in c5_live])
check("C5 --once TOTAL n/PASS/FAIL/ERROR/calls = live",
      total_line(r3.stdout).split()[2:6] + total_line(r3.stdout).split()[7:8] == counters(total_line(r.stdout))[2:])
# C1 real follow: watcher tails -F, events appended later, exits on done (no poll/sleep in watcher)
F = T / "rB/s1.jsonl"
rows = shard_log(F, "bb", 1, 2, True)
F.write_text("".join(json.dumps(x) + "\n" for x in rows[:2]))
p = subprocess.Popen([sys.executable, str(FLEET), "eval-watch", "itf", "--source", f"bb:{F}"],
                     env=dict(ENV, STUB_FOLLOW="1"), stdout=subprocess.PIPE, text=True)
p.stdout.readline()                    # first render = first event arrived
with F.open("a") as f:
    f.writelines(json.dumps(x) + "\n" for x in rows[2:])
try:
    out, _ = p.communicate(timeout=30)   # test-side guard only
    check(f"C1 follow mode ends on `done` (rc={p.returncode})", p.returncode == 0)
    check("C1 follow mode final TOTAL DONE 2/2", re.search(r"TOTAL\s+DONE\s+2/2", out) is not None)
except subprocess.TimeoutExpired:
    p.kill()
    check("C1 follow mode ends on `done`", False)
# a re-run shard: older start..done in the same file must not end the watch early
G = T / "rC/s1.jsonl"
old = shard_log(G, "bd", 1, 2, True)
new = shard_log(T / "tmp.jsonl", "bd", 1, 3, True, t0=600)
for x in new:
    x["seq"] += len(old)
G.write_text("".join(json.dumps(x) + "\n" for x in old + new))
r4 = watch("itr", "--source", f"bd:{G}")
check("C2 re-run shard counts from its latest start (3/3, not 5)",
      re.search(r"bd/1\s+DONE\s+3/3\s", r4.stdout.split("BOX/SHARD")[-1]) is not None)
# C4 idle-safety: a long-idle live runner keeps the watch open (no timeout); a runner that
# dies without `done` ends it as ABORTED (tail --pid + writer-exited sentinel), not a hang
W = T / "rE/s1.jsonl"
run = subprocess.Popen(["sleep", "300"])
wr = shard_log(W, "be", 1, 1, False)
wr[0]["pid"] = run.pid
W.write_text("".join(json.dumps(x, separators=(",", ":")) + "\n" for x in wr))
p = subprocess.Popen([sys.executable, str(FLEET), "eval-watch", "ite", "--source", f"be:{W}"],
                     env=dict(ENV, STUB_FOLLOW="1"), stdout=subprocess.PIPE, text=True)
p.stdout.readline()
try:
    p.wait(timeout=4)
    check("C4 idle live runner: watch stays open", False)
except subprocess.TimeoutExpired:
    check("C4 idle live runner (4s, no events): watch stays open", True)
run.kill(); run.wait()
try:
    out, _ = p.communicate(timeout=30)   # test-side guard only
    check(f"C4 runner died without done -> ABORTED, rc 1 (rc={p.returncode})",
          p.returncode == 1 and re.search(r"be/1\s+ABORTED\s+1/3", out) is not None)
except subprocess.TimeoutExpired:
    p.kill()
    check("C4 runner died without done -> watch ends", False)
check("live: no history -> --once exits 2", watch("nohist", "--once").returncode == 2)

if "--curve" in sys.argv:
    # D1 curves over a midnight wrap: shard events 23:58..00:03 + a second shard on the same box
    shard_log(T / "rD/s1.jsonl", "bx", 1, 12, True, step=30, base="2026-10-03T23:58:00")
    shard_log(T / "rD/s2.jsonl", "bx", 2, 6, False, step=40, base="2026-10-03T23:59:00")
    r = watch("itc", "--source", f"bx:{T}/rD/s1.jsonl", "--source", f"bx:{T}/rD/s2.jsonl")
    o = watch("itc", "--once").stdout
    lines = o.splitlines()
    check("D4 two shards on one box = two rows", sum(l.startswith("bx/") for l in lines) == 2)
    check("D1 curve header spans the midnight wrap ..00:0x",
          re.search(r"-- curves, 60 x 1-min buckets UTC 23:0\d\.\.00:0\d", o) is not None)
    g = next(l for l in lines if l.startswith("graded/min"))
    bars = g.split("|")[1]
    check("D1 graded/min sparkline 60 buckets, max 4 (00:01 = 2 s1 + 2 s2)", len(bars) == 60 and g.endswith("max 4"))
    check("D1 calls/min and PASS% cum lines present",
          any(l.startswith("calls/min  |") for l in lines) and any(l.startswith("PASS% cum  |") for l in lines))
    pc = next(l for l in lines if l.startswith("PASS% cum"))
    check("D1 cumulative PASS% = 9/18 = 50.0%", pc.endswith("now 50.0%"))
    check("D1 every line <= 100 columns", max(len(l) for l in lines) <= 100)
    # D4 partial history + duplicate rows in history (reconnect artefact) -> same counters
    H = T / "ev/itc/history.jsonl"
    hl = H.read_text().splitlines()
    (T / "part.jsonl").write_text("\n".join(hl[:5] + hl[:5] + ["not json"]) + "\n")
    rp = watch("itc", "--once", str(T / "part.jsonl"))
    first = [json.loads(l) for l in hl[:5]]   # arrival order of 2 concurrent sources varies
    nq = sum(e["event"] == "question" for e in first)
    check(f"D4 partial+duplicated history counts each event once (TOTAL {nq} graded)",
          re.search(rf"TOTAL\s+RUN\s+{nq}/", rp.stdout) is not None)
    (T / "empty.jsonl").write_text("")
    re_ = watch("itc", "--once", str(T / "empty.jsonl"))
    check("D4 empty history: rc 0, 'no question events yet'", re_.returncode == 0 and "no question events yet" in re_.stdout)
    # D2 eval-progress.sh --history ITER == fleet.py eval-watch ITER --once
    ep = subprocess.run(["bash", str(ROOT / ".github/skills/askbench/eval-progress.sh"), "--history", "itc"],
                        env=ENV, capture_output=True, text=True)
    check("D2 eval-progress.sh --history = eval-watch --once", ep.returncode == 0 and ep.stdout == o)
    # D3 cli eval --iter ITER [--once|--source ...] reaches eval-watch
    cl = subprocess.run(["bash", str(ROOT / "bin/cli-sessions.sh"), "eval", "--iter", "itc", "--once"],
                        env=dict(ENV, CLI_FEED="0"), capture_output=True, text=True)
    check("D3 cli eval --iter ITER --once = eval-watch --once", cl.returncode == 0 and cl.stdout == o)
    cs = subprocess.run(["bash", str(ROOT / "bin/cli-sessions.sh"), "eval", "--iter", "itd",
                         "--source", f"bx:{T}/rD/s1.jsonl"], env=dict(ENV, CLI_FEED="0"), capture_output=True, text=True)
    check("D3 cli eval --iter ITER --source live = DONE 12/12", re.search(r"TOTAL\s+DONE\s+12/12", cs.stdout) is not None)

# 11w (2026-10-13): a retried case = ONE graded row with its LAST verdict (RETRY -> ERROR)
sys.path.insert(0, str(ROOT / "bin"))
import fleet as _fl
_v = _fl.EvalView(None)
for k, (vd, ts) in enumerate([(None, "00:00:00"), ("RETRY", "00:01:00"), ("PASS", "00:02:00")], 1):
    e = {"schema": 1, "ts": f"2026-10-13T{ts}Z", "iter": "rt", "box": "b", "shard": 1, "seq": k,
         "event": "start" if k == 1 else "question", "case": None if k == 1 else "S2/x", "qid": None,
         "verdict": vd, "calls": 0, "total": 1}
    _v.add(e, write=False)
_r = list(_v.rows().values())[0]
check("R1 retried case folds to one row, last verdict wins (n=1 PASS=1 ERROR=0)",
      (_r["n"], _r["PASS"], _r["ERROR"]) == (1, 1, 0))
print(f"== eval-watch-test: {PASS} pass, {FAIL} fail")
sys.exit(1 if FAIL else 0)
