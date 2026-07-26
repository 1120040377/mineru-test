#!/usr/bin/env bash
set -euo pipefail

LABEL="${1:-3090-w64-c1}"
if [[ ! "${LABEL}" =~ ^[A-Za-z0-9._-]+$ ]]; then
  echo "invalid API label: ${LABEL}" >&2
  exit 2
fi
PID_FILE="/root/autodl-tmp/mineru-bench/logs/api-${LABEL}.pid"
EXPECTED_COMMAND='/root/autodl-tmp/mineru-bench/venv/bin/python /root/autodl-tmp/mineru-bench/venv/bin/mineru-api --host 127.0.0.1 --port 8000 --enable-vlm-preload true'

if [[ ! -f "${PID_FILE}" ]]; then
  echo "API PID file does not exist"
  exit 0
fi

pid="$(cat "${PID_FILE}")"
if [[ ! "${pid}" =~ ^[0-9]+$ ]]; then
  echo "invalid API PID: ${pid}" >&2
  exit 1
fi
if ! kill -0 "${pid}" 2>/dev/null; then
  echo "API process is already stopped: ${pid}"
  exit 0
fi

actual_command="$(ps -p "${pid}" -o args=)"
if [[ "${actual_command}" != "${EXPECTED_COMMAND}" ]]; then
  echo "refusing to stop unexpected process: ${actual_command}" >&2
  exit 1
fi

kill -TERM "${pid}"
for _ in $(seq 1 60); do
  if ! kill -0 "${pid}" 2>/dev/null; then
    echo "API stopped cleanly: ${pid}"
    exit 0
  fi
  sleep 1
done

echo "API did not stop within 60 seconds: ${pid}" >&2
exit 1
