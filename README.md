# YoloPestTrap 🪰

A lightweight, high-performance automated pest trap system powered by a Raspberry Pi 5 and YOLOv8 object detection.

This guide will show you how to configure, deploy, and monitor your PestTrap system from your laptop in a few simple steps.

---

## Quick Start Guide

### 📋 Prerequisites
1. A **laptop** and a **Raspberry Pi 5** connected to the **same Wi-Fi network**.
2. Python 3 installed on your laptop.

---

### Step 1: Find your Raspberry Pi's IP Address (Headless Setup)
Since the Raspberry Pi is headless (no monitor, keyboard, or mouse connected), you can discover its IP address directly from your laptop using one of the following methods:

#### Method A: Ping the Local Hostname (mDNS)
If your Pi is connected to the same network, its default local hostname is usually discoverable. Open a terminal on your laptop and run:
```bash
ping raspberrypi.local
```
*(If you customized the Pi's hostname during OS flashing, replace `raspberrypi` with your hostname, e.g. `ping customname.local`)*. The output will reveal the Pi's IP address.

#### Method B: Check the Router Admin Dashboard
1. Log in to your router's administrative page (usually at `192.168.1.1`, `192.168.0.1`, or `192.168.68.1`).
2. Navigate to the **DHCP Client List**, **Device Map**, or **Connected Devices** section.
3. Look for a device named `raspberrypi` to find its assigned IP.

#### Method C: Search the Laptop's ARP Cache
If your laptop has recently communicated on the network, it stores local MAC-to-IP mappings. Run:
```bash
arp -a
```
Look for IP addresses associated with Raspberry Pi MAC addresses, which typically start with:
* `b8:27:eb`
* `dc:a6:32`
* `e4:5f:01`

#### Method D: Network Scan (using `nmap`)
If you have `nmap` installed on your laptop, you can scan your local subnet:
1. Get your laptop's current IP:
   ```bash
   ipconfig getifaddr en0  # (Use en1/en2 if using a USB-Ethernet adapter)
   ```
2. Scan the subnet (replace `192.168.1` with your subnet prefix):
   ```bash
   nmap -sn 192.168.1.0/24
   ```
   Look for entries manufactured by the *Raspberry Pi Foundation*.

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
