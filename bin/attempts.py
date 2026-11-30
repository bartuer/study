#!/usr/bin/env python3
"""Card events: lab/attempts/<day>.jsonl (written by lab/serve.py POST /attempt, from lab/who.js) -> the private yqe repo
(plan 05 Phase B; owner 2026-11-30T10:51Z, translated from Chinese: "a very simple way to record which user is using these
cards, and record in detail the wrong, stuck, slow, missed ones and durations; DuckDB in the backend").

    python3 bin/attempts.py sync [--repo /workspace/yqe]   # new rows since the last sync -> yqe events/<user>/<yyyy-mm>.jsonl
    python3 bin/attempts.py selftest                        # the G4 test tool (plan 05 B.4)

sync is idempotent: a row is identified by its id; lab/attempts/.synced keeps the ids already pushed (one per line), so
re-running sends nothing twice.  Rows go through bin/record.py (same schema check, same git retry loop).  Run hourly from
cron on c16:  7 * * * *  cd /workspace/study && python3 bin/attempts.py sync >> /tmp/attempts-sync.log 2>&1

selftest: a headless Chromium session (user _selftest, a fresh device) on 2 deck pages through the real server --
  bank2d.html quiz: card 1 tapped RIGHT after one replay, card 2 tapped WRONG then left to TIME OUT (9 s reveal);
  deck.html (a block deck): card 1 answered right.
Then it checks the rows that reached lab/attempts (by the session ids it created) and syncs them into a throwaway bare
clone of yqe (bin/record.py --selftest pattern, no pollution), and checks the same rows landed there.
"""
import json
import os
import subprocess
import sys
import tempfile
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "bin"))
import record  # noqa: E402

ATT = ROOT / "lab/attempts"
SYNCED = ATT / ".synced"


def rows_since(done):
    out = []
    for f in sorted(ATT.glob("*.jsonl")):
        for ln in f.read_text(encoding="utf-8").splitlines():
            if not ln.strip():
                continue
            r = json.loads(ln)
            if r.get("id") and r["id"] not in done:
                r.pop("received_at", None)
                out.append(r)
    return out


def sync(repo=record.REPO, only=None):
    done = set(SYNCED.read_text().split()) if SYNCED.exists() else set()
    rows = [r for r in rows_since(done) if only is None or only(r)]
    if not rows:
        print("attempts sync: nothing new"); return 0, []
    good, bad, rc = record.record([json.dumps(r, ensure_ascii=False) for r in rows], repo, f"attempts sync: {len(rows)} card events")
    if rc == 0 and only is None:
        with SYNCED.open("a") as f:
            f.write("".join(r["id"] + "\n" for r in rows))
    print(f"attempts sync: {len(good)} rows -> {repo}, rejected {len(bad)}, push rc {rc}")
    return rc, rows


SELF_JS = r"""
const { chromium } = require(process.env.PLAYWRIGHT_CORE || 'playwright-core');
(async () => {
  const b = await chromium.launch({ executablePath: process.env.CHROMIUM, args: ['--use-angle=swiftshader', '--enable-unsafe-swiftshader'] });
  const base = process.argv[2], out = {};
  // stub the audio: a clip "plays" for 300 ms (the timings, not the sound, are under test)
  const stub = () => { let c; Object.defineProperty(window, 'clip', { configurable: true, set(v) { c = v; v.play = () => new Promise(r => setTimeout(() => r('clip'), 300)); }, get() { return c; } }); };
  // 1) bank2d quiz: right after a replay, then wrong + timeout
  let p = await b.newPage({ viewport: { width: 820, height: 1180 } }); await p.addInitScript(stub);
  await p.goto(base + '/lab/bank2d.html?u=_selftest'); await p.waitForFunction(() => window.__place && window.who);
  out.s1 = await p.evaluate(() => who.session);
  await p.click('#quizB'); await p.waitForTimeout(800);
  const target = () => p.evaluate(() => document.getElementById('w').textContent.replace(' 🔊', ''));
  const spotOf = w => p.evaluate(w => { const i = [...document.querySelectorAll('.chips button')].findIndex(b => b.textContent === w);
    const r = document.querySelectorAll('.spot')[i].getBoundingClientRect(); return [r.x + r.width / 2, r.y + r.height / 2, i]; }, w);
  let t1 = await target(); out.card1 = t1;
  await p.click('#w'); await p.waitForTimeout(500);                    // replay
  // a point that hits the target: sample its shape until pick says so
  const hitPoint = w => p.evaluate(w => { const fr = document.getElementById('frame').getBoundingClientRect(); const words = [...document.querySelectorAll('.chips button')].map(b => b.textContent);
    const g = document.querySelectorAll('.spot')[words.indexOf(w)], pts = g.querySelector('polygon').getAttribute('points').split(' ').map(s => s.split(',').map(Number));
    const xs = pts.map(q => q[0]), ys = pts.map(q => q[1]);
    for (let a = 1; a < 12; a++) for (let c = 1; c < 12; c++) { const x = Math.min(...xs) + (Math.max(...xs) - Math.min(...xs)) * a / 12, y = Math.min(...ys) + (Math.max(...ys) - Math.min(...ys)) * c / 12;
      const sx = fr.left + x / 1000 * fr.width, sy = fr.top + y / 1000 * fr.height; const h = window.__place.pick(sx, sy); if (h[0] === w) return [sx, sy]; } return null; }, w);
  const missPoint = w => p.evaluate(w => { const fr = document.getElementById('frame').getBoundingClientRect();
    for (let a = 1; a < 30; a++) for (let c = 1; c < 30; c++) { const sx = fr.left + fr.width * a / 30, sy = fr.top + fr.height * c / 30, h = window.__place.pick(sx, sy);
      if (h.length && !h.includes(w)) return [sx, sy, h[0]]; } return null; }, w);
  let hp = await hitPoint(t1); await p.mouse.click(hp[0], hp[1]); await p.waitForTimeout(2500);   // right -> next
  let t2 = await target(); out.card2 = t2;
  const mp = await missPoint(t2); out.wrongTapped = mp[2]; await p.mouse.click(mp[0], mp[1]);      // wrong
  await p.waitForTimeout(11000);                                       // no more taps: 9 s timeout -> reveal -> next
  out.card3 = await target();
  await p.goto('about:blank'); await p.waitForTimeout(300); await p.close();   // navigating away fires pagehide -> card 3 "leave"
  // 2) deck.html (block deck): card 1 answered right
  p = await b.newPage({ viewport: { width: 390, height: 844 } }); await p.addInitScript(stub);
  await p.goto(base + '/lab/deck.html?set=t_money_0&u=_selftest'); await p.waitForFunction(() => window.who && document.querySelectorAll('#choices button').length);
  out.s2 = await p.evaluate(() => who.session);
  await p.click('#speak'); await p.waitForTimeout(600);
  out.card4 = await p.evaluate(() => document.getElementById('bw').textContent);
  await p.evaluate(w => [...document.querySelectorAll('#choices button')].find(b => b.textContent === w).click(), out.card4);
  await p.waitForTimeout(500); await p.close();
  await b.close(); console.log(JSON.stringify(out));
})().catch(e => { console.error(e); process.exit(1); });
"""


