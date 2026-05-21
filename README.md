# YoloPestTrap 🪰

A lightweight, high-performance automated pest trap system powered by a Raspberry Pi 5 and YOLOv8 object detection.

This guide will show you how to configure, deploy, and monitor your PestTrap system from your laptop in a few simple steps.

---

## Quick Start Guide

### 📋 Prerequisites
1. A **laptop** and a **Raspberry Pi 5** connected to the **same Wi-Fi network**.
2. Python 3 installed on your laptop.

---

### Step 1: Find your Raspberry Pi's IP Address
To send code to your Pi, you need to know its network address:
1. Turn on your Raspberry Pi.
2. Open the terminal on your Pi and run:
   ```bash
   hostname -I
   ```
3. Copy the first IP address listed (e.g., `raspberrypi.local`).

---

### Step 2: Configure the Deployment Details on Your Laptop
1. Open the project folder on your laptop.
2. Locate the `config/` directory.
3. If it doesn't exist, create a file named `deploy.yaml` inside `config/` (you can copy the format from `config/deploy.yaml.example`).
4. Open `config/deploy.yaml` and update it with your Pi's IP, username, and password:
   ```yaml
   host: raspberrypi.local       # <-- Change this to your Pi's IP address
   user: admin                # <-- Your Pi's SSH username (default is often 'admin' or 'pi')
   password: YOUR_PASSWORD         # <-- Your Pi's password
   remote_path: /home/admin/pest_trap
   server_port: 8085
   ```

---

### Step 3: Run the Setup and Deploy
Open a terminal on your laptop, navigate to the `YoloPestTrap` directory, and run the following commands:

1. **Set up the local helper tools** (only needs to be run once):
   ```bash
   ./scripts/setup_local.sh
   ```
2. **Deploy to the Pi**:
   ```bash
   python3 scripts/deploy.py
   ```

The script will automatically connect to your Pi, copy the necessary code, install dependencies, register background system services, and start the system.

---

### Step 4: Open the Monitoring Dashboard
Once the deployment finishes successfully, open your browser and navigate to:
```text
http://<YOUR_PI_IP>:8085
```
*(Example: `http://raspberrypi.local:8085`)*

From this dashboard, you can view real-time statistics of good vs. bad bugs detected, view images of captured pests, and monitor your system's CPU and memory health.
