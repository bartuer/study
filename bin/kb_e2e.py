#!/usr/bin/env python3
"""Plan 09 F.1 (and 06-11 F.1), part 2: a scripted student session through lab/item.html -> rows in yqe -> mastery.py weak.

    python3 bin/kb_e2e.py run --subject biology [--user _selftest] [--sittings 3] [--minutes 30] [--seed 1]
                              [--base http://127.0.0.1:8088] [--push]

A headless Chromium plays a student with 3 hidden weak points (drawn like kb.py simulate --subject: seed, from the points
with >= 3 good items).  For every item the page shows, the student is right iff the item tests none of the weak points:
a choice item -> taps the key (or a wrong option), an open item -> opens the answer + solutions and taps check / x.
One sitting = the page's own 30-min clock (sum of time_s); the page asks GET /kbnext after each answer.
Then: the session's rows are read back from lab/attempts (by session id), synced to yqe (only these rows; --push = the
real yqe, else a throwaway bare clone), and mastery.py weak must rank the 3 hidden points on top.  Prints one JSON line.
"""
import argparse
import json
import os
import random
import subprocess
import sys
import tempfile
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "bin"))
import attempts  # noqa: E402
import kb  # noqa: E402
import mastery  # noqa: E402
import record  # noqa: E402

JS = r"""
const { chromium } = require(process.env.PLAYWRIGHT_CORE || 'playwright-core');
(async () => {
  const [base, subject, user, minutes, sittings, weakJson] = process.argv.slice(2);
  const weak = new Set(JSON.parse(weakJson));
  const b = await chromium.launch({ ...(process.env.CHROMIUM ? { executablePath: process.env.CHROMIUM } : {}),
    args: ['--use-angle=swiftshader', '--enable-unsafe-swiftshader'] });
  const out = { sessions: [], items: [], errors: [], figures: 0, solutions_shown: 0, tex_errors: [] };
  for (let s = 0; s < Number(sittings); s++) {
    const p = await b.newPage({ viewport: { width: 820, height: 1180 } });
    p.on('pageerror', e => out.errors.push(String(e).slice(0, 160)));
    await p.goto(`${base}/lab/item.html?s=${subject}&m=${minutes}&u=${user}`);
    out.sessions.push(await p.evaluate(() => who.session));
    for (let k = 0; k < 400; k++) {
      await p.waitForFunction(() => window.__item && (window.__item.finished || (window.__item.item && !window.__item.done
        && document.querySelector('.stem'))), null, { timeout: 120000 });
      const st = await p.evaluate(() => ({ fin: !!__item.finished, it: __item.finished ? null : { id: __item.item.id,
        type: __item.item.type, knowledge: __item.item.knowledge, answer: __item.item.answer, time_s: __item.item.time_s,
        nopts: document.querySelectorAll('.opts button').length, imgs: document.querySelectorAll('#card img').length } }));
      if (st.fin) break;
      const it = st.it, right = !it.knowledge.some(x => weak.has(x));
      out.figures += it.imgs;
      if (it.nopts) {
        const keys = await p.$$eval('.opts button', bs => bs.map(b => b.dataset.k));
        const key = String(it.answer).replace(/[^A-H]/g, '');
        const pick = right ? key[0] : keys.find(x => !key.includes(x));
        await p.click(`.opts button[data-k="${pick}"]`);
      } else {
        await p.click('#show'); await p.waitForSelector('#gOk');
        await p.click(right ? '#gOk' : '#gBad');
      }
      out.solutions_shown += await p.$$eval('.sol', x => x.length);
      await p.waitForTimeout(50);
      if (await p.$$eval('mjx-merror, [data-mjx-error]', x => x.length)) out.tex_errors.push(it.id);
      out.items.push({ sitting: s + 1, id: it.id, right, time_s: it.time_s, type: it.type });
      await p.waitForSelector('#next:not([hidden])'); await p.click('#next');
    }
    out.weakShown = await p.evaluate(() => (__item.weak || []).map(w => w.point));
    await p.evaluate(() => who.flush()); await p.waitForTimeout(600); await p.close();
  }
  await b.close(); console.log(JSON.stringify(out));
})().catch(e => { console.error(e); process.exit(1); });
"""


def hidden_weak(subject, seed, n=3):
    know = kb.read_knowledge(subject); P = {k["id"] for k in know}
    good = {}
    for it in kb.read_items(subject):
        if (it.get("quality") or 0) >= .8 and it.get("knowledge") and it.get("time_s") and all(x in P for x in it["knowledge"]):
            for x in it["knowledge"]:
                good[x] = good.get(x, 0) + 1
    return sorted(random.Random(seed).sample(sorted(x for x in P if good.get(x, 0) >= 3), n))


