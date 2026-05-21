import paramiko
import sys
from pathlib import Path

def main():
    client = paramiko.SSHClient()
    client.set_missing_host_key_policy(paramiko.AutoAddPolicy())
    try:
        client.connect('raspberrypi.local', username='admin', password='YOUR_PASSWORD')
        print("Connected to Pi successfully.")
    except Exception as e:
        print(f"Failed to connect: {e}")
        return

    # Helper function to execute and print output
    def run_cmd(cmd):
        print(f"\n--- Executing: {cmd} ---")
        stdin, stdout, stderr = client.exec_command(cmd)
        
        # Read in real-time
        while not stdout.channel.exit_status_ready():
            if stdout.channel.recv_ready():
                line = stdout.readline()
                if line:
                    print(line.strip())
            if stderr.channel.recv_stderr_ready():
                line = stderr.readline()
                if line:
                    print(f"Stderr: {line.strip()}")
        
        # Final read
        for line in stdout:
            print(line.strip())
        for line in stderr:
            print(f"Stderr: {line.strip()}")
        
        rc = stdout.channel.recv_exit_status()
        print(f"Return code: {rc}")
        return rc

    # 1. Install onnxruntime
    run_cmd('/home/admin/pest_trap/venv/bin/pip install onnxruntime')

    # 2. Create python script to export model on the Pi
    export_script = """
import time
from ultralytics import YOLO
print("Starting export...")
model = YOLO('/home/admin/pest_trap/train/best.pt')
model.export(format='onnx', imgsz=640)
print("Export complete.")
"""
    sftp = client.open_sftp()
    with sftp.file('/home/admin/pest_trap/export_model.py', 'w') as f:
        f.write(export_script)
    sftp.close()

    # Run the export script
    run_cmd('/home/admin/pest_trap/venv/bin/python /home/admin/pest_trap/export_model.py')

    # 3. Create python script to benchmark ONNX on the Pi
    benchmark_script = """
import time
import numpy as np
from ultralytics import YOLO

print("Loading ONNX model...")
model = YOLO('/home/admin/pest_trap/train/best.onnx')

frame = np.zeros((640, 640, 3), dtype=np.uint8)

# Warmup
t0 = time.time()
model.predict(source=frame, conf=0.6, verbose=False)
t1 = time.time()
print(f"First inference (Warmup): {(t1-t0)*1000:.1f}ms")

# Benchmark
times = []
for i in range(10):
    t_start = time.time()
    model.predict(source=frame, conf=0.6, verbose=False)
    t_end = time.time()
    times.append((t_end - t_start) * 1000)

print(f"Average subsequent inference (10 runs): {sum(times)/len(times):.1f}ms")
print(f"Min: {min(times):.1f}ms, Max: {max(times):.1f}ms")
"""
    sftp = client.open_sftp()
    with sftp.file('/home/admin/pest_trap/benchmark_onnx.py', 'w') as f:
        f.write(benchmark_script)
    sftp.close()

    # Run the benchmark script
    run_cmd('/home/admin/pest_trap/venv/bin/python /home/admin/pest_trap/benchmark_onnx.py')

    client.close()

if __name__ == '__main__':
    main()
