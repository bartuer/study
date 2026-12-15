#!/usr/bin/env python3
"""Bundle hill_climb_on_logit into ONE offline HTML (KaTeX + fonts, three.js, script/cases/timing JSON, every m4a inlined as
data: URLs) -> lab/notes/hill_climb_on_logit.html, zipped to lab/dl/hill_climb_on_logit.zip.  Owner 12-15T10:33Z "download the HTML
locally", 10:34Z "a link the browser downloads as soon as it opens": the .zip is served application/zip, so it downloads."""
import json,base64,re,os
D='/workspace/study/lab/play/hill_climb_on_logit'; K=os.environ.get('KATEX_DIR','/tmp/katex')  # katex.min.css/js + fonts/*.woff2 from cdn.jsdelivr.net/npm/katex@0.16.11/dist
h=open(f'{D}/index.html').read()
css=open(f'{K}/katex.min.css').read()
def font(m):
    p=m.group(1)
    if p.endswith('.woff2'): return 'url(data:font/woff2;base64,'+base64.b64encode(open(f'{K}/{p}','rb').read()).decode()+')'
    return 'url()'
css=re.sub(r'url\(([^)]+?)\)',font,css)
css=re.sub(r',\s*url\(\)\s*format\("woff"\)|,\s*url\(\)\s*format\("truetype"\)','',css)
icons=open(f'{D}/../../icons.css').read()
h=h.replace('<link rel="stylesheet" href="../../icons.css">','<style>'+icons+'</style>')
h=h.replace('<link rel="stylesheet" href="https://cdn.jsdelivr.net/npm/katex@0.16.11/dist/katex.min.css">','<style>'+css+'</style>')
kjs=open(f'{K}/katex.min.js').read().replace('</script','<\\/script')
h=h.replace('<script src="https://cdn.jsdelivr.net/npm/katex@0.16.11/dist/katex.min.js"></script>','<script>'+kjs+'</script>')
three=open(f'{D}/../../vendor/three@0.170.0/three.module.min.js','rb').read()
tu='data:text/javascript;base64,'+base64.b64encode(three).decode()
h=h.replace('{"imports":{"three":"../../vendor/three@0.170.0/three.module.min.js"}}',json.dumps({"imports":{"three":tu}}))
files={f:json.load(open(f'{D}/{f}')) for f in ['script.json','cases.json','audio/zh/timing.json','audio/en/timing.json']}
old="const [SC,CS,TZ,TE]=await Promise.all(['script.json','cases.json','audio/zh/timing.json','audio/en/timing.json'].map(f=>fetch(f).then(r=>r.json())));"
assert old in h
h=h.replace(old,'const __F='+json.dumps(files,ensure_ascii=False).replace('</','<\\/')+';const [SC,CS,TZ,TE]=[\'script.json\',\'cases.json\',\'audio/zh/timing.json\',\'audio/en/timing.json\'].map(f=>__F[f]);')
aud={}
for lang in ('zh','en'):
    for f in sorted(os.listdir(f'{D}/audio/{lang}')):
        if f.endswith('.m4a'): aud[f'{lang}/{f[:-4]}']='data:audio/mp4;base64,'+base64.b64encode(open(f'{D}/audio/{lang}/{f}','rb').read()).decode()
old2="au.src=`audio/${lang}/${S[cur].id}.m4a`"
assert old2 in h
h=h.replace(old2,"au.src=__A[`${lang}/${S[cur].id}`]")
h=h.replace('const __F=','const __A='+json.dumps(aud)+';const __F=',1)
open('/workspace/study/lab/notes/hill_climb_on_logit.html','w').write(h)
import zipfile
with zipfile.ZipFile('/workspace/study/lab/dl/hill_climb_on_logit.zip','w',zipfile.ZIP_DEFLATED) as z: z.writestr('hill_climb_on_logit.html',h)
print(len(h)//1024,'KB','cdn' in h)
