# MinerU RTX 3090服务器部署指南

适用环境：

```text
Ubuntu 22.04
RTX 3090 24 GB
NVIDIA Driver 570.124.04
CUDA能力 12.8
50 GB数据盘挂载于/root/autodl-tmp
```

目标版本：

```text
Python 3.10.12
vLLM 0.10.2（CUDA 12.8）
MinerU 3.4.0
```

## 1. 部署原则

- 不升级或替换平台的NVIDIA驱动。
- 不使用CUDA 13版vLLM。
- 不把模型、缓存和批量输出放在30 GB系统盘。
- 不重定义系统 `HOME`。
- 不把密码放入命令行、脚本、日志或Git。
- 所有正式测试版本必须锁定并导出依赖清单。

## 2. 首次连接检查

```bash
nvidia-smi
cat /etc/os-release
df -hT
findmnt -D
free -h
```

重点确认：

- GPU是RTX 3090且无其他计算进程；
- 驱动为570.124.04，CUDA显示12.8；
- `/root/autodl-tmp`对应独立50 GB数据盘；
- 系统盘和数据盘没有异常占用。

容器里显示的宿主机总CPU/内存不一定等于实例配额，应另外保存：

```bash
cat /sys/fs/cgroup/cpu.max
cat /sys/fs/cgroup/memory.max
cat /sys/fs/cgroup/cpuset.cpus.effective
```

## 3. 上传测试包

本地通过 `scripts/server_remote.py` 上传：

```powershell
$env:UV_CACHE_DIR = Join-Path (Get-Location) '.uv-cache'
uv run --with paramiko python scripts\server_remote.py put `
  packages\mineru-bench-slim.zip `
  /root/autodl-tmp/mineru-bench/incoming/mineru-bench-slim.zip
uv run --with paramiko python scripts\server_remote.py put `
  packages\mineru-bench-slim.zip.sha256 `
  /root/autodl-tmp/mineru-bench/incoming/mineru-bench-slim.zip.sha256
```

服务器校验：

```bash
cd /root/autodl-tmp/mineru-bench/incoming
tr -d '\r' < mineru-bench-slim.zip.sha256 | sha256sum -c -
unzip -q mineru-bench-slim.zip -d /root/autodl-tmp/mineru-bench
cd /root/autodl-tmp/mineru-bench/mineru-bench-slim
sha256sum -c BUNDLE_SHA256SUMS
```

必须看到外层ZIP通过，包内637项全部通过。

## 4. 数据盘环境变量

部署使用 `scripts/remote_env.sh`。关键目录：

```bash
export MINERU_BENCH_ROOT=/root/autodl-tmp/mineru-bench
export VIRTUAL_ENV="${MINERU_BENCH_ROOT}/venv"
export UV_CACHE_DIR="${MINERU_BENCH_ROOT}/cache/uv"
export UV_PYTHON_INSTALL_DIR="${MINERU_BENCH_ROOT}/python"
export HF_HOME="${MINERU_BENCH_ROOT}/cache/huggingface"
export MODELSCOPE_CACHE="${MINERU_BENCH_ROOT}/cache/modelscope"
export TORCH_HOME="${MINERU_BENCH_ROOT}/cache/torch"
export XDG_CACHE_HOME="${MINERU_BENCH_ROOT}/cache/xdg"
export TMPDIR="${MINERU_BENCH_ROOT}/tmp"
```

不要添加：

```bash
export HOME=/root/autodl-tmp/...
```

## 5. 安装Python和uv

当前基础镜像虽然名称包含“PyTorch 2.8 / Python 3.12”，实际容器没有
`python`、`python3`、pip或PyTorch。不要只依赖镜像名称，先执行
`command -v python3`验证。

本机通过华为云Ubuntu源补齐系统Python，速度明显优于从GitHub下载uv独立
Python 3.12：

```bash
unset http_proxy https_proxy HTTP_PROXY HTTPS_PROXY
export DEBIAN_FRONTEND=noninteractive
apt-get update
apt-get install -y --no-install-recommends \
  python3.10 \
  python3.10-venv \
  python3.10-dev \
  ca-certificates
/usr/bin/python3.10 --version
```

