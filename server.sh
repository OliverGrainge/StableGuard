#!/usr/bin/env bash
set -euo pipefail

# Activate venv if present
if [ -f ".venv/bin/activate" ]; then
    source .venv/bin/activate
fi

echo "Installing package..."
pip install -e .

redis-server --daemonize yes
echo "Redis started"

python -m stableguard.worker &
WORKER_PID=$!
echo "Worker started (PID $WORKER_PID)"

echo "Starting server on http://0.0.0.0:8000 ..."
cleanup() {
    kill "$WORKER_PID" 2>/dev/null || true
    redis-cli shutdown 2>/dev/null || true
}
trap cleanup EXIT

python -m stableguard.server
