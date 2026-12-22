"""
scripts/deploy_config.py
------------------------
Shared loader for Raspberry Pi deployment/connection settings.

Resolution priority (highest to lowest):
  1. Process environment variables (PI_HOST, PI_USER, PI_PASSWORD, ...)
  2. Project-root `.env` file (git-ignored)
  3. `config/deploy.yaml` (git-ignored, backwards-compatible fallback)
"""
from __future__ import annotations

import os
import sys
from pathlib import Path

_PROJECT_ROOT = Path(__file__).resolve().parent.parent
_ENV_FILE = _PROJECT_ROOT / ".env"
_DEPLOY_YAML = _PROJECT_ROOT / "config" / "deploy.yaml"


def _parse_env_file(path: Path) -> dict[str, str]:
    values: dict[str, str] = {}
    if not path.exists():
        return values
    for raw_line in path.read_text(encoding="utf-8").splitlines():
        line = raw_line.strip()
        if not line or line.startswith("#"):
            continue
        if line.startswith("export "):
            line = line[len("export "):].strip()
        if "=" not in line:
            continue
        key, val = line.split("=", 1)
        key = key.strip()
        val = val.strip()
        if len(val) >= 2 and val[0] == val[-1] and val[0] in ("'", '"'):
            val = val[1:-1]
        if key:
            values[key] = val
    return values


def _load_yaml_fallback(path: Path) -> dict:
    if not path.exists():
        return {}
    try:
        import yaml
    except ImportError:
        return {}
    with open(path, encoding="utf-8") as f:
        return yaml.safe_load(f) or {}


def load_deploy_config(require_credentials: bool = False) -> dict:
    """Return normalized connection settings from env vars, .env, or deploy.yaml."""
    env_vals = _parse_env_file(_ENV_FILE)
    yaml_vals = _load_yaml_fallback(_DEPLOY_YAML)

    def get(env_key: str, yaml_key: str | None = None, default=None):
        if os.environ.get(env_key):
            return os.environ[env_key]
        if env_vals.get(env_key):
            return env_vals[env_key]
        if yaml_key and yaml_vals.get(yaml_key) not in (None, ""):
            return yaml_vals[yaml_key]
        return default

    host = get("PI_HOST", "host")
    user = get("PI_USER", "user")
    password = get("PI_PASSWORD", "password")
    key_path = get("PI_KEY_PATH", "key_path")
    port_raw = get("PI_SERVER_PORT", "server_port", 8085)
    port = int(port_raw)
    default_remote = f"/home/{user}/pest_trap" if user else "/home/pi/pest_trap"
    remote_path = get("PI_REMOTE_PATH", "remote_path", default_remote)
    pi_url = get("PI_URL", None) or (f"http://{host}:{port}" if host else None)

    if require_credentials and (not host or not user):
        print(
            "❌  Missing Raspberry Pi connection settings (PI_HOST / PI_USER).\n"
            "    Copy .env.example to .env (or config/deploy.yaml.example to config/deploy.yaml)\n"
            "    and fill in your Pi's details."
        )
        sys.exit(1)

    return {
        "host": host or "raspberrypi.local",
        "user": user or "pi",
        "password": password,
        "key_path": key_path,
        "remote_path": remote_path,
        "server_port": port,
        "pi_url": pi_url or f"http://raspberrypi.local:{port}",
    }


def ssh_connect(cfg: dict):
    """Open an authenticated Paramiko SSHClient using key_path or password."""
    import paramiko

    client = paramiko.SSHClient()
    client.set_missing_host_key_policy(paramiko.AutoAddPolicy())
    kwargs: dict = {
        "hostname": cfg["host"],
        "username": cfg["user"],
        "timeout": 15,
    }
    if cfg.get("key_path"):
        kwargs["key_filename"] = str(Path(cfg["key_path"]).expanduser())
    elif cfg.get("password"):
        kwargs["password"] = cfg["password"]
    client.connect(**kwargs)
    return client
