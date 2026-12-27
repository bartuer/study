#!/usr/bin/env python3
"""R-STUDY-PAPER outputs for one student set (owner Feishu 2026-12-27T05:33Z): a marking web page and a PDF of new
questions targeted at the lost points.

  python3 bin/paperout.py <user> <set> [--n 3]
    -> lab/play/mark/<set>.html            marking page: per item her answer, key, score, analysis, K/M, cause_class
    -> lab/play/mark/<set>.practice.html   new-question sheet (real items for the top-lost points, passages included,
                                           answers + explanations at the end)
    -> lab/play/mark/<set>.practice.pdf    the sheet printed by headless Chromium (CHROMIUM env or the playwright cache)

Inputs: data/scorebook/<user>.jsonl rows of <set> (optional per-row fields shown on the page: stem, analysis, key_src)
and kb.  Outputs are student data under lab/play/mark (committed since 2026-12-27).  Pure stdlib; the PDF print shells out to chrome-headless-shell.
"""
import collections
import glob
import html
import json
import os
import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "bin"))
import scorebook as sb  # noqa: E402

OUT = ROOT / "lab/play/mark"
E = html.escape
CSS = """:root{--ink:#1d1d1f;--mute:#6e6e73;--bg:#f5f5f7;--ok:#1a7f37;--bad:#c62828;--part:#b26a00;--acc:#0071e3}
*{box-sizing:border-box}body{margin:0;background:var(--bg);color:var(--ink);font:16px/1.7 -apple-system,"PingFang SC","Noto Sans CJK SC",system-ui,sans-serif}
main{max-width:780px;margin:0 auto;padding:14px 14px 60px}h1{font-size:21px;margin:6px 0}h2{font-size:17px;margin:0 0 6px}
.sub{color:var(--mute);font-size:14px}.card{background:#fff;border-radius:14px;padding:12px 16px;margin:12px 0;box-shadow:0 1px 3px #0001;break-inside:avoid}
.row{display:flex;gap:12px;flex-wrap:wrap;font-size:15px}.ok{color:var(--ok)}.bad{color:var(--bad)}.part{color:var(--part)}
.tag{display:inline-block;font-size:12.5px;color:var(--mute);border:1px solid #ddd;border-radius:999px;padding:0 8px;margin:2px 4px 0 0}
table{border-collapse:collapse;width:100%;font-size:14.5px}td,th{border-bottom:1px solid #eee;padding:4px 6px;text-align:left}
.passage p{text-indent:2em;margin:.4em 0}.step{font-weight:700;margin:14px 0 4px;color:var(--acc)}.qid{font:700 15px/1 ui-monospace,Menlo,Consolas,monospace;background:#fff;color:#000;padding:2px 0;margin-right:10px;letter-spacing:1px}.sheethead{display:flex;justify-content:space-between;font:600 13px ui-monospace,Menlo,monospace;color:#333;border-bottom:1px solid #999;padding:2px 0;margin-bottom:6px}.abox{width:64px;height:40px;border:2px solid #333;border-radius:6px;margin:6px 0}.ex{border-left:4px solid var(--acc);padding:4px 10px;background:#f0f6ff;border-radius:6px;font-size:15px;white-space:pre-wrap}
.grp{display:grid;grid-template-columns:1fr 1fr;gap:14px;align-items:start;margin:10px 0}
.grp .pcol{position:sticky;top:0;max-height:100vh;overflow:auto}
.grp .pcol .card{margin-top:0}.grp .qcol .card{margin:0 0 10px}
em.dot{font-style:normal;text-emphasis:dot;text-emphasis-position:under;-webkit-text-emphasis:dot;-webkit-text-emphasis-position:under}
sup.dq{font-size:10px;color:#b26a00}
@media (max-width:700px){.grp{grid-template-columns:1fr}.grp .pcol{max-height:45vh;z-index:2}}
.qrow{display:flex;gap:10px;align-items:flex-start}.qrow>div:first-child{flex:1}.qrow .abox{flex:none;margin:0}
.pairnote{font-size:12.5px;color:var(--mute)}.mhint{font-size:12px;color:#7a4b00;background:#fff7e6;border-radius:4px;padding:2px 6px;margin:2px 0 4px}.bubrow{display:flex;align-items:center;gap:10px;margin-top:6px;font-size:12.5px;color:var(--mute)}.bub{display:flex;gap:14px;flex:none}.bub span{display:inline-grid;place-items:center;width:34px;height:20px;color:var(--ink);border:1.5px solid #222;border-radius:50%;font:700 10px/1 ui-monospace,monospace}.card2{border:1.5px solid #222;border-radius:8px;padding:6px 10px;margin:6px 0}.card2 .r{display:flex;gap:12px;align-items:center;margin:3px 0;font:600 12.5px ui-monospace,monospace}.annot{position:relative;width:186mm;max-width:none}.annot .txt{width:62%}.annot .txt p{font-size:13.5px;line-height:1.75;text-indent:2em;margin:.35em 0}.annot .note{position:absolute;left:66%;width:34%;box-sizing:border-box;padding:3px 6px;border:1.5px solid #1a7f37;border-radius:6px;background:#f3fbf5;font-size:11.5px;line-height:1.45}.annot .note b{color:#1a7f37}.annot svg{position:absolute;left:0;top:0;width:100%;height:100%;pointer-events:none;overflow:visible}.hit{background:#fff3b0;border-bottom:1.5px solid #1a7f37}.annot-wrap{overflow-x:auto}
@media print{body{background:#fff}.card{box-shadow:none;border:1px solid #ddd;padding:6px 10px;margin:6px 0}.pb{break-before:page}
 @page{size:A4;margin:9mm}main{max-width:none;padding:0}
 .grp{display:block}.grp .pcol,.grp~.grp .qcol{break-before:page}.grp .qcol,.grp .pcol{position:static;max-height:none;overflow:visible}
 .qcol{font-size:12.5px;line-height:1.5}.qcol h2{font-size:13px}.passage p{font-size:13.5px;line-height:1.65}.step{margin:4px 0}}"""
