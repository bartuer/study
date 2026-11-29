#!/usr/bin/env python3
"""Check plan 02 B.2 against browser reports stored on the lab server."""

import argparse
import json
from pathlib import Path

# Owner 2026-11-29T06:40Z: Mac browsers dropped from the gate; the iPad containers decide (plan 02 B.2).
CONTAINERS = ("ipad-safari", "ipad-lark", "ipad-wechat")
ACCEPTED = CONTAINERS + ("mac-chrome", "mac-safari")   # still accepted as optional reports
METRICS = (
    "environment", "webgl2", "webgpu", "webnn", "wasm", "tts", "asr",
    "microphone", "share_files", "pointer", "frame_time",
)


def collect(folder):
    reports = {}
    for path in sorted(folder.glob("*.jsonl")):
        for number, line in enumerate(path.read_text().splitlines(), 1):
            try:
                row = json.loads(line)
            except ValueError as error:
                raise ValueError(f"{path}:{number}: invalid JSON") from error
            report = row.get("report", {}) if isinstance(row, dict) else {}
            if not isinstance(report, dict) or report.get("kind") != "foundation":
                continue
            container = report.get("container")
            metrics = report.get("metrics")
            if (container not in ACCEPTED or report.get("schema_version") != 1
                    or not isinstance(report.get("user_agent"), str)
                    or not report["user_agent"]
                    or report["user_agent"].startswith("UNIT TEST")
                    or not isinstance(metrics, dict)):
                continue
            if any(not isinstance(metrics.get(name), dict) or not metrics[name] for name in METRICS):
                continue
            frames = metrics["frame_time"]
            if (frames.get("status") != "complete"
                    or not isinstance(frames.get("duration_ms"), (int, float))
                    or frames["duration_ms"] < 5000
                    or not isinstance(frames.get("samples"), int)
                    or frames["samples"] < 1
                    or not all(isinstance(frames.get(key), (int, float))
                               for key in ("p50_ms", "p95_ms"))):
                continue
            reports[container] = (report, f"{path.name}:{number}")
    return reports


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("folder", nargs="?", type=Path, default=Path(__file__).parent / "reports")
    args = parser.parse_args()
    try:
        reports = collect(args.folder)
    except ValueError as error:
        print(f"FAIL: {error}")
        return 1
    print("| Feature | " + " | ".join(CONTAINERS) + " |")
    print("| --- | " + " | ".join("---" for _ in CONTAINERS) + " |")
    print("| Report source | " + " | ".join(
        reports[name][1] if name in reports else "NOT MEASURED" for name in CONTAINERS) + " |")
    for metric in METRICS:
        values = []
        for name in CONTAINERS:
            value = (json.dumps(reports[name][0]["metrics"][metric], ensure_ascii=True, sort_keys=True)
                     if name in reports else "NOT MEASURED")
            values.append(value.replace("|", "&#124;").replace("\n", " "))
        print("| " + metric + " | " + " | ".join(values) + " |")
    n = sum(1 for c in CONTAINERS if c in reports)
    print(f"{'PASS' if n == len(CONTAINERS) else 'FAIL'}: {n}/{len(CONTAINERS)} distinct iPad container reports")
    return 0 if n == len(CONTAINERS) else 1


if __name__ == "__main__":
    raise SystemExit(main())
