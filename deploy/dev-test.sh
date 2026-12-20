#!/usr/bin/env bash
set -euo pipefail
cd "$(dirname "$0")/.."
docker run --rm -v "$PWD":/app -v minepanel-pip:/root/.cache/pip -w /app python:3.12-slim sh -c 'pip install -q -r requirements-dev.txt && python -m pytest -q -o cache_dir=/tmp/pytest_cache'
docker run --rm -v "$PWD":/w node:22-alpine sh -c 'node --check /w/manager/static/app.js && node --check /w/manager/static/join.js'
