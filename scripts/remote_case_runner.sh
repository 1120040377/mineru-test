#!/usr/bin/env bash
set -uo pipefail

source /root/autodl-tmp/mineru-bench/env.sh
cd "${MINERU_WORKSPACE}"

if [[ $# -lt 2 ]]; then
  echo "usage: $0 CASE_ID RUN_CASE_ARGS..." >&2
  exit 2
fi

case_id="$1"
shift
if [[ ! "${case_id}" =~ ^[A-Za-z0-9._-]+$ ]]; then
  echo "invalid case id: ${case_id}" >&2
  exit 2
fi

runner_log="${MINERU_BENCH_ROOT}/logs/case-${case_id}.log"
status_file="${MINERU_BENCH_ROOT}/logs/case-${case_id}.status"
started_file="${MINERU_BENCH_ROOT}/logs/case-${case_id}.started"
completed_file="${MINERU_BENCH_ROOT}/logs/case-${case_id}.completed"

if [[ -e "${status_file}" || -e "${started_file}" ]]; then
  echo "refusing to reuse case runner state: ${case_id}" >&2
  exit 2
fi

date --iso-8601=seconds > "${started_file}"
echo "case_started=$(cat "${started_file}")"
echo "case_id=${case_id}"

set +e
bash scripts/run_case.sh \
  --case-id "${case_id}" \
  "$@" \
  > "${runner_log}" \
  2>&1
status=$?
set -e

printf '%s\n' "${status}" > "${status_file}"
date --iso-8601=seconds > "${completed_file}"
echo "case_completed=$(cat "${completed_file}")"
echo "case_status=${status}"
exit "${status}"
