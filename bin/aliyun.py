#!/usr/bin/env python3
"""aliyun -- the one Aliyun (Bailian) key reader + usage ledger for every study caller (plan 16 Phase P.2 / P.3).

Owner 2026-12-10 06:41Z / 06:45Z (translated from Chinese): "add one item to study's REPL plan: pay by usage" -- option 1,
buy the model / TTS services pay-as-you-go.  Callers: bin/tts.py (speech), bin/illus.py (images + vision), bin/kb_split.py
(bank chat calls).

    import aliyun
    r = aliyun.post("/compatible-mode/v1/chat/completions", body, script="kb_split", model="qwen4-max", units={...})

Keys, in order, each paired with ITS OWN host (MEASURED 11-29 15:11Z: the Token Plan key answers 401 on dashscope):
  payg        .api_key/ali_payg.md   https://dashscope.aliyuncs.com              (bin/aliyun_tts_payg.sh install)
  token-plan  .api_key/ali.md        https://token-plan.cn-beijing.maas.aliyuncs.com
A key whose host says "out of money / out of quota" (402, Arrearage, 429 insufficient_quota / AllocationQuota) is skipped
for the rest of the process and the next key is tried; when every key is out, OutOfQuota is raised with ONE line naming
each key and why -- never a silent stop.  Other HTTP errors (400 bad input, 5xx) are raised as they are, not retried on
the other key (they would fail there too and cost twice).

Ledger: every call appends one row to lab/usage/aliyun.jsonl (gitignored):
  {ts, script, model, key, status ("ok" or why the key was refused), units: {chars | tokens_in, tokens_out | images}, est_cny}
est_cny uses PRICE below (CNY; fix.archive/54, read 2026-12-05 -- recheck the Bailian console before a big run).  A Token
Plan call is paid from the monthly Credits, so its est_cny is what the same call would cost pay-as-you-go."""
import json
import os
import sys
import threading
import time
import urllib.error
import urllib.request
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
KEYS = (("payg", ".api_key/ali_payg.md", "https://dashscope.aliyuncs.com"),
        ("token-plan", ".api_key/ali.md", "https://token-plan.cn-beijing.maas.aliyuncs.com"))
LEDGER = Path(os.environ.get("ALIYUN_LEDGER") or ROOT / "lab/usage/aliyun.jsonl")
# CNY per unit.  tts: per char (1.4 / 10k chars, qwen-audio-3.0-tts-plus); image: per picture; chat: per 1k tokens in / out.
# Image and chat prices are list prices for the Beijing region read 2026-12-10 -- RECHECK in the console.
PRICE = {"qwen-audio-3.0-tts-plus": {"chars": 1.4e-4}, "qwen-audio-3.0-tts-flash": {"chars": 1.0e-4},
         "wan2.7-image": {"images": 0.20}, "qwen-image-3.0-pro": {"images": 0.25},
         "qwen4-max": {"tokens_in": 2.4e-6, "tokens_out": 9.6e-6}}   # CNY per token = 2.4 / 9.6 per 1M tokens
_out = {}                       # key name -> reason, once a host said the money / quota is gone
_lock = threading.Lock()


class OutOfQuota(RuntimeError):
    pass


def _read(rel):
    f = ROOT / rel
    if not f.exists():
        return None
    L = [l.strip() for l in f.read_text().splitlines() if l.strip()]
    return L[L.index("key:") + 1] if "key:" in L else None


def keys():
    """[(name, key, host)] in try order, only the ones installed and not yet out (key values never printed)"""
    return [(n, k, h) for n, rel, h in KEYS if (k := _read(rel)) and n not in _out]


def _quota_reason(code, raw):
    s = raw.decode("utf-8", "replace") if isinstance(raw, bytes) else str(raw)
    if code == 402 or "Arrearage" in s:
        return "Arrearage (account balance empty -- top up in the Aliyun console)"
    if code == 429 and ("insufficient_quota" in s or "AllocationQuota" in s or "quota" in s.lower()):
        import re
        m = re.search(r"reset at ([^.\"]+)", s)
        return "quota exhausted" + (f" (resets {m.group(1)})" if m else "")
    return None


def status():
    """one line: which keys are installed / out (for messages)"""
    parts = []
    for n, rel, _ in KEYS:
        parts.append(f"{n}: " + ("not installed" if not _read(rel) else _out.get(n, "ok")))
    return "; ".join(parts)


