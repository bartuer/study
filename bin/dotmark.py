#!/usr/bin/env python3
"""dotmark: the dotted (jia-dian) words of a classical-Chinese item, located in its passage (owner Feishu 2026-12-27T09:00Z,
translated: "in the passage, mark every word the questions put a dot under").

    dotmark.py build [subject]      # kb items whose stem asks about dotted words -> data/dotmarks.<subject>.json (cached, one fleet-model call
                                    # per item; MEASURED: regex alone found the word in 86 of 112 choices -- 2024 writes
                                    # "sentence+word:gloss" with no space, 2019 lists ①..⑧ -- so the model reads each item)
    from dotmark import marks; marks(item_id) -> [(sentence as in the passage, dotted word)]

paperout.py uses it: every passage sentence that a question quotes gets its dotted word(s) underlined with a dot
(CSS text-emphasis, the print convention for dotted words) and a small superscript question number."""
import glob, json, re, sys, time
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "bin"))


def cache(sub="chinese"):
    return ROOT / f"data/dotmarks.{sub}.json"


def marks(item_id, sub="chinese"):
    f = cache(sub)
    rows = json.loads(f.read_text(encoding="utf-8")).get(item_id, []) if f.exists() else []
    return [(r["sent"], r["word"]) for r in rows]


PROMPT = json.loads((ROOT / "data/dotmark.zh.json").read_text(encoding="utf-8"))["prompt"]   # Chinese prompt kept in data/


LSERVER = "http://127.0.0.1:11434/v1/chat/completions"   # fleet lserver (kb_split.py KB_LSERVER); MEASURED 12-27 09:1xZ: the
# Aliyun payg key answers 403 "free quota exhausted", so dotmark uses the fleet model (no per-call cost)


def chat(prompt):
    import os, urllib.request
    body = json.dumps({"model": os.environ.get("DOTMARK_MODEL", "gpt-6.1-sol"), "messages": [{"role": "user", "content": prompt}],
                       "max_tokens": 1500, "temperature": 0}).encode()
    req = urllib.request.Request(os.environ.get("KB_LSERVER", LSERVER), body, {"Authorization": "Bearer x", "Content-Type": "application/json"})
    return json.load(urllib.request.urlopen(req, timeout=600))["choices"][0]["message"]["content"]


def build(sub="chinese"):
    pas = {json.loads(l)["id"]: json.loads(l).get("text", "") for l in open(ROOT / f"kb/{sub}/passages.jsonl", encoding="utf-8")}
    items = [json.loads(l) for f in sorted(glob.glob(str(ROOT / f"kb/{sub}/items/*.jsonl"))) for l in open(f, encoding="utf-8")]
    items = [r for r in items if "\u52a0\u70b9" in (r.get("stem") or "") and r.get("passage") in pas]   # stem mentions dotted words
    out = json.loads(cache(sub).read_text(encoding="utf-8")) if cache(sub).exists() else {}
    todo = [r for r in items if r["id"] not in out]

    def one(r):
        p = PROMPT.replace("{stem}", r.get("stem") or "").replace("{choices}", "\n".join(r.get("choices") or [])).replace(
            "{passage}", pas[r["passage"]][:4000])
        err = None
        for a in range(3):
            try:
                t = re.sub(r"^```(json)?|```$", "", chat(p).strip(), flags=re.M)
                rows = json.loads(t)
                text = re.sub(r"\s", "", pas[r["passage"]])
                good = [x for x in rows if x.get("word") and x["word"] in x.get("sent", "")
                        and re.sub(r"[\s，。、；：！？“”‘’]", "", x["sent"]) and _find(text, x["sent"]) >= 0]
                return r["id"], good
            except Exception as e:
                err = e; time.sleep(3)
        print(f"dotmark: {r['id']} failed: {str(err)[:120]}", file=sys.stderr)
        return r["id"], None

    with ThreadPoolExecutor(6) as ex:
        for i, g in ex.map(one, todo):
            if g is not None:        # a failed call is retried on the next build, never cached as "no marks"
                out[i] = g
    cache(sub).write_text(json.dumps(out, ensure_ascii=False, indent=1) + "\n", encoding="utf-8")
    n = sum(1 for r in items if out.get(r["id"]))
    print(f"dotmark: {len(items)} items with 加点, {n} with located words, {sum(len(v) for v in out.values())} marks -> {cache(sub).name}")


PUNCT = r"[\s，。、；：！？“”‘’,.;:!?\"'（）()《》．【】0-9]"   # ． = the OCR'd dot mark itself (kb passages keep it after
# the dotted character, e.g. a full-width dot after the character; MEASURED 12-27: without it 6 of 8 sentences of bjgk 2025 q7 failed to match)


def _norm(s):
    return re.sub(PUNCT, "", s)


def _find(text, sent):
    """index of sent in text ignoring punctuation/whitespace, -1 if absent (text already whitespace-free)"""
    return _norm(text).find(_norm(sent))


def mark_html(paragraph, ms, esc):
    """escape one passage paragraph and wrap each dotted word of a quoted sentence in <em class=dot>; ms = [(sent, word, qn)]"""
    spans = []                                   # (start, end, qn) in the raw paragraph
    raw = paragraph
    keep = [i for i, ch in enumerate(raw) if not re.match(PUNCT, ch)]
    flat = "".join(raw[i] for i in keep)
    for sent, word, qn in ms:
        k = flat.find(_norm(sent))
        if k < 0:
            continue
        j = _norm(sent).find(word)
        if j < 0:
            continue
        a, b = keep[k + j], keep[k + j + len(word) - 1] + 1
        if not any(a < e and s < b for s, e, _ in spans):
            spans.append((a, b, qn))
    out, last = [], 0
    for a, b, qn in sorted(spans):
        out.append(esc(raw[last:a]) + f'<em class="dot">{esc(raw[a:b])}</em><sup class="dq">{qn}</sup>'); last = b
    return "".join(out) + esc(raw[last:])


if __name__ == "__main__":
    if sys.argv[1:2] == ["build"]:
        build(*(sys.argv[2:3] or ["chinese"]))
    else:
        print(__doc__)
