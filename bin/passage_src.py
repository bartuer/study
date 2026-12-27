#!/usr/bin/env python3
"""passage_src: where do the Beijing classical-prose / poetry passages come from, and what kind of text gets chosen
(owner Feishu 2026-12-27T10:12Z, translated: "the classical texts and poems in these real papers will not be reused,
but are they self-written or taken from real sources?  Can the sources be clustered?  Per passage write a summary of
source, era, genre, theme and the comprehension skills tested; then cluster those features with EVoC + LLM to estimate
the likely search space -- e.g. simple narratives rarely make hard questions; texts needing background knowledge test
another field such as history; so the chosen genre tends to be essays / political argument whose information is all
in the text").

    passage_src.py summarize [subject]   # one fleet-model call per passage (+ its items) -> data/passage_src.<subject>.json
    passage_src.py cluster   [subject]   # text-embedding-3-large of the feature text -> EVoC layers -> LLM names each cluster
    passage_src.py report    [subject]   # distributions + clusters + difficulty (bin/trapdiff.py) per cluster"""
import glob, json, os, sys, urllib.request
from collections import Counter, defaultdict
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
LS = os.environ.get("KB_LSERVER", "http://127.0.0.1:11434/v1/chat/completions")
EMB = LS.replace("/chat/completions", "/embeddings")
MODEL = os.environ.get("PSRC_MODEL", "gpt-6.1-sol")
GENRES = ["biography", "anecdote_narrative", "political_essay", "philosophical_argument", "memorial_to_throne",
          "letter_preface", "travel_record", "historical_commentary", "landscape_record", "poem_landscape",
          "poem_farewell_longing", "poem_frontier_war", "poem_history_nostalgia", "poem_reflection_life",
          "poem_object", "ci_lyric", "other"]
PROMPT = """You catalogue a passage from a Beijing gaokao / district mock Chinese paper (classical prose or poetry).
Identify it from your knowledge; say "unknown" if unsure -- do not invent a source.
Return ONLY one JSON object:
{"title": "...", "author": "...", "dynasty": "Pre-Qin|Han|Wei-Jin|Tang|Song|Yuan|Ming|Qing|Modern|unknown",
 "source_work": "book / collection it comes from, or unknown", "authentic": "original|adapted|self-written|unknown",
 "genre": one of %s,
 "theme": "<= 20 Chinese characters",
 "argument_or_narrative": "argument|narrative|description|lyric|mixed",
 "self_contained": 1-3 (3 = everything needed is in the text; 1 = needs outside history / allusions / background),
 "background_needed": "none|history|allusion|biography_of_author|philosophy_school|institution",
 "skills": list of the comprehension skills its questions test, from [word_meaning, function_word, sentence_translation,
   content_summary, author_view, argument_structure, character_judgement, emotion, imagery, technique, comparison,
   background_link],
 "summary": "<= 60 Chinese characters: what the text says"}
Passage:
{passage}
Its questions (stems + options):
{items}"""


def chat(p):
    body = json.dumps({"model": MODEL, "messages": [{"role": "user", "content": p}], "temperature": 0}).encode()
    r = urllib.request.Request(LS, body, {"Authorization": "Bearer x", "Content-Type": "application/json"})
    return json.load(urllib.request.urlopen(r, timeout=240))["choices"][0]["message"]["content"]


def embed(texts):
    body = json.dumps({"model": "text-embedding-3-large", "input": texts}).encode()
    r = urllib.request.Request(EMB, body, {"Authorization": "Bearer x", "Content-Type": "application/json"})
    return [d["embedding"] for d in json.load(urllib.request.urlopen(r, timeout=240))["data"]]


def load(sub):
    its = [json.loads(l) for f in glob.glob(str(ROOT / f"kb/{sub}/items/*.jsonl")) for l in open(f, encoding="utf-8")]
    P = {json.loads(l)["id"]: json.loads(l) for l in open(ROOT / f"kb/{sub}/passages.jsonl", encoding="utf-8")}
    by = defaultdict(list)
    for it in its:
        if it.get("section") in ("classical-chinese", "poetry") and it.get("passage") in P:
            by[it["passage"]].append(it)
    return P, by


def F(sub):
    return ROOT / f"data/passage_src.{sub}.json"


def summarize(sub="chinese"):
    P, by = load(sub)
    out = json.loads(F(sub).read_text(encoding="utf-8")) if F(sub).exists() else {}
    todo = [p for p in by if p not in out.get("passages", {})]

    def one(pid):
        items = "\n".join((i.get("stem") or "") + " | " + " / ".join(i.get("choices") or []) for i in by[pid])[:2500]
        pr = PROMPT.replace("%s", json.dumps(GENRES)).replace("{passage}", P[pid]["text"][:3500]).replace("{items}", items)
        for _ in range(3):
            try:
                t = chat(pr); t = t[t.find("{"): t.rfind("}") + 1]; d = json.loads(t)
                d["genre"] = d.get("genre") if d.get("genre") in GENRES else "other"
                d["section"] = by[pid][0]["section"]; d["paper"] = pid.split(".")[1]; d["year"] = pid.split(".")[2]
                d["items"] = [i["id"] for i in by[pid]]
                return pid, d
            except Exception:
                continue
        return pid, None

    res = out.setdefault("passages", {})
    with ThreadPoolExecutor(10) as ex:
        for pid, d in ex.map(one, todo):
            if d:
                res[pid] = d
    F(sub).write_text(json.dumps(out, ensure_ascii=False, indent=0) + "\n", encoding="utf-8")
    print(json.dumps({"passages": len(by), "summarized": len(res)}))


