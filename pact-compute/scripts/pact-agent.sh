#!/usr/bin/env bash
# PACT node agent (WSL2 / Linux). Same as `python -m pact.platform.agent ...` with the backend on PYTHONPATH.
#   ./scripts/pact-agent.sh doctor | enroll --server URL --token enroll_... | run | benchmark | reclaim on|off | status
set -euo pipefail
ROOT="$(cd "$(dirname "$0")/.." && pwd)"
PY="$ROOT/.venv-agent/bin/python"; [ -x "$PY" ] || PY="$ROOT/.venv/bin/python"; [ -x "$PY" ] || PY=python3
PYTHONPATH="$ROOT/backend" exec "$PY" -m pact.platform.agent "$@"
