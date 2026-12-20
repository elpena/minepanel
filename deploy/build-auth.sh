#!/usr/bin/env bash
set -euo pipefail
cd "$(dirname "$0")/.."
export PANEL_DATA="${PANEL_DATA:-/srv/minepanel}"
python3 auth/discover-versions.py
bash auth/build-matrix.sh "${1:-}" --cleanup-volume
