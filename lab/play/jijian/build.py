#!/usr/bin/env python3
"""极简学习法 audiobook (owner group 忆秦娥 12-28T01:27Z, same pipeline as lab/play/kaoshi): book.md -> book.json (chapters > sections > clips) +
Aliyun qwen-audio-3.0-tts-plus longanhuan_v3.6 clips audio/<id>.m4a (payg key, 429 -> backoff).  Re-run = only new/changed clips."""
import json,os,re,subprocess,sys,time,hashlib,urllib.request,urllib.error
from concurrent.futures import ThreadPoolExecutor
D=os.path.dirname(os.path.abspath(__file__)); os.chdir(D)
ROOT='/workspace/study'; K=[l.strip() for l in open(f'{ROOT}/.api_key/ali_payg.md') if l.strip()]; K=K[K.index('key:')+1]
U='https://dashscope.aliyuncs.com/api/v1/services/audio/tts/SpeechSynthesizer'
MAXC=450
def sents(p): return [s for s in re.findall(r'[^。！？；!?]+[。！？；!?]*[”’」』）)]*',p) if s.strip()]
def clips_of(paras):
    out=[];cur=''
    for p in paras:
        if len(p)>MAXC:
            if cur: out.append(cur);cur=''
            b=''
            for s in sents(p):
                if b and len(b)+len(s)>MAXC: out.append(b);b=''
                b+=s
            if b: out.append(b)
            continue
        if cur and len(cur)+len(p)>MAXC: out.append(cur);cur=''
        cur=(cur+'\n'+p) if cur else p
    if cur: out.append(cur)
    return out
# parse md
chs=[];sec=None
for ln in open('book.md',encoding='utf-8').read().splitlines():
    ln=ln.strip()
    if not ln: continue
    m=re.match(r'^(#+)\s*(.+)$',ln)
    if m:
        lv,t=len(m.group(1)),m.group(2).replace('\u3000',' ').strip()
        if lv==1: chs.append({'title':t,'secs':[]}); sec={'h':t,'lv':1,'p':[]}; chs[-1]['secs'].append(sec)
        else: sec={'h':t,'lv':lv,'p':[]}; chs[-1]['secs'].append(sec)
        continue
    sec['p'].append(ln)
book={'title':'极简学习法','author':'廖恒','voice':'aliyun qwen-audio-3.0-tts-plus longanhuan_v3.6','chapters':[]}
jobs=[];n=0
for ci,c in enumerate(chs):
    C={'title':c['title'],'clips':[]}
    for s in c['secs']:
        texts=clips_of(s['p']) or ['']
        for j,t in enumerate(texts):
            spoken=((s['h']+'。\n') if j==0 else '')+t
            cid=f'c{ci:02d}_{len(C["clips"]):03d}'
            C['clips'].append({'id':cid,'h':s['h'] if j==0 else None,'lv':s['lv'],'text':t,'say':spoken.strip()})
            jobs.append((cid,spoken.strip()))
    book['chapters'].append(C)
os.makedirs('audio',exist_ok=True)
tf='audio/timing.json'; tim=json.load(open(tf)) if os.path.exists(tf) else {}
def tts(t):
    for a in range(10):
        rq=urllib.request.Request(U,json.dumps({"model":"qwen-audio-3.0-tts-plus","input":{"text":t,"voice":"longanhuan_v3.6","format":"mp3","sample_rate":24000}}).encode(),{"Authorization":"Bearer "+K,"Content-Type":"application/json"})
        try:
            r=json.load(urllib.request.urlopen(rq,timeout=240)); b=urllib.request.urlopen(r['output']['audio']['url'],timeout=120).read()
            if len(b)>2000: return b
        except urllib.error.HTTPError as e:
            if e.code!=429 and e.code<500: raise SystemExit(f'tts {e.code} {e.read()[:200]}')
        except Exception as e: print('retry',a,str(e)[:80],flush=True)
        time.sleep(4*(a+1))
    raise SystemExit('tts failed')
def one(j):
    cid,t=j; h=hashlib.sha1(t.encode()).hexdigest()[:12]; f=f'audio/{cid}.m4a'
    if tim.get(cid,{}).get('h')==h and os.path.exists(f): return cid,tim[cid]
    mp=f'/tmp/kaoshi_{cid}.mp3'; open(mp,'wb').write(tts(t))
    subprocess.run(['ffmpeg','-loglevel','error','-y','-i',mp,'-c:a','aac','-b:a','48k','-ac','1',f],check=True); os.unlink(mp)
    d=float(subprocess.run(['ffprobe','-v','error','-show_entries','format=duration','-of','csv=p=0',f],capture_output=True,text=True).stdout)
    print(cid,round(d,1),flush=True); return cid,{'dur':round(d,2),'h':h,'chars':len(t)}
W=int(sys.argv[1]) if len(sys.argv)>1 else 4
with ThreadPoolExecutor(W) as ex:
    for cid,v in ex.map(one,jobs):
        tim[cid]=v
        json.dump(tim,open(tf,'w'),indent=0)
for C in book['chapters']:
    for x in C['clips']: x['dur']=tim[x['id']]['dur']; del x['say']
    C['dur']=round(sum(x['dur'] for x in C['clips']),1)
book['dur']=round(sum(C['dur'] for C in book['chapters']),1)
json.dump(book,open('book.json','w'),ensure_ascii=False,indent=0)
print('clips',len(jobs),'audio',book['dur'],'s',round(book['dur']/3600,2),'h; at 1.5x',round(book['dur']/1.5/3600,2),'h')

# owner 12-28T00:53Z: quiet clip starts at speed -> one continuous file per chapter (audio/chNN.m4a); each clip gets its
# PCM offset x.oc inside the chapter file (the player follows currentTime instead of swapping <audio> src per clip).
SR = 24000
def _pcm(f):
    return subprocess.run(["ffmpeg", "-loglevel", "error", "-i", f, "-f", "s16le", "-ac", "1", "-ar", str(SR), "-"],
                          capture_output=True, check=True).stdout
for ci, C in enumerate(book["chapters"]):
    raw = bytearray()
    for x in C["clips"]:
        x["oc"] = round(len(raw) / SR / 2, 3); raw += _pcm(f"audio/{x['id']}.m4a")
    out = f"audio/ch{ci:02d}.m4a"
    subprocess.run(["ffmpeg", "-loglevel", "error", "-y", "-f", "s16le", "-ac", "1", "-ar", str(SR), "-i", "-",
                    "-c:a", "aac", "-b:a", "48k", out], input=bytes(raw), check=True)
    C["file"] = f"ch{ci:02d}.m4a"
json.dump(book, open("book.json", "w"), ensure_ascii=False, indent=0)
print("chapter files", len(book["chapters"]))