MARK = {"ok": "\u2713 \u6b63\u786e", "part": "\u25d0 \u90e8\u5206\u5f97\u5206", "bad": "\u2717 \u9519\u8bef"}


def page(title, body):
    return ('<!doctype html><html lang="zh-CN"><meta charset="utf-8"><meta name="viewport" '
            f'content="width=device-width, initial-scale=1"><title>{E(title)}</title><style>{CSS}</style><main>{body}</main></html>')


def items_by_id(subject):
    return {r["id"]: r for f in glob.glob(str(sb.KB / subject / "items/*.jsonl")) for r in sb.jl(f)}


def passages(subject):
    return {r["id"]: r for r in sb.jl(sb.KB / subject / "passages.jsonl")}


def lost_by(rows):
    byc, byk = collections.Counter(), collections.Counter()
    for r in rows:
        if r["score"] < r["max"]:
            byc[r.get("cause_class", "unclassified")] += r["max"] - r["score"]
            for k in r["knowledge"]:
                byk[k] += (r["max"] - r["score"]) / len(r["knowledge"])
    return byc, byk


def marking(set_, rows, nm, L):
    got, mx = sum(r["score"] for r in rows), sum(r["max"] for r in rows)
    byc, byk = lost_by(rows)
    h = [f'<h1>{E(set_)} {L["mark"]}</h1><div class="sub">{E(rows[0].get("source", ""))}</div>',
         f'<div class="card"><h2>{L["score"]} {got:g} / {mx:g}</h2><table><tr><th>{L["cls"]}</th><th>{L["lost"]}</th></tr>']
    h += [f"<tr><td>{E(c)}<br><span class=sub>{E(sb.CLASSES.get(c, ''))}</span></td><td>{v:g}</td></tr>" for c, v in byc.most_common()]
    h.append(f'</table><table><tr><th>{L["kp"]}</th><th>{L["lost"]}</th></tr>')
    h += [f"<tr><td>{E(nm.get(k, k))}<br><span class=sub>{E(k)}</span></td><td>{v:g}</td></tr>" for k, v in byk.most_common()]
    h.append("</table></div>")
    for r in rows:
        cls = "ok" if r["score"] >= r["max"] else ("part" if r["score"] > 0 else "bad")
        tags = "".join(f'<span class="tag">{E(nm.get(x, x))}</span>' for x in r["knowledge"] + r.get("methods", []))
        h.append(f'<div class="card"><h2>{E(r["item"])} <span class="{cls}">{MARK[cls]}</span> {r["score"]:g}/{r["max"]:g}</h2>'
                 + (f'<div>{E(r["stem"])}</div>' if r.get("stem") else "")
                 + f'<div class="row"><div>{L["yours"]}<b>{E(str(r.get("picked", "-")))}</b></div>'
                 + f'<div>{L["key"]}<b>{E(str(r.get("key", "-")))}</b></div></div>'
                 + (f'<div class="sub">{E(r["read"])}</div>' if r.get("read") else "")
                 + (f'<div class="ex">{E(r["analysis"])}</div>' if r.get("analysis") else "")
                 + (f'<div class="sub">{L["cause"]}{E(r.get("cause_class", ""))}: {E(r.get("cause", ""))}</div>' if cls != "ok" else "")
                 + f"<div>{tags}</div></div>")
    return page(f'{set_} {L["mark"]}', "".join(h))


