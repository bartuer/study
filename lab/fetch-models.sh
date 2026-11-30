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
# owner 11:46Z voice plan: (1) English Kokoro in the page -- kokoro-js 1.2.1 (patched to load from lab/models, see
# vendor/kokoro-js@1.2.1/kokoro.web.js header) + its onnxruntime 3.5.1 wasm + Kokoro-82M q8 + 7 voices;
# (2) Chinese prerendered on c16 -- sherpa-onnx Kokoro v1.1-zh for bin/tts.py (python venv: /tmp/tts-venv, pip sherpa-onnx).
K=models/onnx-community/Kokoro-82M-v1.0-ONNX
for f in config.json tokenizer.json tokenizer_config.json onnx/model_quantized.onnx; do
  get "https://huggingface.co/onnx-community/Kokoro-82M-v1.0-ONNX/resolve/main/$f" "$K/$f"; done
for v in af_heart af_bella af_nicole am_michael am_fenrir bf_emma bm_george; do
  get "https://huggingface.co/onnx-community/Kokoro-82M-v1.0-ONNX/resolve/main/voices/$v.bin" "$K/voices/$v.bin"; done
for f in ort-wasm-simd-threaded.jsep.mjs ort-wasm-simd-threaded.jsep.wasm; do
  get "https://cdn.jsdelivr.net/npm/@huggingface/transformers@3.5.1/dist/$f" "vendor/transformers@3.5.1/$f"; done
if [ ! -s vendor/kokoro-js@1.2.1/kokoro.web.js ]; then
  get https://cdn.jsdelivr.net/npm/kokoro-js@1.2.1/dist/kokoro.web.js vendor/kokoro-js@1.2.1/kokoro.web.js
  sed -i -e 's#remoteHost:"https://huggingface.co/"#remoteHost:new URL("../../models/",import.meta.url).href#' \
    -e 's#remotePathTemplate:"{model}/resolve/{revision}/"#remotePathTemplate:"{model}/"#' \
    -e 's#`https://huggingface.co/onnx-community/Kokoro-82M-v1.0-ONNX/resolve/main/voices/${e}.bin`#new URL(`../../models/onnx-community/Kokoro-82M-v1.0-ONNX/voices/${e}.bin`,import.meta.url).href#' \
    vendor/kokoro-js@1.2.1/kokoro.web.js
fi
[ -s models/sherpa/kokoro-multi-lang-v1_1/model.onnx ] || { mkdir -p models/sherpa
  curl -sSfL https://github.com/k2-fsa/sherpa-onnx/releases/download/tts-models/kokoro-multi-lang-v1_1.tar.bz2 | tar xj -C models/sherpa; }
du -sh vendor models
# owner 13:22Z question bank page (lab/problem.html): MathJax 3.2.2 tex-svg, served same-origin.
get https://cdn.jsdelivr.net/npm/mathjax@3.2.2/es5/tex-svg.js vendor/mathjax@3.2.2/tex-svg.js
# owner 13:26Z step 4 (handwritten formula -> LaTeX, lab/hw2tex.html): texify q8 (encoder 79 MB + decoder 240 MB).
for f in $FILES; do get "https://huggingface.co/Xenova/texify/resolve/main/$f" "models/Xenova/texify/$f"; done
# owner 14:35Z: English narration clips are rendered by bin/tts-en.cjs (kokoro-js + the Kokoro-82M files above, voice
# af_heart) -- no extra download.  (The sherpa kokoro-multi-lang-v1_0 lexicon path drops OOV words; not used.)
# owner 15:41Z interactive solid geometry (lab/solid.html): three.js 0.170 vendored (WebGL, no CDN)
for f in build/three.module.min.js examples/jsm/controls/OrbitControls.js; do
  get "https://cdn.jsdelivr.net/npm/three@0.170.0/$f" "vendor/three@0.170.0/$(basename $f)"; done
# owner 11-30 04:00Z model library (lab/kscene.js loads CC0 Kenney glTF from lab/props): GLTFLoader + its two utils
for f in loaders/GLTFLoader.js utils/BufferGeometryUtils.js utils/SkeletonUtils.js; do
  get "https://cdn.jsdelivr.net/npm/three@0.170.0/examples/jsm/$f" "vendor/three@0.170.0/$f"; done
# owner 11-30 04:30Z "a LEGO model set is acceptable too, but it must fit": LDraw scenes (lab/lego.html, lab/lego/*.mpd
# packed from the LDraw.org library by bin/ldraw-pack.mjs, CC BY 4.0) need three's LDrawLoader
for f in loaders/LDrawLoader.js materials/LDrawConditionalLineMaterial.js; do
  get "https://cdn.jsdelivr.net/npm/three@0.170.0/examples/jsm/$f" "vendor/three@0.170.0/$f"; done
