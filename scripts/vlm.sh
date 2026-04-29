#!/usr/bin/env bash
set -euo pipefail

SCRIPT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
ROOT="$(cd "$SCRIPT_DIR/.." && pwd)"
cd "$ROOT"

if [ -f ".env" ]; then
    set -a
    source .env
    set +a
fi

IDENTIFIER="${LM_STUDIO_MODEL}"
PORT="1234"

echo "Starting LM Studio daemon..."
lms daemon up || true

load_model() {
    echo "Loading model: $IDENTIFIER"
    if lms load -y "$IDENTIFIER"; then
        return 0
    fi

    echo "Model load failed, attempting download: $IDENTIFIER"
    lms get -y "$IDENTIFIER"
    lms load -y "$IDENTIFIER"
}

load_model

echo "Starting LM Studio server on port $PORT..."
lms server start --port "$PORT"