def marked(paragraph, nums):
    """paragraph html with the dotted words of the group's questions marked (bin/dotmark.py, optional)"""
    try:
        import dotmark
    except ImportError:
        return E(paragraph)
    spots = [(s, w, nums[i]) for i in nums for s, w in (dotmark.marks(i) or [])]
    return dotmark.mark_html(paragraph, spots, E) if spots else E(paragraph)


PUN = "\uff0c\u3002\u3001\uff1b\uff1a\uff01\uff1f\u201c\u201d\u2018\u2019,.;:!?\"'\uff08\uff09()\u300a\u300b\u3010\u3011 \t\n\u3000/\uff0f\u2026\uff0e"


def _flat(s):
    keep = [i for i, ch in enumerate(s) if ch not in PUN]
    return "".join(s[i] for i in keep), keep


def anchor(paras, it, key_letter):
    """(paragraph index, start, end) of the passage text the KEY option quotes (longest common run >= 5 chars, else the
    longest over all options), or None.  Options of translation / word items quote the passage; summary items may not."""
    opts = it.get("choices") or []
    def quoted(o):
        o = o.split("\n")[0]
        o = o[2:] if len(o) > 1 and o[1] in ".\uff0e\u3001 " else o
        return o.split("\uff1a")[0].split(":")[0]
    cand = [o for o in opts if o[:1] == str(key_letter)[:1]] + [o for o in opts if o[:1] != str(key_letter)[:1]]
    best = None
    for o in cand[:1] or cand:
        q, _ = _flat(quoted(o))
        for pi, p in enumerate(paras):
            f, keep = _flat(p)
            n = len(q)
            for L in range(min(n, 40), 4, -1):
                hit = next(((s, f.find(q[s:s + L])) for s in range(0, n - L + 1) if f.find(q[s:s + L]) >= 0), None)
                if hit:
                    if not best or L > best[0]:
                        best = (L, pi, keep[hit[1]], keep[hit[1] + L - 1] + 1)
                    break
    return best[1:] if best else None


def sentence_end(p, b):
    """index just after the sentence that contains position b"""
    for j in range(b, len(p)):
        if p[j] in "\u3002\uff01\uff1f\uff1b":
            return j + 1 + (1 if j + 1 < len(p) and p[j + 1] in "\u201d\u2019" else 0)
    return len(p)


