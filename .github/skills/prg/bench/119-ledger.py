#!/usr/bin/env python3
# 119-ledger.py -- plan 119 A.0 (model-free, seconds).  Checks the assumption ledger TSVs
#   id  plan  stage  claim  evidence_ref  code_ref  verdict
# rc 1 on: wrong column count, duplicate id, unknown stage, unknown verdict, an evidence_ref that does not resolve,
# a code_ref file:line past EOF (or missing file), or code_ref '-' with verdict != unmeasured.  Prints the
# per-file row count, every error, and a stage x verdict count table.  A header row (first cell 'id') is skipped.
#
# Refs: one or more, ';'-separated.  Each is PATH or PATH:LINE (or PATH:L1-L2).  PATH is resolved against
# $LEDGER_ROOTS (':'-separated; default cwd, /workspace, /workspace/askbench-eval, /workspace/cluster,
# /workspace/bin2md) -- so `askbench-eval/h30.debug/rca.md`, `h30.debug/rca.md`, `.github/REPL/117...` and
# `bin2md:src/x.rs:12` (repo-prefix form REPO:PATH) all resolve.  A directory is a valid evidence PATH.
# usage: 119-ledger.py LEDGER.tsv...      119-ledger.py --self-test      119-ledger.py --code 119.C*.md (Phase C)
#        119-ledger.py --evidence 119.B.*.tsv (Phase B)
import os, sys, glob, tempfile

STAGES = ["ingest", "join", "spec", "intent", "plan", "sql", "cells", "answer", "apply", "eval"]
#   ingest=ingest/type  join=join graph  cells=cells/budget  apply=ctxcore apply  eval=bench/grader/rubric
VERDICTS = ["holds", "broken", "unmeasured"]
COLS = ["id", "plan", "stage", "claim", "evidence_ref", "code_ref", "verdict"]
REPOS = {"cluster": "/workspace/cluster", "bin2md": "/workspace/bin2md", "askbench-eval": "/workspace/askbench-eval",
         "ae": "/workspace/askbench-eval"}

def roots():
    r = os.environ.get("LEDGER_ROOTS")
    return r.split(":") if r else [os.getcwd(), "/workspace", "/workspace/askbench-eval", "/workspace/cluster",
                                   "/workspace/bin2md"]

def split_ref(ref):
    """PATH[:LINE[-LINE2]] or REPO:PATH[:LINE] -> (candidate paths, line or None)."""
    line = None
    head, sep, tail = ref.rpartition(":")
    if sep and tail.replace("-", "").isdigit() and tail[0].isdigit():
        line = int(tail.split("-")[-1]); ref = head
    cands = []
    repo, sep, rest = ref.partition(":")
    if sep and repo in REPOS: cands.append(os.path.join(REPOS[repo], rest))
    cands += [ref] if os.path.isabs(ref) else [os.path.join(r, ref) for r in roots()]
    return cands, line

def nlines(p):
    with open(p, "rb") as f: return sum(1 for _ in f)

def check_ref(ref, need_line):
    cands, line = split_ref(ref)
    hit = next((c for c in cands if os.path.exists(c)), None)
    if not hit: return f"unresolved path {ref!r}"
    if need_line and line is None: return f"code_ref {ref!r} has no :LINE"
    if line is not None:
        if os.path.isdir(hit): return f"{ref!r} is a directory, has :LINE"
        n = nlines(hit)
        if line < 1 or line > n: return f"{ref!r} line {line} past EOF ({n} lines)"
    return None

