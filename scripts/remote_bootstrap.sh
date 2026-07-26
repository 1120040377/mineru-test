#!/usr/bin/env bash
set -euo pipefail

source /root/autodl-tmp/mineru-bench/env.sh

mkdir -p \
  "${MINERU_BENCH_ROOT}/bin" \
  "${MINERU_BENCH_ROOT}/cache/uv" \
  "${HF_HOME}" \
  "${MODELSCOPE_CACHE}" \
  "${TORCH_HOME}" \
  "${XDG_CACHE_HOME}" \
  "${XDG_CONFIG_HOME}" \
  "${XDG_DATA_HOME}" \
  "${TMPDIR}" \
  "${MINERU_BENCH_ROOT}/logs" \
  "${MINERU_BENCH_ROOT}/results"

echo "bootstrap_started=$(date --iso-8601=seconds)"

UV_INSTALLER="${TMPDIR}/uv-install.sh"
if [[ -x "${MINERU_BENCH_ROOT}/bin/uv" ]]; then
  echo "reusing existing uv installation"
else
  source /etc/network_turbo
  curl --proto '=https' --tlsv1.2 -LsSf https://astral.sh/uv/install.sh -o "${UV_INSTALLER}"
  env \
    UV_INSTALL_DIR="${MINERU_BENCH_ROOT}/bin" \
    UV_NO_MODIFY_PATH=1 \
    sh "${UV_INSTALLER}"
fi

uv --version

if [[ ! -x "${VIRTUAL_ENV}/bin/python" ]]; then
  if [[ ! -x /usr/bin/python3.10 ]]; then
    echo "missing required system interpreter: /usr/bin/python3.10" >&2
    echo "run remote_install_system_python.sh first" >&2
    exit 1
  fi
  uv venv --python /usr/bin/python3.10 --seed "${VIRTUAL_ENV}"
fi

unset http_proxy https_proxy HTTP_PROXY HTTPS_PROXY
UV_DEFAULT_INDEX=https://mirrors.aliyun.com/pypi/simple \
UV_TORCH_BACKEND=cu128 \
uv pip install \
  --python "${VIRTUAL_ENV}/bin/python" \
  "vllm==0.10.2" \
  "mineru[core]==3.4.0" \
  "pdftext==0.6.3" \
  "pypdfium2==4.30.0" \
  "pymupdf" \
  "pypdf"

python --version
python -c 'import torch; print("torch", torch.__version__); print("torch_cuda", torch.version.cuda); print("cuda_available", torch.cuda.is_available()); print("device", torch.cuda.get_device_name(0) if torch.cuda.is_available() else "")'
python -c 'import vllm; print("vllm", vllm.__version__)'
mineru --version

uv pip freeze --python "${VIRTUAL_ENV}/bin/python" \
  > "${MINERU_BENCH_ROOT}/logs/python-environment-lock.txt"

nvidia-smi \
  --query-gpu=index,name,driver_version,memory.total \
  --format=csv,noheader \
  > "${MINERU_BENCH_ROOT}/logs/bootstrap-gpu.txt"

df -h "${MINERU_BENCH_ROOT}"
echo "bootstrap_completed=$(date --iso-8601=seconds)"
touch "${MINERU_BENCH_ROOT}/logs/bootstrap.success"
