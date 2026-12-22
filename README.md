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
Since the Raspberry Pi is headless (no monitor or keyboard connected), you can discover its IP address from your laptop. 

#### 💻 Console-Only Discovery (Recommended)
You can find the Pi's IP directly from your laptop's terminal:

1. **Option 1: Ping the Local Hostname (mDNS)**
   Open a terminal on your laptop and run:
   ```bash
   ping raspberrypi.local
   ```
   *(If you changed the default hostname, replace `raspberrypi` with your hostname, e.g., `ping customname.local`).* The IP will be shown in the replies.

2. **Option 2: Search the ARP Cache**
   Run the following to check local network MAC-to-IP mappings:
   ```bash
   arp -a
   ```
   Look for IP addresses associated with Raspberry Pi MAC address prefixes: `b8:27:eb`, `dc:a6:32`, or `e4:5f:01`.

3. **Option 3: Local Network Scan (using `nmap`)**
   If you have `nmap` installed, scan your local subnet:
   * Find your laptop's local IP address:
     ```bash
     ipconfig getifaddr en0  # (Use en1/en2/en3 if using a USB-to-Ethernet adapter)
     ```
   * Scan your subnet (e.g., if your IP is `192.168.1.15`, scan `192.168.1.0/24`):
     ```bash
     nmap -sn 192.168.1.0/24
     ```
     Look for entries labeled under the *Raspberry Pi Foundation*.

#### 🌐 Non-Console Fallback
* **Check your Router Admin Dashboard:** Log in to your router's admin portal (typically `192.168.1.1` or `192.168.68.1`) via a web browser and check the connected DHCP client list for `raspberrypi`.

---

### Step 2: Configure the Deployment Details on Your Laptop
1. Open the project folder on your laptop.
2. Copy `.env.example` to `.env`:
   ```bash
   cp .env.example .env
   ```
3. Open `.env` and fill in your Raspberry Pi's details (`.env` is git-ignored and will never be committed):
   ```dotenv
   PI_HOST=<YOUR_PI_IP>             # e.g. raspberrypi.local
   PI_USER=<YOUR_PI_USERNAME>
   PI_PASSWORD=<YOUR_PI_PASSWORD>   # or leave blank and set PI_KEY_PATH
   PI_KEY_PATH=                     # optional: e.g. ~/.ssh/id_rsa
   PI_REMOTE_PATH=/home/<YOUR_PI_USERNAME>/pest_trap
   PI_SERVER_PORT=8085
   ```
   *(Alternatively, you can copy `config/deploy.yaml.example` to `config/deploy.yaml` — both `.env` and `config/deploy.yaml` are supported and git-ignored.)*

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

From this dashboard, you can view real-time statistics of good vs. bad bugs detected, view images of captured pests, and monitor your system's CPU and memory health.

---

### 🌐 Optional: Configuring Wi-Fi on the Pi via SSH
If your Pi is connected via Ethernet and you want to configure it to connect to Wi-Fi instead, you must first SSH into it from your laptop:

1. Open your laptop's terminal.
2. Run the SSH command (replace with your username and the Pi's IP address):
   ```bash
   ssh <YOUR_PI_USERNAME>@<YOUR_PI_IP>
   # or:
   ssh <YOUR_PI_USERNAME>@raspberrypi.local
   ```
3. Type `yes` if prompted to accept the key fingerprint, then enter your Pi's password when prompted.

Once you are connected to the Pi's command-line shell, follow these steps:

#### Method 1: For Modern OS (Raspberry Pi OS Bookworm / Pi 5)
Uses **NetworkManager** (the default since Bookworm). Run these commands over SSH:
1. Scan for nearby Wi-Fi SSIDs to ensure your network is reachable:
   ```bash
   sudo nmcli dev wifi list
   ```
2. Connect to the Wi-Fi:
   ```bash
   sudo nmcli dev wifi connect "YOUR_SSID" password "YOUR_PASSWORD"
   ```

#### Method 2: For Older/Legacy OS (Raspberry Pi OS Bullseye and older)
Uses **wpa_supplicant**. Run these commands over SSH:
1. Append the credentials directly to `/etc/wpa_supplicant/wpa_supplicant.conf`:
   ```bash
   wpa_passphrase "YOUR_SSID" "YOUR_PASSWORD" | sudo tee -a /etc/wpa_supplicant/wpa_supplicant.conf > /dev/null
   ```
2. Force the Wi-Fi client to reload the configuration:
   ```bash
   sudo wpa_cli -i wlan0 reconfigure
   ```



