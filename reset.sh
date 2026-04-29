#!/usr/bin/env bash
# Remove the database and uploaded files to start fresh.

set -euo pipefail

if [ -f .env ]; then
    source .env
fi

DB_PATH="${STABLEGUARD_DB_PATH:-data/stableguard.db}"
DATA_DIR="${STABLEGUARD_DATA_DIR:-data/object}"

rm -f "$DB_PATH" && echo "Database removed" || echo "No database found"
rm -rf "$DATA_DIR/profiles" && echo "Profiles removed" || echo "No profiles found"
rm -rf "$DATA_DIR/frames" && echo "Frames removed" || echo "No frames found"
redis-cli FLUSHDB 2>/dev/null && echo "Redis queue flushed" || echo "Redis not running (skipped)"
