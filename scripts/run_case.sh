#!/usr/bin/env bash
set -euo pipefail

SCRIPT_DIR="$(cd "${BASH_SOURCE[0]%/*}" && pwd)"
REPO_ROOT="$(cd "${SCRIPT_DIR}/.." && pwd)"
PYTHON_BIN="${PYTHON_BIN:-python3}"
RESULTS_ROOT="${RESULTS_ROOT:-${REPO_ROOT}/results}"

CASE_ID=""
MANIFEST=""
API_URL="http://127.0.0.1:8002"
BACKEND="hybrid-engine"
EFFORT="medium"
CONCURRENCY="1"
REPEATS="3"
WARMUP="1"
TIMEOUT="3600"
HOURLY_COST="0"
API_ENV_FILE=""
TRANSPORT="cli"

usage() {
  echo "Usage: $0 --case-id ID --manifest FILE [options]"
  echo "  --api-url URL          Default: http://127.0.0.1:8002"
  echo "  --backend NAME         Default: hybrid-engine"
  echo "  --effort medium|high   Default: medium"
  echo "  --concurrency N        Default: 1"
  echo "  --repeats N            Default: 3"
  echo "  --warmup N             Default: 1"
  echo "  --timeout SECONDS      Default: 3600 per document"
  echo "  --hourly-cost NUMBER   Whole-instance hourly price"
  echo "  --api-env-file FILE    Parameter file written when the API started"
  echo "  --transport cli|api    Default: cli (one mineru process per document)"
}

while [[ $# -gt 0 ]]; do
  case "$1" in
    --case-id) CASE_ID="$2"; shift 2 ;;
    --manifest) MANIFEST="$2"; shift 2 ;;
    --api-url) API_URL="$2"; shift 2 ;;
    --backend) BACKEND="$2"; shift 2 ;;
    --effort) EFFORT="$2"; shift 2 ;;
    --concurrency) CONCURRENCY="$2"; shift 2 ;;
    --repeats) REPEATS="$2"; shift 2 ;;
    --warmup) WARMUP="$2"; shift 2 ;;
    --timeout) TIMEOUT="$2"; shift 2 ;;
    --hourly-cost) HOURLY_COST="$2"; shift 2 ;;
    --api-env-file) API_ENV_FILE="$2"; shift 2 ;;
    --transport) TRANSPORT="$2"; shift 2 ;;
    --help|-h) usage; exit 0 ;;
    *) echo "Unknown option: $1" >&2; usage >&2; exit 2 ;;
  esac
done

if [[ -z "${CASE_ID}" || -z "${MANIFEST}" ]]; then
  usage >&2
  exit 2
fi

RUN_DIR="${RESULTS_ROOT}/${CASE_ID}"
if [[ -e "${RUN_DIR}/benchmark_results.csv" || -e "${RUN_DIR}/run_meta.json" ]]; then
  echo "Refusing to overwrite an existing run: ${RUN_DIR}" >&2
  exit 2
fi
mkdir -p "${RUN_DIR}"

CAPTURE_ARGS=(
  --output-dir "${RUN_DIR}"
  --manifest "${MANIFEST}"
  --api-url "${API_URL}"
)
if [[ -n "${API_ENV_FILE}" ]]; then
  CAPTURE_ARGS+=(--api-env-file "${API_ENV_FILE}")
fi
"${PYTHON_BIN}" "${SCRIPT_DIR}/capture_environment.py" "${CAPTURE_ARGS[@]}"

"${PYTHON_BIN}" "${SCRIPT_DIR}/monitor_resources.py" \
  --output-dir "${RUN_DIR}" \
  --interval 1 \
  >"${RUN_DIR}/monitor.stdout.log" \
  2>"${RUN_DIR}/monitor.stderr.log" &
MONITOR_PID=$!

stop_monitor() {
  if kill -0 "${MONITOR_PID}" 2>/dev/null; then
    kill -INT "${MONITOR_PID}" 2>/dev/null || true
    wait "${MONITOR_PID}" 2>/dev/null || true
  fi
}
trap stop_monitor EXIT INT TERM

set +e
"${PYTHON_BIN}" "${SCRIPT_DIR}/run_benchmark.py" \
  --manifest "${MANIFEST}" \
  --output-dir "${RUN_DIR}" \
  --api-url "${API_URL}" \
  --backend "${BACKEND}" \
  --effort "${EFFORT}" \
  --concurrency "${CONCURRENCY}" \
  --repeats "${REPEATS}" \
  --warmup "${WARMUP}" \
  --timeout "${TIMEOUT}" \
  --transport "${TRANSPORT}" \
  2>&1 | tee "${RUN_DIR}/benchmark.log"
BENCHMARK_STATUS=${PIPESTATUS[0]}
set -e

stop_monitor
trap - EXIT INT TERM

if [[ -f "${RUN_DIR}/run_meta.json" && -f "${RUN_DIR}/benchmark_results.csv" ]]; then
  "${PYTHON_BIN}" "${SCRIPT_DIR}/summarize_run.py" \
    --run-dir "${RUN_DIR}" \
    --hourly-cost "${HOURLY_COST}"
fi

echo "Run directory: ${RUN_DIR}"
exit "${BENCHMARK_STATUS}"
