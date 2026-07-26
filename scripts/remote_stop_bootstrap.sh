#!/usr/bin/env bash
set -euo pipefail

PID_FILE=/root/autodl-tmp/mineru-bench/logs/bootstrap.pid
EXPECTED_COMMAND='bash /root/autodl-tmp/mineru-bench/remote_bootstrap.sh'

if [[ ! -f "${PID_FILE}" ]]; then
  echo "bootstrap PID file does not exist"
  exit 0
fi

root_pid="$(cat "${PID_FILE}")"
if [[ ! "${root_pid}" =~ ^[0-9]+$ ]]; then
  echo "invalid bootstrap PID: ${root_pid}" >&2
  exit 1
fi

actual_command="$(ps -p "${root_pid}" -o args= || true)"
if [[ "${actual_command}" != "${EXPECTED_COMMAND}" ]]; then
  echo "refusing to stop unexpected process: ${actual_command}" >&2
  exit 1
fi

stop_children() {
  local parent_pid="$1"
  local child_pid
  while read -r child_pid; do
    [[ -n "${child_pid}" ]] || continue
    stop_children "${child_pid}"
    kill "${child_pid}" 2>/dev/null || true
  done < <(pgrep -P "${parent_pid}" || true)
}

stop_children "${root_pid}"
kill "${root_pid}" 2>/dev/null || true
echo "stopped bootstrap process tree rooted at PID ${root_pid}"

