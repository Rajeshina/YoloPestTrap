"""server/routes/status.py — /api/status"""
from __future__ import annotations

import subprocess
import time
from datetime import datetime
from pathlib import Path

import psutil
from fastapi import APIRouter

router = APIRouter()


def _find_detection_process(process_name: str):
    """Find the detection process by script name using psutil."""
    for proc in psutil.process_iter(["pid", "name", "cmdline", "create_time", "status"]):
        try:
            cmdline = proc.info["cmdline"] or []
            if any(process_name in arg for arg in cmdline):
                return proc
        except (psutil.NoSuchProcess, psutil.AccessDenied):
            pass
    return None


def _ps_check(process_name: str) -> str:
    """Fallback: run `ps aux | grep <name>` and return raw output."""
    try:
        result = subprocess.run(
            ["ps", "aux"],
            capture_output=True, text=True, timeout=3
        )
        lines = [l for l in result.stdout.splitlines() if process_name in l and "grep" not in l]
        return lines[0] if lines else ""
    except Exception:
        return ""


def build_status_response(process_name: str, image_dir: str, max_gb: float):
    proc = _find_detection_process(process_name)

    if proc:
        try:
            with proc.oneshot():
                pid = proc.pid
                status = proc.status()
                cpu = proc.cpu_percent(interval=0.2)
                mem_mb = proc.memory_info().rss / (1024 ** 2)
                create_time = datetime.fromtimestamp(proc.create_time())
                uptime_secs = int(time.time() - proc.create_time())
                uptime_str = _fmt_uptime(uptime_secs)
        except (psutil.NoSuchProcess, psutil.AccessDenied):
            proc = None

    detection_active = proc is not None
    pid = proc.pid if proc else None

    # Image folder size
    img_bytes = _folder_size(image_dir)
    img_gb = img_bytes / (1024 ** 3)

    # System metrics
    sys_cpu = psutil.cpu_percent()
    sys_ram = psutil.virtual_memory()

    return {
        "detection_active": detection_active,
        "pid": pid,
        "cpu_usage": f"{cpu:.1f}%" if detection_active else "0%",
        "memory_mb": round(mem_mb, 1) if detection_active else 0,
        "uptime": uptime_str if detection_active else "N/A",
        "ps_line": _ps_check(process_name) if detection_active else "",
        "disk": {
            "image_gb": round(img_gb, 3),
            "limit_gb": max_gb,
            "percent": min(round(img_gb / max_gb * 100, 1), 100.0),
        },
        "system": {
            "cpu_percent": sys_cpu,
            "ram_percent": sys_ram.percent,
            "ram_used_mb": round((sys_ram.total - sys_ram.available) / 1024 ** 2),
            "ram_total_mb": round(sys_ram.total / 1024 ** 2),
        },
    }


def _folder_size(path: str) -> int:
    p = Path(path)
    if not p.exists():
        return 0
    return sum(f.stat().st_size for f in p.iterdir() if f.is_file())


def _fmt_uptime(seconds: int) -> str:
    h, r = divmod(seconds, 3600)
    m, s = divmod(r, 60)
    return f"{h:02d}h {m:02d}m {s:02d}s"
