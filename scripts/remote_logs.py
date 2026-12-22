import sys
import time
from pathlib import Path

import requests

_SCRIPT_DIR = Path(__file__).resolve().parent
if str(_SCRIPT_DIR) not in sys.path:
    sys.path.insert(0, str(_SCRIPT_DIR))

from deploy_config import load_deploy_config

_cfg = load_deploy_config(require_credentials=True)
PI_URL = _cfg["pi_url"].rstrip("/")
LAST_LINE = None


def fetch_logs():
    global LAST_LINE
    try:
        # Fetching last 20 lines
        response = requests.get(f"{PI_URL}/api/logs?lines=20", timeout=5)
        if response.status_code != 200:
            return

        lines = response.json().get("lines", [])
        if not lines:
            return

        # On first run, print everything
        if LAST_LINE is None:
            for line in lines:
                print(line)
            LAST_LINE = lines[-1]
            return

        # Only print lines that appeared after our last seen line
        try:
            idx = lines.index(LAST_LINE)
            new_lines = lines[idx + 1:]
        except ValueError:
            # Last line not in current batch, just print everything
            new_lines = lines

        for line in new_lines:
            print(line)
            if line:
                LAST_LINE = line

    except Exception:
        # Silently retry on connection issues
        pass


if __name__ == "__main__":
    print(f"📡 Streaming logs from {PI_URL}... (Ctrl+C to stop)")
    try:
        while True:
            fetch_logs()
            time.sleep(2)
    except KeyboardInterrupt:
        print("\n👋 Stopped log stream.")
