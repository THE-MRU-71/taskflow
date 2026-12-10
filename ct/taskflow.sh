#!/usr/bin/env bash
_CS_DEFAULT_URL="https://raw.githubusercontent.com/THE-MRU-71/taskflow/main"
_cs_boot="${COMMUNITY_SCRIPTS_CORE_DIR:-$(dirname "${BASH_SOURCE[0]}")/../../core}/core/build.func"
source "$_cs_boot" 2>/dev/null || source <(curl -fsSL "${COMMUNITY_SCRIPTS_CORE_URL:-https://raw.githubusercontent.com/community-scripts/core/main}/core/build.func")
# Copyright (c) 2026 THE-MRU-71
# Author: THE-MRU-71
# License: MIT | https://github.com/THE-MRU-71/taskflow/raw/main/LICENSE
# Source: https://github.com/THE-MRU-71/taskflow

APP="Taskflow"
var_tags="${var_tags:-tasks;productivity}"
var_cpu="${var_cpu:-1}"
var_ram="${var_ram:-1024}"
var_disk="${var_disk:-4}"
var_os="${var_os:-debian}"
var_version="${var_version:-13}"
#var_arm64="${var_arm64:-no}" # unset = ask the user; set yes/no only when verified
var_unprivileged="${var_unprivileged:-1}"

header_info "$APP"
variables
color
catch_errors

function update_script() {
  header_info
  check_container_storage
  check_container_resources

  if [[ ! -d /opt/taskflow ]]; then
    msg_error "No ${APP} Installation Found!"
    exit
  fi

  if check_for_gh_release "taskflow" "THE-MRU-71/taskflow"; then
    msg_info "Stopping Taskflow"
    systemctl stop taskflow
    msg_ok "Stopped Taskflow"

    create_backup /opt/taskflow/.env

    CLEAN_INSTALL=1 CLEAN_INSTALL_KEEP="data" fetch_and_deploy_gh_release "taskflow" "THE-MRU-71/taskflow" "tarball"

    restore_backup

    PYTHON_VERSION="3.13" setup_uv

    msg_info "Updating Python Environment"
    $STD uv venv --python 3.13 /opt/taskflow/.venv
    $STD uv pip install --python /opt/taskflow/.venv/bin/python -r /opt/taskflow/requirements.txt
    msg_ok "Updated Python Environment"

    # Installs made before this fix hid /root from the service, where uv
    # keeps Python: the service could not start.
    if grep -q '^ProtectHome=true$' /etc/systemd/system/taskflow.service; then
      sed -i 's/^ProtectHome=true$/ProtectHome=read-only/' /etc/systemd/system/taskflow.service
      systemctl daemon-reload
    fi

    msg_info "Starting Taskflow"
    systemctl start taskflow
    msg_ok "Started Taskflow"
    msg_ok "Updated successfully!"
  fi
  exit
}

start
build_container
description

msg_ok "Completed Successfully!\n"
echo -e "${CREATING}${GN}${APP} setup has been successfully initialized!${CL}"
echo -e "${INFO}${YW}Access it using the following URL:${CL}"
echo -e "${GATEWAY}${BGN}http://${IP}:8000${CL}"
