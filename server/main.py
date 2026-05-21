"""
server/main.py
---------------
FastAPI application for the YoloPestTrap monitoring dashboard.

Runs independently from the detection engine.  Never writes to the DB.
Start via:
    python -m server.main
Or via systemd (see systemd/pest-trap-server.service).
"""
from __future__ import annotations

import subprocess
import sys
from pathlib import Path

# Allow running from project root
_PROJECT_ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(_PROJECT_ROOT))

from fastapi import FastAPI, HTTPException, Query, UploadFile, File
from fastapi.responses import FileResponse, HTMLResponse
from fastapi.staticfiles import StaticFiles
from pydantic import BaseModel, Field
import shutil
import os

from config.config_loader import get_config, reload_config_in_place
from server.db_reader import get_recent, get_summary
from server.routes.status import build_status_response

cfg = get_config()

app = FastAPI(
    title="YoloPestTrap Monitor",
    description="Lightweight monitoring dashboard for the pest detection engine.",
    version="1.0.0",
    docs_url="/docs",
)

# ---------------------------------------------------------------------------
# Static files
# ---------------------------------------------------------------------------
_STATIC = Path(__file__).parent / "static"
app.mount("/static", StaticFiles(directory=str(_STATIC)), name="static")


# ---------------------------------------------------------------------------
# Dashboard root
# ---------------------------------------------------------------------------

@app.get("/", response_class=HTMLResponse, include_in_schema=False)
async def dashboard():
    return (_STATIC / "index.html").read_text()


# ---------------------------------------------------------------------------
# API — Status
# ---------------------------------------------------------------------------

@app.get("/api/status", tags=["monitoring"])
async def api_status():
    """
    Returns detection process status, CPU/RAM usage, disk usage for images.
    Uses `psutil` + `ps` fallback — zero impact on the detection process.
    """
    return build_status_response(
        process_name=cfg.detection_process_name,
        image_dir=cfg.storage.image_dir,
        max_gb=cfg.storage.max_image_gb,
    )


# ---------------------------------------------------------------------------
# API — Stats
# ---------------------------------------------------------------------------

@app.get("/api/stats", tags=["data"])
async def api_stats():
    """Total detections, per-label counts, today's count, hourly trend."""
    return get_summary(cfg.storage.db_path, bad_bugs=cfg.inference.bad_bugs)


@app.get("/api/detections", tags=["data"])
async def api_detections(limit: int = 5):
    """Return the last 5 detection records from the DB."""
    return get_recent(cfg.storage.db_path, limit)


@app.get("/api/recent", tags=["data"])
async def api_recent(limit: int = Query(default=5, ge=1, le=200)):
    """Most recent 5 detection records."""
    return {"detections": get_recent(cfg.storage.db_path, limit=limit)}


# ---------------------------------------------------------------------------
# API — Logs
# ---------------------------------------------------------------------------

@app.get("/api/logs", tags=["debugging"])
async def api_logs(lines: int = Query(default=cfg.server.default_log_lines, ge=10, le=500)):
    """
    Return the last N lines from detection.log.
    """
    log_file = Path(cfg.storage.log_dir) / "detection.log"
    if not log_file.exists():
        return {"lines": [], "warning": "Log file not found yet."}
    try:
        result = subprocess.run(
            ["tail", "-n", str(lines), str(log_file)],
            capture_output=True, text=True, timeout=3,
        )
        return {"lines": result.stdout.splitlines()}
    except Exception as exc:
        return {"lines": [], "error": str(exc)}


# ---------------------------------------------------------------------------
# API — Images
# ---------------------------------------------------------------------------

@app.get("/api/images", tags=["data"])
async def api_image_list(limit: int = Query(default=30, ge=1, le=200)):
    """List the most recent image filenames in the images folder."""
    img_dir = Path(cfg.storage.image_dir)
    if not img_dir.exists():
        return {"images": []}
    files = sorted(
        [f.name for f in img_dir.iterdir() if f.is_file() and f.suffix.lower() in {".jpg", ".jpeg", ".png"}],
        reverse=True,
    )[:limit]
    return {"images": files}


@app.get("/api/images/{filename}", tags=["data"])
async def api_image_file(filename: str):
    """Serve a single detection image by filename."""
    # Security: reject any path traversal attempts
    if "/" in filename or "\\" in filename or ".." in filename:
        raise HTTPException(status_code=400, detail="Invalid filename.")
    img_path = Path(cfg.storage.image_dir) / filename
    if not img_path.exists():
        raise HTTPException(status_code=404, detail="Image not found.")
    return FileResponse(str(img_path))


# ---------------------------------------------------------------------------
# API — System Configuration
# ---------------------------------------------------------------------------

class ConfigUpdateSchema(BaseModel):
    fps: int = Field(..., ge=1, le=60, description="Camera frames per second")
    check_interval_seconds: float = Field(..., ge=0.1, le=3600.0, description="YOLO check cooldown in seconds")
    motion_sensitivity: int = Field(..., ge=10, le=100000, description="Motion sensitivity (number of pixels changed)")
    confidence_threshold: float = Field(..., ge=0.01, le=1.0, description="YOLO confidence threshold")


