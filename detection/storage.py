"""
detection/storage.py
---------------------
Saves cropped detection images and enforces the 5 GB folder limit.
Cleanup deletes the oldest files first and updates the DB.
"""
from __future__ import annotations

import logging
import os
from datetime import datetime
from pathlib import Path
from typing import Optional

import cv2
import numpy as np

from detection.database import mark_for_cleanup

logger = logging.getLogger(__name__)


class StorageManager:
    def __init__(
        self,
        image_dir: str,
        db_path: str,
        max_gb: float = 5.0,
        observability_mode: bool = False,
    ) -> None:
        self.image_dir = Path(image_dir)
        self.db_path = db_path
        self.max_bytes = int(max_gb * 1024 ** 3)
        self.observability_mode = observability_mode
        self.image_dir.mkdir(parents=True, exist_ok=True)

    # ------------------------------------------------------------------
    # Public API
    # ------------------------------------------------------------------

    def save_image(self, frame: np.ndarray, label: str, confidence: float) -> Optional[str]:
        """
        Save a BGR frame as JPEG.  Returns the absolute path string, or None on error.
        Triggers cleanup if the folder is over the limit.
        """
        ts = datetime.now().strftime("%Y%m%d_%H%M%S_%f")
        filename = f"{label}_{confidence:.2f}_{ts}.jpg"
        filepath = self.image_dir / filename

        try:
            cv2.imwrite(str(filepath), frame, [cv2.IMWRITE_JPEG_QUALITY, 85])
            logger.debug("Saved image: %s", filepath)
        except Exception as exc:
            logger.error("Failed to save image %s: %s", filepath, exc)
            return None

        # Non-blocking size check — cleanup if over limit
        self._maybe_cleanup()
        return str(filepath)

    def folder_size_bytes(self) -> int:
        """Return current total size of the image folder in bytes."""
        total = 0
        for entry in self.image_dir.iterdir():
            if entry.is_file():
                try:
                    total += entry.stat().st_size
                except OSError:
                    pass
        return total

    def folder_size_gb(self) -> float:
        return self.folder_size_bytes() / (1024 ** 3)

    # ------------------------------------------------------------------
    # Internal
    # ------------------------------------------------------------------

    def _maybe_cleanup(self) -> None:
        """Delete oldest images until folder is under 80 % of max_bytes."""
        current = self.folder_size_bytes()
        if current <= self.max_bytes:
            return

        target = int(self.max_bytes * 0.80)
        logger.warning(
            "Image folder at %.2f GB — starting cleanup (target %.2f GB)",
            current / 1024 ** 3,
            target / 1024 ** 3,
        )

        # Sort by modification time ascending (oldest first)
        files = sorted(
            (f for f in self.image_dir.iterdir() if f.is_file()),
            key=lambda f: f.stat().st_mtime,
        )

        deleted_paths: list[str] = []
        for f in files:
            if current <= target:
                break
            try:
                size = f.stat().st_size
                if not self.observability_mode:
                    f.unlink()
                deleted_paths.append(str(f))
                current -= size
                logger.info("Cleaned up: %s", f.name)
            except OSError as exc:
                logger.warning("Could not delete %s: %s", f, exc)

        # Mark rows in DB
        if deleted_paths:
            mark_for_cleanup(
                self.db_path,
                deleted_paths,
                keep_obs=self.observability_mode,
            )
