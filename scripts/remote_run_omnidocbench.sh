#!/usr/bin/env bash
# Evaluate one benchmark case's MinerU output with the official OmniDocBench
# end2end evaluator.
#
# CDM (formula rendering) is deliberately not requested: it needs a separate
# rendering environment. This round reports edit distance, TEDS and reading
# order only, and the missing metric is recorded rather than silently omitted.
set -euo pipefail

source /root/autodl-tmp/mineru-bench/env.sh

CASE_ID="${1:?usage: $0 CASE_ID [MANIFEST]}"
MANIFEST_NAME="${2:-public-quality-hard.csv}"
WORKERS="${WORKERS:-6}"

if [[ ! "${CASE_ID}" =~ ^[A-Za-z0-9._-]+$ ]]; then
  echo "invalid case id: ${CASE_ID}" >&2
  exit 2
fi

TOOL_DIR="${MINERU_BENCH_ROOT}/eval-tools/OmniDocBench"
VENV_PY="${MINERU_BENCH_ROOT}/venv-odb/bin/python"
RUN_DIR="${MINERU_WORKSPACE}/results/${CASE_ID}"
QUALITY_DIR="${RUN_DIR}/quality"
PREDICTION_DIR="${QUALITY_DIR}/predictions-${CASE_ID}"
GROUND_TRUTH="${MINERU_WORKSPACE}/datasets/source/OmniDocBench-aa1ee96d106d/OmniDocBench.json"
CONFIG="${QUALITY_DIR}/end2end-${CASE_ID}.yaml"
LOG="${MINERU_BENCH_ROOT}/logs/quality-${CASE_ID}.log"

for path in "${TOOL_DIR}" "${RUN_DIR}"; do
  if [[ ! -d "${path}" ]]; then
    echo "missing directory: ${path}" >&2
    exit 2
  fi
done
for path in "${VENV_PY}" "${GROUND_TRUTH}"; do
  if [[ ! -f "${path}" ]]; then
    echo "missing file: ${path}" >&2
    exit 2
  fi
done
PREDICTION_META="${QUALITY_DIR}/$(basename "${PREDICTION_DIR}")-meta.json"
reuse_predictions=0
if [[ -e "${PREDICTION_DIR}" ]]; then
  # A prediction set is a pure function of the case outputs, so re-exporting it
  # would produce identical files. Reuse it only when its own meta file proves
  # it is complete; anything else is a partial set and must not be evaluated.
  if [[ -f "${PREDICTION_META}" ]] && "${VENV_PY}" -c "
import json, sys
meta = json.load(open(sys.argv[1]))
sys.exit(0 if meta['exported_predictions'] == meta['manifest_samples']
         and not meta['missing'] else 1)
" "${PREDICTION_META}"; then
    reuse_predictions=1
  else
    echo "refusing to reuse an incomplete prediction set: ${PREDICTION_DIR}" >&2
    exit 2
  fi
fi

exec > >(tee -a "${LOG}") 2>&1
echo "quality_started=$(date --iso-8601=seconds) case_id=${CASE_ID}"

# The evaluator forks a timeout-guarded child per LaTeX fragment while holding
# every prediction file open. The container's default soft limit of 1024
# descriptors is exhausted part way through matching, which shows up as
# "[Errno 24] Too many open files" and aborts the run.
ulimit -n 65536 || echo "warning=could_not_raise_file_descriptor_limit"
echo "open_file_limit=$(ulimit -n)"

# With a positive timeout the evaluator runs every LaTeX fragment in a forked
# multiprocessing.Process. In this image that fork collides with filelock's fork
# guard ("os.fork is unsafe while filelock is changing descriptor ownership"),
# the call returns None, and safe_latex_to_text silently falls back to the raw
# LaTeX string — so those formulas get scored unnormalised. Setting the tool's
# own timeout variable to 0 selects its in-process path, which has no fork.
# The trade-off is losing the per-fragment watchdog, so the run is monitored.
export OMNIDOCBENCH_LATEX_TO_TEXT_TIMEOUT_SEC=0
echo "latex_to_text_timeout_sec=${OMNIDOCBENCH_LATEX_TO_TEXT_TIMEOUT_SEC} (0 = in-process, no fork)"

if [[ "${reuse_predictions}" -eq 1 ]]; then
  echo "reusing_complete_prediction_set=${PREDICTION_DIR}"
else
  mkdir -p "${PREDICTION_DIR}"
  "${VENV_PY}" "${MINERU_WORKSPACE}/scripts/build_omnidocbench_predictions.py" \
    --run-dir "${RUN_DIR}" \
    --manifest "${MINERU_WORKSPACE}/manifests/${MANIFEST_NAME}" \
    --output-dir "${PREDICTION_DIR}"
fi

cat > "${CONFIG}" <<EOF
end2end_eval:
  metrics:
    text_block:
      metric:
      - Edit_dist
    display_formula:
      metric:
      - Edit_dist
    table:
      metric:
      - TEDS
      - Edit_dist
      teds_workers: ${WORKERS}
    reading_order:
      metric:
      - Edit_dist
  dataset:
    dataset_name: end2end_dataset
    ground_truth:
      data_path: ${GROUND_TRUTH}
    prediction:
      data_path: ${PREDICTION_DIR}
    match_method: quick_match
    match_workers: ${WORKERS}
    quick_match_truncated_timeout_sec: 300
    match_timeout_sec: 420
    timeout_fallback_max_chunk_span: 10
    timeout_fallback_order_penalty: 0.10
EOF
echo "config_sha256=$(sha256sum "${CONFIG}" | cut -d' ' -f1)"

cd "${TOOL_DIR}"
"${VENV_PY}" pdf_validation.py --config "${CONFIG}"

# The evaluator writes into ./result relative to its own directory; move the
# files produced for this case next to the case they describe.
save_name="$(basename "${PREDICTION_DIR}")_quick_match"
found=0
for produced in "${TOOL_DIR}/result/${save_name}"*; do
  [[ -e "${produced}" ]] || continue
  cp -r "${produced}" "${QUALITY_DIR}/"
  found=$((found + 1))
done
echo "copied_result_files=${found}"
if [[ "${found}" -eq 0 ]]; then
  echo "evaluator produced no result files for ${save_name}" >&2
  exit 1
fi

echo "quality_completed=$(date --iso-8601=seconds)"
