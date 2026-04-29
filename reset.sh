#!/usr/bin/env bash
# Remove the database and uploaded files to start fresh.

set -euo pipefail

# Preserve explicit overrides from the caller, then load .env defaults.
STABLEGUARD_DB_PATH_OVERRIDE="${STABLEGUARD_DB_PATH:-}"
STABLEGUARD_DATA_DIR_OVERRIDE="${STABLEGUARD_DATA_DIR:-}"

if [ -f .env ]; then
    source .env
fi

if [ -n "$STABLEGUARD_DB_PATH_OVERRIDE" ]; then
    export STABLEGUARD_DB_PATH="$STABLEGUARD_DB_PATH_OVERRIDE"
fi
if [ -n "$STABLEGUARD_DATA_DIR_OVERRIDE" ]; then
    export STABLEGUARD_DATA_DIR="$STABLEGUARD_DATA_DIR_OVERRIDE"
fi

DB_PATH="${STABLEGUARD_DB_PATH:-data/stableguard.db}"
DATA_DIR="${STABLEGUARD_DATA_DIR:-data/object}"

rm -f "$DB_PATH" && echo "Database removed" || echo "No database found"
rm -rf "$DATA_DIR/profiles" && echo "Profiles removed" || echo "No profiles found"
rm -rf "$DATA_DIR/frames" && echo "Frames removed" || echo "No frames found"
redis-cli FLUSHDB 2>/dev/null && echo "Redis queue flushed" || echo "Redis not running (skipped)"
