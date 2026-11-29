#!/usr/bin/env bash
set -euo pipefail
cd /workspace/study
test -x /root/bin/devtunnel
python3 lab/tunnel.py --setup
install -m 644 lab/systemd/study-lab.service lab/systemd/study-lab-tunnel.service /etc/systemd/system/
systemctl daemon-reload
systemctl enable --now study-lab.service study-lab-tunnel.service
systemctl is-active study-lab.service study-lab-tunnel.service
