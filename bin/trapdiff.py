#!/usr/bin/env python3
"""trapdiff: difficulty of every distractor in data/traps.<subject>.json (owner Feishu 2026-12-27T09:55Z, translated:
"look at the distribution by distractor difficulty: the hardest look right but are wrong, even the official answer
explains them poorly; the easiest are give-aways that turn 4-choose-1 into 3-choose-1; the hard ones must be put back
into context, the worst are those where both readings fit and a larger context decides; does the score hint at it?").

    trapdiff.py build [subject]   # two fleet models rate each wrong option L1-L4 + context span + evidence strength
    trapdiff.py report [subject]  # distribution, by section / trap type / score / year, model agreement, examples

Levels: L1 give-away (wrong on its face or contradicts the text at once); L2 found by locating the one quoted
sentence; L3 needs the surrounding sentences (the quoted sentence alone allows both readings); L4 needs the whole
passage / notes / background, plausible-but-wrong, and the official explanation itself is thin or indirect."""
import json, os, sys, urllib.request, glob
from collections import Counter, defaultdict
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
LSERVER = os.environ.get("KB_LSERVER", "http://127.0.0.1:11434/v1/chat/completions")
MODELS = ["gpt-6.1-sol", "claude-sonnet-5-5"]   # two families; gpt-54-mini answers 404 on lserver (12-27)
PROMPT = """Each option listed under FLAWED contains a planted error (for a "choose the INCORRECT one" stem that is the
key; for a "choose the CORRECT one" stem those are the distractors).  For EACH flawed option, rate how hard it is for a
good high-school student who reads the text carefully to SEE the error.  Use the official explanation as evidence.
Rate exactly the FLAWED options, nothing else.
level: 1 = give-away (wrong on its face, or the text contradicts it directly);
       2 = eliminated by locating the single sentence it quotes;
       3 = the quoted sentence alone allows both readings; the surrounding sentences decide;
       4 = needs the whole passage / notes / background; plausible-but-wrong; the official explanation is thin,
           indirect or argues from interpretation.
span: "sentence" | "paragraph" | "passage" | "outside" (notes, background, common knowledge)
evidence: "explicit" (explanation quotes text that contradicts the option) | "inferential" | "weak"
Return ONLY JSON: [{"option":"C","level":3,"span":"paragraph","evidence":"inferential"}]
Question: {stem}
Options:
{choices}
Key: {key}
FLAWED: {flawed}
Official explanation:
{sol}
Passage (for span judgement):
{passage}"""


def chat(model, prompt):
    body = json.dumps({"model": model, "messages": [{"role": "user", "content": prompt}], "temperature": 0}).encode()
    req = urllib.request.Request(LSERVER, body, {"Authorization": "Bearer x", "Content-Type": "application/json"})
    return json.load(urllib.request.urlopen(req, timeout=240))["choices"][0]["message"]["content"]


def build(sub="chinese"):
    sys.path.insert(0, str(ROOT / "bin"))
    import traps
    its = {r["id"]: r for f in glob.glob(str(ROOT / f"kb/{sub}/items/*.jsonl")) for r in map(json.loads, open(f, encoding="utf-8"))}
    pas = {r["id"]: r["text"] for r in map(json.loads, open(ROOT / f"kb/{sub}/passages.jsonl", encoding="utf-8"))}
    T = json.loads(traps.cache(sub).read_text(encoding="utf-8"))
    outf = ROOT / f"data/trapdiff.{sub}.json"
    out = json.loads(outf.read_text(encoding="utf-8")) if outf.exists() else {}
    jobs = [(i, m) for i in T for m in MODELS if m not in out.get(i, {})]

    def one(job):
        i, m = job
        r = its[i]
        p = (PROMPT.replace("{stem}", r.get("stem") or "").replace("{choices}", "\n".join(r["choices"]))
             .replace("{key}", str(r.get("answer"))).replace("{sol}", traps.sol(r)[:3000])
             .replace("{flawed}", ", ".join(str(w.get("option"))[:1] for w in T[i]["wrong"]))
             .replace("{passage}", pas.get(r.get("passage"), "")[:3500]))
        for _ in range(3):
            try:
                t = chat(m, p).strip(); t = t[t.find("["): t.rfind("]") + 1]
                rows = [x for x in json.loads(t) if isinstance(x, dict) and x.get("level") in (1, 2, 3, 4)]
                if rows:
                    return i, m, rows
            except Exception:
                continue
        return i, m, None

    with ThreadPoolExecutor(10) as ex:
        for i, m, rows in ex.map(one, jobs):
            if rows:
                out.setdefault(i, {})[m] = rows
    outf.write_text(json.dumps(out, ensure_ascii=False, indent=0) + "\n", encoding="utf-8")
    print(json.dumps({"items": len(T), "rated": sum(1 for v in out.values() if len(v) == len(MODELS))}))


