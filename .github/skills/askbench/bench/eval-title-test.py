#!/usr/bin/env python3
"""95 E.4/E.5: backend source is a display label, not stored provider identity."""
import importlib.util
import json
import os
import subprocess
import sys
import tempfile
from pathlib import Path

ROOT = Path(__file__).resolve().parents[4]
spec = importlib.util.spec_from_file_location("fleet", ROOT / "bin/fleet.py")
fleet = importlib.util.module_from_spec(spec)
sys.modules[spec.name] = fleet
spec.loader.exec_module(fleet)

def title(provider, backends=None, arm="lserver", model="m"):
    view = fleet.EvalView(None)
    view.meta["it"] = {"arm": arm, "provider": provider, "model": model}
    if backends is not None:
        view.ev = [{"iter": "it", "backends": backends}]
    before = json.dumps(view.meta)
    result = view.title("it")
    assert before == json.dumps(view.meta), "provider identity mutated"
    assert "github" not in result, result
    return result

assert title("custom", {"ghe": 2, "substrate": 1}) == "it  lserver/substrate+ghe 33/67/m"
assert title("custom", {"ghe": 3}) == "it  lserver/ghe/m"
assert title("custom", {"substrate": 3}) == "it  lserver/substrate/m"
assert title("custom") == "it  lserver/substrate/m"
assert title("custom", {}) == "it  lserver/substrate/m"
assert title("custom", arm="agent") == "it  agent@lserver/substrate/m"
assert title("custom", {}, arm="agent") == "it  agent@lserver/substrate/m"
assert title("custom", {"ghe": 3}, arm="agent") == "it  agent@lserver/ghe/m"
assert title("custom", {"substrate": 1, "ghe": 2}, arm="agent") == "it  agent@lserver/substrate+ghe 33/67/m"
for lm in ("gpt-5.6-luna", "gpt-6-luna", "gpt-5.6-terra", "gpt-6.1-sol"):
    assert title("custom", arm="agent", model=lm) == f"it  agent@lserver/ghe/{lm}", lm
assert title("custom", arm="agent", model="gpt-5.6-sol") == "it  agent@lserver/substrate/gpt-5.6-sol"
assert title("github", arm="agent", model="gpt-5.6-luna") == "it  agent/ghe/gpt-5.6-luna"
assert title("github", arm="agent") == "it  agent/ghe/m"
assert title("none", arm="keyword") == "it  keyword/none/m"
view = fleet.EvalView(None)
view.meta["it"] = {"arm": "onx", "env": "wserver", "model": "trace-model"}
assert view.title("it") == "it  onx/substrate/trace-model"
view.ev = [{"iter": "it", "backends": {"substrate": 1}},
           {"iter": "it", "backends": {"ghe": 2}},
           {"iter": "other", "backends": {"substrate": 100}}]
assert view.title("it") == "it  onx/substrate+ghe 33/67/trace-model"

with tempfile.TemporaryDirectory(prefix="eval-title.") as tmp:
    root = Path(tmp)
    it = root / "one"
    it.mkdir()
    (it / "meta.json").write_text(json.dumps({
        "arm": "lserver", "provider": "custom", "model": "dev-gpt56-sol"}))
    events = [{"schema": 1, "iter": "one", "box": "fixture", "shard": 1, "seq": seq,
               "ts": "2026-10-12T14:00:00Z", "event": event, "total": 1, "calls": 1,
               "verdict": "PASS", **({"backends": {"substrate": 1}} if event == "question" else {})}
              for seq, event in enumerate(("start", "question", "done"), 1)]
    (it / "history.jsonl").write_text("".join(json.dumps(e) + "\n" for e in events))
    result = subprocess.run(
        ["bash", str(ROOT / "bin/cli-sessions.sh"), "eval", "--iter", "one", "--once"],
        env=dict(os.environ, ASKBENCH_EVAL=str(root), CLI_FEED="0"),
        capture_output=True, text=True)
    assert result.returncode == 0, result.stderr
    assert "lserver/substrate/dev-gpt56-sol" in result.stdout, result.stdout
    assert "custom" not in result.stdout and "github" not in result.stdout, result.stdout
    print(result.stdout.rstrip())
print("PASS eval-title-test")
