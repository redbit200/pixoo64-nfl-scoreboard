#!/bin/bash
# Sets the scoreboard up to start with the Pi. Run as your normal user: bash install.sh
set -euo pipefail
cd "$(dirname "$(readlink -f "$0")")"
if [ "$(id -u)" = 0 ]; then echo "Run this without sudo; it asks for sudo itself."; exit 1; fi
sudo apt-get update
sudo apt-get install -y python3-pil
sudo tee /etc/systemd/system/pixoo-nfl.service >/dev/null <<UNIT
[Unit]
Description=NFL scoreboard for the Pixoo 64
Wants=network-online.target
After=network-online.target

[Service]
User=$(id -un)
WorkingDirectory=$PWD
ExecStart=/usr/bin/python3 "$PWD/app.py"
Restart=always
RestartSec=5
Nice=10

[Install]
WantedBy=multi-user.target
UNIT
sudo systemctl daemon-reload
sudo systemctl enable pixoo-nfl
sudo systemctl restart pixoo-nfl
echo
echo "Done. On your phone, open:  http://$(hostname -I | awk '{print $1}'):8064"
