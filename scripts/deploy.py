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
import os
import sys
import time
from pathlib import Path

try:
    import paramiko
except ImportError:
    import subprocess
    project_root = Path(__file__).resolve().parent.parent
    venv_python = project_root / "venv" / "bin" / "python3"
    if not venv_python.exists():
        venv_python = project_root / "venv" / "bin" / "python"
    if venv_python.exists() and sys.executable != str(venv_python):
        if os.environ.get("_DEPLOY_NO_REEXEC") != "1":
            env = os.environ.copy()
            env["_DEPLOY_NO_REEXEC"] = "1"
            sys.exit(subprocess.call([str(venv_python), __file__] + sys.argv[1:], env=env))
    print("❌  paramiko not found. Please set up the local environment first by running:")
    print("    ./scripts/setup_local.sh")
    sys.exit(1)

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


def ssh_exec(client: paramiko.SSHClient, cmd: str, check: bool = True, timeout: int = 120) -> tuple[str, str]:
    """Execute a command on the remote host and stream output to local terminal in real-time."""
    _in, stdout, stderr = client.exec_command(cmd, timeout=timeout)
    
    out_lines = []
    err_lines = []

    # Stream stdout
    while not stdout.channel.exit_status_ready():
        if stdout.channel.recv_ready():
            line = stdout.readline()
            if line:
                print(f"       {line.strip()}")
                out_lines.append(line)
        
        if stderr.channel.recv_stderr_ready():
            line = stderr.readline()
            if line:
                print(f"  ⚠    {line.strip()}")
                err_lines.append(line)
        
        time.sleep(0.01)

    # Final check for any remaining output
    for line in stdout:
        print(f"       {line.strip()}")
        out_lines.append(line)
    for line in stderr:
        print(f"  ⚠    {line.strip()}")
        err_lines.append(line)

    rc = stdout.channel.recv_exit_status()
    out = "".join(out_lines).strip()
    err = "".join(err_lines).strip()

    if check and rc != 0:
        print(f"  ❌  Command failed (rc={rc}): {cmd}")
    return out, err


# ── SFTP upload ──────────────────────────────────────────────
def sftp_upload(ssh_client: paramiko.SSHClient, remote_path: str) -> None:
    """
    Uploads only changed source files using SFTP.
    Checks size and mtime before transfer.
    """
    sftp = ssh_client.open_sftp()
    
    excludes = {
        "images", "database", "logs", "__pycache__", ".git", 
        ".env", "config/deploy.yaml", "venv", ".DS_Store"
    }

    print("  📦  Syncing files via SFTP (smart mode)...")
    
    def recursive_upload(local_dir, remote_dir):
        for item in os.listdir(local_dir):
            if item in excludes:
                continue
            
            local_item = os.path.join(local_dir, item)
            remote_item = os.path.join(remote_dir, item).replace("\\", "/")
            
            if os.path.isdir(local_item):
                try:
                    sftp.mkdir(remote_item)
                except IOError:
                    pass # Already exists
                recursive_upload(local_item, remote_item)
            else:
                # Get local stats
                local_stat = os.stat(local_item)
                local_size = local_stat.st_size
                local_mtime = int(local_stat.st_mtime)

                # Get remote stats if file exists
                try:
                    remote_stat = sftp.stat(remote_item)
                    if remote_stat.st_size == local_size and int(remote_stat.st_mtime) >= local_mtime:
                        continue # Skip - file is same or newer
                except IOError:
                    pass # File missing, upload it

                print(f"     ↑ {item}")
                sftp.put(local_item, remote_item)
                # Sync mtime so next check works
                sftp.utime(remote_item, (local_mtime, local_mtime))

    recursive_upload(str(_PROJECT_ROOT), remote_path)
    sftp.close()
    print("  ✅  Sync complete.")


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
def deploy(dry_run: bool = False, clean: bool = False) -> None:
    cfg       = load_deploy_cfg()
    host      = cfg.get("host", "raspberrypi.local")
    user      = cfg.get("user", "pi")
    password  = cfg.get("password")
    key_path  = cfg.get("key_path")
    remote    = cfg.get("remote_path", "/home/admin/pest_trap")
    port      = cfg.get("server_port", 8085)

    print(f"\n🚀  Deploying YoloPestTrap → {user}@{host}:{remote}\n")

    if dry_run:
        print("  [dry-run] Would connect to SSH and upload files via SFTP.")
        return

    # 1. SSH connect
    print(f"  🔌  Connecting via SSH...")
    try:
        client = ssh_connect(host, user, password, key_path)
    except Exception as exc:
        print(f"❌  SSH connection failed: {exc}")
        sys.exit(1)
    print(f"  ✅  Connected to {host}")

    # 2. Create directories
    ssh_exec(client, f"mkdir -p {remote}/{{logs,images,database,train/weights}}")

    # 3. Upload files via SFTP (uses the same connection/password)
    sftp_upload(client, remote)

    # 4. Install System & Python dependencies
    print("  📦  Ensuring system dependencies (libcap-dev, ufw)...")
    sudo_cmd = f"echo {password} | sudo -S apt-get install -y -q libcap-dev ufw && echo {password} | sudo -S ufw allow {port}/tcp"
    ssh_exec(client, sudo_cmd)

    if clean:
        print("  🧹  Cleaning existing virtual environment...")
        ssh_exec(client, f"rm -rf {remote}/venv")

    print("  📦  Checking virtual environment on Pi...")
    # Create venv with --system-site-packages so it inherits picamera2 from the OS
    venv_cmd = f"[ -f {remote}/venv/bin/python3 ] || python3 -m venv --system-site-packages {remote}/venv"
    ssh_exec(client, venv_cmd)
    
    print("  📦  Syncing Python dependencies (pip)...")
    pip_bin = f"{remote}/venv/bin/pip"
    # Pip is smart—it will skip already-installed packages in seconds
    pip_cmd = f"{pip_bin} install -r {remote}/requirements.txt"
    out, err = ssh_exec(client, pip_cmd, timeout=600)
    if err:
        print(f"     {err[:500]}")

    # 5. Set permissions
    ssh_exec(client, f"chmod +x {remote}/scripts/manage.sh")

    # 6. Stop existing nohup/manage.sh processes to avoid duplicate camera access
    print("  🧹  Stopping any non-systemd processes via manage.sh...")
    ssh_exec(client, f"cd {remote} && ./scripts/manage.sh stop all", check=False)

    # 7. Update, enable & restart Systemd services
    print("  🔄  Updating, enabling & restarting Systemd services...")
    systemd_cmd = (
        f"echo {password} | sudo -S cp {remote}/systemd/*.service /etc/systemd/system/ && "
        f"echo {password} | sudo -S systemctl daemon-reload && "
        f"echo {password} | sudo -S systemctl enable pest-trap-detection pest-trap-server && "
        f"echo {password} | sudo -S systemctl restart pest-trap-detection pest-trap-server"
    )
    out_sys, err_sys = ssh_exec(client, systemd_cmd)
    if out_sys:
        print(f"     {out_sys}")
    if err_sys:
        print(f"  ⚠  {err_sys[:500]}")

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
    parser.add_argument("--clean", action="store_true", help="Force recreate the virtual environment on Pi")
    args = parser.parse_args()
    deploy(dry_run=args.dry_run, clean=args.clean)