def report(sub="chinese"):
    sys.path.insert(0, str(ROOT / "bin"))
    import traps
    its = {r["id"]: r for f in glob.glob(str(ROOT / f"kb/{sub}/items/*.jsonl")) for r in map(json.loads, open(f, encoding="utf-8"))}
    T = json.loads(traps.cache(sub).read_text(encoding="utf-8"))
    D = json.loads((ROOT / f"data/trapdiff.{sub}.json").read_text(encoding="utf-8"))
    lv, agree, n = Counter(), Counter(), 0
    by_sec, by_type, by_score, by_src, span_lv, ev_lv = (defaultdict(Counter) for _ in range(6))
    item_max = defaultdict(Counter)
    miss = [0]
    ex = defaultdict(list)
    for i, v in D.items():
        if len(v) < 2:
            continue
        a = {str(x.get("option"))[:1]: x for x in v[MODELS[0]]}
        b = {str(x.get("option"))[:1]: x for x in v[MODELS[1]]}
        types = {str(w.get("option"))[:1]: w["types"] for w in T[i]["wrong"]}
        top = 0
        flawed = [str(w.get("option"))[:1] for w in T[i]["wrong"]]
        for o in flawed:
            if o not in a or o not in b:
                miss[0] += 1
                continue
            n += 1
            la, lb = a[o]["level"], b[o]["level"]
            agree["exact" if la == lb else ("within1" if abs(la - lb) == 1 else "off")] += 1
            L = max(la, lb) if abs(la - lb) == 1 else round((la + lb) / 2 + 0.01)   # conservative: the harder of adjacent
            lv[L] += 1; top = max(top, L)
            by_sec[T[i]["section"]][L] += 1
            by_score[str(its[i].get("score"))][L] += 1
            by_src["bjgk" if ".bjgk." in i else "mock"][L] += 1
            span_lv[a[o].get("span")][L] += 1; ev_lv[a[o].get("evidence")][L] += 1
            for t in types.get(o, []):
                by_type[t][L] += 1
            if len(ex[L]) < 3:
                ex[L].append({"item": i, "option": o, "types": types.get(o)})
        if top:
            item_max[T[i]["section"]][top] += 1
    f = lambda c: {f"L{k}": c[k] for k in sorted(c)}
    print(json.dumps({"flawed_options": n, "unrated": miss[0], "levels": f(lv), "model_agreement": dict(agree),
                      "hardest_option_per_item": {s: f(c) for s, c in item_max.items()},
                      "by_section": {s: f(c) for s, c in by_sec.items()}, "by_source": {s: f(c) for s, c in by_src.items()},
                      "by_score": {s: f(c) for s, c in by_score.items()},
                      "by_trap_type": {t: f(c) for t, c in sorted(by_type.items(), key=lambda x: -sum(x[1].values()))},
                      "by_span(model1)": {s: f(c) for s, c in span_lv.items()},
                      "by_evidence(model1)": {s: f(c) for s, c in ev_lv.items()}, "examples": ex},
                     ensure_ascii=False, indent=1))


if __name__ == "__main__":
    a = sys.argv[1:] or ["report"]
    {"build": build, "report": report}[a[0]](*(a[1:2] or ["chinese"]))