def check(paths):
    errs, rows, ids = [], [], {}
    for p in paths:
        n = 0
        for i, raw in enumerate(open(p, encoding="utf-8", errors="replace"), 1):
            l = raw.rstrip("\n")
            if not l.strip() or l.startswith("#"): continue
            c = l.split("\t")
            if c[0] == "id": continue
            where = f"{os.path.basename(p)}:{i}"
            if len(c) != len(COLS): errs.append(f"{where} {len(c)} columns, want {len(COLS)}"); continue
            r = dict(zip(COLS, (x.strip() for x in c))); n += 1
            if r["id"] in ids: errs.append(f"{where} duplicate id {r['id']} (first {ids[r['id']]})")
            ids.setdefault(r["id"], where)
            if r["stage"] not in STAGES: errs.append(f"{where} unknown stage {r['stage']!r}")
            if r["verdict"] not in VERDICTS: errs.append(f"{where} unknown verdict {r['verdict']!r}")
            if not r["claim"]: errs.append(f"{where} empty claim")
            if not r["evidence_ref"] or r["evidence_ref"] == "-": errs.append(f"{where} empty evidence_ref")
            else:
                for e in r["evidence_ref"].split(";"):
                    m = check_ref(e.strip(), False)
                    if m: errs.append(f"{where} evidence {m}")
            if r["code_ref"] == "-":
                if r["verdict"] != "unmeasured": errs.append(f"{where} code_ref '-' needs verdict unmeasured")
            else:
                for e in r["code_ref"].split(";"):
                    m = check_ref(e.strip(), True)
                    if m: errs.append(f"{where} code {m}")
            rows.append(r)
        print(f"FILE {p} rows={n}")
    for e in errs: print("ERR", e)
    t = {}
    for r in rows: t[(r["stage"], r["verdict"])] = t.get((r["stage"], r["verdict"]), 0) + 1
    print("stage\t" + "\t".join(VERDICTS) + "\ttotal")
    for s in STAGES + sorted({r["stage"] for r in rows} - set(STAGES)):
        v = [t.get((s, x), 0) for x in VERDICTS]
        if sum(v): print(s + "\t" + "\t".join(map(str, v)) + f"\t{sum(v)}")
    print(f"TOTAL rows={len(rows)} errors={len(errs)} -> {'PASS' if not errs and rows else 'FAIL'}")
    return 0 if not errs and rows else 1

def self_test():
    me = os.path.abspath(__file__)
    good = [f"g1\t117\tspec\tspec only adds\t{me}\t{me}:1\tholds",
            f"g2\t115\tjoin\tequality joins\t{os.path.dirname(me)}\t{me}:2;{me}:3\tbroken",
            f"g3\t118\tintent\tkeyword intent\t{me}:4\t-\tunmeasured"]
    bad = [f"b1\t117\tspeck\tbad stage\t{me}\t{me}:1\tholds",
           f"b2\t117\tspec\tmissing evidence\t/nonexistent/x.md\t{me}:1\tholds",
           f"b3\t117\tspec\tline past EOF\t{me}\t{me}:999999\tholds"]
    ok = True
    with tempfile.TemporaryDirectory() as d:
        g = os.path.join(d, "good.tsv"); open(g, "w").write("\t".join(COLS) + "\n" + "\n".join(good) + "\n")
        rc = check([g]); ok &= rc == 0; print(f"SELFTEST good rc={rc} {'ok' if rc == 0 else 'WRONG'}")
        for b in bad:
            f = os.path.join(d, b[:2] + ".tsv"); open(f, "w").write(b + "\n")
            rc = check([f]); ok &= rc == 1; print(f"SELFTEST {b[:2]} rc={rc} {'ok' if rc == 1 else 'WRONG'}")
    ok &= self_test_evidence()
    print("SELFTEST", "PASS" if ok else "FAIL"); return 0 if ok else 1

# ---- Phase C: --code 119.C<n>.md --------------------------------------------------------------------------
# A code-audit shard is markdown with:
#   a line `audited: cluster@SHA bin2md@SHA` (shas must exist in /workspace/<repo>);
#   a line `stage: S[,S..]` (S in STAGES);
#   sections `## Contract`, `## Code`, `## Departures`, `## B classes` (non-empty);
#   cites in backticks `REPO:PATH:LINE[-LINE2]` (REPO cluster|bin2md resolved AT the audited sha via git show;
#   ae/askbench-eval resolved on disk).  Every cite must resolve (line <= EOF at that sha); every bullet in
#   `## Code` and `## Departures` carries >= 1 cite; >= 10 distinct cites per file.
import re, subprocess
CITE = re.compile(r"`((?:cluster|bin2md|ae|askbench-eval):[^`\s]+?:\d+(?:-\d+)?)`")
SECTIONS = ["Contract", "Code", "Departures", "B classes"]
_gitlines = {}

