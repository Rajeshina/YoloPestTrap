"""
detection/detection_main.py
----------------------------
Main orchestrator for the pest detection pipeline.

Lifecycle:
  1. Load config
  2. Init DB, storage, camera, inferencer
  3. Stream frames → infer → save image → write DB → log
  4. Handle SIGTERM gracefully

Run as a standalone script::

    python -m detection.detection_main

Or via systemd (see systemd/pest-trap-detection.service).
"""
from __future__ import annotations

import logging
import os
import signal
import sys
import time
from pathlib import Path
from types import FrameType
from typing import Optional

import cv2
import numpy as np

# ---------------------------------------------------------------------------
# Allow running as `python detection/detection_main.py` from project root
# ---------------------------------------------------------------------------
_PROJECT_ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(_PROJECT_ROOT))

from config.config_loader import get_config
from detection.camera import Camera, CameraError
from detection.database import init_db, insert_detection
from detection.inferencer import Inferencer
from detection.storage import StorageManager


# ---------------------------------------------------------------------------
# Logging setup — structured, goes to logs/detection.log + stdout
# ---------------------------------------------------------------------------

def _setup_logging(log_dir: str) -> None:
    Path(log_dir).mkdir(parents=True, exist_ok=True)
    log_file = Path(log_dir) / "detection.log"

    fmt = "%(asctime)s [%(levelname)-8s] %(name)s — %(message)s"
    datefmt = "%Y-%m-%d %H:%M:%S"

    handlers = [
        logging.StreamHandler(sys.stdout),
        logging.FileHandler(str(log_file), mode="a"),
    ]

    logging.basicConfig(level=logging.INFO, format=fmt, datefmt=datefmt, handlers=handlers)


logger = logging.getLogger("detection_main")


# ---------------------------------------------------------------------------
# Graceful shutdown
# ---------------------------------------------------------------------------

_shutdown_requested = False


def _handle_signal(signum: int, _frame: Optional[FrameType]) -> None:
    global _shutdown_requested
    logger.info("Signal %d received — shutting down gracefully...", signum)
    _shutdown_requested = True


# ---------------------------------------------------------------------------
# Main pipeline
# ---------------------------------------------------------------------------

def run() -> None:
    global _shutdown_requested

    cfg = get_config()
    _setup_logging(cfg.storage.log_dir)

    logger.info("=" * 60)
    logger.info("YoloPestTrap Detection Engine Starting")
    logger.info("Model : %s", cfg.inference.model_path)
    logger.info("Camera: %dx%d @ %dfps", cfg.camera.width, cfg.camera.height, cfg.camera.fps)
    logger.info("DB    : %s", cfg.storage.db_path)
    logger.info("Images: %s (limit %.1f GB)", cfg.storage.image_dir, cfg.storage.max_image_gb)
    logger.info("=" * 60)

    # Register signal handlers
    signal.signal(signal.SIGTERM, _handle_signal)
    signal.signal(signal.SIGINT, _handle_signal)

    # Initialise subsystems
    init_db(cfg.storage.db_path)
    storage = StorageManager(
        image_dir=cfg.storage.image_dir,
        db_path=cfg.storage.db_path,
        max_gb=cfg.storage.max_image_gb,
        observability_mode=cfg.storage.observability_mode,
    )
    inferencer = Inferencer(cfg.inference)
    camera = Camera(cfg.camera)

    # ----- Main loop -------------------------------------------------------
    # Motion detection threshold (0.5% of total pixels changed)
    total_pixels = cfg.camera.width * cfg.camera.height
    motion_thresh_pixels = total_pixels * 0.005
    prev_gray = None

    try:
        for frame in camera.stream():
            if _shutdown_requested:
                break

            # --- Cool Running Timer ---
            # Sleep here to ensure we only check once every N seconds
            time.sleep(cfg.inference.check_interval_seconds)

            # 1. Ultra-fast Motion Detection (saves CPU)
            gray = cv2.cvtColor(frame, cv2.COLOR_BGR2GRAY)
            gray = cv2.GaussianBlur(gray, (21, 21), 0)

            if prev_gray is None:
                prev_gray = gray
                continue

            frame_diff = cv2.absdiff(prev_gray, gray)
            _, thresh = cv2.threshold(frame_diff, 25, 255, cv2.THRESH_BINARY)
            changed_pixels = cv2.countNonZero(thresh)

            # Always update prev_gray so we track moving objects properly
            prev_gray = gray

            if changed_pixels < motion_thresh_pixels:
                # No movement detected, skip heavy YOLO inference
                continue

            # 2. Motion detected! Run YOLO
            detections = inferencer.infer(frame)

            for det in detections:
                img_path = storage.save_image(det.cropped, det.label, det.confidence)
                row_id = insert_detection(
                    db_path=cfg.storage.db_path,
                    label=det.label,
                    confidence=det.confidence,
                    image_path=img_path,
                )
                logger.info(
                    "DETECTION id=%-5d  label=%-6s  conf=%.2f  img=%s",
                    row_id,
                    det.label.upper(),
                    det.confidence,
                    Path(img_path).name if img_path else "none",
                )

    except CameraError as exc:
        logger.critical("Unrecoverable camera error: %s", exc)
        sys.exit(1)
    except Exception as exc:
        logger.exception("Unexpected error in main loop: %s", exc)
        sys.exit(1)
    finally:
        camera.stop()
        logger.info("Detection engine stopped.")


if __name__ == "__main__":
    run()
