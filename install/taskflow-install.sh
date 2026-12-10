#!/usr/bin/env bash

# Copyright (c) 2026 THE-MRU-71
# Author: THE-MRU-71
# License: MIT | https://github.com/THE-MRU-71/taskflow/raw/main/LICENSE
# Source: https://github.com/THE-MRU-71/taskflow

source /dev/stdin <<<"$FUNCTIONS_FILE_PATH"
color
verb_ip6
catch_errors
setting_up_container
network_check
update_os

msg_info "Installing Dependencies"
$STD apt install -y sqlite3
msg_ok "Installed Dependencies"

fetch_and_deploy_gh_release "taskflow" "THE-MRU-71/taskflow" "tarball"
PYTHON_VERSION="3.13" setup_uv

msg_info "Setting up Python Environment"
$STD uv venv --python 3.13 /opt/taskflow/.venv
$STD uv pip install --python /opt/taskflow/.venv/bin/python -r /opt/taskflow/requirements.txt
msg_ok "Set up Python Environment"

msg_info "Configuring Taskflow"
mkdir -p /opt/taskflow/data/uploads /var/lib/taskflow-journal
cat <<EOT >/opt/taskflow/.env
SECRET_KEY=$(openssl rand -hex 32)
DATABASE_URL=sqlite:///./data/taskflow.db
UPLOAD_DIR=./data/uploads
BASE_URL=http://${LOCAL_IP}:8000
SECURE_COOKIES=false
REGISTRATION_MODE=candidature
ADMIN_EMAIL=
SMTP_HOST=
SMTP_PORT=587
SMTP_USER=
SMTP_PASSWORD=
SMTP_FROM=
SMTP_STARTTLS=true
DELETION_LOG_PATH=/var/lib/taskflow-journal/deletions.jsonl
EOT
chmod 600 /opt/taskflow/.env
msg_ok "Configured Taskflow"

msg_info "Creating Service"
cat <<EOT >/etc/systemd/system/taskflow.service
[Unit]
Description=Taskflow
After=network-online.target
Wants=network-online.target

[Service]
Type=simple
User=root
WorkingDirectory=/opt/taskflow
ExecStart=/opt/taskflow/.venv/bin/uvicorn app.main:app --host 0.0.0.0 --port 8000 --no-access-log
Restart=on-failure
RestartSec=5
NoNewPrivileges=true
PrivateTmp=true
ProtectSystem=strict
# read-only, not true: uv installs Python 3.13 under /root/.local/share/uv,
# and the venv interpreter must stay reachable.
ProtectHome=read-only
ReadWritePaths=/opt/taskflow/data /var/lib/taskflow-journal

[Install]
WantedBy=multi-user.target
EOT
systemctl enable -q --now taskflow
msg_ok "Created Service"

motd_ssh
customize
cleanup_lxc
