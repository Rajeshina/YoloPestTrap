"""
detection/database.py
---------------------
Thin SQLite helper.  All writes go through the detection process.
The web server uses db_reader.py (read-only) — never imports this module.
"""
from __future__ import annotations

import sqlite3
import logging
from pathlib import Path
from typing import Optional

logger = logging.getLogger(__name__)

# Schema
_CREATE_TABLE = """
CREATE TABLE IF NOT EXISTS detections (
    id              INTEGER PRIMARY KEY AUTOINCREMENT,
    timestamp       DATETIME DEFAULT CURRENT_TIMESTAMP,
    label           TEXT     NOT NULL,
    confidence      REAL     NOT NULL,
    image_path      TEXT,
    cleanup         INTEGER  DEFAULT 0,
    kept_for_obs    INTEGER  DEFAULT 0
);
"""

_CREATE_IDX_TS   = "CREATE INDEX IF NOT EXISTS idx_ts    ON detections (timestamp);"
_CREATE_IDX_LBL  = "CREATE INDEX IF NOT EXISTS idx_label ON detections (label);"


def init_db(db_path: str) -> None:
    """Create tables and indexes if they don't exist."""
    Path(db_path).parent.mkdir(parents=True, exist_ok=True)
    with sqlite3.connect(db_path) as conn:
        conn.execute("PRAGMA journal_mode=WAL;")  # allows concurrent readers
        conn.execute(_CREATE_TABLE)
        conn.execute(_CREATE_IDX_TS)
        conn.execute(_CREATE_IDX_LBL)
        conn.commit()
    logger.info("Database initialised at %s", db_path)


def insert_detection(
    db_path: str,
    label: str,
    confidence: float,
    image_path: Optional[str] = None,
) -> int:
    """Insert one detection record. Returns the new row id."""
    db_file = Path(db_path)
    if not db_file.parent.exists():
        db_file.parent.mkdir(parents=True, exist_ok=True)

    sql = """
        INSERT INTO detections (label, confidence, image_path)
        VALUES (?, ?, ?)
    """
    try:
        with sqlite3.connect(db_path) as conn:
            cursor = conn.execute(sql, (label, round(confidence, 4), image_path))
            conn.commit()
            row_id = cursor.lastrowid
        logger.debug("Inserted detection id=%s label=%s conf=%.2f", row_id, label, confidence)
        return row_id
    except Exception as exc:
        logger.error("DATABASE ERROR: Could not save detection to %s: %s", db_path, exc)
        return -1


def mark_for_cleanup(db_path: str, image_paths: list[str], keep_obs: bool = False) -> None:
    """Mark rows whose image_path is in the list as cleanup=1.
    If keep_obs is True, also set kept_for_obs=1 so the UI can distinguish them.
    """
    if not image_paths:
        return
    placeholders = ",".join("?" * len(image_paths))
    obs_val = 1 if keep_obs else 0
    sql = f"""
        UPDATE detections
           SET cleanup = 1,
               kept_for_obs = {obs_val}
         WHERE image_path IN ({placeholders})
    """
    with sqlite3.connect(db_path) as conn:
        conn.execute(sql, image_paths)
        conn.commit()
    logger.info("Marked %d rows for cleanup (observability=%s)", len(image_paths), keep_obs)