def post(path, body, script, model, units=None, timeout=180, raw=False):
    """POST json to <host><path> with the first usable key -> parsed JSON (or bytes if raw).  units: a dict, or a callable
    (response -> dict) for counts only the reply knows (tokens).  Appends one ledger row per successful call."""
    tried = []
    for name, k, host in keys():
        rq = urllib.request.Request(host + path, json.dumps(body).encode(), {"Authorization": "Bearer " + k, "Content-Type": "application/json"})
        try:
            with urllib.request.urlopen(rq, timeout=timeout) as r:
                data = r.read()
        except urllib.error.HTTPError as e:
            payload = e.read()
            why = _quota_reason(e.code, payload)
            if why:
                with _lock:
                    if name not in _out:
                        _out[name] = why
                        print(f"aliyun: {name} key {why} -> {'trying the next key' if len(keys()) else 'no key left'}", file=sys.stderr)
                tried.append(f"{name}: {why}")
                log(script, model, name, {}, status=why)       # a refused call is a ledger row too (0 CNY)
                continue
            raise RuntimeError(f"aliyun {name} HTTP {e.code}: {payload[:200].decode('utf-8', 'replace')}") from None
        out = data if raw else json.loads(data)
        u = units(out) if callable(units) else (units or {})
        log(script, model, name, u)
        return out
    raise OutOfQuota("aliyun: no usable key -- " + ("; ".join(tried) if tried else status())
                     + ".  Install a pay-as-you-go key: bin/aliyun_tts_payg.sh install (fix.archive/54).")


def est_cny(model, units):
    p = PRICE.get(model, {})
    return round(sum(p.get(k, 0) * v for k, v in (units or {}).items() if isinstance(v, (int, float))), 6)


def log(script, model, key, units, status="ok"):
    row = {"ts": time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime()), "script": script, "model": model, "key": key,
           "status": status, "units": units, "est_cny": est_cny(model, units) if status == "ok" else 0.0}
    with _lock:
        LEDGER.parent.mkdir(parents=True, exist_ok=True)
        with open(LEDGER, "a", encoding="utf-8") as fh:
            fh.write(json.dumps(row, ensure_ascii=False) + "\n")
    return row


def chat_tokens(resp):
    u = (resp or {}).get("usage") or {}
    return {"tokens_in": int(u.get("prompt_tokens") or 0), "tokens_out": int(u.get("completion_tokens") or 0)}


def usage(month=None):
    """month x service table from the ledger (bin/aliyun_tts_payg.sh usage)"""
    from collections import defaultdict
    rows = [json.loads(l) for l in LEDGER.read_text(encoding="utf-8").splitlines() if l.strip()] if LEDGER.exists() else []
    svc = lambda r: {"tts": "speech", "illus": "image", "kb_split": "chat"}.get(r["script"], r["script"])   # noqa: E731
    agg = defaultdict(lambda: {"calls": 0, "refused": 0, "cny": 0.0, "units": defaultdict(float), "keys": defaultdict(int)})
    for r in rows:
        m = r["ts"][:7]
        if month and m != month:
            continue
        a = agg[(m, svc(r), r["model"])]
        ok = r.get("status", "ok") == "ok"
        a["calls"] += ok; a["refused"] += not ok; a["cny"] += r.get("est_cny") or 0; a["keys"][r.get("key")] += 1
        for k, v in (r.get("units") or {}).items():
            if isinstance(v, (int, float)):
                a["units"][k] += v
    print(f"{'month':<8} {'service':<8} {'model':<26} {'calls':>6} {'refused':>8}  {'units':<34} {'est CNY':>9}  keys")
    tot = defaultdict(float)
    for (m, s, mo), a in sorted(agg.items()):
        un = ", ".join(f"{k} {int(v):,}" for k, v in sorted(a["units"].items()))
        ks = ", ".join(f"{k} {v}" for k, v in sorted(a["keys"].items()))
        print(f"{m:<8} {s:<8} {mo:<26} {a['calls']:>6} {a['refused']:>8}  {un or '-':<34} {a['cny']:>9.2f}  {ks}")
        tot[m] += a["cny"]
    for m, v in sorted(tot.items()):
        print(f"{m:<8} {'total':<8} {'':<26} {'':>6} {'':>8}  {'':<34} {v:>9.2f}")
    if not agg:
        print(f"(no ledger rows{' for ' + month if month else ''}: {LEDGER})")
    print("est CNY = pay-as-you-go list price (fix.archive/54; recheck the console); Token Plan calls are paid from its monthly Credits.")
    return 0


if __name__ == "__main__":
    import argparse
    ap = argparse.ArgumentParser()
    ap.add_argument("cmd", choices=["usage", "status"])
    ap.add_argument("--month")
    a = ap.parse_args()
    sys.exit(usage(a.month) if a.cmd == "usage" else print(status()) or 0)