`python3.10-dev`不是可选项：vLLM/Triton首次加载时会用系统gcc编译CUDA辅助
扩展，需要 `/usr/include/python3.10/Python.h`。缺少时模型下载和Torch CUDA
检查仍会通过，但API预加载阶段才失败。

再下载uv官方安装脚本到任务临时目录并创建数据盘虚拟环境：

```bash
source /root/autodl-tmp/mineru-bench/env.sh
mkdir -p "${MINERU_BENCH_ROOT}/bin" "${TMPDIR}"
if [[ -x "${MINERU_BENCH_ROOT}/bin/uv" ]]; then
  echo "reusing existing uv installation"
else
  source /etc/network_turbo
  curl --proto '=https' --tlsv1.2 -LsSf \
    https://astral.sh/uv/install.sh \
    -o "${TMPDIR}/uv-install.sh"
  env \
    UV_INSTALL_DIR="${MINERU_BENCH_ROOT}/bin" \
    UV_NO_MODIFY_PATH=1 \
    sh "${TMPDIR}/uv-install.sh"
fi
uv --version
uv venv --python /usr/bin/python3.10 --seed "${VIRTUAL_ENV}"
```

该平台访问GitHub/Hugging Face前应加载 `/etc/network_turbo`。进入PyPI依赖
安装阶段前取消代理：

```bash
unset http_proxy https_proxy HTTP_PROXY HTTPS_PROXY
```

## 6. 安装锁定依赖

```bash
source /root/autodl-tmp/mineru-bench/env.sh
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
```

不要在本机使用未锁定的：

```bash
pip install mineru[all]
```

否则依赖解析可能选择需要CUDA 12.9或13的较新vLLM。

注意：uv不会自动读取 `/etc/pip.conf`中的 `index-url`，必须通过
`UV_DEFAULT_INDEX`或 `--default-index`显式指定。`UV_TORCH_BACKEND=cu128`
会额外选择PyTorch官方CUDA 12.8轮子，不要用普通镜像中的CPU版Torch替代。

MinerU 3.4.0对 `pdftext`和 `pypdfium2`只有下限约束，但2026年的新版已经改变
原生文字抽取API。必须显式锁定 `pdftext==0.6.3`和
`pypdfium2==4.30.0`；否则图片输入可能正常，而原生文字PDF会出现
`PageChars object is not iterable`或 `PdfImage.get_pos`缺失。

## 7. 环境验证与锁定

```bash
source /root/autodl-tmp/mineru-bench/env.sh
python --version
python -c 'import torch; print(torch.__version__); print(torch.version.cuda); print(torch.cuda.is_available()); print(torch.cuda.get_device_name(0))'
python -c 'import vllm; print(vllm.__version__)'
mineru --version
uv pip freeze --python "${VIRTUAL_ENV}/bin/python" \
  > "${MINERU_BENCH_ROOT}/logs/python-environment-lock.txt"
```

预期：

```text
Python 3.10.12
Torch CUDA 12.8
CUDA available = True
GPU = NVIDIA GeForce RTX 3090
vLLM = 0.10.2
MinerU = 3.4.0
```

## 8. 下载模型

环境验证通过后再下载，不与软件安装混在一次正式计时中：

```bash
source /root/autodl-tmp/mineru-bench/env.sh
export HF_HUB_DISABLE_XET=1
source /etc/network_turbo
mineru-models-download -s huggingface -m all
```

如果Hugging Face在服务器地区速度不稳定，可改用MinerU支持的ModelScope来源；
一旦选定，同一轮硬件对比必须使用相同来源和完全相同的模型文件。下载完成后保存
模型目录大小、文件清单和哈希。

若出现 `cas-server.xethub.hf.co ... 401 Unauthorized`，这是平台代理与
Hugging Face Xet/CAS通道不兼容，不代表公开模型需要账号。保留失败日志并设置
`HF_HUB_DISABLE_XET=1`后重试普通HTTP/LFS；不要把访问令牌写进脚本或日志。

