#!/usr/bin/env bash
# Full demo: reset, start server, add horses, send frames.
# Usage: ./scripts/demo.sh
# Press Ctrl+C to stop.

set -euo pipefail

SCRIPT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
ROOT="$(cd "$SCRIPT_DIR/.." && pwd)"
cd "$ROOT"

HOST="http://localhost:8000"
IMG="$ROOT/assets/images"

timestamp_hours_ago() {
    python - "$1" <<'PY'
from datetime import datetime, timedelta
import sys

hours_ago = int(sys.argv[1])
print((datetime.now() - timedelta(hours=hours_ago)).strftime("%Y-%m-%dT%H:%M:%S"))
PY
}

# --- Activate venv ---
if [ -f ".venv/bin/activate" ]; then
    source .venv/bin/activate
fi

# --- Reset ---
echo "=== Resetting ==="
./reset.sh

# --- Install ---
echo "Installing package (this can take a while on first run)..."
pip install -e . >/dev/null
echo "Package installed"

# --- Download models ---
./scripts/download_models.sh

# --- Start services ---
redis-server --daemonize yes
redis-cli FLUSHDB > /dev/null 2>&1
echo "Redis started"

python -m stableguard.worker &
WORKER_PID=$!
echo "Worker started (PID $WORKER_PID)"

python -m stableguard.server &
SERVER_PID=$!
echo "Server started (PID $SERVER_PID)"

# Clean up on exit
cleanup() {
    echo ""
    echo "=== Shutting down ==="
    kill $SERVER_PID 2>/dev/null
    kill $WORKER_PID 2>/dev/null
    redis-cli shutdown 2>/dev/null
    echo "Done."
}
trap cleanup EXIT

# Wait for server to be ready
echo "Waiting for server..."
READY=0
for i in $(seq 1 30); do
    if curl -s "$HOST/horse_profiles" > /dev/null 2>&1; then
        READY=1
        break
    fi
    sleep 1
done
if [ "$READY" -ne 1 ]; then
    echo "Server did not become ready within 30 seconds"
    exit 1
fi

# --- Add horses ---
echo ""
echo "=== Adding horse profiles ==="
echo "Adding Phillip..."
curl -s -X POST "$HOST/add_horse_profile" -F "name=Phillip" -F "file=@$IMG/phillip1.png"
echo
echo "Adding Kenny..."
curl -s -X POST "$HOST/add_horse_profile" -F "name=Kenny" -F "file=@$IMG/kenny1.png"
echo

# --- Send frames ---
echo ""
echo "=== Sending frames (spread over last 24h) ==="

IMAGES=("$IMG/phillip1.png" "$IMG/phillip2.png" "$IMG/kenny1.png" "$IMG/kenny2.png" "$IMG/kenny3.png")
CAMERAS=("cam01" "cam02")

COUNT=0
for hours_ago in 23 20 18 16 14 12 10 8 6 5 4 3 2 1 0; do
    ts="$(timestamp_hours_ago "$hours_ago")"
    img="${IMAGES[$((COUNT % ${#IMAGES[@]}))]}"
    cam="${CAMERAS[$((COUNT % ${#CAMERAS[@]}))]}"

    curl -s -X POST "$HOST/frame/$cam?timestamp=$ts" -F "file=@$img"
    echo "  [$ts] $cam <- $(basename "$img")"

    COUNT=$((COUNT + 1))
done

echo ""
echo "=== Ready ==="
echo "Open $HOST in your browser."
echo "Press Ctrl+C to stop."
wait