def short_expl(sol, key):
    """the part of the explanation about the key option, else its first 140 characters"""
    for ln in (sol or "").split("\n"):
        if ln.strip().startswith((f"{key}\u9879", f"{key}.", f"{key}\uff0e")):
            return ln.strip()[:220]
    return (sol or "").strip().replace("\n", " ")[:140]


def annotated(paras, notes, L):
    """owner Feishu 2026-12-27T09:15Z: in the passage, mark the anchored sentence and draw a LINE from it to a margin note
    "question N, answer X: why".  Text column 62 %, notes in the right margin; LEADER_JS places each note level with
    its sentence (stacked when they collide) and draws the lines.  Fixed 186 mm width = the same layout on screen and in
    the A4 print, so the positions computed at load hold in the PDF.  notes = [(pi, a, b, code, n, key, expl)]"""
    out, side = [], []
    for pi, p in enumerate(paras):
        mine = sorted((n for n in notes if n[0] == pi), key=lambda n: n[1])
        h, last = [], 0
        for _, a, b, code_, n, key, expl in mine:
            e = max(sentence_end(p, b), last)
            if a < last:
                a = last
            h.append(E(p[last:a]) + f'<span class="hit" data-n="{n}">' + E(p[a:e]) + "</span>")
            side.append(f'<div class="note" data-n="{n}"><b>{L["qn"].format(n=n)} {L["ans"]}{E(str(key))}</b>'
                        f'<span style="font:600 10px ui-monospace,monospace;color:#666"> {code_}</span><br>{E(expl)}</div>')
            last = e
        out.append("<p>" + "".join(h) + E(p[last:]) + "</p>")
    return (f'<div class="annot-wrap"><div class="annot"><div class="txt">{"".join(out)}</div>{"".join(side)}'
            '<svg></svg></div></div>')


LEADER_JS = """<script>
function leaders(){document.querySelectorAll('.annot').forEach(box=>{
 const B=box.getBoundingClientRect(),svg=box.querySelector('svg');svg.innerHTML='';let low=0;
 box.querySelectorAll('.note').forEach(nt=>{const hit=box.querySelector('.hit[data-n="'+nt.dataset.n+'"]');if(!hit)return;
  const rs=hit.getClientRects(),r=rs[rs.length-1],y0=r.top-B.top;const top=Math.max(y0-8,low);nt.style.top=top+'px';
  low=top+nt.offsetHeight+6;const ny=top+10,x1=r.right-B.left+2,x2=nt.offsetLeft-2;
  svg.insertAdjacentHTML('beforeend','<circle cx="'+x1+'" cy="'+(r.bottom-B.top-2)+'" r="2.2" fill="#1a7f37"/>'+
   '<polyline fill="none" stroke="#1a7f37" stroke-width="1.2" points="'+x1+','+(r.bottom-B.top-2)+' '+(x2-14)+','+(r.bottom-B.top-2)+' '+x2+','+ny+'"/>');});
 box.style.minHeight=Math.max(box.querySelector('.txt').offsetHeight,low)+'px';});}
leaders();addEventListener('load',leaders);addEventListener('resize',leaders);
</script>"""


def qtype(it):
    """question type for the method hints (data/methods.zh.json); stems are Chinese, matched by key phrases"""
    st, sec = it.get("stem") or "", it.get("section") or ""
    if not it.get("choices"):
        return "open"
    if sec.startswith("english") or it.get("id", "").startswith("english."):
        return "english"
    if sec == "poetry":
        return "poem"
    if "\u52a0\u70b9" in st:                          # dotted word
        return "word"
    if "\u8bed\u53e5" in st or "\u7ffb\u8bd1" in st:   # sentence / translate
        return "sentence"
    return "content"


def method_card(M, used):
    """one-page card: the marking shorthand + the steps of every question type on this sheet"""
    rows = "".join(f'<div class="card"><h2>{E(M["types"][t]["name"])}</h2>' + "".join(f"<div>{E(s)}</div>" for s in M["types"][t]["steps"]) + "</div>"
                   for t in used)
    return f'<h1>{E(M["card_title"])}</h1><div class="card"><b>{E(M["marks"])}</b></div>{rows}<div class="pb"></div>'


