"""
server/db_reader.py
--------------------
Read-only SQLite queries for the web server.  Never imports detection modules.
Uses WAL mode connections so reads never block the detection writer.
"""
from __future__ import annotations

import sqlite3
from typing import Any


def _connect(db_path: str) -> sqlite3.Connection:
    conn = sqlite3.connect(f"file:{db_path}?mode=ro", uri=True)
    conn.row_factory = sqlite3.Row
    return conn


def get_summary(db_path: str, bad_bugs: list[str] | None = None) -> dict[str, Any]:
    """Total detections, per-label counts, today's count, and good/bad aggregates."""
    try:
        with _connect(db_path) as conn:
            total = conn.execute("SELECT COUNT(*) FROM detections").fetchone()[0]
            rows = conn.execute(
                "SELECT label, COUNT(*) as cnt FROM detections GROUP BY label"
            ).fetchall()
            counts = {r["label"]: r["cnt"] for r in rows}

            # Map the multi-class counts to the simplified good vs bad categories
            if bad_bugs is not None:
                bad_lower = {b.lower() for b in bad_bugs}
                bad_cnt = 0
                good_cnt = 0
                for label, cnt in counts.items():
                    if label.lower() in bad_lower:
                        bad_cnt += cnt
                    elif label.lower() != "motion":
                        good_cnt += cnt
                counts["good"] = good_cnt
                counts["bad"] = bad_cnt

            today = conn.execute(
                "SELECT COUNT(*) FROM detections WHERE date(timestamp) = date('now')"
            ).fetchone()[0]

            # Hourly trend for last 24 h
            trend = conn.execute(
                """
                SELECT strftime('%H', timestamp) as hour, COUNT(*) as cnt
                  FROM detections
                 WHERE timestamp >= datetime('now', '-24 hours')
                 GROUP BY hour
                 ORDER BY hour
                """
            ).fetchall()

        return {
            "total": total,
            "today": today,
            "counts": counts,
            "bad_bugs": bad_bugs or [],
            "hourly_trend": [{"hour": r["hour"], "count": r["cnt"]} for r in trend],
        }
    except Exception as exc:
        return {"error": str(exc), "total": 0, "today": 0, "counts": {}, "bad_bugs": [], "hourly_trend": []}


def get_recent(db_path: str, limit: int = 20) -> list[dict[str, Any]]:
    """Return the most recent detections."""
    try:
        with _connect(db_path) as conn:
            rows = conn.execute(
                """
                SELECT id, timestamp, label, confidence, image_path, cleanup, kept_for_obs
                  FROM detections
                 ORDER BY timestamp DESC
                 LIMIT ?
                """,
                (limit,),
            ).fetchall()
        return [dict(r) for r in rows]
    except Exception as exc:
        return [{"error": str(exc)}]
