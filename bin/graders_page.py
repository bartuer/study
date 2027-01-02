#!/usr/bin/env python3
"""Plan 23 F.2 (G4): build lab/play/mark/graders.html -- the grader status page for the owner.

    python3 bin/graders_page.py      # writes lab/play/mark/graders.html from the template graders.tmpl.html

Data: bin/grade.py status (per profile: Beijing items, official answers, gold rubrics, single-rubric probe, state),
data/grader/panels.json (the S.5 rubric panels per profile), the probes in kb/.../probe.<tag>.jsonl (marker = official
rubric, setter = generated rubric), data/grader/exact.probe.json (F.1).  User-facing labels live in the template.
"""
import html, json, re, subprocess, sys, time
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "bin"))
CFG = json.loads((ROOT / "data/grader/profiles.json").read_text(encoding="utf-8"))["profiles"]
PANELS = json.loads((ROOT / "data/grader/panels.json").read_text(encoding="utf-8"))
TMPL = (ROOT / "lab/play/mark/graders.tmpl.html").read_text(encoding="utf-8")


def status_rows():
    out = subprocess.run([sys.executable, str(ROOT / "bin/grade.py"), "status"], capture_output=True, text=True, cwd=ROOT,
                         env={"GRADE_WORKTREE": "1", "PATH": "/usr/bin:/bin"}).stdout
    rows = {}
    for l in out.splitlines()[1:]:
        m = re.match(r"(\S+)\s+(\d+)\s+(\d+)\s+(\d+)\s+(\S+)\s+(\S+)\s+(\S+)\s+(.*)", l)
        if m:
            rows[m[1]] = dict(beijing=int(m[2]), official=int(m[3]), gold=int(m[4]), probe=m[5], full=m[6], state=m[7], plan=m[8])
    return rows


def probe(prof, tag):
    d = ROOT / CFG[prof]["dir"]
    return {(r["item"], r["variant"]): r for r in map(json.loads, open(d / f"probe.{tag}.jsonl", encoding="utf-8")) if r.get("gen") is not None}


def panel_numbers(prof, tags):
    import poemgrade as P
    L = {t: probe(prof, t) for t in tags}
    keys = set.intersection(*[set(v) for v in L.values()])
    try:
        sys.argv = [sys.argv[0], f"--profile={prof}"]
        import importlib, rubricgold as G
        importlib.reload(G)
        items = {r["id"]: r for r in G.items()}
        keys = {k for k in keys if not P.no_key(items.get(k[0], {}).get("answer", ""))}
    except Exception:
        pass
    ref = L[tags[0]]
    w1 = lambda f: sum(abs(f(k) - ref[k]["true"]) <= 1 for k in keys) / len(keys)
    full = [k for k in keys if k[1] == "full"]
    marker = w1(lambda k: ref[k]["gold"])
    single = [w1(lambda k, t=t: L[t][k]["gen"]) for t in tags]
    pmax = w1(lambda k: max(L[t][k]["gen"] for t in tags))
    pfull = sum(max(L[t][k]["gen"] for t in tags) >= ref[k]["total"] - 1 for k in full) / len(full)
    return dict(rows=len(keys), marker=marker, single_lo=min(single), single_hi=max(single), panel=pmax, panel_full=pfull)


def pct(x):
    return f"{100 * x:.1f}%"


def main():
    st = status_rows()
    names = json.loads((ROOT / "lab/play/mark/graders.names.json").read_text(encoding="utf-8"))
    body = []
    for n, p in CFG.items():
        s = st.get(n, {})
        pan = PANELS.get(n)
        if pan:
            x = panel_numbers(n, pan["rubrics"])
            marker, setter = pct(x["marker"]), f"{pct(x['single_lo'])}–{pct(x['single_hi'])}"
            panel = f"{pct(x['panel'])}（{len(pan['rubrics'])}）"
            ok = x["marker"] >= 0.9 and x["panel"] >= 0.8
            state = ("single" if len(pan["rubrics"]) == 1 or x["single_lo"] >= 0.8 else "bar") if ok else "provisional"
        elif p.get("exact"):
            marker = setter = "-"; panel = s.get("probe", "-"); state = s.get("state", "exact")
        else:
            marker = setter = panel = "-"; state = s.get("state", "queued")
        cls = {"single": "ok", "bar": "mid", "exact-ok": "ok", "READY": "ok", "provisional": "mid"}.get(state, "q")
        body.append(f"<tr class='{cls}'><td>{html.escape(names.get(n, n))}</td><td>{s.get('beijing', '')}</td><td>{s.get('official', '')}</td>"
                    f"<td>{s.get('gold', '')}</td><td>{marker}</td><td>{setter}</td><td>{panel}</td>"
                    f"<td>{html.escape(names.get('state.' + state, state))}</td><td>{html.escape(s.get('plan', ''))}</td></tr>")
    page = TMPL.replace("{{ROWS}}", "\n".join(body)).replace("{{TIME}}", time.strftime("%Y-%m-%d %H:%MZ", time.gmtime()))
    out = ROOT / "lab/play/mark/graders.html"
    out.write_text(page, encoding="utf-8")
    print(out, len(body), "profiles")


if __name__ == "__main__":
    main()
