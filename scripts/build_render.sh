#!/bin/sh
set -eu

python -m pip install -r requirements.txt
if [ -n "${GEMINI_API_KEY:-}" ]; then
    python -m scripts.index_sdu
fi
