#!/usr/bin/env bash
# `pact` command-line client for the GPU platform (Linux, macOS, WSL). Same commands as scripts/pact.ps1.
#   ./scripts/pact.sh login --server http://127.0.0.1:8765 -u admin
set -euo pipefail
ROOT="$(cd "$(dirname "$0")/.." && pwd)"
PY="$ROOT/.venv/bin/python"; [ -x "$PY" ] || PY=python3
PYTHONPATH="$ROOT/backend" exec "$PY" -m pact.platform.cli "$@"
