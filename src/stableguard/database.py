from __future__ import annotations

import os
import sqlite3
from pathlib import Path
from typing import TYPE_CHECKING

if TYPE_CHECKING:
    from stableguard.schemas import HorseProfile

DB_PATH = os.environ.get("STABLEGUARD_DB_PATH", "horse_monitor.db")


def init_db():
    Path(DB_PATH).parent.mkdir(parents=True, exist_ok=True)
    conn = sqlite3.connect(DB_PATH)
    conn.execute("""
        CREATE TABLE IF NOT EXISTS horse_profiles (
            horse_id TEXT PRIMARY KEY,
            name TEXT NOT NULL,
            photo_path TEXT,
            created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP
        )
    """)
    conn.execute("""
        CREATE TABLE IF NOT EXISTS frame_events (
            frame_id TEXT PRIMARY KEY,
            camera_id TEXT NOT NULL,
            timestamp TIMESTAMP NOT NULL,
            frame_path TEXT NOT NULL,

            horse_detected BOOLEAN DEFAULT FALSE,
            horse_bounding_box TEXT,
            head_bounding_box TEXT,

            horse_id TEXT,
            behaviour TEXT,

            FOREIGN KEY (horse_id) REFERENCES horse_profiles(horse_id)
        )
    """)
    conn.execute("""
        CREATE INDEX IF NOT EXISTS idx_horse_time
        ON frame_events(horse_id, timestamp)
    """)
    conn.commit()
    conn.close()


def add_profile(horse_id: str, name: str, photo_path: str):
    conn = sqlite3.connect(DB_PATH)
    conn.execute(
        "INSERT INTO horse_profiles (horse_id, name, photo_path) VALUES (?, ?, ?)",
        (horse_id, name, photo_path),
    )
    conn.commit()
    conn.close()


def remove_profile(horse_id: str) -> bool:
    conn = sqlite3.connect(DB_PATH)
    cursor = conn.execute("DELETE FROM horse_profiles WHERE horse_id = ?", (horse_id,))
    conn.commit()
    conn.close()
    return cursor.rowcount > 0


def get_profiles() -> list[HorseProfile]:
    from stableguard.schemas import HorseProfile

    conn = sqlite3.connect(DB_PATH)
    conn.row_factory = sqlite3.Row
    rows = conn.execute("SELECT horse_id, name, photo_path FROM horse_profiles").fetchall()
    conn.close()
    return [HorseProfile.model_validate(dict(row)) for row in rows]


def get_recent_activity(horse_id: str, since_iso: str) -> list[dict]:
    conn = sqlite3.connect(DB_PATH)
    conn.row_factory = sqlite3.Row
    rows = conn.execute(
        "SELECT frame_id, camera_id, timestamp, behaviour "
        "FROM frame_events WHERE horse_id = ? AND timestamp >= ? "
        "ORDER BY timestamp DESC",
        (horse_id, since_iso),
    ).fetchall()
    conn.close()
    return [dict(row) for row in rows]


def get_detections(limit: int = 20) -> list[dict]:
    conn = sqlite3.connect(DB_PATH)
    conn.row_factory = sqlite3.Row
    rows = conn.execute(
        "SELECT frame_id, camera_id, timestamp, frame_path, "
        "horse_detected, horse_bounding_box, head_bounding_box, horse_id, behaviour "
        "FROM frame_events WHERE horse_detected = 1 "
        "ORDER BY timestamp DESC LIMIT ?",
        (limit,),
    ).fetchall()
    conn.close()
    return [dict(row) for row in rows]


def get_detection(frame_id: str) -> dict | None:
    conn = sqlite3.connect(DB_PATH)
    conn.row_factory = sqlite3.Row
    row = conn.execute(
        "SELECT frame_id, camera_id, timestamp, frame_path, "
        "horse_detected, horse_bounding_box, head_bounding_box, horse_id, behaviour "
        "FROM frame_events WHERE frame_id = ?",
        (frame_id,),
    ).fetchone()
    conn.close()
    return dict(row) if row else None


def write_record(record):
    conn = sqlite3.connect(DB_PATH)
    conn.execute("""
        INSERT INTO frame_events
        (frame_id, camera_id, timestamp, frame_path,
         horse_detected, horse_bounding_box, head_bounding_box,
         horse_id, behaviour)
        VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)
    """, (
        record.frame_id, record.camera_id, record.timestamp.isoformat(),
        record.frame_path,
        record.horse_detected, str(record.horse_bounding_box),
        str(record.head_bounding_box),
        record.horse_id, record.behaviour,
    ))
    conn.commit()
    conn.close()
