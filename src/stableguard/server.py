from dotenv import load_dotenv
load_dotenv()

from datetime import datetime, timedelta
from pathlib import Path
from uuid import uuid4

from fastapi import FastAPI, UploadFile, Form, HTTPException
import uvicorn

from stableguard.database import add_profile, get_recent_activity, init_db, remove_profile
from stableguard.schemas import FrameRecord
from stableguard.task_queue import submit

app = FastAPI()
init_db()
FRAME_DIR = Path("frames")
PROFILE_DIR = Path("profiles")


@app.post("/frame/{camera_id}")
async def receive_frame(camera_id: str, file: UploadFile):
    """Receive a frame from an edge camera, save to disk, push to queue."""
    timestamp = datetime.now()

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


@app.get("/activity/{horse_id}")
async def horse_activity(horse_id: str):
    """Return activity records for a horse over the last 24 hours."""
    since = datetime.now() - timedelta(hours=24)
    records = get_recent_activity(horse_id, since.isoformat())
    return {"horse_id": horse_id, "since": since.isoformat(), "records": records}


if __name__ == "__main__":
    uvicorn.run(app, host="0.0.0.0", port=8000)
