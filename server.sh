#!/usr/bin/env bash
set -e

# Activate venv if present
if [ -f ".venv/bin/activate" ]; then
    source .venv/bin/activate
fi

pip install -e .

redis-server --daemonize yes
echo "Redis started"

python -m stableguard.worker &
WORKER_PID=$!
echo "Worker started (PID $WORKER_PID)"

echo "Starting server on http://0.0.0.0:8000 ..."
python -m stableguard.server

# Clean up worker when server exits
kill $WORKER_PID 2>/dev/null
redis-cli shutdown 2>/dev/null
