#!/usr/bin/env bash
set -euo pipefail

source /root/autodl-tmp/mineru-bench/env.sh

mkdir -p \
  "${MINERU_BENCH_ROOT}/logs" \
  "${HF_HOME}" \
  "${MODELSCOPE_CACHE}" \
  "${XDG_CONFIG_HOME}"

echo "model_download_started=$(date --iso-8601=seconds)"
echo "model_source=huggingface"
echo "model_type=all"
export HF_HUB_DISABLE_XET=1
echo "HF_HUB_DISABLE_XET=${HF_HUB_DISABLE_XET}"
source /etc/network_turbo

mineru-models-download --source huggingface --model_type all

unset http_proxy https_proxy HTTP_PROXY HTTPS_PROXY
echo "model_download_files:"
find \
  "${HF_HOME}" \
  "${MODELSCOPE_CACHE}" \
  "${XDG_CONFIG_HOME}" \
  /root/mineru.json \
  -type f \
  -printf '%s\t%p\n' \
  | sort -k2 \
  > "${MINERU_BENCH_ROOT}/logs/model-inventory.tsv"

find \
  "${HF_HOME}" \
  "${MODELSCOPE_CACHE}" \
  "${XDG_CONFIG_HOME}" \
  /root/mineru.json \
  -type f \
  -print0 \
  | sort -z \
  | xargs -0 -r sha256sum \
  > "${MINERU_BENCH_ROOT}/logs/model-sha256.txt"

wc -l \
  "${MINERU_BENCH_ROOT}/logs/model-inventory.tsv" \
  "${MINERU_BENCH_ROOT}/logs/model-sha256.txt"
du -sh "${HF_HOME}" "${MODELSCOPE_CACHE}" "${XDG_CONFIG_HOME}"
df -h "${MINERU_BENCH_ROOT}"
echo "model_download_completed=$(date --iso-8601=seconds)"
touch "${MINERU_BENCH_ROOT}/logs/model-download.success"