def sheet_id(set_, picks):
    """short printable sheet id: YYMMDD-NNNN (date + 4 digits from the set and its item list); digits only, because
    letters in a photographed code were misread (MEASURED 12-27: tesseract read 'DC5D' as 'pcsp' / 'Dc5D')"""
    import hashlib
    from datetime import datetime, timezone
    h = hashlib.sha1((set_ + "|" + ",".join(i for _, i in picks)).encode()).hexdigest()
    return datetime.now(timezone.utc).strftime("%y%m%d") + "-" + f"{int(h, 16) % 10000:04d}"


def practice(user, set_, rows, nm, n, L, items=None):
    """items = explicit bank ids (a diagnostic test, `paperout.py test`); else picks follow the user's lost points"""
    sub = sb.subject(items[0] if items else rows[0]["knowledge"][0])
    its, ps = items_by_id(sub), passages(sub)
    if items:
        picks = [((its[i].get("knowledge") or [sub])[0], i) for i in items]
    else:
        _, lost = lost_by(sb.jl(sb.SB / f"{user}.jsonl"))
        picks = [(k, i) for k, _ in lost.most_common(3) for i in sb.similar(sub, k, n)]
    # R-STUDY-QCODE (owner Feishu 2026-12-27T08:49Z): every printed question carries a code SHEET-NN (sheet id + number)
    # beside the question and its answer box, so a photo of the done sheet maps back to the bank item without guessing;
    # the code -> item map is written next to the sheet (<set>.practice.manifest.json) and read by `paperout.py lookup`.
    sid = sheet_id(set_, picks)
    code = lambda q: f"{sid}-{q:02d}"
    manifest = {"sheet": sid, "set": set_, "user": user, "items": []}
    h = [f'<div class="sheethead"><span>{L["sheet"]} {sid}</span><span>{E(user)}</span></div>'
         f'<h1>{L["prac"]}{E(set_)}</h1><div class="sub">{L["prac_sub"]} {L["code_hint"]}</div>']
    # R-STUDY-QFIRST (owner Feishu 2026-12-27T08:20Z): reading items are laid out QUESTIONS -> PASSAGE -> ANSWER SPACE,
    # so she reads the questions first and then reads the text with them in mind.  Items sharing a passage form one
    # group (in first-pick order); answers + explanations stay at the end of the sheet.
    groups, order = {}, []
    for k, i in picks:
        g = its[i].get("passage") if its[i].get("passage") in ps else i
        if g not in groups:
            groups[g] = []; order.append(g)
        groups[g].append((k, i))
    keys, q, akeys, card, used = [], 0, [], [], []
    M = json.loads((ROOT / "data/methods.zh.json").read_text(encoding="utf-8"))
    for g in order:
        qs, notes = [], []
        for k, i in groups[g]:
            q += 1
            it = its[i]
            ch = "".join(f"<div>{E(c)}</div>" for c in (it.get("choices") or []))
            letters = [c[:1] for c in (it.get("choices") or []) if c[:1].isalpha()] or list("ABCD")
            bub = '<div class="bub">' + "".join(f"<span>{x}</span>" for x in letters) + "</div>"
            manifest["items"].append({"code": code(q), "n": q, "item": i, "knowledge": k, "kind": "choice" if it.get("choices") else "open",
                                      "key": it.get("answer"), "passage": it.get("passage")})
            # answer space sits beside / under its own question, so the questions sheet is the answer sheet
            # owner Feishu 2026-12-27T09:19Z: guide every answer with the general method for its type
            t_ = qtype(it); used.append(t_) if t_ not in used else None
            hint = f'<div class="mhint">{L["method"]}{E(M["types"][t_]["name"])}：{E(" ".join(s[2:] for s in M["types"][t_]["steps"][:3]))}</div>'
            qs.append(f'<div class="card"><div class="qrow"><div><h2><span class="qid">{code(q)}</span>{q}. <span class="tag">{E(nm.get(k, k))}</span></h2>{hint}'
                      f'<div>{E(it.get("stem") or "")}</div>{ch}' + (f'<div class="bubrow">{L["fill"]}{bub}</div>' if ch else "") + "</div></div>"
                      + ("" if ch else '<div style="height:90px;border-bottom:1px dashed #999"></div>') + "</div>")
            sol = next((s["text"] for s in it.get("solutions") or [] if len(s.get("text") or "") > 3), "")
            if ch:
                card.append(f'<div class="r"><span>{code(q)}</span>' + bub + "</div>")
            if g in ps:
                paras_g = [x for x in ps[g]["text"].split("\n") if x.strip()]
                at = anchor(paras_g, it, it.get("answer")) if ch else None
                if at:
                    notes.append((*at, code(q), q, it.get("answer"), short_expl(sol, str(it.get("answer"))[:1])))
                manifest["items"][-1]["anchored"] = bool(at)
            keys.append(f'<div class="card"><h2><span class="qid">{code(q)}</span>{q}. {L["ans"]}{E(str(it.get("answer")))}</h2><div class="sub">{E(i)}</div>'
                        f'<div class="ex">{E(sol)}</div></div>')
        # Erbao Feishu 2026-12-27T09:03Z (translated): "let the passage and the questions be visible at the same time, don't
        # make me flip back and forth" -> screen: questions left, passage right (sticky); paper: one questions page
        # (answer box beside each question) + one passage page per group, to lay side by side on the desk.  Dotted words of the questions are marked in the passage (09:00Z,
        # bin/dotmark.py by cj11_yiqine_5) when that module is present.
        # paper: the questions sheet and the passage sheet are separate pages, laid side by side on the desk
        qcol = f'<div class="step">{L["step_q"]}</div><div class="pairnote">{L["pair_q"]}</div>' + "".join(qs)
        if g in ps:
            p, i0 = ps[g], groups[g][0][1]
            nums = {i: n0 for n0, (_, i) in enumerate(groups[g], q - len(groups[g]) + 1)}
            paras = [x for x in p["text"].split("\n") if x.strip()]
            body = "".join(f"<p>{marked(x, nums)}</p>" for x in paras)
            pcol = (f'<div class="step">{L["step_read"]}</div><div class="pairnote">{L["pair_p"]}</div><div class="card passage"><h2>{L["read"]}{E(p.get("title") or "")} '
                    f'({E(i0.split(".")[2])} {L["bj"]})</h2>{body}</div>')
            h.append(f'<div class="grp"><div class="qcol">{qcol}</div><div class="pcol">{pcol}</div></div>')
            # owner Feishu 2026-12-27T09:06Z (translated): "where an answer maps to a place in the passage, write the
            # question and the correct answer at that place, so no marking is needed -- she checks it herself".
            akeys.append(f'<div class="card passage"><h2>{L["anc_title"]}{E(p.get("title") or "")}</h2>'
                         f'<div class="sub">{L["anc_sub"]}</div>{annotated(paras, notes, L)}</div>')
        else:
            h.append(f'<div class="grp" style="grid-template-columns:1fr"><div class="qcol">{qcol}</div></div>')
    # owner 09:06Z: choice items answered on a fill-in bubble card (one row per code), on its own page
    sheetcard = (f'<div class="pb"></div><h1>{L["card"]}</h1><div class="sub">{L["card_sub"]}</div>'
                 f'<div class="card2">{"".join(card)}</div>') if card else ""
    h.insert(1, method_card(M, used))
    return page(f'{set_} {L["prac"]}', "".join(h) + sheetcard + f'<div class="pb"></div><h1>{L["keys"]}</h1>'
                + "".join(akeys) + "".join(keys) + LEADER_JS), q, manifest


