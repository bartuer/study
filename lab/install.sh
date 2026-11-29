#!/usr/bin/env bash
set -euo pipefail
cd /workspace/study
test -x /root/bin/devtunnel
python3 lab/tunnel.py --setup
(cd lab/hwsrv && npm ci --ignore-scripts --silent)   # onnxruntime-node CPU binaries ship in the package
lab/fetch-models.sh >/dev/null
install -m 644 lab/systemd/study-lab.service lab/systemd/study-lab-tunnel.service lab/systemd/study-hw2tex.service /etc/systemd/system/
systemctl daemon-reload
systemctl enable --now study-lab.service study-lab-tunnel.service study-hw2tex.service
systemctl is-active study-lab.service study-lab-tunnel.service study-hw2tex.service
