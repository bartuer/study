#!/usr/bin/env python3
"""Listening re-solve: one paper's transcript + its listening questions -> opus-5-5 and neon each answer all; per item
compare with the official key (kv.same).  usage: solve.py SOURCE TRANSCRIPT.txt [only-open]"""
import os,sys,json,glob
sys.path.insert(0,"/workspace/study/bin")
import kb_verify as kv
src,tf=sys.argv[1],sys.argv[2]
T=open(tf).read()
pas=kv.passages("english")
rows=[json.loads(l) for l in open(f"{kv.KB}/english/items/{src}.jsonl")]
L=[r for r in rows if r.get('type')=='listening' or r.get('section')=='listening']
qs="\n".join(f"[{r['id'].split('.q')[-1]}] {r['stem']}\n"+"\n".join(r.get('choices') or []) for r in L)
P=f"""You are a Beijing gaokao English teacher.  Below is the full listening TRANSCRIPT (tapescript) of one exam paper
and its listening QUESTIONS (choice items: pick A/B/C; fill-in items: one word or number per blank, as heard).
Answer every question from the transcript.  Return JSON {{"answers": {{"<question number>": {{"answer": "...", "evidence": "<the transcript sentence(s)>"}}}}}}.
=== TRANSCRIPT ===
{T}
=== QUESTIONS ===
{qs}"""
out={}
for m in ("claude-opus-5-5","gemini-4-neon"):
  r=kv.chat(m,P,timeout=900)
  out[m]=r.get("answers") or {}
res=[]
for r in L:
  q=r['id'].split('.q')[-1]
  a={m:(out[m].get(q) or {}) for m in out}
  off=r['answer'] if r.get('answer') not in (None,'','pending','无法确定') else None
  ag={m:(bool(off) and kv.same(r,str(a[m].get('answer','')),off,pas)) for m in a}
  pair=kv.same(r,str(a["claude-opus-5-5"].get('answer','')),str(a["gemini-4-neon"].get('answer','')),pas) if all(a[m].get('answer') for m in a) else False
  res.append({"id":r['id'],"official":off,"open":'needs_review' in (r.get('tags') or []),"ans":{m:a[m].get('answer') for m in a},"ev":a["claude-opus-5-5"].get('evidence'),"agree_key":ag,"pair_same":pair})
json.dump(res,open(tf+".solve.json","w"),ensure_ascii=False,indent=0)
for x in res: print(x['id'],x['official'],x['ans'],'key✓' if any(x['agree_key'].values()) else '', 'pair✓' if x['pair_same'] else '')