def run(subject, user, sittings, minutes, seed, base, push):
    weak = hidden_weak(subject, seed)
    env = dict(os.environ)
    env.setdefault("PLAYWRIGHT_CORE", "/tmp/node_modules/playwright-core")
    env.setdefault("CHROMIUM", "/root/.cache/ms-playwright/chromium_headless_shell-1228/chrome-headless-shell-linux64/chrome-headless-shell")
    js = Path(tempfile.mkdtemp(prefix="kb-e2e.")) / "s.cjs"; js.write_text(JS)
    t0 = time.time()
    p = subprocess.run(["node", str(js), base, subject, user, str(minutes), str(sittings), json.dumps(weak)],
                       capture_output=True, text=True, env=env, timeout=3600)
    if p.returncode:
        print(p.stderr[-1500:]); print("KB E2E FAIL (browser)"); return 1
    s = json.loads(p.stdout.strip().splitlines()[-1])
    time.sleep(1)
    mine = [r for r in attempts.rows_since(set()) if r.get("session") in s["sessions"]]
    answers = [r for r in mine if r.get("event") == "answer"]
    # rows -> yqe: only this session's rows
    if push:
        repo = record.REPO
        subprocess.run(["git", "-C", repo, "pull", "-q", "--rebase"], check=False)
    else:
        repo = tempfile.mkdtemp(prefix="kb-e2e-yqe."); e2 = dict(os.environ, GIT_LFS_SKIP_SMUDGE="1")
        subprocess.run(["git", "clone", "-q", "--bare", record.REPO, f"{repo}/o.git"], check=True, env=e2)
        subprocess.run(["git", "clone", "-q", f"{repo}/o.git", f"{repo}/c"], check=True, env=e2); repo = f"{repo}/c"
        record.git(repo, "config", "user.email", "kb-e2e@study"); record.git(repo, "config", "user.name", "kb e2e")
    rc, sent = attempts.sync(repo, only=lambda r: r.get("session") in s["sessions"])
    if push and rc == 0:
        sy = attempts.SYNCED
        with sy.open("a") as f:
            f.write("".join(r["id"] + "\n" for r in sent))
    landed = set()
    for f in Path(repo, "events", user).glob("*.jsonl"):
        landed |= {json.loads(l)["id"] for l in f.read_text().splitlines() if l.strip()}
    # mastery.py weak over yqe (the repo the rows landed in)
    rows = mastery.weak(user, subject, repo=repo, db=":memory:", k=10, as_json=False) if rc == 0 else []
    top = [r["point"] for r in rows[:3]]
    checks = {
        "every shown item answered (rows = items)": len(answers) == len(s["items"]),
        "per sitting time_s <= minutes": all(sum(i["time_s"] for i in s["items"] if i["sitting"] == k) <= minutes * 60
                                             for k in range(1, sittings + 1)),
        "solutions shown side by side (>= 2 per item on average)": s["solutions_shown"] >= 2 * len(s["items"]),
        "no page errors": not s["errors"],
        "one who.js session per sitting (no reload)": len({r["session"] for r in mine}) == sittings,
        "no TeX errors on shown items": not s["tex_errors"],
        "rows synced to yqe": rc == 0 and {r["id"] for r in mine} <= landed,
        "mastery.py weak top-3 == hidden weak": sorted(top) == weak,
    }
    for k, v in checks.items():
        print(f"  {'ok ' if v else 'BAD'} {k}")
    summ = {"subject": subject, "user": user, "weak": weak, "top3": top, "sittings": sittings,
            "items": len(s["items"]), "wrong": sum(not i["right"] for i in s["items"]),
            "per_sitting": [sum(1 for i in s["items"] if i["sitting"] == k) for k in range(1, sittings + 1)],
            "figures_shown": s["figures"], "rows": len(mine), "yqe": repo if not push else "pushed",
            "page_weak": s.get("weakShown"), "tex_errors": s["tex_errors"][:5], "secs": round(time.time() - t0)}
    print(json.dumps(summ, ensure_ascii=False))
    ok = all(checks.values())
    print("KB E2E PASS" if ok else "KB E2E FAIL")
    return 0 if ok else 1


if __name__ == "__main__":
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("cmd", choices=["run"])
    ap.add_argument("--subject", default="biology"); ap.add_argument("--user", default="_selftest")
    ap.add_argument("--sittings", type=int, default=3); ap.add_argument("--minutes", type=float, default=30)
    ap.add_argument("--seed", type=int, default=1); ap.add_argument("--base", default="http://127.0.0.1:8088")
    ap.add_argument("--push", action="store_true")
    a = ap.parse_args()
    sys.exit(run(a.subject, a.user, a.sittings, a.minutes, a.seed, a.base, a.push))
