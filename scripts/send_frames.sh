#!/usr/bin/env bash
# Send sample frames spread over the last 24 hours.
# Usage: ./scripts/send_frames.sh [HOST]

set -euo pipefail

SCRIPT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
ROOT="$(cd "$SCRIPT_DIR/.." && pwd)"
IMG="$ROOT/assets/images"

HOST="${1:-http://localhost:8000}"

timestamp_hours_ago() {
    python - "$1" <<'PY'
from datetime import datetime, timedelta
import sys

hours_ago = int(sys.argv[1])
print((datetime.now() - timedelta(hours=hours_ago)).strftime("%Y-%m-%dT%H:%M:%S"))
PY
}

# Images to cycle through
IMAGES=("$IMG/phillip1.png" "$IMG/phillip2.png" "$IMG/kenny1.png" "$IMG/kenny2.png" "$IMG/kenny3.png")
CAMERAS=("cam01" "cam02")

echo "Sending frames spread over the last 24 hours to $HOST ..."

COUNT=0
for hours_ago in 23 20 18 16 14 12 10 8 6 5 4 3 2 1 0; do
    ts="$(timestamp_hours_ago "$hours_ago")"
    img="${IMAGES[$((COUNT % ${#IMAGES[@]}))]}"
    cam="${CAMERAS[$((COUNT % ${#CAMERAS[@]}))]}"

    curl -s -X POST "$HOST/frame/$cam?timestamp=$ts" -F "file=@$img"
    echo "  [$ts] $cam <- $(basename "$img")"

    COUNT=$((COUNT + 1))
done

echo "Done. Sent $COUNT frames."
