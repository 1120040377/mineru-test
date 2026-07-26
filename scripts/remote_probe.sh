#!/usr/bin/env bash
set -u

echo "[identity]"
hostname
date --iso-8601=seconds
id

echo "[operating-system]"
cat /etc/os-release
uname -a

echo "[gpu]"
nvidia-smi
nvidia-smi \
  --query-gpu=index,name,uuid,driver_version,memory.total,memory.used,utilization.gpu,temperature.gpu,power.draw,power.limit \
  --format=csv,noheader,nounits

echo "[python]"
command -v python || true
command -v python3 || true
python --version 2>&1 || true
python3 --version 2>&1 || true
python -c 'import torch; print("torch", torch.__version__); print("torch_cuda", torch.version.cuda); print("cuda_available", torch.cuda.is_available()); print("device_count", torch.cuda.device_count()); print("device", torch.cuda.get_device_name(0) if torch.cuda.is_available() else "")' 2>&1 || true

echo "[cpu-memory]"
nproc
lscpu
free -h

echo "[storage]"
pwd
df -hT
lsblk -o NAME,SIZE,FSTYPE,TYPE,MOUNTPOINTS
findmnt -D

echo "[tools]"
for command_name in git curl wget unzip tar sha256sum docker uv pip pip3; do
  printf '%-12s ' "${command_name}"
  command -v "${command_name}" || true
done

echo "[gpu-processes]"
nvidia-smi --query-compute-apps=gpu_uuid,pid,process_name,used_memory --format=csv,noheader,nounits