def git_nlines(repo, sha, path):
    k = (repo, sha, path)
    if k not in _gitlines:
        r = subprocess.run(["git", "-C", REPOS[repo], "show", f"{sha}:{path}"], capture_output=True)
        _gitlines[k] = r.stdout.count(b"\n") + (1 if r.stdout and not r.stdout.endswith(b"\n") else 0) \
            if r.returncode == 0 else None
    return _gitlines[k]

def check_cite(c, shas):
    repo, _, rest = c.partition(":")
    path, _, ln = rest.rpartition(":")
    line = int(ln.split("-")[-1])
    if repo in ("cluster", "bin2md"):
        n = git_nlines(repo, shas[repo], path)
        if n is None: return f"cite {c!r}: {path} not in {repo}@{shas[repo][:8]}"
    else:
        f = os.path.join(REPOS[repo], path)
        if not os.path.isfile(f): return f"cite {c!r}: no file"
        n = nlines(f)
    return None if 1 <= line <= n else f"cite {c!r}: line {line} past EOF ({n} lines)"

def check_code(paths):
    if not paths: print("FAIL no 119.C*.md file"); return 1
    errs, tot = [], 0
    for p in paths:
        if not os.path.isfile(p): errs.append(f"{p}: missing"); continue
        t = open(p, encoding="utf-8", errors="replace").read(); b = os.path.basename(p); fe = []
        m = re.search(r"^audited:\s*cluster@([0-9a-f]{7,40})\s+bin2md@([0-9a-f]{7,40})", t, re.M)
        shas = {}
        if not m: fe.append("no `audited: cluster@SHA bin2md@SHA` line")
        else:
            shas = {"cluster": m.group(1), "bin2md": m.group(2)}
            for r, s in shas.items():
                if subprocess.run(["git", "-C", REPOS[r], "cat-file", "-e", s + "^{commit}"],
                                  capture_output=True).returncode: fe.append(f"{r}@{s} not a commit")
        st = re.search(r"^stage:\s*(.+)$", t, re.M)
        if not st: fe.append("no `stage:` line")
        else:
            for s in re.split(r"[,\s]+", st.group(1).strip()):
                if s and s not in STAGES: fe.append(f"unknown stage {s!r}")
        sec = {}
        for h in SECTIONS:
            mm = re.search(rf"^## {re.escape(h)}\s*$(.*?)(?=^## |\Z)", t, re.M | re.S)
            if not mm or not mm.group(1).strip(): fe.append(f"section `## {h}` missing or empty"); continue
            sec[h] = mm.group(1)
        for h in ("Code", "Departures"):
            for i, bl in enumerate(re.findall(r"^\s*[-*] .*(?:\n(?!\s*[-*] |\s*$|#).*)*", sec.get(h, ""), re.M), 1):
                if not CITE.search(bl): fe.append(f"## {h} bullet {i} has no file:line cite: {bl.strip()[:70]!r}")
        cites = sorted(set(CITE.findall(t)))
        if len(cites) < 10: fe.append(f"only {len(cites)} distinct cites (want >= 10)")
        if shas and not any(e.startswith(("cluster@", "bin2md@")) for e in fe):
            for c in cites:
                e = check_cite(c, shas)
                if e: fe.append(e)
        print(f"FILE {b} stage={st.group(1).strip() if st else '?'} cites={len(cites)} errors={len(fe)}")
        errs += [f"{b}: {e}" for e in fe]; tot += len(cites)
    for e in errs: print("ERR", e)
    print(f"TOTAL files={len(paths)} cites={tot} errors={len(errs)} -> {'PASS' if not errs else 'FAIL'}")
    return 0 if not errs else 1

