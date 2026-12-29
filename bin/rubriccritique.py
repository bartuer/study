#!/usr/bin/env python3
"""Plan 21 B.2 round r6: a second pass where the model critiques a generated rubric against the official-answer habits
checklist (data/grader/rubric.zh.json "critique" + "gen_habits") and outputs the revised rubric.

    RUBRIC_MODEL=claude-opus-5-5 python3 bin/rubriccritique.py   # gen.r5.jsonl -> gen.r6.jsonl
"""
import json,re,sys,time
from concurrent.futures import ThreadPoolExecutor
sys.path.insert(0, str(__import__("pathlib").Path(__file__).resolve().parent))
import rubricgold as G, rubricgen as RG
R=G.ROOT/'kb/chinese/rubrics'
d={json.loads(l)['item']:json.loads(l) for l in open(R/'gen.r5.jsonl')}
items={r['id']:r for r in G.items()}; ps=RG.passages()
def fix(k):
    r=items[k]; t=d[k]['total']; poem=(ps.get(r.get('passage')) or {}).get('text','')
    draft=json.dumps({x:d[k][x] for x in ('answer','points')},ensure_ascii=False)
    p=G.PROMPT['critique'].replace('{total}',f'{t:g}').replace('{habits}',G.PROMPT['gen_habits']).replace('{poem}',poem).replace('{stem}',r['stem']).replace('{draft}',draft)
    for _ in range(3):
        try:
            j=json.loads(re.sub(r"^```(json)?|```$","",G.chat(p).strip(),flags=re.M))
            if abs(sum(x['pts'] for x in j['points'])-t)<1e-6:
                o=dict(d[k]); o.update(answer=j.get('answer',''),points=j['points']); return o
        except Exception: time.sleep(3)
    return d[k]
with ThreadPoolExecutor(6) as ex: rows=list(ex.map(fix,sorted(d)))
with open(R/'gen.r6.jsonl','w') as f:
    for o in rows: f.write(json.dumps(o,ensure_ascii=False)+'\n')
