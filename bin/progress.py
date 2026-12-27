#!/usr/bin/env python3
"""progress: a student's practice tracker + per-topic ladder chart (owner Feishu 2026-12-27T10:42Z / 10:43Z, translated:
"make Erbao a table tracking her practice: subject, topic, status (not started / done / graded), progress converted to
real-exam item types and points, time used, follow-up practice of the same topic -- so each topic gets a progress curve
on a time axis; stacking many topic curves shows her overall resource allocation and progress.  Like our B03 ladder
chart" (cluster 188.legs/path.start87.tsv: one row per step, KEEP raises the stair, REVERT is drawn but the line holds).

    progress.py build <user>    -> data/progress/<user>.tsv + lab/play/progress/<user>.html

A step = one graded set or self-checked quiz of a topic.  y = projected real-exam points of that topic = accuracy on the
step x the topic's points in the 2025 Beijing paper (TOPICS).  verdict: KEEP when it beats the topic's last kept level
(the stair rises), else HOLD (drawn, the stair stays).  Sheets issued but not returned are rows with status "issued";
returned but not graded are "done".  Sources: data/scorebook/<user>.jsonl (graded), lab/play/mark/*.manifest.json
(issued sheets), lab/attempts + yqe/events quiz answers (self-checked pages), data/progress/<user>.sets.json (when a
paper was handed in, and sets still waiting)."""
import glob, html, json, sys
from collections import defaultdict, Counter
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
E = html.escape
# topic -> (subject, real-exam points in the 2025 Beijing paper, knowledge-id prefixes); points per room 42c9 (cj11_yiqine_5)
TOPICS = {
    "classical": ("chinese", 18, ["chinese.K.4.1"]),
    "poetry": ("chinese", 12, ["chinese.K.4.2"]),
    "recitation": ("chinese", 8, ["chinese.K.4.3"]),
    "en_cloze": ("english", 15, []),
    "en_reading": ("english", 28, []),
    "en_7of5": ("english", 10, []),
    "en_expression": ("english", 12, []),
}
ZH = {"classical": "文言文", "poetry": "古诗鉴赏", "recitation": "名句默写", "en_cloze": "英语完形", "en_reading": "英语阅读",
      "en_7of5": "英语七选五", "en_expression": "英语阅读表达", "chinese": "语文", "english": "英语"}
STATUS_ZH = {"issued": "已发未做", "done": "已做未评", "graded": "已评", "selfcheck": "网页自评"}


def topic_of(kid):
    for t, (_, _, pre) in TOPICS.items():
        if any(kid.startswith(p) for p in pre):
            return t
    return None


def jl(p):
    return [json.loads(l) for l in open(p, encoding="utf-8") if l.strip()] if Path(p).exists() else []


