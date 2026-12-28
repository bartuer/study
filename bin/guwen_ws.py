#!/usr/bin/env python3
"""plan 20 A.3 / expand: Tang-Song-Ming-Qing prose collections missing from Classical-Modern, fetched from zh.wikisource
(CC BY-SA 4.0; texts are public domain).  One root page per collection; every subpage ROOT/... is fetched as plain text
(action=parse -> text, HTML stripped).  Output data/guwen/ws/<work>/<subpage>.txt + data/guwen/ws/index.tsv."""
import json,os,re,sys,time,html,urllib.request,urllib.parse
OUT="/workspace/study/data/guwen/ws"
ROOTS={  # range work -> candidate wikisource roots; the one with the most subpages wins (MEASURED 12-28: titles differ by
 # edition -- the plain Liu Zongyuan collection title is a 169-char disambiguation stub; the text sits under an edition root)
 "柳河東集":["河東先生集 (四部叢刊本)","增廣註釋音辯唐柳先生集 (四部叢刊本)","柳河東全集","新刊詁訓唐柳先生文集"],
 "昌黎先生集":["昌黎先生集","昌黎先生集 (四部叢刊本)"],"劉賓客文集":["劉賓客文集 (四部叢刊本)","劉賓客文集","劉夢得文集 (四部叢刊本)"],
 "東坡志林":["東坡志林"],"嘉祐集":["嘉祐集 (四部叢刊本)","嘉祐集"],"欒城集":["欒城集 (四部叢刊本)","欒城集"],
 "臨川先生文集":["臨川先生文集 (四部叢刊本)"],"歐陽文忠公文集":["歐陽文忠公文集 (四部叢刊本)","歐陽修集"],
 "元豐類稿":["元豐類稿 (四部叢刊本)","元豐類稿"],"震川先生集":["震川先生集 (四部叢刊本)","震川先生集"],
 "白蘇齋類集":["白蘇齋類集"],"珂雪齋集":["珂雪齋集"],"小倉山房文集":["小倉山房文集"]}
UA={"User-Agent":"study-guwen/0.1 (education research; bazhou)"}
def api(**k):
    k.update(format="json")
    for a in range(5):
        try: return json.load(urllib.request.urlopen(urllib.request.Request("https://zh.wikisource.org/w/api.php?"+urllib.parse.urlencode(k),headers=UA),timeout=60))
        except Exception as e: time.sleep(3*(a+1)); err=e
    raise err
def subpages(root):
    out=[];cont={}
    while True:
        d=api(action="query",list="allpages",apprefix=root+"/",aplimit=500,**cont)
        out+= [p["title"] for p in d["query"]["allpages"]]
        if "continue" not in d: return out
        cont={"apcontinue":d["continue"]["apcontinue"]}
def text(title):
    d=api(action="parse",page=title,prop="text",redirects=1)
    h=d.get("parse",{}).get("text",{}).get("*","")
    h=re.sub(r"(?s)<(script|style|table class=\"(?:header|wikitable ws-noexport)[^>]*)>.*?</\w+>","",h)
    h=re.sub(r"(?s)<div class=\"ws-noexport.*?</div>","",h)
    t=html.unescape(re.sub(r"<br\s*/?>|</p>|</div>|</h\d>","\n",h)); t=re.sub(r"<[^>]+>","",t)
    return "\n".join(l.strip() for l in t.split("\n") if l.strip())
def main(only=None):
    os.makedirs(OUT,exist_ok=True); idx=open(f"{OUT}/index.tsv","a")
    for work,roots in ROOTS.items():
        if only and work not in only: continue
        best=max(((r,subpages(r)) for r in roots),key=lambda x:len(x[1]))
        root,pages=best
        if not pages: pages=[root]
        d=f"{OUT}/{work}"; os.makedirs(d,exist_ok=True); n=chars=0
        for t in pages:
            f=f"{d}/{re.sub(r'[/:]','_',t[len(root)+1:] or 'index')}.txt"
            if os.path.exists(f): continue
            try: s=text(t)
            except Exception as e: print("skip",t,str(e)[:60],file=sys.stderr); continue
            open(f,"w").write(s); n+=1; chars+=len(s); time.sleep(0.3)
        idx.write(f"{work}\t{root}\t{len(pages)}\t{chars}\n"); idx.flush()
        print(work,root,"pages",len(pages),"new",n,"chars",chars,flush=True)
if __name__=="__main__": main(sys.argv[1:] or None)
