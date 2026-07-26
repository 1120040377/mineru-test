#!/usr/bin/env bash
set -euo pipefail

BENCH_ROOT=/root/autodl-tmp/mineru-bench
INCOMING_DIR="${BENCH_ROOT}/incoming"
WORKSPACE_DIR="${BENCH_ROOT}/mineru-bench-slim"
LOG_DIR="${BENCH_ROOT}/logs"

cd "${INCOMING_DIR}"
tr -d '\r' < mineru-bench-slim.zip.sha256 | sha256sum -c -

if [[ -e "${WORKSPACE_DIR}" ]]; then
  echo "refusing to overwrite existing workspace: ${WORKSPACE_DIR}" >&2
  exit 1
fi

unzip -q mineru-bench-slim.zip -d "${BENCH_ROOT}"

cd "${WORKSPACE_DIR}"
sha256sum -c BUNDLE_SHA256SUMS >"${LOG_DIR}/bundle-sha256-check.log"

expected_checks="$(wc -l < BUNDLE_SHA256SUMS)"
passed_checks="$(grep -c ': OK$' "${LOG_DIR}/bundle-sha256-check.log")"
omni_images="$(find datasets/source/OmniDocBench-aa1ee96d106d/images -maxdepth 1 -type f | wc -l)"
parse_pdfs="$(find datasets/source/ParseBench-2805a1d940f9/docs/text -maxdepth 1 -type f -name '*.pdf' | wc -l)"

if [[ "${passed_checks}" -ne "${expected_checks}" ]]; then
  echo "bundle verification mismatch: ${passed_checks}/${expected_checks}" >&2
  exit 1
fi

echo "bundle_checks=${passed_checks}/${expected_checks}"
echo "omnidocbench_images=${omni_images}"
echo "parsebench_native_pdfs=${parse_pdfs}"
du -sh "${WORKSPACE_DIR}" "${INCOMING_DIR}"
df -h "${BENCH_ROOT}"
