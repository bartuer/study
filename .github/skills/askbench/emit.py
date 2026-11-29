#!/usr/bin/env python3
"""73 Phase E -- questions.jsonl -> CopilotDatasets suite microcosmo-ask.

Reads ONLY the 73 file contracts (plan 73 * Context):
  out/questions.jsonl  (D)  {id, qid, query, workbook, fids[], why, model, cached}
  out/cases.tsv        (A)  id case form action band soc wave n_files starting refs unrelated
  out/utter.tsv        (B)  id utterance workbook src negatives(;-sep)
  out/gold/<id>.json   (C)  [{fid, claim, kind, addr:[{file,sheet,a,v,f?}|{file,line}], from}]
  jgold/<id>.json      (I)  challenge rows (J.1: .challenge, .join.jgold): the gold is
                            the jgold entry whose qid is in fids[]; addrs are
                            {file,sheet,a,v} (xlsx) or {file,tbl,r,c,v} (pdf table);
                            metadata.askbench.join = {files,sql,score,class,...}
  officejs-check.py    (G.2) officejs-check.py <gold.json> --workbook W -> officejs_check string
Ids: A writes t<task>cv<hash> for grid cases, B/C write t<task>cv; both resolve.
Any contract file that is absent is DERIVED model-free from the corpus
(meta.json + case_matrix.tsv); questions fall back to D's own no-gold rule
(one question = the utterance, fids []).  Writes
  out/suite/microcosmo-ask/microcosmo-ask.json   {tags, tests:[...]}
Per test: properties = EVN keys only (id query workbook tags grader
groundingFiles metadata) + officejs_check (CopilotDatasets grader key);
every askbench extra lives under properties.metadata.askbench.
Stdlib only; no model call (G1).
"""
from __future__ import annotations

import argparse
import csv
import json
import os
import re
import sys
from pathlib import Path

HERE = Path(__file__).resolve().parent
CORPUS = Path(os.environ.get(
    "ASKBENCH_CORPUS", "/workspace/datasets/microcosmo/crossapp-cases-1224"))
SUITE = "microcosmo-ask"
FIXTURE = ["soc-11-1011.00_task-8825_v2", "soc-11-1011.00_task-8830_v2",
           "soc-11-1011.00_task-8830_cv-522e8bcd"]
EVN_PROPS = {"query", "workbook", "grader", "groundingFiles", "metadata",
             "officejs_check"}


def short_id(case: str) -> str:
    m = re.search(r"task-(\d+)_(.+)$", case)
    return f"t{m.group(1)}{re.sub(r'[^A-Za-z0-9]', '', m.group(2))}" if m else case


def alias_id(case: str) -> str:
    """B/C key grid cases as t<task>cv (no hash); A keys t<task>cv<hash>.
    Measured 0 collisions over 1224 either way, so emit joins on both."""
    m = re.search(r"_task-(\d+)_(v\d+|cv)", case)
    return f"t{m.group(1)}{m.group(2)}" if m else case


def read_tsv(p: Path) -> dict[str, dict[str, str]]:
    if not p.is_file():
        return {}
    with p.open(encoding="utf-8", newline="") as fh:
        return {r["id"]: r for r in csv.DictReader(fh, delimiter="\t")}


def matrix() -> dict[str, dict[str, str]]:
    p = CORPUS / "case_matrix.tsv"
    if not p.is_file():
        return {}
    with p.open(encoding="utf-8", newline="") as fh:
        return {r["case"]: r for r in csv.DictReader(fh, delimiter="\t")}


def present_files(cdir: Path, meta: dict) -> list[dict]:
    return [f for f in meta.get("files") or []
            if f.get("present", True) and ".prg." not in f["filename"]
            and not f["filename"].startswith("~$")
            and (cdir / "files" / f["filename"]).is_file()]


def pick_workbook(meta: dict, files: list[dict], hint: str) -> str | None:
    xlsx = [f["filename"] for f in files if f["filename"].lower().endswith(".xlsx")]
    if hint:
        hint = Path(hint.strip().strip("`")).name
        if hint in xlsx:
            return hint
    text = f"{meta.get('in_app_phrasing') or ''}\n{meta.get('query') or ''}"
    named = [x for x in xlsx if x in text]
    if named:
        return named[0]
    for role in ("target", "starting material", "reference"):
        for f in files:
            if f.get("role") == role and f["filename"] in xlsx:
                return f["filename"]
    return xlsx[0] if xlsx else None


