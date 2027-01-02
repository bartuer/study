#!/usr/bin/env python3
"""Plan 23 S.5 audit step (owner 2027-01-02T03:20Z: simulate the setting committee's discussion).

    RUBRIC_MODEL=... python3 bin/rubricaudit.py --profile=literary --panel v1,v2,v3 --tag a1

One model call per item reads the stem, the passage and the panel's generated rubrics and writes ONE rubric with the
official total: (a) drop a point the passage does not support, (b) widen a point's accepted wording (must groups) where
the panel rubrics say the same idea differently, (c) merge.  The official answer is never shown.  Output gen.<tag>.jsonl
next to the panel; probe it with rubricprobe.py --gen <tag>.
"""
import argparse, json, re, sys, time
from concurrent.futures import ThreadPoolExecutor

ap = argparse.ArgumentParser()
ap.add_argument("--profile", required=True); ap.add_argument("--panel", required=True); ap.add_argument("--tag", default="a1")
a = ap.parse_args()
sys.argv = [sys.argv[0], f"--profile={a.profile}"]
sys.path.insert(0, "bin")
import poemgrade as P, rubricgold as G, rubricgen as RG  # noqa: E402

items = {r["id"]: r for r in G.items()}
ps = RG.passages()
tags = a.panel.split(",")
panel = {t: P.rubrics(t) for t in tags}


def show(rb):
    return "\n".join(f"- {p['id']}（{p['pts']:g} 分，{p.get('slot', '')}）{p['text']}\n  必含：{json.dumps(p.get('must', []), ensure_ascii=False)}"
                     for p in rb["points"])


def one(k):
    it = items[k]; total = panel[tags[0]][k]["total"]
    text = (ps.get(it.get("passage")) or {}).get("text", "")
    drafts = "\n\n".join(f"【命题人{i + 1}的细则】\n{show(panel[t][k])}" for i, t in enumerate(tags))
    p = G.PROMPT["audit"].replace("{poem}", text).replace("{stem}", it["stem"]).replace("{total}", f"{total:g}").replace("{drafts}", drafts)
    err = None
    for i in range(4):
        try:
            j = json.loads(re.sub(r"^```(json)?|```$", "", G.chat(p).strip(), flags=re.M))
            s = sum(x["pts"] for x in j["points"])
            if abs(s - total) > 1e-6:
                p += f"\n\n得分点分值之和为 {s:g}，必须等于 {total:g}，请修正后重新输出。"; err = f"sum {s}"; continue
            return {"item": k, "total": total, "src": "audited", "panel": tags, "answer": j.get("answer", ""),
                    "points": j["points"], "looseness": "loose", "notes": j.get("notes", "")}
        except Exception as e:
            err = str(e)[:120]; time.sleep(15 * (i + 1))
    return {"item": k, "error": err}


keys = [k for k in sorted(panel[tags[0]]) if all(k in panel[t] for t in tags) and k in items]
out = P.R / f"gen.{a.tag}.jsonl"
have = {}
if out.exists():
    have = {json.loads(l)["item"]: json.loads(l) for l in out.open(encoding="utf-8")}
    have = {k: v for k, v in have.items() if "error" not in v}
with ThreadPoolExecutor(4) as ex:
    for rb in ex.map(one, [k for k in keys if k not in have]):
        have[rb["item"]] = rb; print(rb["item"], rb.get("error", "ok"), flush=True)
out.write_text("".join(json.dumps(have[k], ensure_ascii=False) + "\n" for k in sorted(have)), encoding="utf-8")
