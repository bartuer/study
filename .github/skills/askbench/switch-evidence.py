#!/usr/bin/env python3
"""Retain switch markers and per-request model identities for one run window."""
import argparse
import json
import re
import subprocess
from datetime import datetime, timezone
from pathlib import Path


def timestamp(value):
    return datetime.fromisoformat(value.replace("Z", "+00:00")).astimezone(timezone.utc)


def model_lines(root, since, until):
    rows = []
    for path in sorted(root.glob("*.json")):
        if path.name.endswith(".response.json"):
            continue
        try:
            stamp = datetime.strptime(path.name.split("_", 1)[0], "%Y-%m-%dT%H-%M-%S-%fZ")
        except ValueError:
            continue
        stamp = stamp.replace(tzinfo=timezone.utc)
        if not since <= stamp <= until:
            continue
        data = json.loads(path.read_text())
        if isinstance(data, dict) and isinstance(data.get("model"), str):
            rows.append(f"model-request ts={stamp.isoformat()} model={data['model']} request={path.name}")
    return rows


def ghe_usage(root, request_ids):
    """automode 01 F.3: measured usage per request id from L-server GHE_USAGE log lines
    (L-server >= 3f3b2af).  Missing id = no GHE_USAGE line (older L-server / non-GHE route)."""
    want, out = set(request_ids), {}
    for path in sorted(root.glob("server.jsonl*")):
        with path.open(errors="replace") as fh:
            for line in fh:
                if "GHE_USAGE" not in line:
                    continue
                try:
                    data = json.loads(line)
                except ValueError:
                    continue
                if data.get("msg") == "GHE_USAGE" and data.get("requestId") in want:
                    out[data["requestId"]] = {k: data.get(k) for k in (
                        "input_tokens", "cached_tokens", "output_tokens", "reasoning_tokens")}
    return out


def collect(container, root, since, until):
    logs = subprocess.run(
        ["docker", "logs", "--since", since, "--until", until, container],
        capture_output=True, text=True, check=True, timeout=30,
    )
    markers = [
        line for line in (logs.stdout + logs.stderr).splitlines()
        if re.search(r"switch-at-tool|graduat", line, re.IGNORECASE)
        and "MonitoredResources," not in line
    ]
    for line in (logs.stdout + logs.stderr).splitlines():
        match = re.search(r"Using ghcp orchestrator for model=([A-Za-z0-9._-]+)", line)
        if match:
            markers.append(f"agent-model model={match[1]}")
    models = model_lines(root, timestamp(since), timestamp(until))
    if not models:
        raise RuntimeError("No per-request model evidence in the requested run window")
    return markers + models


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--iter", type=Path, required=True)
    parser.add_argument("--container", required=True)
    parser.add_argument("--since", required=True)
    parser.add_argument("--until", required=True)
    parser.add_argument("--log-dir", type=Path, default=Path("/workspace/L-server"))
    args = parser.parse_args()
    rows = collect(args.container, args.log_dir, args.since, args.until)
    args.iter.mkdir(parents=True, exist_ok=True)
    with (args.iter / "switch.log").open("a") as out:
        out.write(f"window since={args.since} until={args.until}\n")
        out.write("\n".join(rows) + "\n")
    print(json.dumps({"model_requests": sum(r.startswith("model-request ") for r in rows),
                      "switch_markers": sum("switch-at-tool" in r for r in rows)}))


if __name__ == "__main__":
    main()
