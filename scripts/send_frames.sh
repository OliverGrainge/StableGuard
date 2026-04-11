#!/usr/bin/env bash
# Send sample frames to the StableGuard server.
# Usage: ./scripts/send_frames.sh [HOST]
#   HOST - server URL (default: http://localhost:8000)

SCRIPT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
ROOT="$(cd "$SCRIPT_DIR/.." && pwd)"
IMG="$ROOT/assets/images"

HOST="${1:-http://localhost:8000}"

echo "Sending frames from $IMG to $HOST ..."

curl -s -X POST "$HOST/frame/cam01" -F "file=@$IMG/phillip1.png"
echo

curl -s -X POST "$HOST/frame/cam02" -F "file=@$IMG/kenny1.png"
echo

curl -s -X POST "$HOST/frame/cam01" -F "file=@$IMG/phillip2.png"
echo

echo "Done."
