#!/usr/bin/env python3
"""handgrade: a scanned, handwritten practice set -> confirmed answers -> scored rows (owner Feishu 2026-12-27T05:20Z/05:21Z:
"ingest Erbao's classical-Chinese practice, match it to bank items, read his answers, grade, targeted explanations and
variants; work out a grading system; where the handwriting is unclear make a web page and let him choose").

A vision read is only a CANDIDATE shown on lab/confirm.html; the student's tap is the answer.  Choice items are graded
against the bank key; open items are scored by a grader (agent) against the bank's official answer + checked solutions,
and every lost point gets a cause_class in the scorebook (bin/scorebook.py).

    handgrade.py confirm SET.json          # -> lab/play/confirm/<set>.json (+ crops) for confirm.html?set=<set>&u=<user>
    handgrade.py status  SET.json USER     # which items the student has confirmed (lab/attempts + yqe events)
    handgrade.py grade   SET.json USER     # confirmed choice items -> data/scorebook/<user>.jsonl; lists open items

SET.json (student data, committed -- keep it under lab/play/confirm/) =
  {"set", "title", "source", "items": [{"id", "label", "crop": path, "kind": "choice"|"open", "item": bank id|null,
    "key": letter|null, "max", "knowledge": [K], "methods": [M], "reads": [str, ...]}]}
reads = two vision models on a per-question crop (qwen3.8-max, qwen3-vl-plus).  MEASURED 2026-12-27 on a 6-page scan:
whole-page reads disagreed widely; per-question crops still disagreed on 13 of 36 choice picks -> no read is trusted alone.
"""
import glob, json, os, shutil, sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
CONF = ROOT / "lab/play/confirm"
YQE = os.environ.get("YQE", str(__import__("pathlib").Path(__file__).resolve().parents[1] / "yqe"))
LETTERS = ["A", "B", "C", "D", "没作答"]


def load(p):
    return json.loads(Path(p).read_text(encoding="utf-8"))


def confirm(setf):
    s = load(setf); CONF.mkdir(parents=True, exist_ok=True); items = []
    for it in s["items"]:
        img = None
        if it.get("crop"):
            img = f"{s['set']}_{it['id']}{Path(it['crop']).suffix}"; shutil.copyfile(it["crop"], CONF / img)
        card = {"id": it["id"], "label": it["label"], "img": "play/confirm/" + img if img else None}
        if it["kind"] == "choice":
            seen = " / ".join(r or "空" for r in it.get("reads", []))
            r = [x.strip() for x in it.get("reads", [])]
            card.update(note=f"机器读作：{seen}。请点你最终选的字母。", reads=LETTERS)
            if len(r) == 2 and r[0] == r[1] and r[0] in LETTERS:   # both models agree -> pre-selected, still tappable
                card.update(pre=r[0], note=f"两个模型都读作 {r[0]}，对的话不用动。")
        else:
            reads = list(dict.fromkeys(x.strip() for x in it.get("reads", []) if x and x.strip()))
            card.update(note="两个模型的识别结果（□ = 看不清）。点对的那一个；都不对就在框里照你写的抄一遍。",
                        reads=reads or ["（没作答）"])
        items.append(card)
    (CONF / f"{s['set']}.json").write_text(json.dumps({"title": s["title"], "items": items}, ensure_ascii=False, indent=1))
    print(f"confirm: {len(items)} cards -> lab/confirm.html?set={s['set']}")


def picks(setf, user):
    s = load(setf); deck = "confirm_" + s["set"]; got = {}
    files = sorted(glob.glob(str(ROOT / "lab/attempts/*.jsonl")) + glob.glob(os.path.join(YQE, "events", user, "*.jsonl")))
    for f in files:
        for l in open(f, encoding="utf-8"):
            try:
                r = json.loads(l)
            except ValueError:
                continue
            if r.get("deck") == deck and r.get("user") == user and r.get("event") == "answer":
                if r["card"] not in got or r.get("ts", "") >= got[r["card"]].get("ts", ""):
                    got[r["card"]] = r
    return s, got


def status(setf, user):
    s, p = picks(setf, user)
    for it in s["items"]:
        print(f"  {it['id']:<12} {'confirmed: ' + p[it['id']]['tapped'][:50] if it['id'] in p else 'waiting'}")
    print(f"{len(p)}/{len(s['items'])} confirmed")


def grade(setf, user):
    s, p = picks(setf, user); sb = ROOT / "data/scorebook" / f"{user}.jsonl"; sb.parent.mkdir(parents=True, exist_ok=True)
    old = [json.loads(l) for l in open(sb, encoding="utf-8") if l.strip()] if sb.exists() else []
    # owner 2026-12-27T08:15Z: sets are graded on the machine read first; a later confirmation REPLACES that row when the
    # confirmed pick differs (re-grade), and is a no-op when it matches.
    replaced = {(r["set"], r["item"]) for r in old if r["set"] == s["set"] and r["item"] in p and r.get("kind") == "choice"
                and r.get("picked") != ("" if p[r["item"]]["tapped"] == "没作答" else p[r["item"]]["tapped"])}
    have = {(r["set"], r["item"]) for r in old} - replaced
    new, openq, tot, got = [], [], 0, 0
    for it in s["items"]:
        if it["id"] not in p:
            continue
        if it["kind"] != "choice" or not it.get("key"):
            openq.append(it["id"]); continue
        tap = p[it["id"]]["tapped"]; pick = "" if tap == "没作答" else tap
        sc = it["max"] if pick == it["key"] else 0
        print(f"  {it['label']:<24} picked {pick or '-':<2} key {it['key']}  {sc:g}/{it['max']:g}")
        if not pick:
            continue
        tot += it["max"]; got += sc
        if (s["set"], it["id"]) in have:
            continue
        new.append({"set": s["set"], "item": it["id"], "bank": it.get("item"), "kind": "choice", "score": sc, "max": it["max"],
                    "picked": pick, "key": it["key"], "knowledge": it["knowledge"], "methods": it.get("methods", []),
                    "source": s["source"], "confirmed": "student tapped on lab/confirm.html", "ts": p[it["id"]].get("ts", "")})
    if replaced:
        keep = [r for r in old if (r["set"], r["item"]) not in replaced]
        sb.write_text("".join(json.dumps(r, ensure_ascii=False) + "\n" for r in keep), encoding="utf-8")
        print(f"re-graded {len(replaced)} rows the student corrected: {', '.join(sorted(i for _, i in replaced))}")
    with open(sb, "a", encoding="utf-8") as fh:
        for r in new:
            fh.write(json.dumps(r, ensure_ascii=False) + "\n")
    print(f"choice {got:g}/{tot:g}; {len(new)} new scorebook rows (wrong rows need cause + cause_class from the grader);"
          f" open items for the grader: {', '.join(openq) or '-'}")


if __name__ == "__main__":
    cmd = sys.argv[1] if len(sys.argv) > 1 else ""
    fn = {"confirm": lambda: confirm(sys.argv[2]), "status": lambda: status(*sys.argv[2:4]), "grade": lambda: grade(*sys.argv[2:4])}
    sys.exit(fn[cmd]() if cmd in fn else print(__doc__) or 2)
