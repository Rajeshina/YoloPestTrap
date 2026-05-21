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

from config.config_loader import get_config, reload_config_in_place
from detection.camera import Camera, CameraError
from detection.database import init_db, insert_detection
from detection.inferencer import Inferencer
from detection.storage import StorageManager
from detection.led_controller import LEDController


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
    led_controller = LEDController(pin=cfg.inference.led_pin)

    # ----- Main loop -------------------------------------------------------
    prev_gray = None
    last_reload_check_time = 0.0
    last_yolo_time = 0.0
    
    config_file_path = Path(_PROJECT_ROOT) / "config" / "config.yaml"
    last_config_mtime = config_file_path.stat().st_mtime if config_file_path.exists() else 0.0

    try:
        for frame in camera.stream():
            if _shutdown_requested:
                break

            current_time = time.time()

            # 1. Dynamic Model and Configuration Reload Check (every 2 seconds)
            if current_time - last_reload_check_time >= 2.0:
                inferencer.check_for_reload()
                
                if config_file_path.exists():
                    try:
                        cfg_mtime = config_file_path.stat().st_mtime
                        if cfg_mtime > last_config_mtime:
                            logger.info("Configuration file change detected. Reloading in-place...")
                            reload_config_in_place()
                            camera.update_fps()
                            last_config_mtime = cfg_mtime
                            logger.info("Configuration reloaded. FPS: %d, Cooldown: %.2fs, Motion Sens: %d, Confidence: %.2f",
                                        cfg.camera.fps, cfg.inference.check_interval_seconds,
                                        cfg.inference.motion_sensitivity, cfg.inference.confidence_threshold)
                    except Exception as e:
                        logger.error("Error during config reload check: %s", e)
                
                last_reload_check_time = current_time

            # 2. Lightweight Motion Detection (on 320x240 frame)
            motion_check_size = (320, 240)
            small_frame = cv2.resize(frame, motion_check_size)
            gray = cv2.cvtColor(small_frame, cv2.COLOR_BGR2GRAY)
            gray = cv2.GaussianBlur(gray, (5, 5), 0)

            if prev_gray is None:
                prev_gray = gray
                continue

            frame_diff = cv2.absdiff(prev_gray, gray)
            _, thresh = cv2.threshold(frame_diff, 15, 255, cv2.THRESH_BINARY)
            changed_pixels = cv2.countNonZero(thresh)
            prev_gray = gray

            motion_detected = changed_pixels > cfg.inference.motion_sensitivity

            # 3. YOLO Inference Gated by Motion and Cooldown
            if motion_detected:
                if current_time - last_yolo_time >= cfg.inference.check_interval_seconds:
                    logger.info("Motion detected (%d px) — running YOLO inference", changed_pixels)
                    last_yolo_time = current_time

                    detections = inferencer.infer(frame)
                    if detections:
                        # Draw bounding boxes and labels for all detections on the full frame
                        annotated_frame = inferencer.draw_predictions(frame, detections)
                        
                        # Downscale annotated frame to 1280 width to maintain 4:3 camera aspect ratio and look sharp
                        target_width = 1280
                        h, w = annotated_frame.shape[:2]
                        target_height = int(h * (target_width / w))
                        resized_frame = cv2.resize(annotated_frame, (target_width, target_height), interpolation=cv2.INTER_AREA)
                        
                        # Save the annotated frame once to disk
                        primary_det = detections[0]
                        img_path = storage.save_image(resized_frame, primary_det.label, primary_det.confidence)
                        
                        if img_path:
                            # Insert database record for each detection pointing to the same image file
                            for det in detections:
                                insert_detection(cfg.storage.db_path, det.label, det.confidence, img_path)
                        
                        # Log detections and activate LED if any bad bug is found
                        is_any_bad = any(det.label.lower() in [b.lower() for b in cfg.inference.bad_bugs] for det in detections)
                        
                        for det in detections:
                            is_bad = det.label.lower() in [b.lower() for b in cfg.inference.bad_bugs]
                            if is_bad:
                                logger.info("🚨 BAD BUG DETECTED: %s (%.2f conf) — Storing annotated frame and updating database", det.label.upper(), det.confidence)
                            else:
                                logger.info("🟢 Good bug detected: %s (%.2f conf) — Storing annotated frame and updating database", det.label.upper(), det.confidence)
                                
                        if is_any_bad:
                            logger.info("💡 Activating LED alert (pin %d) for %.1f seconds", led_controller.pin, cfg.inference.led_glow_duration_seconds)
                            led_controller.glow_for_duration(cfg.inference.led_glow_duration_seconds)

    except CameraError as exc:
        logger.critical("Unrecoverable camera error: %s", exc)
        sys.exit(1)
    except Exception as exc:
        logger.exception("Unexpected error in main loop: %s", exc)
        sys.exit(1)
    finally:
        camera.stop()
        led_controller.cleanup()
        logger.info("Detection engine stopped.")


if __name__ == "__main__":
    run()
