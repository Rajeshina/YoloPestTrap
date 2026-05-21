"""
config/config_loader.py
-----------------------
Typed configuration loader. Reads config/config.yaml relative to the
project root and exposes flat dataclass instances for each subsystem.
"""
from __future__ import annotations

import os
from dataclasses import dataclass, field
from pathlib import Path
from typing import List

import yaml

# Project root is two levels up from this file: config/ -> project root
_PROJECT_ROOT = Path(__file__).resolve().parent.parent


# ---------------------------------------------------------------------------
# Dataclasses — one per config section
# ---------------------------------------------------------------------------

@dataclass
class CameraConfig:
    width: int = 1280
    height: int = 1280
    zoom: float = 1.0
    fps: int = 10
    rotation: int = 0
    awb_mode: str = "auto"
    reconnect_delay: int = 5
    max_reconnect_attempts: int = 0


@dataclass
class InferenceConfig:
    model_path: str = "train/weights/best.pt"
    confidence_threshold: float = 0.60
    iou_threshold: float = 0.45
    class_labels: List[str] = field(default_factory=lambda: ["good", "bad"])
    check_interval_seconds: float = 5.0
    motion_sensitivity: int = 500
    use_gpu: bool = False
    bad_bugs: List[str] = field(default_factory=lambda: ["Aphids", "Tree borer", "White fly", "bad"])
    led_pin: int = 23
    led_glow_duration_seconds: float = 3.0

    @property
    def abs_model_path(self) -> Path:
        """Resolve model path relative to project root if not absolute."""
        p = Path(self.model_path)
        if p.is_absolute():
            return p
        return _PROJECT_ROOT / p


@dataclass
class StorageConfig:
    base_dir: str = "/home/pi/pest_trap"
    image_dir: str = "/home/pi/pest_trap/images"
    db_path: str = "/home/pi/pest_trap/database/pest_trap.db"
    log_dir: str = "/home/pi/pest_trap/logs"
    max_image_gb: float = 5.0
    observability_mode: bool = False


@dataclass
class ServerConfig:
    host: str = "0.0.0.0"
    port: int = 8000
    default_log_lines: int = 100


@dataclass
class AppConfig:
    camera: CameraConfig = field(default_factory=CameraConfig)
    inference: InferenceConfig = field(default_factory=InferenceConfig)
    storage: StorageConfig = field(default_factory=StorageConfig)
    server: ServerConfig = field(default_factory=ServerConfig)
    detection_process_name: str = "detection_main.py"


# ---------------------------------------------------------------------------
# Loader
# ---------------------------------------------------------------------------

def load_config(config_path: str | None = None) -> AppConfig:
    """
    Load and validate config.yaml.  Falls back to defaults if a key is missing.

    Args:
        config_path: Explicit path to config.yaml.  Defaults to
                     <project_root>/config/config.yaml.
    """
    if config_path is None:
        config_path = str(_PROJECT_ROOT / "config" / "config.yaml")

    if not os.path.exists(config_path):
        raise FileNotFoundError(
            f"Config file not found: {config_path}. "
            "Copy config/config.yaml.example and edit it."
        )

    with open(config_path, "r") as f:
        raw = yaml.safe_load(f) or {}

    camera = CameraConfig(**raw.get("camera", {}))
    inference = InferenceConfig(**raw.get("inference", {}))
    
    storage_raw = raw.get("storage", {})
    import sys
    if sys.platform == "darwin":
        for key in ["base_dir", "image_dir", "db_path", "log_dir"]:
            val = storage_raw.get(key)
            if val and val.startswith("/home/"):
                parts = val.split("/home/", 1)[1].split("/", 1)
                suffix = parts[1] if len(parts) > 1 else parts[0]
                storage_raw[key] = str(_PROJECT_ROOT / suffix)

    storage = StorageConfig(**storage_raw)
    server = ServerConfig(**raw.get("server", {}))

    return AppConfig(
        camera=camera,
        inference=inference,
        storage=storage,
        server=server,
        detection_process_name=raw.get("detection_process_name", "detection_main.py"),
    )


# Convenience singleton — imported by other modules
_config: AppConfig | None = None


def get_config() -> AppConfig:
    """Return the singleton config, loading it on first call."""
    global _config
    if _config is None:
        _config = load_config()
    return _config


def reload_config_in_place() -> AppConfig:
    """
    Reload config.yaml and update the properties of the global singleton
    _config in-place. This updates all other modules holding references
    to the config without breaking their references.
    """
    global _config
    if _config is None:
        return get_config()

    try:
        new_cfg = load_config()
        # Copy camera fields
        for field_name in _config.camera.__dataclass_fields__:
            setattr(_config.camera, field_name, getattr(new_cfg.camera, field_name))
        # Copy inference fields
        for field_name in _config.inference.__dataclass_fields__:
            setattr(_config.inference, field_name, getattr(new_cfg.inference, field_name))
        # Copy storage fields
        for field_name in _config.storage.__dataclass_fields__:
            setattr(_config.storage, field_name, getattr(new_cfg.storage, field_name))
        # Copy server fields
        for field_name in _config.server.__dataclass_fields__:
            setattr(_config.server, field_name, getattr(new_cfg.server, field_name))
            
        # Copy root fields
        _config.detection_process_name = new_cfg.detection_process_name
        
    except Exception as e:
        import logging
        logging.getLogger("config_loader").error("Failed to reload configuration file in-place: %s", e)
        
    return _config
