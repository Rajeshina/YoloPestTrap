import shlex
import sys
from pathlib import Path

_SCRIPT_DIR = Path(__file__).resolve().parent
if str(_SCRIPT_DIR) not in sys.path:
    sys.path.insert(0, str(_SCRIPT_DIR))

from deploy_config import load_deploy_config, ssh_connect


def _sudo_cmd(command: str, password: str | None) -> str:
    if password:
        return f"echo {shlex.quote(password)} | sudo -S {command}"
    return f"sudo -n {command}"


def main():
    cfg = load_deploy_config(require_credentials=True)
    remote = cfg["remote_path"].rstrip("/")
    password = cfg.get("password")

    try:
        client = ssh_connect(cfg)
    except Exception as e:
        print(f"Failed to connect: {e}")
        return

    # Write python code to benchmark directly on the Pi
    benchmark_code = f"""
import time
import cv2
import yaml
from picamera2 import Picamera2
from libcamera import Transform
from ultralytics import YOLO

with open('{remote}/config/config.yaml') as f:
    cfg = yaml.safe_load(f)

print('Initializing Picamera2...')
picam = Picamera2()
config = picam.create_video_configuration(
    main={{'size': (cfg['camera']['width'], cfg['camera']['height']), 'format': 'BGR888'}},
    transform=Transform(rotation=cfg['camera']['rotation']),
    controls={{'FrameRate': float(cfg['camera']['fps'])}}
)
picam.configure(config)
picam.start()
time.sleep(1.0)

print('Loading YOLOv8 model...')
model = YOLO('{remote}/train/best.pt')

print('Running benchmark for 5 frames...')
for i in range(5):
    t0 = time.time()
    frame = picam.capture_array()
    t1 = time.time()

    t_res_0 = time.time()
    resized = cv2.resize(frame, (640, 640))
    t_res_1 = time.time()

    # Original frame inference
    t_inf_orig_0 = time.time()
    _ = model.predict(source=frame, conf=0.6, verbose=False, device='cpu')
    t_inf_orig_1 = time.time()

    # Resized frame inference
    t_inf_res_0 = time.time()
    _ = model.predict(source=resized, conf=0.6, verbose=False, device='cpu')
    t_inf_res_1 = time.time()

    print(f'Frame {{i}}:')
    print(f'  Capture:  {{(t1-t0)*1000:.1f}}ms')
    print(f'  Resize:   {{(t_res_1-t_res_0)*1000:.1f}}ms')
    print(f'  Inf Orig: {{(t_inf_orig_1-t_inf_orig_0)*1000:.1f}}ms')
    print(f'  Inf Res:  {{(t_inf_res_1-t_inf_res_0)*1000:.1f}}ms')

picam.stop()
picam.close()
"""

    sftp = client.open_sftp()
    with sftp.file(f"{remote}/benchmark.py", "w") as f:
        f.write(benchmark_code)
    sftp.close()

    # Stop the running service temporarily to release the camera lock
    print("Stopping pest-trap-detection service...")
    client.exec_command(_sudo_cmd("systemctl stop pest-trap-detection", password))

    print("Running benchmark on Pi...")
    stdin, stdout, stderr = client.exec_command(
        f"{remote}/venv/bin/python {remote}/benchmark.py"
    )
    print(stdout.read().decode())
    print(stderr.read().decode())

    # Restart the service
    print("Starting pest-trap-detection service back up...")
    client.exec_command(_sudo_cmd("systemctl start pest-trap-detection", password))

    client.close()


if __name__ == "__main__":
    main()
