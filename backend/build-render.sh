#!/usr/bin/env bash
set -euo pipefail
cd -- "$(dirname -- "$0")"
python -m pip install --only-binary=:all: -r requirements-render.txt
python -m app.deploy_assets
OCR_BACKEND=wheel OCR_LANGUAGE=eng python -m app.check_deploy_runtime
