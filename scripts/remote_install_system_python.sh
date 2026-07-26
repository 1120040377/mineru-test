#!/usr/bin/env bash
set -euo pipefail

source /root/autodl-tmp/mineru-bench/env.sh
mkdir -p "${MINERU_BENCH_ROOT}/logs"

echo "system_python_install_started=$(date --iso-8601=seconds)"
unset http_proxy https_proxy HTTP_PROXY HTTPS_PROXY

export DEBIAN_FRONTEND=noninteractive
apt-get update
apt-get install -y --no-install-recommends \
  python3.10 \
  python3.10-venv \
  python3.10-dev \
  ca-certificates

/usr/bin/python3.10 --version
dpkg-query -W \
  -f='${binary:Package}\t${Version}\n' \
  python3.10 python3.10-minimal python3.10-venv python3.10-dev \
  libpython3.10-dev ca-certificates
echo "system_python_install_completed=$(date --iso-8601=seconds)"
