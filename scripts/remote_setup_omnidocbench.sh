#!/usr/bin/env bash
# Install the OmniDocBench evaluator in its own virtual environment.
#
# It is kept separate from the MinerU environment on purpose: OmniDocBench pins
# numpy 1.24 / pandas 2.0, and installing those next to PyTorch 2.8 would risk
# changing the environment whose performance numbers are already recorded.
set -euo pipefail

source /root/autodl-tmp/mineru-bench/env.sh

TOOLS_ROOT="${MINERU_BENCH_ROOT}/eval-tools"
TOOL_DIR="${TOOLS_ROOT}/OmniDocBench"
VENV_DIR="${MINERU_BENCH_ROOT}/venv-odb"
ARCHIVE="${MINERU_BENCH_ROOT}/incoming/omnidocbench.tar.gz"
LOG="${MINERU_BENCH_ROOT}/logs/omnidocbench-setup.log"
EXPECTED_COMMIT="c3e100b386d59b4ba1497786fb99b75220947c40"

exec > >(tee -a "${LOG}") 2>&1
echo "setup_started=$(date --iso-8601=seconds)"

if [[ ! -f "${ARCHIVE}" ]]; then
  echo "archive not found: ${ARCHIVE}" >&2
  exit 2
fi

if [[ -d "${TOOL_DIR}" ]]; then
  echo "tool directory already exists, skipping extraction: ${TOOL_DIR}"
else
  mkdir -p "${TOOLS_ROOT}"
  tar -xzf "${ARCHIVE}" -C "${TOOLS_ROOT}" --no-same-owner
fi

# The tree arrives from a Windows host, so its recorded ownership does not match
# the local uid and git refuses to read the repository. Taking ownership fixes
# the cause; a safe.directory exception would only silence the symptom.
chown -R "$(id -u):$(id -g)" "${TOOL_DIR}"

cd "${TOOL_DIR}"
actual_commit="$(git rev-parse HEAD)"
echo "omnidocbench_commit=${actual_commit}"
if [[ "${actual_commit}" != "${EXPECTED_COMMIT}" ]]; then
  echo "commit mismatch: expected ${EXPECTED_COMMIT}" >&2
  exit 1
fi

# The MinerU virtual environment is on PATH via env.sh; use the system
# interpreter explicitly so the evaluator never resolves to it by accident.
if [[ -x "${VENV_DIR}/bin/python" ]]; then
  echo "venv already exists: ${VENV_DIR}"
else
  "${MINERU_BENCH_ROOT}/bin/uv" venv --python /usr/bin/python3.10 "${VENV_DIR}"
fi

UV_DEFAULT_INDEX="https://mirrors.aliyun.com/pypi/simple" \
VIRTUAL_ENV="${VENV_DIR}" \
  "${MINERU_BENCH_ROOT}/bin/uv" pip install --python "${VENV_DIR}/bin/python" .

"${VENV_DIR}/bin/python" - <<'PY'
import apted
import Levenshtein
import lxml
import pandas
import numpy
print("apted", apted.__name__)
print("Levenshtein", Levenshtein.__version__)
print("numpy", numpy.__version__)
print("pandas", pandas.__version__)
PY

"${VENV_DIR}/bin/python" -m pip freeze \
  > "${MINERU_BENCH_ROOT}/logs/omnidocbench-environment-lock.txt" 2>/dev/null \
  || "${MINERU_BENCH_ROOT}/bin/uv" pip freeze --python "${VENV_DIR}/bin/python" \
    > "${MINERU_BENCH_ROOT}/logs/omnidocbench-environment-lock.txt"

echo "setup_completed=$(date --iso-8601=seconds)"