def officejs_check(facts: list[dict], workbook: str, addrs: list[dict]) -> str:
    gen = HERE / "officejs-check.py"
    if gen.is_file() and facts:
        import importlib.util
        spec = importlib.util.spec_from_file_location("askbench_ojc", gen)
        mod = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(mod)
        if mod.gold_addrs(facts):
            return mod.build(facts, workbook)
    # No cell-addressed gold (utterance-only question, or file:line facts):
    # same G.2 calling convention (an Excel.run body); passes iff sheet ctxcore
    # holds at least one citation -- a live link or a "file!Sheet!A1" source.
    return (
        "return await Excel.run(async (context) => {\n"
        "  const ws = context.workbook.worksheets.getItemOrNullObject('ctxcore');\n"
        "  await context.sync();\n"
        "  if (ws.isNullObject) return { passed: false, correct: [], incorrect: ['no sheet ctxcore'] };\n"
        "  const rg = ws.getUsedRange(); rg.load('formulas'); await context.sync();\n"
        "  const cells = [].concat(...(rg.formulas || [])).map((v) => String(v == null ? '' : v));\n"
        "  const cited = cells.filter((v) => /^=.*![$]?[A-Z]+[$]?[0-9]+/.test(v) || /![^!]+![A-Z]+[0-9]+/.test(v));\n"
        "  return { passed: cited.length > 0, correct: cited.slice(0, 20), incorrect: cited.length ? [] : ['no cited cell in ctxcore'] };\n"
        "});")


SKIPPED_FORMULA_V = [0]