def steps(user):
    reg = json.loads((ROOT / f"data/progress/{user}.sets.json").read_text(encoding="utf-8")) if (ROOT / f"data/progress/{user}.sets.json").exists() else {}
    rows = []
    sb = jl(ROOT / f"data/scorebook/{user}.jsonl")
    by = defaultdict(list)
    for r in sb:
        by[r["set"]].append(r)
    for s, rr in by.items():
        per = defaultdict(lambda: [0.0, 0.0, 0, Counter()])
        for r in rr:
            t = topic_of((r.get("knowledge") or [""])[0]) or "classical"
            per[t][0] += float(r.get("score") or 0); per[t][1] += float(r.get("max") or 0); per[t][2] += 1
            if (r.get("score") or 0) < (r.get("max") or 0) and r.get("cause_class"):
                per[t][3][r["cause_class"]] += 1
        meta = reg.get(s, {})
        for t, (sc, mx, n, lost) in per.items():
            rows.append({"ts": meta.get("done") or min(r.get("ts", "") for r in rr), "graded": max(r.get("ts", "") for r in rr),
                         "subject": TOPICS[t][0], "topic": t, "set": s, "title": meta.get("title", s), "status": "graded",
                         "items": n, "score": sc, "max": mx, "minutes": meta.get("minutes"),
                         "note": ", ".join(f"{k} {v}" for k, v in lost.most_common(3))})
    # self-checked quiz pages (who.js answers): first answer per card per session
    ev = {}
    for f in glob.glob(str(ROOT / "lab/attempts/*.jsonl")) + glob.glob(str(ROOT / f"yqe/events/{user}/*.jsonl")):
        for r in jl(f):
            if r.get("user") == user and r.get("event") == "answer" and r.get("deck") in reg and reg[r["deck"]].get("kind") == "quiz":
                ev[r["id"]] = r
    q = defaultdict(lambda: defaultdict(dict))
    for r in sorted(ev.values(), key=lambda r: r["ts"]):
        q[r["deck"]][r["session"]].setdefault(r["card"], r)
    for deck, sess in q.items():
        meta = reg[deck]
        for sid, cards in sess.items():
            if len(cards) < max(2, meta.get("items", 1) // 2):
                continue                                     # an abandoned start, not a sitting
            right = sum(1 for r in cards.values() if r.get("outcome") == "right")
            ms = sum(r.get("ms_to_answer") or 0 for r in cards.values())
            rows.append({"ts": min(r["ts"] for r in cards.values())[:16] + "Z", "graded": max(r["ts"] for r in cards.values())[:16] + "Z",
                         "subject": TOPICS[meta["topic"]][0], "topic": meta["topic"], "set": deck, "title": meta.get("title", deck),
                         "status": "selfcheck", "items": len(cards), "score": right * meta.get("pts", 3), "max": len(cards) * meta.get("pts", 3),
                         "minutes": round(ms / 60000, 1), "note": "wrong " + ",".join(sorted(k for k, r in cards.items() if r.get("outcome") != "right"))})
    graded_sets = {r["set"] for r in rows}
    # sets handed in or sheets issued but not graded
    for s, meta in reg.items():
        if s in graded_sets or meta.get("kind") == "quiz":
            continue
        rows.append({"ts": meta.get("done") or meta.get("issued", ""), "graded": "", "subject": TOPICS[meta["topic"]][0], "topic": meta["topic"],
                     "set": s, "title": meta.get("title", s), "status": "done" if meta.get("done") else "issued",
                     "items": meta.get("items"), "score": None, "max": None, "minutes": meta.get("minutes"), "note": meta.get("note", "")})
    for f in sorted(glob.glob(str(ROOT / "lab/play/mark/*.practice.manifest.json"))):
        m = json.loads(Path(f).read_text(encoding="utf-8"))
        if m.get("user") != user or m["sheet"] in graded_sets or m["set"] in reg and reg[m["set"]].get("sheet") == m["sheet"]:
            continue
        t = Counter(topic_of(it.get("knowledge") or "") or ("en_reading" if str(it.get("item", "")).startswith("english.") else "classical")
                    for it in m["items"]).most_common(1)[0][0]
        rows.append({"ts": reg.get(m["sheet"], {}).get("issued") or Path(f).stat().st_mtime_ns and _mt(f), "graded": "",
                     "subject": TOPICS[t][0], "topic": t, "set": m["sheet"], "title": f'{m["set"]} sheet {m["sheet"]}',
                     "status": "issued", "items": len(m["items"]), "score": None, "max": None, "minutes": None,
                     "note": "follow-up of " + m["set"]})
    rows.sort(key=lambda r: (r["ts"] or "9", r["topic"]))
    # ladder: KEEP raises the topic stair, HOLD keeps it
    kept = {}
    for r in rows:
        if r["score"] is None or not r["max"]:
            r["proj"] = None; r["verdict"] = "-"; r["level"] = kept.get(r["topic"]); continue
        r["proj"] = round(r["score"] / r["max"] * TOPICS[r["topic"]][1], 1)
        prev = kept.get(r["topic"])
        r["verdict"] = "START" if prev is None else ("KEEP" if r["proj"] > prev else "HOLD")
        if prev is None or r["proj"] > prev:
            kept[r["topic"]] = r["proj"]
        r["level"] = kept[r["topic"]]
    # follow-up: the next row of the same topic
    for i, r in enumerate(rows):
        nxt = next((x for x in rows[i + 1:] if x["topic"] == r["topic"]), None)
        r["followup"] = f'{nxt["set"]} ({STATUS_ZH[nxt["status"]]})' if nxt else ""
    return rows


def _mt(f):
    import datetime
    return datetime.datetime.utcfromtimestamp(Path(f).stat().st_mtime).strftime("%Y-%m-%dT%H:%MZ")


COLS = ["ts", "subject", "topic", "title", "status", "items", "score", "max", "proj", "verdict", "level", "minutes", "followup", "note"]


def chart(rows):
    """SVG: one ladder per topic (step line of the kept level, dots for every step: filled KEEP/START, hollow HOLD) +
    a stacked area of the kept levels of all topics over the steps -- 'overall allocation and progress'."""
    pts = [r for r in rows if r["proj"] is not None]
    if not pts:
        return "<p>暂无已评数据</p>"
    W, H, L, B = 900, 300, 50, 40
    xs = {id(r): i for i, r in enumerate(pts)}
    n = max(1, len(pts) - 1)
    X = lambda i: L + (W - L - 20) * i / n
    tmax = sum(v[1] for v in TOPICS.values())
    col = {"classical": "#0071e3", "poetry": "#b26a00", "recitation": "#8e44ad", "en_cloze": "#1a7f37", "en_reading": "#c62828",
           "en_7of5": "#00838f", "en_expression": "#6d4c41"}
    # per-topic ladder (y = topic points)
    out = []
    topics = [t for t in TOPICS if any(r["topic"] == t for r in pts)]
    for t in topics:
        full = TOPICS[t][1]
        Y = lambda v: H - B - (H - B - 20) * v / full
        s = [r for r in pts if r["topic"] == t]
        path, last = [], None
        for r in s:
            x = X(xs[id(r)])
            if last is not None:
                path.append(f"L{x:.0f},{Y(last):.0f}")
            path.append(("M" if last is None else "L") + f"{x:.0f},{Y(r['level']):.0f}")
            last = r["level"]
        g = [f'<svg viewBox="0 0 {W} {H}" class="lad"><text x="{L}" y="14" font-size="13" font-weight="700">{ZH[t]}（满分 {full} 分）阶梯</text>',
             f'<line x1="{L}" y1="{H-B}" x2="{W-10}" y2="{H-B}" stroke="#999"/><line x1="{L}" y1="20" x2="{L}" y2="{H-B}" stroke="#999"/>']
        for v in (0, full / 2, full):
            g.append(f'<text x="{L-6}" y="{Y(v)+4:.0f}" font-size="11" text-anchor="end">{v:g}</text><line x1="{L}" x2="{W-10}" y1="{Y(v):.0f}" y2="{Y(v):.0f}" stroke="#eee"/>')
        g.append(f'<path d="{" ".join(path)}" fill="none" stroke="{col[t]}" stroke-width="2.5"/>')
        for r in s:
            x, y = X(xs[id(r)]), Y(r["proj"])
            g.append(f'<circle cx="{x:.0f}" cy="{y:.0f}" r="5" fill="{col[t] if r["verdict"] != "HOLD" else "#fff"}" stroke="{col[t]}" stroke-width="2">'
                     f'<title>{E(r["ts"])} {E(r["title"])} {r["score"]:g}/{r["max"]:g} -> {r["proj"]} 分 {r["verdict"]}</title></circle>'
                     f'<text x="{x:.0f}" y="{y-9:.0f}" font-size="11" text-anchor="middle">{r["proj"]:g}</text>'
                     f'<text x="{x:.0f}" y="{H-B+14}" font-size="10" text-anchor="middle">{E(r["ts"][5:16].replace("T", " "))}</text>')
        g.append("</svg>")
        out.append("".join(g))
    # stacked kept levels
    Y = lambda v: H - B - (H - B - 20) * v / tmax
    lev = {t: 0.0 for t in topics}
    stack = []
    for r in pts:
        lev[r["topic"]] = r["level"]
        stack.append(dict(lev))
    g = [f'<svg viewBox="0 0 {W} {H}" class="lad"><text x="{L}" y="14" font-size="13" font-weight="700">叠加：各专项折算分（总计 {tmax} 分里已拿到的）</text>',
         f'<line x1="{L}" y1="{H-B}" x2="{W-10}" y2="{H-B}" stroke="#999"/>']
    base = [0.0] * len(stack)
    for t in topics:
        top = [b + s[t] for b, s in zip(base, stack)]
        poly = " ".join(f"{X(i):.0f},{Y(v):.0f}" for i, v in enumerate(top)) + " " + " ".join(f"{X(i):.0f},{Y(v):.0f}" for i, v in reversed(list(enumerate(base))))
        g.append(f'<polygon points="{poly}" fill="{col[t]}" fill-opacity=".35" stroke="{col[t]}"><title>{ZH[t]}</title></polygon>')
        base = top
    g.append(f'<text x="{X(len(stack)-1):.0f}" y="{Y(base[-1])-6:.0f}" font-size="12" text-anchor="end">{base[-1]:g} / {tmax}</text></svg>')
    legend = " ".join(f'<span style="color:{col[t]}">■ {ZH[t]}</span>' for t in topics)
    return "".join(out) + "".join(g) + f"<div>{legend}</div>"


def page(user, rows):
    tr = "".join("<tr>" + "".join(f"<td>{E(str(r.get(c) if r.get(c) is not None else '-'))}</td>" for c in
                                  ["ts", "subject", "topic", "title", "status", "items", "score", "max", "proj", "verdict", "level", "minutes", "followup", "note"]
                                  ).replace(f'<td>{r["status"]}</td>', f'<td>{STATUS_ZH[r["status"]]}</td>', 1)
                 .replace(f'<td>{r["subject"]}</td>', f'<td>{ZH[r["subject"]]}</td>', 1).replace(f'<td>{r["topic"]}</td>', f'<td>{ZH[r["topic"]]}</td>', 1) + "</tr>"
                 for r in rows)
    head = "".join(f"<th>{h}</th>" for h in ["时间", "科目", "专项", "练习", "状态", "题数", "得分", "满分", "折算真题分", "判定", "当前台阶",
                                              "用时(分)", "后续同专项", "主要失分"])
    css = ("body{font:14px/1.6 -apple-system,'PingFang SC','Noto Sans CJK SC',sans-serif;margin:0;background:#f5f5f7}main{max-width:1100px;margin:auto;padding:12px}"
           ".lad{width:100%;height:auto;background:#fff;border-radius:10px;margin:8px 0}table{border-collapse:collapse;width:100%;background:#fff;font-size:12.5px}"
           "td,th{border-bottom:1px solid #eee;padding:4px 6px;text-align:left;white-space:nowrap}.tw{overflow-x:auto}")
    return (f'<!doctype html><html lang="zh-CN"><meta charset="utf-8"><meta name="viewport" content="width=device-width,initial-scale=1">'
            f"<title>{E(user)} 练习进度</title><style>{css}</style><main><h1>{E(user)} 专项练习进度</h1>"
            "<p>每一步 = 一次已评的练习。折算真题分 = 正确率 × 该专项在 2025 北京卷中的分值。实心点 = 超过此前台阶（台阶上升），空心点 = 没超过（台阶不变）。</p>"
            f'{chart(rows)}<h2>进度表</h2><div class="tw"><table><tr>{head}</tr>{tr}</table></div></main></html>')


def build(user):
    rows = steps(user)
    d = ROOT / "data/progress"; d.mkdir(parents=True, exist_ok=True)
    (d / f"{user}.tsv").write_text("\t".join(COLS) + "\n" + "".join("\t".join("" if r.get(c) is None else str(r.get(c)) for c in COLS) + "\n" for r in rows), encoding="utf-8")
    o = ROOT / "lab/play/progress"; o.mkdir(parents=True, exist_ok=True)
    (o / f"{user}.html").write_text(page(user, rows), encoding="utf-8")
    print(json.dumps({"rows": len(rows), "status": Counter(r["status"] for r in rows), "page": f"lab/play/progress/{user}.html"}))


if __name__ == "__main__":
    a = sys.argv[1:]
    if a[:1] == ["build"] and len(a) == 2:
        build(a[1])
    else:
        print(__doc__)