def selftest():
    env = dict(os.environ)
    env.setdefault("PLAYWRIGHT_CORE", "/tmp/node_modules/playwright-core")
    env.setdefault("CHROMIUM", "/root/.cache/ms-playwright/chromium_headless_shell-1228/chrome-headless-shell-linux64/chrome-headless-shell")
    js = Path(tempfile.mkdtemp(prefix="attempts-selftest.")) / "s.cjs"; js.write_text(SELF_JS)
    t0 = time.time()
    p = subprocess.run(["node", str(js), "http://127.0.0.1:8088"], capture_output=True, text=True, env=env, timeout=180)
    if p.returncode:
        print(p.stderr[-800:]); print("SELFTEST FAIL (browser)"); return 1
    s = json.loads(p.stdout.strip().splitlines()[-1])
    time.sleep(1)
    mine = [r for r in rows_since(set()) if r.get("session") in (s["s1"], s["s2"])]
    def has(**kw): return [r for r in mine if all(r.get(k) == v for k, v in kw.items())]
    checks = {
        "card1 right after 1 replay": bool(has(card=s["card1"], event="answer", outcome="right", replays=1)),
        "card2 wrong tap": bool(has(card=s["card2"], event="tap", outcome="wrong", tapped=s["wrongTapped"])),
        "card2 timeout reveal >= 9 s": any(r["ms_to_answer"] >= 9000 for r in has(card=s["card2"], event="reveal", outcome="timeout")),
        "card3 shown + left": bool(has(card=s["card3"], event="show")) and bool(has(card=s["card3"], event="leave", outcome="skipped")),
        "deck.html card right": bool(has(card=s["card4"], deck="t_money_0", event="answer", outcome="right", form="block")),
        "durations on answers": all(r.get("ms_to_answer") is not None and r.get("ms_on_card") is not None for r in has(event="answer")),
        "user/device/session": all(r["user"] == "_selftest" and r["device"].startswith("D") for r in mine),
    }
    # sync ONLY these rows into a throwaway bare clone of yqe
    tmp = tempfile.mkdtemp(prefix="attempts-yqe."); e2 = dict(os.environ, GIT_LFS_SKIP_SMUDGE="1")
    subprocess.run(["git", "clone", "-q", "--bare", record.REPO, f"{tmp}/o.git"], check=True, env=e2)
    subprocess.run(["git", "clone", "-q", f"{tmp}/o.git", f"{tmp}/c"], check=True, env=e2)
    record.git(f"{tmp}/c", "config", "user.email", "selftest@study"); record.git(f"{tmp}/c", "config", "user.name", "attempts selftest")
    rc, sent = sync(f"{tmp}/c", only=lambda r: r.get("session") in (s["s1"], s["s2"]))
    landed = []
    for f in Path(f"{tmp}/c/events/_selftest").glob("*.jsonl"):
        landed += [json.loads(l)["id"] for l in f.read_text().splitlines() if l.strip()]
    checks["synced to yqe (bare clone), push rc 0"] = rc == 0 and {r["id"] for r in mine} <= set(landed)
    for k, v in checks.items():
        print(f"  {'ok ' if v else 'BAD'} {k}")
    print(f"rows {len(mine)} (sessions {s['s1']}, {s['s2']}); cards {s['card1']}, {s['card2']} (wrong tap {s['wrongTapped']}), "
          f"{s['card3']}, deck {s['card4']}; {time.time() - t0:.0f} s")
    ok = all(checks.values())
    print("SELFTEST PASS" if ok else "SELFTEST FAIL")
    return 0 if ok else 1


if __name__ == "__main__":
    cmd = sys.argv[1] if len(sys.argv) > 1 else ""
    if cmd == "sync":
        repo = sys.argv[sys.argv.index("--repo") + 1] if "--repo" in sys.argv else record.REPO
        sys.exit(sync(repo)[0])
    if cmd == "selftest":
        sys.exit(selftest())
    print(__doc__); sys.exit(2)
