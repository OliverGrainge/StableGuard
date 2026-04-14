from dotenv import load_dotenv
load_dotenv()

import os
from datetime import datetime, timedelta
from pathlib import Path
from uuid import uuid4

import ast
import io

from fastapi import FastAPI, UploadFile, Form, HTTPException
from fastapi.responses import FileResponse, StreamingResponse
from fastapi.staticfiles import StaticFiles
from PIL import Image, ImageDraw, ImageFont
import uvicorn

import torch
from transformers import Owlv2ForObjectDetection, Owlv2Processor
from ultralytics import YOLO

from stableguard.database import (
    add_profile, get_detection, get_detections, get_profiles,
    get_recent_activity, init_db, remove_profile,
)

HORSE_CLASS_ID = 17
_yolo = None
_owl_model = None
_owl_processor = None

def _get_yolo():
    global _yolo
    if _yolo is None:
        _yolo = YOLO("yolov8n.pt")
    return _yolo

def _get_owl():
    global _owl_model, _owl_processor
    if _owl_model is None:
        model_id = "google/owlv2-base-patch16-ensemble"
        _owl_processor = Owlv2Processor.from_pretrained(model_id)
        _owl_model = Owlv2ForObjectDetection.from_pretrained(model_id)
        _owl_model.eval()
    return _owl_model, _owl_processor
from stableguard.schemas import FrameRecord
from stableguard.task_queue import submit

app = FastAPI()
init_db()
DATA_DIR = Path(os.environ.get("STABLEGUARD_DATA_DIR", "data/object"))
FRAME_DIR = DATA_DIR / "frames"
PROFILE_DIR = DATA_DIR / "profiles"
STATIC_DIR = Path(__file__).parent / "static"


@app.post("/frame/{camera_id}")
async def receive_frame(camera_id: str, file: UploadFile, timestamp: str | None = None):
    """Receive a frame from an edge camera, save to disk, push to queue."""
    timestamp = datetime.fromisoformat(timestamp) if timestamp else datetime.now()

    # Save frame to disk (the one disk write)
    path = FRAME_DIR / camera_id / timestamp.strftime("%Y-%m-%d")
    path.mkdir(parents=True, exist_ok=True)
    frame_path = path / f"{timestamp.strftime('%H%M%S')}_{uuid4().hex[:6]}.jpg"
    frame_path.write_bytes(await file.read())

    # Push onto queue for the worker to pick up
    submit(FrameRecord(
        frame_id=uuid4().hex,
        camera_id=camera_id,
        timestamp=timestamp,
        frame_path=str(frame_path),
    ))

    return {"status": "queued"}


@app.post("/add_horse_profile")
async def add_horse_profile(name: str = Form(...), file: UploadFile = Form(...)):
    """Register a new horse profile with a name and reference photo."""
    horse_id = f"{name.lower().replace(' ', '_')}_{uuid4().hex[:6]}"

    PROFILE_DIR.mkdir(parents=True, exist_ok=True)
    photo_path = str(PROFILE_DIR / f"{horse_id}.jpg")
    raw_bytes = await file.read()

    # Crop to horse, then to head bounding box for identification
    img = Image.open(io.BytesIO(raw_bytes)).convert("RGB")
    results = _get_yolo()(img, verbose=False)
    for box in results[0].boxes:
        if int(box.cls) == HORSE_CLASS_ID:
            x1, y1, x2, y2 = box.xyxy[0].tolist()
            img = img.crop((int(x1), int(y1), int(x2), int(y2)))
            break

    # Detect head within the (possibly cropped) image
    owl_model, owl_processor = _get_owl()
    inputs = owl_processor(text=[["horse head"]], images=img, return_tensors="pt")
    with torch.no_grad():
        outputs = owl_model(**inputs)
    target_sizes = torch.tensor([img.size[::-1]])
    head_results = owl_processor.post_process_grounded_object_detection(
        outputs, threshold=0.1, target_sizes=target_sizes,
    )[0]
    if len(head_results["boxes"]) > 0:
        best = head_results["scores"].argmax().item()
        hx1, hy1, hx2, hy2 = head_results["boxes"][best].tolist()
        img = img.crop((int(hx1), int(hy1), int(hx2), int(hy2)))

    img.save(photo_path)

    add_profile(horse_id, name, photo_path)
    return {"horse_id": horse_id, "name": name}


@app.delete("/remove_horse_profile/{horse_id}")
async def remove_horse_profile(horse_id: str):
    """Remove a horse profile by its ID."""
    if not remove_profile(horse_id):
        raise HTTPException(status_code=404, detail="Horse profile not found")

    # Clean up photo if it exists
    photo = PROFILE_DIR / f"{horse_id}.jpg"
    if photo.exists():
        photo.unlink()

    return {"status": "removed", "horse_id": horse_id}


@app.get("/horse_profiles")
async def list_horse_profiles():
    """Return all registered horse profiles."""
    profiles = get_profiles()
    return [p.model_dump() for p in profiles]


@app.get("/activity/{horse_id}")
async def horse_activity(horse_id: str, hours: int = 24):
    """Return activity records for a horse over the last N hours."""
    since = datetime.now() - timedelta(hours=hours)
    records = get_recent_activity(horse_id, since.isoformat())
    return {"horse_id": horse_id, "hours": hours, "since": since.isoformat(), "records": records}


@app.get("/detections")
async def list_detections(limit: int = 20):
    """Return recent detections."""
    return get_detections(limit)


@app.get("/detection/{frame_id}/image")
async def detection_image(frame_id: str):
    """Return the frame with bounding box, identity, and behaviour drawn on."""
    det = get_detection(frame_id)
    if not det:
        raise HTTPException(status_code=404, detail="Detection not found")

    img = Image.open(det["frame_path"]).convert("RGB")
    draw = ImageDraw.Draw(img)

    if det["horse_bounding_box"]:
        bbox = ast.literal_eval(det["horse_bounding_box"])
        x1, y1, x2, y2 = bbox
        draw.rectangle([x1, y1, x2, y2], outline="#10b981", width=3)

        label_parts = []
        if det["horse_id"]:
            label_parts.append(det["horse_id"])
        if det["behaviour"]:
            label_parts.append(det["behaviour"])
        label = " | ".join(label_parts)

        if label:
            try:
                font = ImageFont.truetype("/System/Library/Fonts/Helvetica.ttc", 16)
            except OSError:
                font = ImageFont.load_default()
            text_bbox = draw.textbbox((x1, y1), label, font=font)
            draw.rectangle([text_bbox[0] - 2, text_bbox[1] - 2, text_bbox[2] + 2, text_bbox[3] + 2], fill="#10b981")
            draw.text((x1, y1), label, fill="white", font=font)

    if det["head_bounding_box"] and det["head_bounding_box"] != "None":
        head_bbox = ast.literal_eval(det["head_bounding_box"])
        hx1, hy1, hx2, hy2 = head_bbox
        draw.rectangle([hx1, hy1, hx2, hy2], outline="#f59e0b", width=2)

    buf = io.BytesIO()
    img.save(buf, format="JPEG")
    buf.seek(0)
    return StreamingResponse(buf, media_type="image/jpeg")


@app.get("/")
async def index():
    return FileResponse(STATIC_DIR / "index.html")


# Static file mounts must come last — they are catch-all
PROFILE_DIR.mkdir(parents=True, exist_ok=True)
app.mount("/photos", StaticFiles(directory=str(PROFILE_DIR)), name="photos")


if __name__ == "__main__":
    uvicorn.run(app, host="0.0.0.0", port=8000)
