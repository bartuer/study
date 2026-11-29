#!/usr/bin/env python3
"""Print runtime evidence and fail until the real iPad bake-off is complete."""

import argparse
import json
import math
from pathlib import Path

ASR_MODELS = (
    "onnx-community/whisper-tiny.en",
    "onnx-community/whisper-base.en",
    "onnx-community/moonshine-tiny-ONNX",
)
KOKORO = "onnx-community/Kokoro-82M-v1.0-ONNX"
LANES = [
    ("asr", "native", "browser-en-US", "browser"),
    *[("asr", "transformers", model, device) for model in ASR_MODELS for device in ("webgpu", "wasm")],
    ("tts", "native", "browser-en-US", "browser"),
    *[("tts", "kokoro", KOKORO, device) for device in ("webgpu", "wasm")],
]


def valid(report, container):
    ua = report.get("userAgent", "")
    ipad = "iPad" in ua or ("Macintosh" in ua and report.get("maxTouchPoints", 0) >= 2)
    metrics = report.get("metrics") or {}
    return (
        report.get("kind") == "runtime"
        and report.get("container") == container
        and ipad
        and report.get("status") == "complete"
        and report.get("test_set") not in (None, "", "public-smoke")
        and report.get("reference_set_loaded") is True
        and metrics.get("samples") == 20
        and metrics.get("steady_samples") == 19
        and all(isinstance(metrics.get(key), (int, float)) and math.isfinite(metrics[key])
                and metrics[key] >= 0 for key in ("first_result_ms", "p50_ms", "p95_ms",
                                                "network_body_bytes", "cached_body_bytes"))
        and metrics.get("byte_measurement") == "response-body"
        and (report.get("task") != "asr" or
             isinstance(metrics.get("wer"), dict) and metrics["wer"].get("units", 0) > 0
             and isinstance(metrics["wer"].get("rate"), (int, float))
             and math.isfinite(metrics["wer"]["rate"]) and metrics["wer"]["rate"] >= 0)
    )


def evidence(folder, container):
    rows = []
    for path in sorted(folder.glob("*.jsonl")):
        for line_number, line in enumerate(path.read_text().splitlines(), 1):
            try:
                report = json.loads(line).get("report", {})
                if valid(report, container):
                    rows.append((report, f"{path.name}:{line_number}"))
            except (ValueError, TypeError, AttributeError):
                continue
    return rows


def table(rows):
    complete = 0
    print("| Task / runtime / model / device | Bytes (online network / cache) | First ms | p50 / p95 ms | WER | Offline reopen | Source |")
    print("| --- | --- | --- | --- | --- | --- | --- |")
    for lane in LANES:
        candidates = [(report, source) for report, source in rows
                      if tuple(report.get(key) for key in ("task", "runtime", "model", "device")) == lane]
        pairs = []
        for online, source in candidates:
            if online.get("offline"):
                continue
            offline = [(report, loc) for report, loc in candidates
                       if report.get("offline_second_open") is True and report.get("offline") is True
                       and report.get("second_open") is True
                       and report.get("test_set") == online.get("test_set")]
            if offline:
                pairs.append((online, source, offline[-1][1]))
        label = " / ".join(lane)
        if not pairs:
            print(f"| {label} | unmeasured | unmeasured | unmeasured | unmeasured | pending | none |")
            continue
        report, source, offline_source = pairs[-1]
        metrics = report["metrics"]
        wer = f"{metrics['wer']['rate']:.3%}" if metrics.get("wer") else "not applicable"
        print(f"| {label} | {metrics['network_body_bytes']} / {metrics['cached_body_bytes']} | "
              f"{metrics['first_result_ms']:.1f} | {metrics['p50_ms']:.1f} / {metrics['p95_ms']:.1f} | "
              f"{wer} | pass | {source}, {offline_source} |")
        complete += 1
    print(f"{'PASS' if complete == len(LANES) else 'PENDING'}: {complete}/{len(LANES)} lanes with online + offline iPad reports")
    return complete == len(LANES)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--reports", type=Path, default=Path(__file__).parent / "reports")
    parser.add_argument("--container", choices=("ipad-lark", "ipad-safari", "ipad-wechat"), default="ipad-lark")
    args = parser.parse_args()
    raise SystemExit(0 if table(evidence(args.reports, args.container)) else 1)
