"""
scripts/deploy.py
------------------
SSH deployment tool for YoloPestTrap.

Reads credentials from config/deploy.yaml (git-ignored).
Steps:
  1. Connect via SSH
  2. Create remote directory structure
  3. Rsync source files (excludes images/, database/, logs/, train/)
  4. pip install -r requirements.txt on remote
  5. Restart services via manage.sh
  6. HTTP health-check the web server port

Usage::
    python scripts/deploy.py
    python scripts/deploy.py --dry-run      # show rsync command only
"""
from __future__ import annotations

import argparse
import subprocess
import sys
import time
from pathlib import Path

import paramiko
import yaml

# ── Paths ────────────────────────────────────────────────────
_SCRIPT_DIR   = Path(__file__).resolve().parent
_PROJECT_ROOT = _SCRIPT_DIR.parent
_DEPLOY_CFG   = _PROJECT_ROOT / "config" / "deploy.yaml"


# ── Load deploy config ────────────────────────────────────────
def load_deploy_cfg() -> dict:
    if not _DEPLOY_CFG.exists():
        print(f"❌  {_DEPLOY_CFG} not found.\nCreate it from config/deploy.yaml.example")
        sys.exit(1)
    with open(_DEPLOY_CFG) as f:
        return yaml.safe_load(f) or {}


# ── SSH helpers ───────────────────────────────────────────────
def ssh_connect(host: str, user: str, password: str | None, key_path: str | None) -> paramiko.SSHClient:
    client = paramiko.SSHClient()
    client.set_missing_host_key_policy(paramiko.AutoAddPolicy())
    kwargs: dict = dict(hostname=host, username=user, timeout=15)
    if key_path:
        kwargs["key_filename"] = str(Path(key_path).expanduser())
    elif password:
        kwargs["password"] = password
    client.connect(**kwargs)
    return client


def ssh_exec(client: paramiko.SSHClient, cmd: str, check: bool = True) -> tuple[str, str]:
    """Execute a command on the remote host and return (stdout, stderr)."""
    _in, stdout, stderr = client.exec_command(cmd, timeout=120)
    out = stdout.read().decode().strip()
    err = stderr.read().decode().strip()
    rc  = stdout.channel.recv_exit_status()
    if check and rc != 0:
        print(f"  ⚠  Command failed (rc={rc}): {cmd}")
        if err:
            print(f"     {err}")
    return out, err


# ── Rsync upload ──────────────────────────────────────────────
def rsync_upload(host: str, user: str, remote_path: str, dry_run: bool = False) -> None:
    """
    Use local rsync over SSH to push source files.
    Excludes runtime data directories to avoid overwriting production data.
    """
    excludes = [
        "--exclude=images/",
        "--exclude=database/",
        "--exclude=logs/",
        "--exclude=__pycache__/",
        "--exclude=*.pyc",
        "--exclude=.git/",
        "--exclude=.env",
        "--exclude=config/deploy.yaml",
    ]

    cmd = [
        "rsync", "-avz", "--progress",
        *excludes,
        str(_PROJECT_ROOT) + "/",
        f"{user}@{host}:{remote_path}/",
    ]

    if dry_run:
        print("  [dry-run] rsync command:")
        print("  " + " ".join(cmd))
        return

    print("  📦  Uploading files via rsync…")
    result = subprocess.run(cmd, text=True)
    if result.returncode != 0:
        print("❌  rsync failed.")
        sys.exit(1)
    print("  ✅  Files uploaded.")


# ── HTTP health check ─────────────────────────────────────────
def http_health_check(host: str, port: int, retries: int = 5) -> bool:
    """Poll /api/status until it responds or retries are exhausted."""
    import urllib.request
    url = f"http://{host}:{port}/api/status"
    for attempt in range(1, retries + 1):
        try:
            with urllib.request.urlopen(url, timeout=5) as resp:
                if resp.status == 200:
                    return True
        except Exception:
            pass
        print(f"  🔄  Waiting for web server… ({attempt}/{retries})")
        time.sleep(3)
    return False


# ── Main ──────────────────────────────────────────────────────
def deploy(dry_run: bool = False) -> None:
    cfg       = load_deploy_cfg()
    host      = cfg.get("host", "raspberrypi.local")
    user      = cfg.get("user", "pi")
    password  = cfg.get("password")
    key_path  = cfg.get("key_path")
    remote    = cfg.get("remote_path", "/home/pi/pest_trap")
    port      = cfg.get("server_port", 8000)

    print(f"\n🚀  Deploying YoloPestTrap → {user}@{host}:{remote}\n")

    # 1. Upload files
    rsync_upload(host, user, remote, dry_run=dry_run)

    if dry_run:
        print("\n[dry-run] Skipping SSH steps.")
        return

    # 2. SSH connect
    print(f"  🔌  Connecting via SSH…")
    try:
        client = ssh_connect(host, user, password, key_path)
    except Exception as exc:
        print(f"❌  SSH connection failed: {exc}")
        sys.exit(1)
    print(f"  ✅  Connected to {host}")

    # 3. Create directories
    ssh_exec(client, f"mkdir -p {remote}/{{logs,images,database,train/weights}}")

    # 4. Install Python dependencies
    print("  📦  Installing Python dependencies…")
    out, _ = ssh_exec(client, f"cd {remote} && pip install -q -r requirements.txt")
    if out:
        print(f"     {out[:200]}")

    # 5. Set permissions
    ssh_exec(client, f"chmod +x {remote}/scripts/manage.sh")

    # 6. Restart services
    print("  🔄  Restarting services…")
    out, _ = ssh_exec(client, f"cd {remote} && ./scripts/manage.sh restart all", check=False)
    print(f"     {out}")

    client.close()

    # 7. Health check
    print(f"\n  🔍  Health-checking http://{host}:{port}/api/status …")
    if http_health_check(host, port):
        print(f"\n✨  Deployment SUCCESSFUL!")
        print(f"    Dashboard → http://{host}:{port}\n")
    else:
        print(f"\n⚠️   Web server did not respond on port {port}.")
        print(f"    SSH in and check: ./scripts/manage.sh status\n")


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description="Deploy YoloPestTrap to Raspberry Pi")
    parser.add_argument("--dry-run", action="store_true", help="Show rsync command without executing SSH steps")
    args = parser.parse_args()
    deploy(dry_run=args.dry_run)
