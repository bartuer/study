#!/usr/bin/env bash
# lab/fetch-models.sh -- mirror the in-browser model pages' library + models onto this box (owner 2026-11-29T10:25Z:
# "download it to the backend first").  Served same-origin by lab/serve.py through the devtunnel; gitignored (~530 MB).
# Idempotent: existing non-empty files are kept.  Usage: lab/fetch-models.sh [extra/model ...]
set -euo pipefail
cd "$(dirname "$0")"
V=vendor/transformers@3.8.1; mkdir -p "$V" models/samples
get() { [ -s "$2" ] || { mkdir -p "$(dirname "$2")"; curl -sSfL --retry 3 -o "$2.part" "$1" && mv "$2.part" "$2"; }; }
for f in transformers.min.js ort-wasm-simd-threaded.jsep.mjs ort-wasm-simd-threaded.jsep.wasm; do
  get "https://cdn.jsdelivr.net/npm/@huggingface/transformers@3.8.1/dist/$f" "$V/$f"; done
FILES="config.json generation_config.json preprocessor_config.json tokenizer.json tokenizer_config.json onnx/encoder_model_quantized.onnx onnx/decoder_model_merged_quantized.onnx"
for m in onnx-community/whisper-tiny.en onnx-community/whisper-base.en Xenova/trocr-small-handwritten Xenova/trocr-base-handwritten "$@"; do
  for f in $FILES; do get "https://huggingface.co/$m/resolve/main/$f" "models/$m/$f"; done; done
get https://huggingface.co/datasets/Xenova/transformers.js-docs/resolve/main/jfk.wav models/samples/jfk.wav
du -sh vendor models
