#!/bin/sh
set -eu

python -m pip install --only-binary=:all: -r requirements-render.txt

revision=321b1453a093b6ed637ddb765600dbdd288610c8
base="https://huggingface.co/sentence-transformers/all-MiniLM-L6-v2/resolve/$revision"
mkdir -p model/hosted
curl --fail --location --silent --show-error --retry 3 --max-time 180 \
  "$base/tokenizer.json" -o model/hosted/tokenizer.json
curl --fail --location --silent --show-error --retry 3 --max-time 180 \
  "$base/onnx/model_quint8_avx2.onnx" -o model/hosted/model.onnx

python - <<'PY'
from hashlib import file_digest

with open("model/hosted/model.onnx", "rb") as model:
    actual = file_digest(model, "sha256").hexdigest()
expected = "b941bf19f1f1283680f449fa6a7336bb5600bdcd5f84d10ddc5cd72218a0fd21"
if actual != expected:
    raise SystemExit("The hosted MiniLM model did not match its expected checksum.")
PY
