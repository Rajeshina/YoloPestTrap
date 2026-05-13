import requests
import time
import sys

# Load config to get Pi address and port
PI_URL = "http://raspberrypi.local:8085" # Updated to your latest config
LAST_LINE = None

def fetch_logs():
    global LAST_LINE
    try:
        # Fetching last 20 lines
        response = requests.get(f"{PI_URL}/api/logs?lines=20", timeout=5)
        if response.status_code != 200:
            return
            
        lines = response.json().get("lines", [])
        if not lines: return

        # On first run, print everything
        if LAST_LINE is None:
            for line in lines:
                print(line)
            LAST_LINE = lines[-1]
            return

        # Only print lines that appeared after our last seen line
        try:
            idx = lines.index(LAST_LINE)
            new_lines = lines[idx+1:]
        except ValueError:
            # Last line not in current batch, just print everything
            new_lines = lines

        for line in new_lines:
            print(line)
            if line: LAST_LINE = line
            
    except Exception as e:
        # Silently retry on connection issues
        pass

print(f"📡 Streaming logs from {PI_URL}... (Ctrl+C to stop)")
try:
    while True:
        fetch_logs()
        time.sleep(2)
except KeyboardInterrupt:
    print("\n👋 Stopped log stream.")
