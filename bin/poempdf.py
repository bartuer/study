#!/usr/bin/env python3
"""poempdf: screened poems -> exam-material HTML/PDF with the POEM TEXT first (owner Feishu 2026-12-29T03:11Z, translated:
"this form with stem analysis is very good; just add the poem's original text and it can be used to set questions").

    poempdf.py [--set l4|pass] [--out lab/play/poems/<set>]   # -> <out>.html + <out>.pdf

Text comes from the corpora the screen read (data/poetry_top100.json, poetry_pool375.json, poemprefilter.json) by
poet|title; screen results from data/poemscreen.json; UI strings from data/poempdf.zh.json.  PDF via chrome-headless-shell.
"""
import html, json, os, subprocess, sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
E = html.escape
CHROME = os.environ.get("CHROMIUM", "/root/.cache/ms-playwright/chromium_headless_shell-1228/chrome-headless-shell-linux64/chrome-headless-shell")


def texts():
    t = {}
    for f in ("data/poetry_top100.json", "data/poetry_pool375.json", "data/poemprefilter.json"):
        p = ROOT / f
        if not p.exists():
            continue
        j = json.loads(p.read_text(encoding="utf-8"))
        for x in (j["poems"] if isinstance(j, dict) else j):
            if x.get("text"):
                t.setdefault(x["poet"] + "|" + x["title"], x["text"])
    return t


def lines(text, stops):
    """One line per sentence (split after each full-stop mark from the zh file)."""
    out, cur = [], ""
    for ch in text:
        cur += ch
        if ch in stops:
            out.append(cur)
            cur = ""
    if cur:
        out.append(cur)
    return out


def card(k, v, txt, z):
    t = v.get("template", {})
    tp = z["tpl"]
    qs = "".join(
        f"<li><b>[{E(z['qtype'].get(q.get('type'), q.get('type', '')))}{z['needbg'] if q.get('needs_background') else ''}]</b> "
        f"{E(q.get('q', ''))}<div class=a>{z['ans']}{E(q.get('answer', ''))}</div></li>" for q in v.get("questions", []))
    poem = "".join(f"<div>{E(s)}</div>" for s in lines(txt, z["stops"])) if txt else ""
    b = z["book"]
    return (f"<div class=card><h3>{E(v['poet'])}{b[0]}{E(v['title'])}{b[1]}</h3>"
            f"<div class=poem>{poem}</div>"
            + (f"<div class=nt><b>{z['notelabel']}</b>{E(v.get('note', ''))}</div>" if v.get("note") else "")
            + f"<p><b>{z['author']}</b>{E(v.get('bio', ''))}<br><b>{z['bg']}</b>{E(v.get('background', ''))}</p>"
            f"<div class=tp>{tp[0]}<u>{E(t.get('describe', ''))}</u>{tp[1]}<u>{E(t.get('thought', ''))}</u>{tp[2]}"
            f"<u>{E(t.get('feeling', ''))}</u>{tp[3]}</div><ol>{qs}</ol></div>")


def build(which="l4", out=None):
    z = json.loads((ROOT / "data/poempdf.zh.json").read_text(encoding="utf-8"))
    d = json.loads((ROOT / "data/poemscreen.json").read_text(encoding="utf-8"))
    tx = texts()
    ok = {k: v for k, v in d.items() if v.get("pass")}
    sel = {k: v for k, v in ok.items() if v.get("l4")} if which == "l4" else ok
    keys = sorted(sel, key=lambda k: (sel[k]["poet"], sel[k]["title"]))
    missing = [k for k in keys if k not in tx]
    head = z["h_l4"] if which == "l4" else z["h_other"]
    css = ("@page{size:A4;margin:12mm}body{font-family:'Microsoft YaHei UI','Noto Sans CJK SC',sans-serif;font-size:9.5pt;color:#222}"
           "h1{font-size:16pt}h2{font-size:13pt;border-left:5px solid #1f6feb;padding-left:6px}"
           ".card{border:1px solid #ccc;border-radius:6px;padding:4px 9px;margin:3mm 0;break-inside:avoid}h3{font-size:11pt;margin:2px 0}"
           ".poem{font-family:'Noto Serif CJK SC','SimSun',serif;font-size:11pt;line-height:1.7;padding:4px 10px;margin:3px 0;"
           "background:#fafafa;border-left:3px solid #999}.tp{background:#eef8f0;padding:4px 7px;margin:3px 0}"
           ".nt{background:#fff8e1;padding:3px 7px;margin:3px 0}.a{color:#555;font-size:8.8pt}ol{margin:3px 0 2px 1.2em;padding:0}"
           "p{margin:3px 0}.note{background:#fff8e1;padding:6px 9px;border-left:4px solid #f9ab00}")
    H = (f"<!doctype html><html lang=zh><meta charset=utf-8><style>{css}</style><h1>{z['title']}</h1>"
         f"<div class=note>{z['note']}</div><h2>{head} · {z['count'].format(n=len(keys))}</h2>"
         + "".join(card(k, sel[k], tx.get(k, ""), z) for k in keys))
    out = Path(out or ROOT / f"lab/play/poems/{which}")
    out.parent.mkdir(parents=True, exist_ok=True)
    h = out.with_suffix(".html")
    h.write_text(H, encoding="utf-8")
    pdf = out.with_suffix(".pdf")
    subprocess.run([CHROME, "--headless", "--no-sandbox", "--disable-gpu", "--no-pdf-header-footer",
                    f"--print-to-pdf={pdf}", h.as_uri()], check=True, capture_output=True, timeout=600)
    print(json.dumps({"set": which, "poems": len(keys), "missing_text": missing, "html": str(h), "pdf": str(pdf),
                      "pdf_bytes": pdf.stat().st_size}, ensure_ascii=False))


if __name__ == "__main__":
    a = sys.argv[1:]
    if a[:1] in (["-h"], ["--help"]):
        print(__doc__)
    else:
        build(a[a.index("--set") + 1] if "--set" in a else "l4", a[a.index("--out") + 1] if "--out" in a else None)