def grader(query: str, workbook: str, addrs: list[dict], dedupe: bool = False) -> dict | None:
    asserts: dict[str, dict] = {}
    seen_v: set[str] = set()
    for a in addrs:
        v = a.get("v")
        # a pdf-table addr {file,tbl,r,c,v} has no A1 but its value is a fact
        if v is None or str(v).strip() == "" or not (a.get("a") or a.get("tbl") is not None):
            continue
        if str(v).startswith("="):  # bin2md GAP: uncalculated formula, v is
            SKIPPED_FORMULA_V[0] += 1  # the formula text, not a value -> no literal
            continue
        if not dedupe or str(v) not in seen_v:  # challenge: both join sides share a key -> one ContainsAnswer
            seen_v.add(str(v))
            asserts[f"G{len(asserts) + 1}"] = {"function": "ContainsAnswer", "arguments": [
                {"source": "literal", "value": query},
                {"source": "literal", "value": str(v)},
                {"source": "chat-log", "path": "[-1]"},
                {"source": "sheet-diff", "path": "."}]}
        if a.get("file") == workbook and a.get("sheet") and a.get("a"):
            asserts[f"H{len(asserts) + dedupe}"] = {"function": "Has", "arguments": [
                {"source": "workbook",
                 "path": f"$.worksheets.'{a['sheet']}'.cells.{a['a']}.meta.formula_value"},
                {"source": "literal", "value": v}],
                "comparisonParams": {"tolerance": 0.001, "stripWhitespace": True}}
    if not asserts:
        return None
    return {"expression": [list(asserts)], "assertions": asserts}


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    out0 = HERE / "out"
    ap.add_argument("--questions", type=Path, default=out0 / "questions.jsonl")
    ap.add_argument("--cases", type=Path, default=None,
                    help="case-dir list (fallback when questions.jsonl absent)")
    ap.add_argument("--gold", type=Path, default=out0 / "gold", help="gold/<id>.json dir (C)")
    ap.add_argument("--out", type=Path, default=out0 / "suite" / SUITE / f"{SUITE}.json")
    a = ap.parse_args(argv)

    cases_tsv = read_tsv(out0 / "cases.tsv")
    utter = read_tsv(out0 / "utter.tsv")
    mx = matrix()
    by_id = {r["id"]: r["case"] for r in cases_tsv.values()}

    if a.questions.is_file() and a.questions.stat().st_size:
        qs = [json.loads(l) for l in a.questions.read_text(encoding="utf-8").splitlines() if l.strip()]
        qsrc = str(a.questions)
    else:
        fx = a.cases or (HERE / "fixtures" / "3cases.txt")
        names = ([l.strip() for l in fx.read_text().splitlines() if l.strip() and not l.startswith("#")]
                 if fx.is_file() else FIXTURE)
        qs = []
        for c in names:
            sid = short_id(c)
            by_id.setdefault(sid, c)
            u = utter.get(sid, {})
            q = u.get("utterance") or json.loads((CORPUS / "cases" / c / "meta.json").read_text()).get("query", "")
            qs.append({"id": sid, "qid": "q1", "query": q, "workbook": u.get("workbook", ""),
                       "fids": [], "why": "no questions.jsonl: utterance (D no-gold rule)",
                       "model": None, "cached": 0})
        qsrc = f"fallback:{fx if fx.is_file() else 'builtin-3'}"

    tests, problems, n_assert, n_gold = [], [], 0, 0
    n_chal = sum(1 for q in qs if q.get("challenge"))
    for q in qs:
        sid = q["id"]
        case = by_id.get(sid) or next((c for c in mx if sid in (short_id(c), alias_id(c))), None)
        if not case:
            problems.append(f"{sid}: no case dir"); continue
        cdir = CORPUS / "cases" / case
        meta = json.loads((cdir / "meta.json").read_text(encoding="utf-8"))
        files = present_files(cdir, meta)
        u = utter.get(sid) or utter.get(alias_id(case)) or {}
        wb = pick_workbook(meta, files, q.get("workbook") or u.get("workbook", ""))
        if not wb:
            problems.append(f"{sid}: no xlsx in case"); continue
        neg = [n for n in (u.get("negatives") or "").split(";") if n] or \
              [f["filename"] for f in files if f.get("role") == "unrelated"]
        grounding = [f["filename"] for f in files
                     if f.get("role") in ("starting material", "reference") and f["filename"] != wb]
        grounding += [n for n in neg if n != wb and n not in grounding
                      and (cdir / "files" / n).is_file()]
        join = q.get("join") if q.get("challenge") else None
        if join:
            jp = Path(join.get("jgold") or "")
            gold_p = jp if jp.is_absolute() else HERE / jp
            if not gold_p.is_file():
                gold_p = next((p for p in (out0 / "jgold" / f"{sid}.json",
                                           out0 / "jgold" / f"{alias_id(case)}.json") if p.is_file()), None)
            # jgold entries are keyed by qid; expose it as fid for one code path
            gold = [dict(g, fid=g.get("qid")) for g in
                    (json.loads(gold_p.read_text(encoding="utf-8")) if gold_p else [])]
            if len(join.get("files") or []) < 2:
                problems.append(f"{sid}.{q['qid']}: challenge row with join.files<2")
        else:
            gold_p = next((p for p in (a.gold / f"{sid}.json", a.gold / f"{alias_id(case)}.json")
                           if p.is_file()), None)
            gold = json.loads(gold_p.read_text(encoding="utf-8")) if gold_p else []
        fids = list(q.get("fids") or [])
        facts = [g for g in gold if g.get("fid") in fids]
        if len(facts) != len(fids):
            problems.append(f"{sid}.{q['qid']}: fids not in gold {sorted(set(fids) - {g.get('fid') for g in facts})}")
        addrs = [dict(ad, fid=g["fid"]) for g in facts for ad in g.get("addr") or []]
        n_gold += len(addrs)
        crow = cases_tsv.get(sid) or cases_tsv.get(short_id(case)) or {}
        mrow = mx.get(case, {})
        tax = {"form": crow.get("form") or meta.get("starting_material_form") or mrow.get("src_forms") or "none",
               "action": crow.get("action") or meta.get("action") or mrow.get("action") or "none",
               "band": crow.get("band") or mrow.get("hard_band") or "none",
               "soc": crow.get("soc") or meta.get("soc_code") or "none",
               "wave": crow.get("wave") or meta.get("wave") or "none"}
        props = {"query": q["query"].strip(),
                 "workbook": str(cdir / "files" / wb),
                 "groundingFiles": grounding}
        g = grader(props["query"], wb, addrs, dedupe=bool(join))
        if g:
            props["grader"] = g
            n_assert += len(g["assertions"])
        props["officejs_check"] = officejs_check(facts, wb, addrs)
        props["metadata"] = {"askbench": {
            "case": case, "id": sid, "gold_file": str(gold_p) if gold_p else None, "qid": q["qid"], "fids": fids,
            "gold": [{k: v for k, v in ad.items()} for ad in addrs],
            "negatives": neg, "why": q.get("why"), "model": q.get("model"),
            "questions_src": qsrc,
            "challenge": bool(join),
            "join": ({k: join.get(k) for k in ("files", "sql", "score", "class", "edge",
                                                "exact_n", "norm_n", "jgold")} if join else None)}}
        bad = set(props) - EVN_PROPS
        if bad:
            problems.append(f"{sid}: keys outside EVN {sorted(bad)}")
        tests.append({"id": f"{sid}.{q['qid']}",
                      "tags": [f"taxonomy.microcosmo.{k}.{v}" for k, v in tax.items()],
                      "properties": props})

    a.out.parent.mkdir(parents=True, exist_ok=True)
    a.out.write_text(json.dumps({"tags": [SUITE, "microcosmo"], "tests": tests},
                                indent=1, ensure_ascii=False) + "\n", encoding="utf-8")
    ids = [t["id"] for t in tests]
    if len(ids) != len(set(ids)):
        problems.append("duplicate test ids")
    for p in problems:
        print(f"emit: PROBLEM {p}", file=sys.stderr)
    print(f"emit: {len(tests)} tests / {len({t['properties']['metadata']['askbench']['case'] for t in tests})} cases"
          f" / gold addrs {n_gold} / assertions {n_assert} (skipped v==formula {SKIPPED_FORMULA_V[0]}) / problems {len(problems)}"
          f" / challenge {n_chal} / src {qsrc} -> {a.out}")
    return 1 if problems or not tests else 0


if __name__ == "__main__":
    sys.exit(main())
