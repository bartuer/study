"""bge-m3 worker: stdin JSON list of texts -> stdout .npy float16 (CLS, L2).  Plan 06 K.2, run on an ODSP box."""
import io, json, os, sys
import numpy as np, torch
from transformers import AutoModel, AutoTokenizer
torch.set_num_threads(int(os.environ.get("KB_THREADS", "16")))
M = os.environ.get("KB_BGE_DIR", "/workspace/kbk/bge-m3")
tok = AutoTokenizer.from_pretrained(M); m = AutoModel.from_pretrained(M).eval()
texts = json.load(sys.stdin); out = []
texts_sorted = sorted(range(len(texts)), key=lambda i: len(texts[i]))   # length-bucketed batches: less padding
with torch.inference_mode():
    for i in range(0, len(texts), 32):
        idx = texts_sorted[i:i + 32]
        b = tok([texts[j] for j in idx], padding=True, truncation=True, max_length=256, return_tensors="pt")
        v = torch.nn.functional.normalize(m(**b).last_hidden_state[:, 0], dim=-1).numpy().astype(np.float16)
        out += list(zip(idx, v))
arr = np.zeros((len(texts), 1024), np.float16)
for j, v in out:
    arr[j] = v
buf = io.BytesIO(); np.save(buf, arr); sys.stdout.buffer.write(buf.getvalue())
