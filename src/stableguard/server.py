from dotenv import load_dotenv
load_dotenv()

import os
from datetime import datetime, timedelta
from pathlib import Path
from uuid import uuid4

from fastapi import FastAPI, UploadFile, Form, HTTPException
from fastapi.responses import FileResponse
from fastapi.staticfiles import StaticFiles
import uvicorn

from stableguard.database import add_profile, get_profiles, get_recent_activity, init_db, remove_profile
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
    Path(photo_path).write_bytes(await file.read())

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


@app.get("/")
async def index():
    return FileResponse(STATIC_DIR / "index.html")


# Static file mounts must come last — they are catch-all
PROFILE_DIR.mkdir(parents=True, exist_ok=True)
app.mount("/photos", StaticFiles(directory=str(PROFILE_DIR)), name="photos")


if __name__ == "__main__":
    uvicorn.run(app, host="0.0.0.0", port=8000)
