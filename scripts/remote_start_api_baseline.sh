#!/usr/bin/env bash
set -euo pipefail

source /root/autodl-tmp/mineru-bench/env.sh

LABEL="${1:-3090-w64-c1}"
MAX_CONCURRENT_REQUESTS="${2:-1}"
PROCESSING_WINDOW_SIZE="${3:-64}"
PDF_RENDER_THREADS="${4:-3}"
HYBRID_BATCH_RATIO="${5:-auto}"
INTRA_OP_NUM_THREADS="${6:-auto}"
INTER_OP_NUM_THREADS="${7:-auto}"

if [[ ! "${LABEL}" =~ ^[A-Za-z0-9._-]+$ ]]; then
  echo "invalid API label: ${LABEL}" >&2
  exit 2
fi
for value in \
  "${MAX_CONCURRENT_REQUESTS}" \
  "${PROCESSING_WINDOW_SIZE}" \
  "${PDF_RENDER_THREADS}"; do
  if [[ ! "${value}" =~ ^[1-9][0-9]*$ ]]; then
    echo "expected a positive integer, got: ${value}" >&2
    exit 2
  fi
done
for pair in \
  "hybrid batch ratio:${HYBRID_BATCH_RATIO}" \
  "intra-op threads:${INTRA_OP_NUM_THREADS}" \
  "inter-op threads:${INTER_OP_NUM_THREADS}"; do
  name="${pair%%:*}"
  value="${pair#*:}"
  if [[ "${value}" != "auto" ]] && [[ ! "${value}" =~ ^[1-9][0-9]*$ ]]; then
    echo "${name} must be auto or a positive integer, got: ${value}" >&2
    exit 2
  fi
done

LOG_ROOT="${MINERU_BENCH_ROOT}/logs"
SERVICE_LOG="${LOG_ROOT}/api-${LABEL}.log"
PID_FILE="${LOG_ROOT}/api-${LABEL}.pid"
HEALTH_FILE="${LOG_ROOT}/api-${LABEL}-health.json"
SUCCESS_FILE="${LOG_ROOT}/api-${LABEL}.success"
ENV_FILE="${LOG_ROOT}/api-${LABEL}.env"

mkdir -p "${LOG_ROOT}"
if curl -fsS --max-time 2 http://127.0.0.1:8000/health >/dev/null 2>&1; then
  echo "refusing: port 8000 already has a healthy service" >&2
  exit 1
fi
if [[ -f "${PID_FILE}" ]]; then
  old_pid="$(cat "${PID_FILE}")"
  if [[ "${old_pid}" =~ ^[0-9]+$ ]] && kill -0 "${old_pid}" 2>/dev/null; then
    echo "refusing: recorded API process is still running: ${old_pid}" >&2
    exit 1
  fi
fi

# "auto" means the variable is deliberately not exported, so MinerU keeps its
# runtime default. Recording it this way keeps the difference between "we chose
# the default" and "we set this number" visible in the archived parameter file.
describe() {
  if [[ "$1" == "auto" ]]; then
    echo "auto (not exported, runtime default)"
  else
    echo "$1"
  fi
}

cat > "${ENV_FILE}" <<EOF
CUDA_VISIBLE_DEVICES=0
MINERU_MODEL_SOURCE=local
MINERU_PROCESSING_WINDOW_SIZE=${PROCESSING_WINDOW_SIZE}
MINERU_API_MAX_CONCURRENT_REQUESTS=${MAX_CONCURRENT_REQUESTS}
MINERU_PDF_RENDER_THREADS=${PDF_RENDER_THREADS}
MINERU_INTRA_OP_NUM_THREADS=$(describe "${INTRA_OP_NUM_THREADS}")
MINERU_INTER_OP_NUM_THREADS=$(describe "${INTER_OP_NUM_THREADS}")
MINERU_HYBRID_BATCH_RATIO=$(describe "${HYBRID_BATCH_RATIO}")
backend=hybrid-engine
effort=medium
host=127.0.0.1
port=8000
enable_vlm_preload=true
EOF

start_epoch="$(date +%s.%N)"
echo "api_start_requested=$(date --iso-8601=seconds)"
echo "api_start_epoch=${start_epoch}"

api_env=(
  "CUDA_VISIBLE_DEVICES=0"
  "MINERU_PROCESSING_WINDOW_SIZE=${PROCESSING_WINDOW_SIZE}"
  "MINERU_API_MAX_CONCURRENT_REQUESTS=${MAX_CONCURRENT_REQUESTS}"
  "MINERU_PDF_RENDER_THREADS=${PDF_RENDER_THREADS}"
)
if [[ "${HYBRID_BATCH_RATIO}" != "auto" ]]; then
  api_env+=("MINERU_HYBRID_BATCH_RATIO=${HYBRID_BATCH_RATIO}")
fi
if [[ "${INTRA_OP_NUM_THREADS}" != "auto" ]]; then
  api_env+=("MINERU_INTRA_OP_NUM_THREADS=${INTRA_OP_NUM_THREADS}")
fi
if [[ "${INTER_OP_NUM_THREADS}" != "auto" ]]; then
  api_env+=("MINERU_INTER_OP_NUM_THREADS=${INTER_OP_NUM_THREADS}")
fi
nohup env "${api_env[@]}" mineru-api \
  --host 127.0.0.1 \
  --port 8000 \
  --enable-vlm-preload true \
  > "${SERVICE_LOG}" \
  2>&1 \
  < /dev/null &
service_pid=$!
echo "${service_pid}" > "${PID_FILE}"
echo "api_pid=${service_pid}"

for attempt in $(seq 1 900); do
  if curl -fsS --max-time 2 \
    http://127.0.0.1:8000/health \
    > "${HEALTH_FILE}" \
    2>/dev/null; then
    end_epoch="$(date +%s.%N)"
    elapsed="$(
      python -c \
        'import sys; print(f"{float(sys.argv[2])-float(sys.argv[1]):.6f}")' \
        "${start_epoch}" \
        "${end_epoch}"
    )"
    echo "api_healthy=$(date --iso-8601=seconds)"
    echo "cold_start_seconds=${elapsed}"
    echo "health_response=$(cat "${HEALTH_FILE}")"
    nvidia-smi \
      --query-gpu=index,name,memory.used,memory.total,utilization.gpu,power.draw \
      --format=csv,noheader
    touch "${SUCCESS_FILE}"
    exit 0
  fi
  if ! kill -0 "${service_pid}" 2>/dev/null; then
    echo "api process exited before becoming healthy" >&2
    tail -n 120 "${SERVICE_LOG}" >&2 || true
    exit 1
  fi
  if (( attempt % 15 == 0 )); then
    echo "waiting_for_health_seconds=${attempt}"
    tail -n 8 "${SERVICE_LOG}" || true
  fi
  sleep 1
done

echo "api did not become healthy within 900 seconds" >&2
tail -n 120 "${SERVICE_LOG}" >&2 || true
exit 1
