from datetime import datetime
from enum import StrEnum

from pydantic import BaseModel


class Behaviour(StrEnum):
    EATING = "eating"
    DRINKING = "drinking"
    STANDING = "standing"
    WALKING = "walking"
    TROTTING = "trotting"
    LYING_DOWN = "lying_down"
    ROLLING = "rolling"
    UNKNOWN = "unknown"


class HorseProfile(BaseModel):
    """A registered horse that the system can identify."""

    horse_id: str
    name: str
    photo_path: str | None = None


class FrameRecord(BaseModel):
    """A single frame from an edge camera, enriched as it flows through the pipeline."""

    # Set at ingest
    frame_id: str
    camera_id: str
    timestamp: datetime
    frame_path: str

    # Set by DetectHorse
    horse_detected: bool = False
    horse_bounding_box: list[int] | None = None  # [x1, y1, x2, y2]

    # Set by DetectHorseHead
    head_bounding_box: list[int] | None = None  # [x1, y1, x2, y2]

    # Set by IdentifyHorse
    horse_id: str | None = None

    # Set by ClassifyBehaviour
    behaviour: Behaviour | None = None