# ---- Phase B: --evidence 119.B.*.tsv ------------------------------------------------------------------------
# One row per (case, arm, run): `case suite arm run verdict stage_of_failure class source_ref` (header 'case' skipped).
# rc 1 on: wrong column count; empty case/suite/arm/run/class; verdict not in EV_VERDICTS; stage not in STAGES or '-';
# a FAIL with stage '-' whose class is neither `unclassified` nor `conflict:*`; a non-FAIL row carrying a stage;
# a source_ref ('-' not allowed; ';'-separated PATH[:LINE]) that does not resolve; a duplicate (case,arm,run)
# unless every copy is marked `conflict` (two disagreeing reviews -> both rows kept).  Prints a FAIL stage x class
# table and per-file suite/arm verdict counts.
EV_COLS = ["case", "suite", "arm", "run", "verdict", "stage_of_failure", "class", "source_ref"]
EV_VERDICTS = ["PASS", "FAIL", "ERROR", "RETRY", "MISSING"]

def check_evidence(paths):
    if not paths: print("FAIL no 119.B*.tsv file"); return 1
    errs, rows, keys = [], [], {}
    for p in paths:
        if not os.path.isfile(p): errs.append(f"{p}: missing"); continue
        n = 0; b = os.path.basename(p)
        for i, raw in enumerate(open(p, encoding="utf-8", errors="replace"), 1):
            l = raw.rstrip("\n")
            if not l.strip() or l.startswith("#"): continue
            c = l.split("\t")
            if c[0] == "case": continue
            where = f"{b}:{i}"
            if len(c) != len(EV_COLS): errs.append(f"{where} {len(c)} columns, want {len(EV_COLS)}"); continue
            r = dict(zip(EV_COLS, (x.strip() for x in c))); r["file"] = b; n += 1
            for k in ("case", "suite", "arm", "run", "class"):
                if not r[k]: errs.append(f"{where} empty {k}")
            v, st, cl = r["verdict"], r["stage_of_failure"], r["class"]
            conf = cl.startswith("conflict")
            if v not in EV_VERDICTS: errs.append(f"{where} unknown verdict {v!r}")
            if st != "-" and st not in STAGES: errs.append(f"{where} unknown stage {st!r}")
            if v == "FAIL" and st == "-" and not (conf or "unclassified" in cl):
                errs.append(f"{where} FAIL class {cl!r} has no stage (use `unclassified` if no review classed it)")
            if v != "FAIL" and st != "-": errs.append(f"{where} {v} row carries stage {st!r}")
            if not r["source_ref"] or r["source_ref"] == "-": errs.append(f"{where} empty source_ref")
            else:
                for e in r["source_ref"].split(";"):
                    m = check_ref(e.strip(), False)
                    if m: errs.append(f"{where} source {m}")
            keys.setdefault((r["case"], r["arm"], r["run"]), []).append((where, conf))
            rows.append(r)
        print(f"FILE {p} rows={n}")
    for k, ws in keys.items():
        if len(ws) > 1 and not all(cf for _, cf in ws):
            errs.append(f"duplicate (case,arm,run) {k} not marked conflict: {', '.join(w for w, _ in ws)}")
    for e in errs: print("ERR", e)
    t = {}
    for r in rows:
        if r["verdict"] == "FAIL":
            k = (r["stage_of_failure"], r["class"]); t[k] = t.get(k, 0) + 1
    order = STAGES + ["-"]
    print("FAIL rows: stage\tclass\tn")
    for (s, cl), n in sorted(t.items(), key=lambda x: (order.index(x[0][0]) if x[0][0] in order else 99,
                                                     -x[1], x[0][1])):
        print(f"  {s}\t{cl}\t{n}")
    v = {}
    for r in rows:
        d = v.setdefault((r["file"], r["suite"], r["arm"]), {}); d[r["verdict"]] = d.get(r["verdict"], 0) + 1
    print("file\tsuite\tarm\t" + "\t".join(EV_VERDICTS))
    for k in sorted(v): print("\t".join(k) + "\t" + "\t".join(str(v[k].get(x, 0)) for x in EV_VERDICTS))
    nconf = sum(1 for r in rows if r["class"].startswith("conflict"))
    print(f"TOTAL rows={len(rows)} keys={len(keys)} conflict_rows={nconf} errors={len(errs)} -> "
          f"{'PASS' if not errs and rows else 'FAIL'}")
    return 0 if not errs and rows else 1

