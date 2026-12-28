#!/usr/bin/env python3
"""poemscreen: is a poem fit for a Beijing-style poetry set? (owner Feishu 2026-12-28T11:20Z, translated from Chinese:
"find the answer template in the audiobook on how to learn, and fit this poem to it ... understanding the mood rests on
the poet's life and the situation when the poem was written -- that is the hardest part, L4 -- so if a poem cannot be
asked the routine questions of past exams that fit the answer template, it is not a qualified poem.  We need a skill to
screen poems: only poems fit for questions, and for hard questions, are candidates.  For each chosen poem: a short
biography of the poet plus the concrete background of the poem.")

Template (the learning book, part 4 section 3): the 5-point thought-and-feeling answer =
  (1) "through describing X" -- quote the poem's concrete content, 1 pt
  (2) "expresses the thought of X" -- 2 pts
  (3) "conveys the feeling of X" -- 2 pts
Beijing open-question types 2016-2025 (bank, 10 items): imagery/image meaning, a line's layered meaning, comparison with
another poem/text, a critic's comment explained, thought/feeling, reasoning in Song shi.

    poemscreen.py run [--src data/poetry_top100.json] [--n N]   # -> data/poemscreen.json (cached per poem)
    poemscreen.py report                                        # pass counts, L4-capable counts, per poet

A poem PASSES when the model can fill all three template slots with poem-grounded keywords AND at least 3 of the 6
Beijing question types; it is L4 when one of those questions needs the poet's life / occasion to answer.  The fleet
lserver (gpt-6.1-sol) is the screener; output keeps the filled template, the questions, the biography and background.
"""
import json, os, re, sys, time, urllib.request
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
OUT = ROOT / "data/poemscreen.json"
LSERVER = os.environ.get("KB_LSERVER", "http://127.0.0.1:11434/v1/chat/completions")
PROMPT = (ROOT / "data/poemscreen.zh.json")


def chat(p):
    body = json.dumps({"model": os.environ.get("SCREEN_MODEL", "gpt-6.1-sol"), "messages": [{"role": "user", "content": p}],
                       "max_tokens": 2200, "temperature": 0}).encode()
    req = urllib.request.Request(LSERVER, body, {"Authorization": "Bearer x", "Content-Type": "application/json"})
    return json.load(urllib.request.urlopen(req, timeout=900))["choices"][0]["message"]["content"]


def screen(poem):
    p = json.loads(PROMPT.read_text(encoding="utf-8"))["prompt"]
    p = p.replace("{poet}", poem["poet"]).replace("{title}", poem["title"]).replace("{text}", poem["text"])
    for a in range(3):
        try:
            t = re.sub(r"^```(json)?|```$", "", chat(p).strip(), flags=re.M)
            r = json.loads(t)
            q = r.get("questions") or []
            tmpl = r.get("template") or {}
            filled = all(str(tmpl.get(k) or "").strip() for k in ("describe", "thought", "feeling"))
            types = {x.get("type") for x in q if x.get("answer")}
            r["pass"] = bool(filled and len(types) >= 3)
            r["l4"] = any(x.get("needs_background") for x in q)
            return r
        except Exception as e:
            err = e; time.sleep(3)
    return {"error": str(err)[:200]}


def run(src, n=None):
    poems = json.loads((ROOT / src).read_text(encoding="utf-8"))
    poems = poems.get("poems", poems) if isinstance(poems, dict) else poems
    poems = poems[:n] if n else poems
    out = json.loads(OUT.read_text(encoding="utf-8")) if OUT.exists() else {}
    key = lambda x: f"{x['poet']}|{x['title']}"
    todo = [x for x in poems if key(x) not in out or "error" in out[key(x)]]
    with ThreadPoolExecutor(int(os.environ.get("SCREEN_JOBS", "4"))) as ex:
        for x, r in zip(todo, ex.map(screen, todo)):
            out[key(x)] = {"poet": x["poet"], "title": x["title"], "kind": x.get("kind"), **r}
            OUT.write_text(json.dumps(out, ensure_ascii=False, indent=1) + "\n", encoding="utf-8")
            print(key(x), "pass" if r.get("pass") else "FAIL", "L4" if r.get("l4") else "", r.get("error", ""), flush=True)
    report()


def report():
    out = json.loads(OUT.read_text(encoding="utf-8")) if OUT.exists() else {}
    ok = [k for k, v in out.items() if v.get("pass")]
    l4 = [k for k in ok if out[k].get("l4")]
    err = [k for k, v in out.items() if "error" in v]
    print(json.dumps({"screened": len(out), "pass": len(ok), "pass_l4": len(l4), "errors": len(err),
                      "fail": sorted(k for k, v in out.items() if "error" not in v and not v.get("pass"))}, ensure_ascii=False))


if __name__ == "__main__":
    a = sys.argv[1:]
    if a[:1] == ["run"]:
        run(a[a.index("--src") + 1] if "--src" in a else "data/poetry_top100.json", int(a[a.index("--n") + 1]) if "--n" in a else None)
    elif a[:1] == ["report"]:
        report()
    else:
        print(__doc__)