def to_pdf(src, dst):
    """chrome-headless-shell --print-to-pdf (no node dependency); CHROMIUM env or the playwright browser cache"""
    exe = os.environ.get("CHROMIUM") or next(iter(glob.glob(
        "/root/.cache/ms-playwright/chromium_headless_shell-*/chrome-headless-shell-linux64/chrome-headless-shell")), "")
    subprocess.run([exe, "--no-sandbox", "--disable-gpu", "--no-pdf-header-footer", "--virtual-time-budget=3000", f"--print-to-pdf={dst}",
                    "file://" + str(src)], check=True, capture_output=True)


def labels():
    """user-facing Chinese strings (allowed in data, R-STUDY-ENGLISH): data/paperout.zh.json"""
    return json.loads((ROOT / "data/paperout.zh.json").read_text(encoding="utf-8"))


def main(user, set_, n=3):
    rows = [r for r in sb.jl(sb.SB / f"{user}.jsonl") if r["set"] == set_]
    if not rows:
        print(f"no rows for {user} {set_}")
        return 1
    L = labels()
    nm = sb.names(sb.subject(rows[0]["knowledge"][0]))
    OUT.mkdir(parents=True, exist_ok=True)
    (OUT / f"{set_}.html").write_text(marking(set_, rows, nm, L), encoding="utf-8")
    sheet, q, manifest = practice(user, set_, rows, nm, n, L)
    (OUT / f"{set_}.practice.html").write_text(sheet, encoding="utf-8")
    (OUT / f"{set_}.practice.manifest.json").write_text(json.dumps(manifest, ensure_ascii=False, indent=1) + "\n", encoding="utf-8")
    to_pdf(OUT / f"{set_}.practice.html", OUT / f"{set_}.practice.pdf")
    print(json.dumps({"marking": f"lab/play/mark/{set_}.html", "pdf": f"lab/play/mark/{set_}.practice.pdf",
                      "sheet": manifest["sheet"], "items": len(rows), "new_questions": q}))
    return 0


