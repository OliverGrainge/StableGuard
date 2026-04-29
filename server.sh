#!/usr/bin/env bash
set -euo pipefail

# Activate venv if present
if [ -f ".venv/bin/activate" ]; then
    source .venv/bin/activate
fi

echo "Installing package..."
pip install -e .

LM_STUDIO_URL="${LM_STUDIO_URL:-http://localhost:1234/v1}"

wait_for_vlm() {
    echo "Waiting for LM Studio at $LM_STUDIO_URL ..."
    for _ in $(seq 1 60); do
        if curl -sSf "$LM_STUDIO_URL/models" >/dev/null 2>&1; then
            echo "LM Studio ready"
            return 0
        fi
        sleep 1
    done
    echo "LM Studio did not become ready within 60 seconds"
    return 1
}

echo "Starting VLM service..."
./vlm.sh &
VLM_PID=$!

wait_for_vlm

redis-server --daemonize yes
redis-cli FLUSHDB > /dev/null 2>&1
echo "Redis started"

python -m stableguard.worker &
WORKER_PID=$!
echo "Worker started (PID $WORKER_PID)"

echo "Starting server on http://0.0.0.0:8000 ..."
cleanup() {
    kill "$WORKER_PID" 2>/dev/null || true
    kill "$VLM_PID" 2>/dev/null || true
    redis-cli shutdown 2>/dev/null || true
}
trap cleanup EXIT

python -m stableguard.server