MinerU 3.4.0会把实际模型路径写入 `/root/mineru.json`。权重仍由 `HF_HOME`或
`MODELSCOPE_CACHE`落到数据盘；归档模型清单时要把这个小配置文件一并计算
SHA256。

## 9. 生成服务器派生测试集

```bash
source /root/autodl-tmp/mineru-bench/env.sh
cd /root/autodl-tmp/mineru-bench/mineru-bench-slim

python scripts/build_matched_pdf_pairs.py \
  --native-manifest manifests/public-native-text-balanced.csv \
  --native-index datasets/index/parsebench-2805a1d940f9/pdf_index.csv \
  --output-dir datasets/derived/parsebench-2805a1d940f9 \
  --manifest-dir manifests \
  --dpi 200 \
  --bundle-pages 50 200

python scripts/build_pdf_corpus.py \
  --dataset-dir datasets/source/OmniDocBench-aa1ee96d106d \
  --sample-index datasets/index/aa1ee96d106d/sample_index.csv \
  --output-dir datasets/derived/aa1ee96d106d \
  --manifest-dir manifests \
  --skip-long
```

派生时间不计入MinerU性能。

## 10. 测试前检查

```bash
source /root/autodl-tmp/mineru-bench/env.sh
nvidia-smi
df -h /root/autodl-tmp
python -m py_compile scripts/*.py tests/mock_mineru.py
```

资源监控冒烟测试：

```bash
python scripts/monitor_resources.py \
  --output-dir "${MINERU_BENCH_ROOT}/logs/monitor-smoke" \
  --duration 3 \
  --interval 1
head -n 5 "${MINERU_BENCH_ROOT}/logs/monitor-smoke/system_metrics.csv"
head -n 5 "${MINERU_BENCH_ROOT}/logs/monitor-smoke/gpu_metrics.csv"
test ! -f "${MINERU_BENCH_ROOT}/logs/monitor-smoke/monitor_errors.log" ||
  cat "${MINERU_BENCH_ROOT}/logs/monitor-smoke/monitor_errors.log"
```

正式结论应使用 `cpu_scope=cgroup-v2`、`memory_scope=cgroup-v2`和
`disk_scope=cgroup-v2`对应的容器配额指标。`host_`前缀字段只用于诊断宿主机
干扰，不能当作租用实例配额。首个CPU百分比为空是累计计数尚无前一个样本，属
正常现象。

正式测试要求：

- GPU无其他进程；
- 数据盘至少保留8～10 GB；
- 模型已经本地化；
- 测试清单全部能解析；
- 监控脚本能写入GPU和系统CSV；
- 冒烟测试成功后再执行完整矩阵。

## 11. 已知问题

### Linux校验Windows生成的SHA256文件失败

症状：

```text
filename\r: No such file or directory
```

处理：

```bash
tr -d '\r' < file.sha256 | sha256sum -c -
```

### 租赁页显示PyTorch镜像，但容器没有Python

不要依赖镜像说明猜测环境。先用 `command -v python` 和
`python --version`验证；缺失时用uv在数据盘安装独立Python。

本次实测发现GitHub代理下载uv独立Python 3.12只有约8.3 KiB/s。该平台更稳妥的
恢复方法是从已配置的华为云Ubuntu源安装 `python3.10` 和
`python3.10-venv`，再让uv基于 `/usr/bin/python3.10`创建数据盘虚拟环境。

### vLLM版本自动升级导致CUDA不匹配

固定 `vllm==0.10.2`，并在安装后同时检查：

```text
torch.__version__
torch.version.cuda
vllm.__version__
nvidia-smi
```

### 不应重定义HOME

只重定向任务缓存目录。保留系统HOME可避免SSH、安装器和系统配置发生意外变化。

## 12. 必须归档的文件

- `docs/server-deployment-log.md`
- `logs/bootstrap.log`
- `logs/python-environment-lock.txt`
- 模型下载日志和模型文件哈希
- `logs/bundle-sha256-check.log`
- 环境快照
- 派生PDF映射和SHA256
- 每次测试的参数、资源监控、结果CSV、错误日志和汇总报告
