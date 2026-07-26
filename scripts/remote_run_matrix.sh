#!/usr/bin/env bash
# Run a queued matrix of (API configuration -> benchmark case) steps unattended.
#
# Each plan row restarts the MinerU API with its own parameters, waits for the
# health check, then runs one case through remote_case_runner.sh. The batch
# stops immediately if an API cannot be stopped or started, because continuing
# would attribute a case to the wrong parameter set.
#
# Plan CSV columns (header required, LF line endings). The last three are
# optional and default to "auto", meaning the variable is not exported and
# MinerU keeps its runtime default:
#   api_label,api_max_concurrent,processing_window,render_threads,
#   case_id,manifest,client_concurrency,repeats,warmup,timeout_s,
#   hybrid_batch_ratio,intra_op_threads,inter_op_threads,transport
set -uo pipefail

source /root/autodl-tmp/mineru-bench/env.sh

BENCH_ROOT="${MINERU_BENCH_ROOT}"
HOURLY_COST="${HOURLY_COST:-1.48}"

PLAN="${1:-}"
BATCH_ID="${2:-}"
if [[ -z "${PLAN}" || -z "${BATCH_ID}" ]]; then
  echo "usage: $0 PLAN_CSV BATCH_ID" >&2
  exit 2
fi
if [[ ! "${BATCH_ID}" =~ ^[A-Za-z0-9._-]+$ ]]; then
  echo "invalid batch id: ${BATCH_ID}" >&2
  exit 2
fi
if [[ ! -f "${PLAN}" ]]; then
  echo "plan file not found: ${PLAN}" >&2
  exit 2
fi

LOG_DIR="${BENCH_ROOT}/logs"
BATCH_LOG="${LOG_DIR}/batch-${BATCH_ID}.log"
STATE_FILE="${LOG_DIR}/batch-${BATCH_ID}.state"
DONE_FILE="${LOG_DIR}/batch-${BATCH_ID}.done"
if [[ -e "${STATE_FILE}" || -e "${BATCH_LOG}" ]]; then
  echo "refusing to reuse batch id: ${BATCH_ID}" >&2
  exit 2
fi
mkdir -p "${LOG_DIR}"

exec >"${BATCH_LOG}" 2>&1
echo "batch_started=$(date --iso-8601=seconds)"
echo "batch_id=${BATCH_ID}"
echo "plan=${PLAN}"
echo "plan_sha256=$(sha256sum "${PLAN}" | cut -d' ' -f1)"
echo "hourly_cost=${HOURLY_COST}"

stop_running_apis() {
  local pidfile label pid
  for pidfile in "${LOG_DIR}"/api-*.pid; do
    [[ -e "${pidfile}" ]] || continue
    label="$(basename "${pidfile}")"
    label="${label#api-}"
    label="${label%.pid}"
    pid="$(cat "${pidfile}" 2>/dev/null)"
    if [[ "${pid}" =~ ^[0-9]+$ ]] && kill -0 "${pid}" 2>/dev/null; then
      echo "stopping_api label=${label} pid=${pid}"
      if ! bash "${BENCH_ROOT}/remote_stop_api.sh" "${label}"; then
        return 1
      fi
    fi
  done
  return 0
}

step=0
while IFS=, read -r api_label api_conc window render case_id manifest \
  client_conc repeats warmup timeout batch_ratio intra_threads inter_threads \
  transport; do
  for name in api_label api_conc window render case_id manifest client_conc \
    repeats warmup timeout batch_ratio intra_threads inter_threads transport; do
    printf -v "${name}" '%s' "${!name%$'\r'}"
  done
  [[ -z "${api_label}" || "${api_label}" == "api_label" ]] && continue
  batch_ratio="${batch_ratio:-auto}"
  intra_threads="${intra_threads:-auto}"
  inter_threads="${inter_threads:-auto}"
  transport="${transport:-cli}"
  step=$((step + 1))

  echo
  echo "=== step=${step} case_id=${case_id}"
  echo "    api_label=${api_label} window=${window} api_conc=${api_conc}" \
    "render=${render} batch_ratio=${batch_ratio} intra=${intra_threads}" \
    "inter=${inter_threads} transport=${transport}" \
    "client_conc=${client_conc} repeats=${repeats}" \
    "warmup=${warmup} timeout=${timeout}"
  echo "    step_started=$(date --iso-8601=seconds)"

  if [[ -e "${MINERU_WORKSPACE}/results/${case_id}" ]]; then
    echo "    skipped=result_directory_exists"
    printf '%s,skipped\n' "${case_id}" >>"${STATE_FILE}"
    continue
  fi

  if ! stop_running_apis; then
    echo "    fatal=cannot_stop_running_api"
    printf '%s,fatal_stop\n' "${case_id}" >>"${STATE_FILE}"
    exit 1
  fi

  if ! bash "${BENCH_ROOT}/remote_start_api_baseline.sh" \
    "${api_label}" "${api_conc}" "${window}" "${render}" \
    "${batch_ratio}" "${intra_threads}" "${inter_threads}"; then
    echo "    fatal=api_start_failed"
    printf '%s,fatal_api_start\n' "${case_id}" >>"${STATE_FILE}"
    exit 1
  fi

  bash "${BENCH_ROOT}/remote_case_runner.sh" "${case_id}" \
    --manifest "${MINERU_WORKSPACE}/manifests/${manifest}" \
    --api-url http://127.0.0.1:8000 \
    --backend hybrid-engine \
    --effort medium \
    --concurrency "${client_conc}" \
    --repeats "${repeats}" \
    --warmup "${warmup}" \
    --timeout "${timeout}" \
    --hourly-cost "${HOURLY_COST}" \
    --api-env-file "${LOG_DIR}/api-${api_label}.env" \
    --transport "${transport}"
  status=$?

  echo "    step_completed=$(date --iso-8601=seconds) status=${status}"
  printf '%s,%s\n' "${case_id}" "${status}" >>"${STATE_FILE}"
done <"${PLAN}"

echo
if ! stop_running_apis; then
  echo "warning=final_api_stop_failed"
fi
echo "batch_completed=$(date --iso-8601=seconds)"
date --iso-8601=seconds >"${DONE_FILE}"
