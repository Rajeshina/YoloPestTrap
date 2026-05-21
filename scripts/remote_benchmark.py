import paramiko
import os
import sys
from pathlib import Path

def main():
    client = paramiko.SSHClient()
    client.set_missing_host_key_policy(paramiko.AutoAddPolicy())
    try:
        client.connect('raspberrypi.local', username='admin', password='YOUR_PASSWORD')
    except Exception as e:
        print(f"Failed to connect: {e}")
        return

    # Write python code to benchmark directly on the Pi
    benchmark_code = """
import time
import numpy as np
import cv2
import yaml
from pathlib import Path
from picamera2 import Picamera2
from libcamera import Transform
from ultralytics import YOLO

with open('/home/admin/pest_trap/config/config.yaml') as f:
    cfg = yaml.safe_load(f)

print('Initializing Picamera2...')
picam = Picamera2()
config = picam.create_video_configuration(
    main={'size': (cfg['camera']['width'], cfg['camera']['height']), 'format': 'BGR888'},
    transform=Transform(rotation=cfg['camera']['rotation']),
    controls={'FrameRate': float(cfg['camera']['fps'])}
)
picam.configure(config)
picam.start()
time.sleep(1.0)

print('Loading YOLOv8 model...')
model = YOLO('/home/admin/pest_trap/train/best.pt')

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
    
    print(f'Frame {i}:')
    print(f'  Capture:  {(t1-t0)*1000:.1f}ms')
    print(f'  Resize:   {(t_res_1-t_res_0)*1000:.1f}ms')
    print(f'  Inf Orig: {(t_inf_orig_1-t_inf_orig_0)*1000:.1f}ms')
    print(f'  Inf Res:  {(t_inf_res_1-t_inf_res_0)*1000:.1f}ms')

picam.stop()
picam.close()
"""
    
    # We will upload the script to /home/admin/pest_trap/benchmark.py and run it
    sftp = client.open_sftp()
    with sftp.file('/home/admin/pest_trap/benchmark.py', 'w') as f:
        f.write(benchmark_code)
    sftp.close()

    # Stop the running service temporarily to release the camera lock
    print("Stopping pest-trap-detection service...")
    client.exec_command("echo YOUR_PASSWORD | sudo -S systemctl stop pest-trap-detection")
    
    print("Running benchmark on Pi...")
    stdin, stdout, stderr = client.exec_command('/home/admin/pest_trap/venv/bin/python /home/admin/pest_trap/benchmark.py')
    print(stdout.read().decode())
    print(stderr.read().decode())
    
    # Restart the service
    print("Starting pest-trap-detection service back up...")
    client.exec_command("echo YOUR_PASSWORD | sudo -S systemctl start pest-trap-detection")
    
    client.close()

if __name__ == '__main__':
    main()
