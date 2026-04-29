#!/usr/bin/env bash
# Pre-download the model weights used by StableGuard.
# Usage: ./scripts/download_models.sh

set -euo pipefail

SCRIPT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
ROOT="$(cd "$SCRIPT_DIR/.." && pwd)"
cd "$ROOT"

# Activate the local virtualenv when available.
if [ -f ".venv/bin/activate" ]; then
    source .venv/bin/activate
fi

if [ -f ".env" ]; then
    set -a
    source .env
    set +a
fi

echo "Pre-downloading StableGuard models..."

python - <<'PY'
from dotenv import load_dotenv
from pathlib import Path

load_dotenv(dotenv_path=Path(".env"))

from ultralytics import YOLO
from transformers import Owlv2ForObjectDetection, Owlv2Processor
import open_clip
import timm

# Ultralytics YOLOv8 horse detector
YOLO("yolov8n.pt")

# OWLv2 horse-head detector
model_id = "google/owlv2-base-patch16-ensemble"
Owlv2Processor.from_pretrained(model_id)
Owlv2ForObjectDetection.from_pretrained(model_id)

# MegaDescriptor identity model
timm.create_model(
    "hf-hub:BVRA/MegaDescriptor-L-384",
    pretrained=True,
    num_classes=0,
)

# OpenCLIP behaviour classifier
open_clip.create_model_and_transforms(
    "ViT-B-32",
    pretrained="laion2b_s34b_b79k",
)
PY

if command -v lms >/dev/null 2>&1; then
    if [ -n "${LM_STUDIO_MODEL:-}" ]; then
        echo "Downloading LM Studio model: $LM_STUDIO_MODEL"
        lms get -y "$LM_STUDIO_MODEL"
    else
        echo "LM_STUDIO_MODEL is not set; skipping LM Studio download."
    fi
else
    echo "lms is not installed; skipping LM Studio download."
fi

echo "Model downloads complete."
