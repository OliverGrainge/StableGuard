#!/usr/bin/env bash
# Register sample horse profiles with the StableGuard server.
# Usage: ./scripts/add_horses.sh [HOST]
#   HOST - server URL (default: http://localhost:8000)

set -euo pipefail

SCRIPT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
ROOT="$(cd "$SCRIPT_DIR/.." && pwd)"
PHILLIP_IMAGE="$ROOT/assets/images/phillip1.png"
KENNY_IMAGE="$ROOT/assets/images/kenny1.png"

HOST="${1:-http://localhost:8000}"

echo "Adding horse profiles to $HOST ..."

echo "Adding Phillip..."
curl -s -X POST "$HOST/add_horse_profile" -F "name=Phillip" -F "file=@$PHILLIP_IMAGE"
echo

echo "Adding Kenny..."
curl -s -X POST "$HOST/add_horse_profile" -F "name=Kenny" -F "file=@$KENNY_IMAGE"
echo

echo "Done."