def test(user, set_, items):
    """a diagnostic sheet of explicit bank items (owner Feishu 2026-12-27T10:34Z: "an English test is needed" -- measure
    before estimating); same layout, codes and manifest as a practice sheet, no marking page (nothing answered yet)"""
    L = dict(labels()); L["prac"], L["prac_sub"] = L["test"], L["test_sub"]   # a diagnostic, not "picked from lost points"
    nm = sb.names(sb.subject(items[0]))
    OUT.mkdir(parents=True, exist_ok=True)
    sheet, q, manifest = practice(user, set_, [], nm, 0, L, items=items)
    (OUT / f"{set_}.practice.html").write_text(sheet, encoding="utf-8")
    (OUT / f"{set_}.practice.manifest.json").write_text(json.dumps(manifest, ensure_ascii=False, indent=1) + "\n", encoding="utf-8")
    to_pdf(OUT / f"{set_}.practice.html", OUT / f"{set_}.practice.pdf")
    print(json.dumps({"pdf": f"lab/play/mark/{set_}.practice.pdf", "sheet": manifest["sheet"], "questions": q}))
    return 0


def lookup(codes):
    """question code(s) (or a sheet id) -> bank item rows from every practice manifest under lab/play/mark"""
    rows = [dict(it, sheet=m["sheet"], set=m["set"], user=m["user"])
            for f in sorted(OUT.glob("*.practice.manifest.json")) for m in [json.loads(f.read_text(encoding="utf-8"))]
            for it in m["items"]]
    hit = 0
    for c in codes:
        c = c.strip().upper()
        for r in rows:
            if r["code"] == c or r["sheet"] == c:
                print(json.dumps(r, ensure_ascii=False)); hit += 1
    return 0 if hit else 1


if __name__ == "__main__":
    a = sys.argv[1:]
    if a and a[0] == "lookup":
        sys.exit(lookup(a[1:]))
    if a and a[0] == "test":          # paperout.py test <user> <set> <bank item id> ...
        sys.exit(test(a[1], a[2], a[3:]))
    sys.exit(main(a[0], a[1], int(a[a.index("--n") + 1]) if "--n" in a else 3))
