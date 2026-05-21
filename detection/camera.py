"""
detection/camera.py
--------------------
Picamera2 wrapper with health monitoring, reconnect loop, and graceful
shutdown on SIGTERM.  Yields frames as BGR numpy arrays.
"""
from __future__ import annotations

import logging
import time
from typing import Generator, Optional

import numpy as np

logger = logging.getLogger(__name__)

# Picamera2 is only available on the Pi — guard import so the rest of the
# codebase (tests, deploy machine) can still import without crashing.
try:
    from picamera2 import Picamera2
    from libcamera import Transform
    _PICAMERA_AVAILABLE = True
except ImportError:
    _PICAMERA_AVAILABLE = False
    logger.warning("picamera2 not available — camera will run in SIMULATION mode.")


class CameraError(RuntimeError):
    """Raised when the camera cannot be initialised or has disconnected."""


class Camera:
    """
    Wrapper around Picamera2 (or a synthetic frame generator for dev/test).

    Usage::

        cam = Camera(cfg.camera)
        for frame in cam.stream():
            process(frame)   # frame is H×W×3 BGR ndarray
    """

    def __init__(self, cfg) -> None:
        self._cfg = cfg
        self._picam: Optional[object] = None

    # ------------------------------------------------------------------
    # Public API
    # ------------------------------------------------------------------

    def stream(self) -> Generator[np.ndarray, None, None]:
        """
        Infinite generator of BGR frames.  Automatically reconnects on failure.
        Raises CameraError only when max_reconnect_attempts is exceeded.
        """
        attempts = 0
        max_attempts = self._cfg.max_reconnect_attempts  # 0 = infinite

        while True:
            try:
                self._start()
                attempts = 0  # reset on successful start
                logger.info("Camera streaming started.")
                yield from self._capture_loop()

            except Exception as exc:
                logger.error("Camera error: %s", exc)
                self._stop()
                attempts += 1
                if max_attempts and attempts >= max_attempts:
                    raise CameraError(
                        f"Camera failed {attempts} times — giving up."
                    ) from exc
                logger.info(
                    "Reconnecting in %ds (attempt %d)...",
                    self._cfg.reconnect_delay,
                    attempts,
                )
                time.sleep(self._cfg.reconnect_delay)

    def stop(self) -> None:
        """Explicit shutdown — call on SIGTERM."""
        self._stop()

    def update_fps(self) -> None:
        """
        Dynamically adjust camera frame rate on the fly if supported by the hardware.
        """
        if not _PICAMERA_AVAILABLE or self._picam is None:
            return

        try:
            if hasattr(self._picam, "set_controls"):
                self._picam.set_controls({"FrameRate": float(self._cfg.fps)})
                logger.info("Camera FPS adjusted on the fly to %d", self._cfg.fps)
            else:
                logger.info("Camera object does not support set_controls. FPS update requires service restart.")
        except Exception as e:
            logger.warning("Could not adjust camera FPS dynamically: %s", e)

    # ------------------------------------------------------------------
    # Internal
    # ------------------------------------------------------------------

    def _start(self) -> None:
        if not _PICAMERA_AVAILABLE:
            return  # simulation mode — no hardware needed

        if self._picam is not None:
            self._stop()

        self._picam = Picamera2()
        config = self._picam.create_video_configuration(
            main={
                "size": (self._cfg.width, self._cfg.height),
                "format": "BGR888",
            },
            transform=Transform(rotation=self._cfg.rotation),
            controls={
                "FrameRate": float(self._cfg.fps),
            },
        )
        self._picam.configure(config)
        self._picam.start()
        time.sleep(0.5)  # warm-up

    def _stop(self) -> None:
        if self._picam is not None:
            try:
                self._picam.stop()
                self._picam.close()
            except Exception:
                pass
            self._picam = None

    def _capture_loop(self) -> Generator[np.ndarray, None, None]:
        """Yield frames from the real camera or from the synthetic generator."""
        if not _PICAMERA_AVAILABLE:
            yield from self._synthetic_frames()
            return

        while True:
            frame = self._picam.capture_array()
            if frame is None:
                raise CameraError("capture_array() returned None — camera disconnected?")
            yield frame

    @staticmethod
    def _synthetic_frames() -> Generator[np.ndarray, None, None]:
        """Yield grey noise frames at ~10 FPS for testing without hardware."""
        logger.info("Synthetic camera: generating noise frames.")
        while True:
            frame = np.random.randint(0, 255, (640, 640, 3), dtype=np.uint8)
            time.sleep(0.1)
            yield frame
