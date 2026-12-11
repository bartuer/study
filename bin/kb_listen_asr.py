#!/usr/bin/env python3
# plan 17 follow-up 3 (owner 12-11 12:50Z): speech-recognise a listening mp3 (faster-whisper small.en, CPU int8) to
# $LIS_DIR/<path>.json [{s,e,t}]; venv: python3 -m venv X && X/bin/pip install faster-whisper.  The lserver takes no audio
# input (MEASURED 12-11: neon rejects input_audio), so ASR is local.  ffmpeg decodes (the wheel PyAV mismatches).
import subprocess,numpy as np,json,sys,os
from faster_whisper import WhisperModel
def load(p): return np.frombuffer(subprocess.run(['ffmpeg','-loglevel','error','-i',p,'-f','s16le','-ac','1','-ar','16000','-'],capture_output=True).stdout,np.int16).astype(np.float32)/32768
m=WhisperModel("small.en",device="cpu",compute_type="int8",cpu_threads=14)
for p in sys.argv[1:]:
  out=os.environ.get('LIS_DIR','/workspace/tmp')+'/'+p.replace('/','_')+'.json'
  if os.path.exists(out): continue
  seg,_=m.transcribe(load(p),beam_size=5,vad_filter=False)
  rows=[{"s":round(s.start,1),"e":round(s.end,1),"t":s.text.strip()} for s in seg]
  json.dump(rows,open(out,'w'),ensure_ascii=False); print(p,len(rows),flush=True)
