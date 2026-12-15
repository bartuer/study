#!/usr/bin/env python3
"""Render narration: Aliyun qwen-audio-3.0-tts-plus longanhuan_v3.6 (one engine, both languages), payg key, SERIAL
(parallel calls hit a 429 rate limit that bin/aliyun.py reads as quota-exhausted).  -> audio/<lang>/<id>.m4a + timing.json"""
import json,os,subprocess,time,urllib.request,urllib.error,hashlib
ROOT='/workspace/study'; K=[l.strip() for l in open(f'{ROOT}/.api_key/ali_payg.md') if l.strip()]; K=K[K.index('key:')+1]
U='https://dashscope.aliyuncs.com/api/v1/services/audio/tts/SpeechSynthesizer'
def tts(t):
    for a in range(8):
        rq=urllib.request.Request(U,json.dumps({"model":"qwen-audio-3.0-tts-plus","input":{"text":t,"voice":"longanhuan_v3.6","format":"mp3","sample_rate":24000}}).encode(),{"Authorization":"Bearer "+K,"Content-Type":"application/json"})
        try:
            r=json.load(urllib.request.urlopen(rq,timeout=120)); b=urllib.request.urlopen(r['output']['audio']['url'],timeout=60).read()
            if len(b)>2000: return b
        except urllib.error.HTTPError as e:
            if e.code!=429: raise
        time.sleep(3*(a+1))
    raise SystemExit('tts failed')
s=json.load(open('script.json'))
for lang in ('zh','en'):
    tf=f'audio/{lang}/timing.json'; old=json.load(open(tf))['clips'] if os.path.exists(tf) else {}; clips={}
    for c in s['chapters']:
        for x in c['s']:
            h=hashlib.sha1(x[lang].encode()).hexdigest()[:12]; f=f'audio/{lang}/{x["id"]}.m4a'
            if old.get(x['id'],{}).get('h')==h and os.path.exists(f): clips[x['id']]=old[x['id']]; continue
            open('/tmp/hc.mp3','wb').write(tts(x[lang])); time.sleep(.6)
            subprocess.run(['ffmpeg','-loglevel','error','-y','-i','/tmp/hc.mp3','-c:a','aac','-b:a','64k',f],check=True)
            d=float(subprocess.run(['ffprobe','-v','error','-show_entries','format=duration','-of','csv=p=0',f],capture_output=True,text=True).stdout)
            clips[x['id']]={'dur':round(d,2),'h':h}
    json.dump({'voice':'aliyun longanhuan_v3.6','clips':clips},open(tf,'w'),indent=1)
    print(lang,len(clips),round(sum(v['dur'] for v in clips.values()),1),'s',flush=True)