def feat(d):
    return (f"{d.get('section')} | {d.get('dynasty')} | {d.get('genre')} | {d.get('argument_or_narrative')} | "
            f"background {d.get('background_needed')} | self-contained {d.get('self_contained')} | "
            f"skills {', '.join(d.get('skills') or [])} | theme {d.get('theme')} | {d.get('summary')}")


def cluster(sub="chinese"):
    import numpy as np
    import evoc
    out = json.loads(F(sub).read_text(encoding="utf-8"))
    ids = sorted(out["passages"])
    X = np.array(embed([feat(out["passages"][i]) for i in ids]), dtype=np.float32)
    X /= np.linalg.norm(X, axis=1, keepdims=True)
    model = evoc.EVoC(random_state=7, base_min_cluster_size=4)
    model.fit(X)
    layers = model.cluster_layers_
    # the layer whose cluster count is closest to 8 (a readable map for ~160 passages)
    best = min(range(len(layers)), key=lambda k: abs(len(set(layers[k]) - {-1}) - 8))
    lab = [int(x) for x in layers[best]]
    groups = defaultdict(list)
    for i, l in zip(ids, lab):
        groups[l].append(i)
    names = {}
    for l, mem in groups.items():
        if l < 0:
            names[l] = {"name": "noise", "why": "EVoC outliers"}; continue
        rows = "\n".join("- " + feat(out["passages"][i]) for i in mem[:40])
        t = chat("Name this cluster of gaokao classical-Chinese / poetry passages and say what they share (source type, "
                 "genre, whether background knowledge is needed, which skills the questions test).  Return ONLY JSON "
                 '{"name": "<= 12 Chinese characters", "why": "<= 60 Chinese characters"}\n' + rows)
        names[l] = json.loads(t[t.find("{"): t.rfind("}") + 1])
    out["cluster"] = {"layer": best, "layers": [len(set(L) - {-1}) for L in layers], "label": dict(zip(ids, lab)),
                      "names": {str(k): v for k, v in names.items()}}
    F(sub).write_text(json.dumps(out, ensure_ascii=False, indent=0) + "\n", encoding="utf-8")
    print(json.dumps({"layers": out["cluster"]["layers"], "chosen": best, "clusters": {str(k): len(v) for k, v in groups.items()}}))


def report(sub="chinese"):
    out = json.loads(F(sub).read_text(encoding="utf-8")); D = out["passages"]
    td = ROOT / f"data/trapdiff.{sub}.json"
    lv = {}
    if td.exists():
        for i, v in json.loads(td.read_text(encoding="utf-8")).items():
            ls = [x["level"] for m in v.values() for x in m]
            if ls:
                lv[i] = sum(ls) / len(ls)
    c = lambda k, s=None: Counter(str(d.get(k)) for d in D.values() if s is None or d["section"] == s).most_common()
    res = {"passages": len(D),
           "authentic": c("authentic"), "dynasty": {s: c("dynasty", s) for s in ("classical-chinese", "poetry")},
           "genre": {s: c("genre", s) for s in ("classical-chinese", "poetry")},
           "self_contained": {s: c("self_contained", s) for s in ("classical-chinese", "poetry")},
           "background_needed": c("background_needed"),
           "skills": Counter(k for d in D.values() for k in d.get("skills") or []).most_common()}
    if "cluster" in out:
        cl = defaultdict(list)
        for i, l in out["cluster"]["label"].items():
            cl[str(l)].append(i)
        res["clusters"] = []
        for l, mem in sorted(cl.items(), key=lambda x: -len(x[1])):
            diffs = [lv[it] for p in mem for it in D[p]["items"] if it in lv]
            res["clusters"].append({"id": l, **out["cluster"]["names"].get(l, {}), "n": len(mem),
                                    "real_gaokao": sum(1 for p in mem if D[p]["paper"] == "bjgk"),
                                    "genre": Counter(D[p]["genre"] for p in mem).most_common(3),
                                    "dynasty": Counter(D[p]["dynasty"] for p in mem).most_common(3),
                                    "self_contained_mean": round(sum(D[p].get("self_contained") or 0 for p in mem) / len(mem), 2),
                                    "distractor_level_mean": round(sum(diffs) / len(diffs), 2) if diffs else None,
                                    "examples": [f'{D[p].get("author")}《{D[p].get("title")}》' for p in mem[:4]]})
    print(json.dumps(res, ensure_ascii=False, indent=1))


if __name__ == "__main__":
    a = sys.argv[1:] or ["report"]
    {"summarize": summarize, "cluster": cluster, "report": report}[a[0]](*(a[1:2] or ["chinese"]))
