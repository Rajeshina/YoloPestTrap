"""
detection/inferencer.py
------------------------
YOLOv8 nano inference wrapper.  Loads the model once and exposes a
single `infer(frame)` method that returns a list of DetectionResult.

Model weights are loaded from train/weights/best.pt (configured via
config.yaml → inference.model_path).
"""
from __future__ import annotations

import logging
from dataclasses import dataclass
from pathlib import Path
from typing import List, Optional

import cv2
import numpy as np

logger = logging.getLogger(__name__)

try:
    from ultralytics import YOLO
    _YOLO_AVAILABLE = True
except ImportError:
    _YOLO_AVAILABLE = False
    logger.warning("ultralytics not available — inferencer will use SIMULATION mode.")


@dataclass
class DetectionResult:
    label: str
    confidence: float
    bbox: tuple[int, int, int, int]   # x1, y1, x2, y2
    cropped: Optional[np.ndarray]     # BGR crop of the detected region


class Inferencer:
    """
    Wraps a YOLOv8 nano model.

    Usage::

        inf = Inferencer(cfg.inference)
        for frame in camera.stream():
            results = inf.infer(frame)
            for r in results:
                print(r.label, r.confidence)
    """

    def __init__(self, cfg) -> None:
        self._cfg = cfg
        self._model = None
        self._frame_counter = 0
        self._load_model()

    # ------------------------------------------------------------------
    # Public API
    # ------------------------------------------------------------------

    def infer(self, frame: np.ndarray) -> List[DetectionResult]:
        """
        Run inference on a BGR frame. 
        Returns an empty list when no objects detected.
        """
        if not _YOLO_AVAILABLE or self._model is None:
            return self._simulate()

        try:
            results = self._model.predict(
                source=frame,
                conf=self._cfg.confidence_threshold,
                iou=self._cfg.iou_threshold,
                verbose=False,
                device="cpu",
            )
        except Exception as exc:
            logger.error("YOLO inference error: %s", exc)
            return []

        return self._parse_results(frame, results)

    # ------------------------------------------------------------------
    # Internal
    # ------------------------------------------------------------------

    def _load_model(self) -> None:
        if not _YOLO_AVAILABLE:
            logger.info("Skipping model load — ultralytics not installed.")
            return

        model_path = self._cfg.abs_model_path
        if not model_path.exists():
            logger.error(
                "Model not found at %s. "
                "Run `yolo train` first or check config.yaml → inference.model_path.",
                model_path,
            )
            return

        logger.info("Loading YOLOv8 model from %s", model_path)
        self._model = YOLO(str(model_path))
        self._last_loaded_mtime = model_path.stat().st_mtime
        logger.info("Model loaded successfully. mtime: %s", self._last_loaded_mtime)

    def check_for_reload(self) -> None:
        if not _YOLO_AVAILABLE:
            return
        model_path = self._cfg.abs_model_path
        if not model_path.exists():
            return
        try:
            current_mtime = model_path.stat().st_mtime
            if not hasattr(self, "_last_loaded_mtime") or current_mtime > self._last_loaded_mtime:
                logger.info("YOLO model file change detected (new mtime: %s). Reloading model...", current_mtime)
                self._load_model()
        except Exception as e:
            logger.error("Error during YOLO model reload check: %s", e)

    def _parse_results(self, frame: np.ndarray, results) -> List[DetectionResult]:
        detections: List[DetectionResult] = []

        for result in results:
            if result.boxes is None:
                continue
            for box in result.boxes:
                cls_id = int(box.cls[0])
                conf = float(box.conf[0])
                x1, y1, x2, y2 = map(int, box.xyxy[0].tolist())

                # Map class index to label
                labels = self._cfg.class_labels
                label = labels[cls_id] if cls_id < len(labels) else f"OBJ_{cls_id}"

                # Draw on a copy of the crop so we don't ruin the original frame
                crop = frame[max(0, y1):y2, max(0, x1):x2].copy()
                if crop.size > 0:
                    # Draw a bright green box and label on the crop
                    color = (0, 255, 0) if "good" in label.lower() else (0, 0, 255)
                    if "motion" in label.lower() or "obj" in label.lower():
                        color = (255, 255, 0) # Yellow for others
                    
                    cv2.rectangle(crop, (0, 0), (crop.shape[1]-1, crop.shape[0]-1), color, 2)
                    cv2.putText(crop, f"{label} {conf:.2f}", (5, 20), 
                                cv2.FONT_HERSHEY_SIMPLEX, 0.5, color, 2)
                else:
                    crop = frame # fallback

                detections.append(
                    DetectionResult(
                        label=label,
                        confidence=conf,
                        bbox=(x1, y1, x2, y2),
                        cropped=crop,
                    )
                )

        return detections

    @staticmethod
    def draw_predictions(frame: np.ndarray, detections: List[DetectionResult]) -> np.ndarray:
        """
        Draw bounding boxes and labels for all detections on a copy of the frame.
        """
        annotated = frame.copy()
        for det in detections:
            x1, y1, x2, y2 = det.bbox
            label = det.label
            conf = det.confidence
            
            # Color based on good/bad bug (default is green, red for bad pests)
            # Since all labels in config.yaml under class_labels are bad bugs, we can check or use class label matching.
            # But let's check label matching or just fallback to checking 'good' or 'bad' or default to red.
            # In our config.yaml, "Lady bird beetle" is a good insect, but wait, the config said:
            # "all names under class_labels are bad bugs" except maybe some. Actually:
            # In config.yaml:
            #   bad_bugs:
            #     - Aphids
            #     - Bee
            #     - Hover fly
            #     - Lady bird beetle
            #     - Liwssii
            #     - Tree borer
            #     - White fly
            # Yes, the config considers all class labels as bad bugs in the setup.
            # Let's just make 'good' green, and other detections red, or keep the same coloring rule as crop.
            color = (0, 255, 0) if "good" in label.lower() else (0, 0, 255)
            if "motion" in label.lower() or "obj" in label.lower():
                color = (255, 255, 0) # Yellow for others
                
            # Draw rectangle with a thicker line (3px) for visibility on high-res frame
            cv2.rectangle(annotated, (x1, y1), (x2, y2), color, 3)
            
            # Draw label background card and text
            text = f"{label} {conf:.2f}"
            font = cv2.FONT_HERSHEY_SIMPLEX
            font_scale = 0.8
            thickness = 2
            
            # Get text size
            (text_w, text_h), baseline = cv2.getTextSize(text, font, font_scale, thickness)
            
            # Bound coordinates to avoid drawing outside the image
            h, w = annotated.shape[:2]
            text_x = max(0, min(x1, w - text_w - 10))
            text_y = max(text_h + 10, min(y1, h - baseline - 10))
            
            # Draw background box
            cv2.rectangle(
                annotated, 
                (text_x, text_y - text_h - 8), 
                (text_x + text_w + 10, text_y + baseline - 4), 
                color, 
                cv2.FILLED
            )
            
            # Draw text on top
            cv2.putText(annotated, text, (text_x + 5, text_y - 4), font, font_scale, (255, 255, 255), thickness)
            
        return annotated

    @staticmethod
    def _simulate() -> List[DetectionResult]:
        """Return a random fake detection for off-Pi testing."""
        import random
        if random.random() < 0.3:  # 30 % chance of a detection
            label = random.choice(["good", "bad"])
            conf = random.uniform(0.65, 0.98)
            fake_frame = np.zeros((100, 100, 3), dtype=np.uint8)
            return [DetectionResult(label=label, confidence=conf, bbox=(0, 0, 100, 100), cropped=fake_frame)]
        return []