def self_test_evidence():
    me = os.path.abspath(__file__)
    H = "\t".join(EV_COLS)
    good = [f"c1\th4.S1\tonx\tr1\tPASS\t-\t-\t{me}:1",
            f"c1\th4.S1\toff\tr1\tFAIL\tingest\trc:A\t{me}:2;{me}:3",
            f"c2\th30\tonx\tr1\tFAIL\tapply\tconflict:a\t{me}:4",
            f"c2\th30\tonx\tr1\tFAIL\teval\tconflict:b\t{me}:5",
            f"c3\th20\toffp\tr1\tFAIL\t-\tunclassified\t{me}",
            f"c3\th20\tonx\tr1\tERROR\t-\tinfra.timeout\t{me}:6"]
    bad = {"e1": f"c1\th4\tonx\tr1\tFAIL\tspeck\tx\t{me}:1",
           "e2": f"c1\th4\tonx\tr1\tFAIL\tjoin\tx\t/nonexistent/x.md:1",
           "e3": f"c1\th4\tonx\tr1\tFAIL\tjoin\tx\t{me}:999999",
           "e4": f"c1\th4\tonx\tr1\tFAIL\tjoin\tx\t{me}:1\n" + f"c1\th4\tonx\tr1\tFAIL\tsql\ty\t{me}:2",
           "e5": f"c1\th4\tonx\tr1\tPASS\tjoin\t-\t{me}:1",
           "e6": f"c1\th4\tonx\tr1\tFAIL\t-\tsomeclass\t{me}:1",
           "e7": f"c1\th4\tonx\tr1\tMAYBE\t-\t-\t{me}:1",
           "e8": f"c1\th4\tonx\tr1\tFAIL\tjoin\tx"}
    ok = True
    with tempfile.TemporaryDirectory() as d:
        g = os.path.join(d, "good.tsv"); open(g, "w").write(H + "\n" + "\n".join(good) + "\n")
        rc = check_evidence([g]); ok &= rc == 0; print(f"SELFTEST evidence good rc={rc} {'ok' if rc == 0 else 'WRONG'}")
        for k, b in bad.items():
            f = os.path.join(d, k + ".tsv"); open(f, "w").write(b + "\n")
            rc = check_evidence([f]); ok &= rc == 1
            print(f"SELFTEST evidence {k} rc={rc} {'ok' if rc == 1 else 'WRONG'}")
    return ok

if __name__ == "__main__":
    a = sys.argv[1:]
    if a[:1] == ["--self-test"]: sys.exit(self_test())
    if a[:1] == ["--evidence"]:
        fs = []
        for x in a[1:]:
            fs += sorted(glob.glob(x)) or next((sorted(glob.glob(os.path.join(r, x))) for r in roots()
                                               if not os.path.isabs(x) and glob.glob(os.path.join(r, x))), [x])
        sys.exit(check_evidence(fs))
    if a[:1] == ["--code"]:
        fs = []
        for x in a[1:]:
            fs += sorted(glob.glob(x)) or next((sorted(glob.glob(os.path.join(r, x))) for r in roots()
                                               if not os.path.isabs(x) and glob.glob(os.path.join(r, x))), [x])
        sys.exit(check_code(fs))
    # the plan's test_tool runs from /workspace/cluster with askbench-eval/...: resolve the glob against roots too
    files = []
    for x in a:
        g = sorted(glob.glob(x)) or next((sorted(glob.glob(os.path.join(r, x))) for r in roots()
                                          if not os.path.isabs(x) and glob.glob(os.path.join(r, x))), [x])
        files += g
    missing = [f for f in files if not os.path.isfile(f)]
    if not files or missing: print("FAIL no ledger file(s):", " ".join(missing or a)); sys.exit(1)
    sys.exit(check(files))