@app.get("/api/config", tags=["configuration"])
async def get_config_api():
    """Get the current adjustable configuration parameters."""
    return {
        "fps": cfg.camera.fps,
        "check_interval_seconds": cfg.inference.check_interval_seconds,
        "motion_sensitivity": cfg.inference.motion_sensitivity,
        "confidence_threshold": cfg.inference.confidence_threshold,
    }


@app.post("/api/config", tags=["configuration"])
async def update_config_api(payload: ConfigUpdateSchema):
    """
    Update configuration parameters dynamically.
    Writes changes back to config.yaml and reloads the server configuration in-place.
    """
    config_path = _PROJECT_ROOT / "config" / "config.yaml"
    if not config_path.exists():
        raise HTTPException(status_code=404, detail="config.yaml file not found.")

    try:
        # Load raw yaml to preserve non-adjustable settings
        import yaml
        with open(config_path, "r") as f:
            raw = yaml.safe_load(f) or {}

        # Update structures
        if "camera" not in raw:
            raw["camera"] = {}
        raw["camera"]["fps"] = payload.fps

        if "inference" not in raw:
            raw["inference"] = {}
        raw["inference"]["check_interval_seconds"] = payload.check_interval_seconds
        raw["inference"]["motion_sensitivity"] = payload.motion_sensitivity
        raw["inference"]["confidence_threshold"] = payload.confidence_threshold

        # Write back to config.yaml
        with open(config_path, "w") as f:
            yaml.safe_dump(raw, f, default_flow_style=False, sort_keys=False)

        # Reload in-place for the current process
        reload_config_in_place()

        return {
            "status": "success",
            "message": "Configuration updated successfully. Settings will reload automatically.",
            "config": {
                "fps": cfg.camera.fps,
                "check_interval_seconds": cfg.inference.check_interval_seconds,
                "motion_sensitivity": cfg.inference.motion_sensitivity,
                "confidence_threshold": cfg.inference.confidence_threshold,
            }
        }
    except Exception as e:
        raise HTTPException(status_code=500, detail=f"Failed to update config: {str(e)}")


# ---------------------------------------------------------------------------
# API — Model Configuration
# ---------------------------------------------------------------------------

@app.get("/api/model/info", tags=["configuration"])
async def get_model_info():
    """Get metadata about the currently loaded YOLO model."""
    model_path = cfg.inference.abs_model_path
    if not model_path.exists():
        return {
            "exists": False,
            "filename": model_path.name,
            "size_mb": 0.0,
            "modified": "Never"
        }
    
    stat = model_path.stat()
    size_mb = stat.st_size / (1024 * 1024)
    import datetime
    modified_time = datetime.datetime.fromtimestamp(stat.st_mtime).strftime("%Y-%m-%d %H:%M:%S")
    
    return {
        "exists": True,
        "filename": model_path.name,
        "size_mb": round(size_mb, 2),
        "modified": modified_time
    }


@app.post("/api/model/upload", tags=["configuration"])
async def upload_model(file: UploadFile = File(...)):
    """
    Upload a new YOLO model (.pt) file.
    Saves it atomically to the configured model path.
    """
    if not file.filename.endswith(".pt"):
        raise HTTPException(status_code=400, detail="Only PyTorch model files (.pt) are supported.")
    
    model_path = cfg.inference.abs_model_path
    model_path.parent.mkdir(parents=True, exist_ok=True)
    
    tmp_path = model_path.with_suffix(".pt.tmp")
    
    try:
        # Write to a temporary file first (atomic write)
        with tmp_path.open("wb") as buffer:
            shutil.copyfileobj(file.file, buffer)
        
        # Verify the file is not empty
        if tmp_path.stat().st_size == 0:
            raise HTTPException(status_code=400, detail="Uploaded file is empty.")
            
        # Atomically rename to best.pt
        os.replace(tmp_path, model_path)
        
        # Remove any cached ONNX model to avoid mismatch
        onnx_path = model_path.with_suffix(".onnx")
        if onnx_path.exists():
            try:
                os.remove(onnx_path)
            except Exception:
                pass
                
        return {"status": "success", "message": "Model uploaded successfully. The detection engine will hot-reload it within 2 seconds."}
    
    except HTTPException:
        if tmp_path.exists():
            os.remove(tmp_path)
        raise
    except Exception as exc:
        if tmp_path.exists():
            os.remove(tmp_path)
        raise HTTPException(status_code=500, detail=f"Failed to save model: {str(exc)}")


# ---------------------------------------------------------------------------
# Entrypoint
# ---------------------------------------------------------------------------

if __name__ == "__main__":
    import uvicorn
    uvicorn.run(
        "server.main:app",
        host=cfg.server.host,
        port=cfg.server.port,
        reload=False,
        log_level="warning",   # keep server logs minimal
    )
