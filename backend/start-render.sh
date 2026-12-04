#!/usr/bin/env bash
set -euo pipefail
cd -- "$(dirname -- "$0")"
export APP_ENV=production
export EMBEDDING_BACKEND=onnx
export OCR_BACKEND=wheel
export RUN_EMBEDDED_WORKER=true
export OCR_TIMEOUT_SECONDS="${OCR_TIMEOUT_SECONDS:-90}"
python -m app.hosting
python -m alembic upgrade head
python -m app.seed
exec python -m uvicorn app.main:app --host 0.0.0.0 --port "${PORT:-10000}" --workers 1 --limit-concurrency 8
