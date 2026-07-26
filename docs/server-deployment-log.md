# MinerU 服务器部署操作日志

状态：进行中  
开始时间：2026-07-25  
服务器用途：RTX 3090 单卡 MinerU 性能测试与参数调优

本文记录实际执行过的操作、观察结果、失败现象、原因和修复。它是审计日志，不是
只保留成功步骤的理想化教程；整理后的可复用步骤见
`docs/server-deployment-guide.md`。

## 1. 安全与记录规则

- SSH 密码只保存在本地 `服务器信息.md`，不复制到本日志、命令行或远端日志。
- 首次连接采用 TOFU，后续连接必须校验已保存的主机密钥。
- 本地保存的 SSH Ed25519 指纹：
  `SHA256:liZ36vNCsNcNdXeWs4f+g5ZIhPM/ZihP834vxs8Ulqc`。
- 虚拟环境、模型、缓存、测试数据和结果都放在免费数据盘。
- 不修改宿主机 NVIDIA 驱动，不安装 CUDA 13运行时。
- 每次重要操作保留日志、版本或 SHA256，不用“最新版”代替实际版本。

## 2. 实际环境核验

| 项目 | 实际观察 |
|---|---|
| 容器主机名 | `autodl-container-8a9b418084-d3c2fee5` |
| 操作系统 | Ubuntu 22.04.5 LTS |
| 内核 | Linux 5.15.0-136-generic |
| GPU | NVIDIA GeForce RTX 3090，24,576 MiB |
| GPU UUID | `GPU-ffba6edc-08fc-570a-91b3-14f1c1bc8631` |
| 驱动 | 570.124.04 |
| `nvidia-smi` CUDA能力 | 12.8 |
| 空闲GPU状态 | 1 MiB显存、0%利用率、无计算进程 |
| GPU功耗上限 | 350 W |
| 数据盘 | `/root/autodl-tmp`，50 GB，初始几乎为空 |
| 系统盘 | 30 GB overlay |
| 共享目录 | `/autodl-pub`，不作为正式测试输入目录 |
| Swap | 0 |

`lscpu` 和 `free` 在容器中显示宿主机的192个逻辑CPU和755 GiB内存，不能直接
当作租赁配额。cgroup v2核验结果：

```text
cpu.max                 = 2000000 100000 = 20核配额
memory.max              = 96636764160字节 = 90 GiB
cpuset.cpus.effective   = 0-191
```

容器可调度到宿主机全部逻辑CPU，但总CPU时间受20核配额限制。后续监控必须优先
采集 `cpu.stat`、`cpu.max`、`memory.current`和`memory.max`，不能把
`/proc/stat`、`/proc/meminfo`的宿主机视图当成实例利用率。

为此已修改 `scripts/monitor_resources.py`：

- `cpu_util_pct`优先表示相对20核配额的cgroup CPU利用率；
- `mem_*`优先表示90 GiB cgroup内存；
- `disk_*`优先读取cgroup v2 `io.stat`；
- 同时保留 `host_cpu_util_pct`、`host_mem_*`和`host_disk_*`作为诊断信息；
- CSV增加 `cpu_scope`、`memory_scope`、`disk_scope`，避免口径不透明。

## 3. 目录约定

服务器工作根目录：

```text
/root/autodl-tmp/mineru-bench/
├── bin/                     # uv等工具
├── cache/                   # uv/Hugging Face/ModelScope/PyTorch缓存
├── config/                  # XDG配置
├── incoming/                # 上传的ZIP与外层SHA256
├── logs/                    # 安装、校验和环境锁文件
├── mineru-bench-slim/       # 解压后的测试项目
├── python/                  # uv管理的Python
├── results/                 # 汇总结果
├── share/                   # XDG数据
├── tmp/                     # 测试临时文件
├── venv/                    # MinerU虚拟环境
└── env.sh                   # 统一环境变量
```

## 4. 时间线

### 4.1 SSH连接与主机密钥

操作：

- 本机缺少 `plink/pscp`，只有 Windows OpenSSH。
- 新增 `scripts/server_remote.py`，通过 Paramiko从本地服务器信息读取凭据。
- 密码不作为参数传入进程，也不打印到日志。
- 首次连接保存主机密钥到本地 `.server_known_hosts`。

结果：

- 连接成功。
- 主机密钥指纹已固定，后续如发生变化，连接应停止而不是自动接受。

### 4.2 只读环境探针

上传并执行 `scripts/remote_probe.sh`，收集：

- OS和内核；
- GPU、驱动、显存、温度、功耗及GPU进程；
- Python、PyTorch是否存在；
- CPU、内存、Swap；
- 磁盘、挂载点；
- Git、curl、wget、unzip等基础工具。

结果：

- GPU、驱动和数据盘与租赁页一致。
- 数据盘真实挂载点为 `/root/autodl-tmp`。
- 容器中没有 `python`、`python3`、PyTorch、pip或uv。

### 4.3 测试包上传与校验

上传文件：

```text
mineru-bench-slim.zip
mineru-bench-slim.zip.sha256
```

本地ZIP：

```text
字节数：297,860,694
SHA256：89df7ba25f2044f8000190cd163a2c0185e9c5a6a9e1d61324e8fab988ebdf2e
```

上传耗时约14秒。SFTP确认远端字节数与本地一致。

第一次外层校验失败：

```text
mineru-bench-slim.zip\r: No such file or directory
```

原因：

- Windows `Path.write_text()`产生CRLF。
- Linux `sha256sum -c`把行尾 `\r`当成文件名的一部分。

修复：

- 远端校验使用 `tr -d '\r'` 后再传给 `sha256sum -c -`。
- 本地 `build_server_bundle.py` 改为 `write_bytes()`，以后固定写LF。
- ZIP内容和哈希没有变化，因此无需重传大文件。

最终结果：

```text
ZIP外层校验：通过
包内逐文件校验：637/637
OmniDocBench原图：296
ParseBench原生PDF：300
解压后项目：304 MiB
上传区：285 MiB
数据盘已用：588 MiB
```

### 4.4 vLLM与CUDA版本选择

最初候选为 `vLLM 0.12.0`。查询官方发布信息后确认：

- `vLLM 0.12.0` 默认使用 PyTorch 2.9.0和CUDA 12.9。
- 当前服务器驱动页面明确为CUDA 12.8。
- 直接安装会偏离约定环境并增加运行时兼容风险。

修正后的锁定目标：

```text
Python 3.10（平台下载链路验证后由3.12调整）
PyTorch 2.8 / CUDA 12.8依赖族
vLLM 0.10.2
MinerU 3.4.0
```

`vLLM 0.10.2` 的官方二进制为CUDA 12.8构建；MinerU 3.4.0声明允许
`vllm>=0.10.1.1,<0.22.0`。

### 4.5 环境变量安全修正

第一次后台启动被本地安全策略拒绝。

原因：

- 初版 `remote_env.sh` 把通用 `HOME`改成数据盘路径。
- 重定义 `HOME`可能影响SSH、系统工具和第三方安装器，风险范围过大。

修复：

- 保留系统 `HOME=/root`。
- 只设置任务专用变量：`UV_CACHE_DIR`、`HF_HOME`、
  `MODELSCOPE_CACHE`、`TORCH_HOME`、`XDG_CACHE_HOME`、
  `XDG_CONFIG_HOME`、`XDG_DATA_HOME`和`TMPDIR`。
- 重新上传修正后的环境脚本和安装脚本。

### 4.6 MinerU环境安装

后台安装启动时间：

```text
2026-07-25T14:30:25+08:00
```

安装日志：

```text
/root/autodl-tmp/mineru-bench/logs/bootstrap.log
```

当前已观察到：

```text
uv目标版本：安装器实际解析为0.11.32
首次下载：约3分钟仅到1,069,056字节，连接停止增长
```

新增问题：

- 容器提供 `/etc/network_turbo`，用于GitHub和Hugging Face学术资源加速。
- 首次安装没有加载该环境，Astral/GitHub下载停滞。
- 处理方式是安全终止已核验命令路径的后台安装进程，保留日志，加载加速环境后
  重启；进入PyPI依赖安装前取消代理，避免其他包源变慢。
- 加速代理首次下载uv时仍出现 `curl: (18) transfer closed`，官方安装器随后自动
  尝试备用GitHub地址；保留该输出用于判断是否需要改为可续传下载。
- uv的Python 3.12独立运行时下载连续约12秒只增长102,105字节，实测约
  8.3 KiB/s。进程并非死锁，但按此速度仅32.6 MiB就需要约一小时，不能作为
  按小时租用服务器的合理部署路径。
- 终止前验证根进程命令必须精确等于
  `bash /root/autodl-tmp/mineru-bench/remote_bootstrap.sh`，再递归终止其子进程，
  没有使用模糊进程名批量杀进程。
- 检查到系统APT源已经指向华为云Ubuntu镜像。执行 `apt-get update` 后通过
  `python3.10`、`python3.10-venv`安装系统解释器：APT共获取约87.6 MB，
  耗时约19秒，Python实际版本为3.10.12。
- 因此本机最终采用Ubuntu 22.04原生Python 3.10.12，而不是继续等待Python
  3.12独立运行时。MinerU 3.4.0和vLLM 0.10.2均支持该版本；GPU依赖版本不变。
- APT安装时出现两条
  `find: '/usr/lib/python3': No such file or directory`，发生在补齐缺失的
  Python基础包之前。整个dpkg事务最终成功，`python3.10 --version`和四个
  关键包版本均已验证，因此它属于镜像不完整引起的可恢复提示，不是最终失败。

第三次环境安装启动时间：

```text
2026-07-25T14:44:56+08:00
```

系统Python安装的完整日志：

```text
/root/autodl-tmp/mineru-bench/logs/system-python-install.log
```

第三次环境安装重试发现新的幂等性问题：

- 原脚本每次重跑都重新执行uv安装器，即使
  `/root/autodl-tmp/mineru-bench/bin/uv`已经完整可用。
- 本轮下载只剩32,967字节时再次出现 `curl: (18)`，安装器返回失败，导致后续
  虚拟环境创建和依赖安装没有开始。
- 修复为：先检查任务数据盘内的uv可执行文件，存在时直接复用并输出版本；
  仅在确实缺失时才访问网络。这样脚本可安全重跑，也避免把瞬时下载故障扩大为
  整个部署失败。
- 依赖解析运行约6分钟后，uv缓存仍只有约24 MiB；检查发现系统
  `/etc/pip.conf`虽然配置了阿里云PyPI，但uv不读取pip的索引配置，仍访问
  `https://pypi.org/simple`。
- 对MinerU索引页实测：官方PyPI为40,228字节/1.22秒，阿里云为22,919字节/
  0.246秒。后者吞吐约为前者2.8倍，且连接建立更快。
- 保留已有uv缓存后安全重启依赖安装，显式设置
  `UV_DEFAULT_INDEX=https://mirrors.aliyun.com/pypi/simple`。
  `UV_TORCH_BACKEND=cu128`继续负责选择PyTorch CUDA 12.8专用索引，因此此优化
  不改变Torch/CUDA版本约束。

### 4.7 资源监控脚本校正与冒烟测试

初版 `monitor_resources.py`读取容器可见的宿主机 `/proc`，会把192个逻辑CPU和
约755 GiB宿主机内存当作租用实例资源，无法回答“分配的20核、90 GiB是否成为
瓶颈”。

修复后：

- CPU优先读取cgroup v2的 `cpu.stat`和`cpu.max`，利用率以20核配额为100%；
- 内存优先读取 `memory.current`、`memory.max`及swap配额；
- 磁盘I/O优先汇总cgroup v2的 `io.stat`；
- 同时保留宿主机 `/proc`值，字段明确加 `host_`前缀，便于诊断但不用于实例
  性能结论；
- GPU继续通过 `nvidia-smi`采集利用率、显存、功耗、温度和时钟。
- `capture_environment.py`也同步保存 `cpu.max`、`cpu.stat`、
  `cpuset.cpus.effective`、内存/swap控制文件和 `io.stat`，确保每次case的环境
  快照能复核当时配额，而不是只依赖本次部署记录。

3秒服务器冒烟测试结果：

```text
cpu_scope=cgroup-v2
cpu_quota_cores=20.0
memory_scope=cgroup-v2
mem_total_mib=92160.0
disk_scope=cgroup-v2
GPU=NVIDIA GeForce RTX 3090
GPU memory_total_mib=24576.0
```

首个CPU样本没有百分比是正常行为：计算利用率至少需要前后两个累计计数。第二、
第三个样本已得到容器CPU利用率。无采集异常时脚本不创建
`monitor_errors.log`；冒烟命令最后直接 `cat`这个可选文件而返回1，但三份CSV
均已成功生成。后续检查改为 `test -f ... && cat ... || true`。

### 4.8 服务器执行子集

为兼顾按小时成本、30/50 GB磁盘限制和文件级追溯，新增
`build_server_test_manifests.py`，固定随机种子 `20260724`生成：

| 清单 | 行数 | SHA256 | 用途 |
|---|---:|---|---|
| `server-smoke-3.csv` | 3 | `5b01d31143ecb62a4d939f1ae74e3c0e00b2824fc3c27bd54d93e4a8cfa4b69e` | 三类困难页各1页，验证端到端链路 |
| `server-perf-30.csv` | 30 | `a98ff5677d2632da998aeefa8879be1dd74fe58962790f2c42cf836a90e4a622` | 公式/版面/表格困难页各10页 |
| `server-matched-native-30.csv` | 30 | `c882eeb300764229d2b3a59e8b3a93f7d0f66e3cfae57df7526c514152cfab98` | 同页原生PDF性能 |
| `server-matched-raster-30.csv` | 30 | `5ebe41e9f913cffd4255238a3077765796be222faec704b319809815fbb2cd52` | 同页200 DPI扫描PDF性能；以服务器生成文件为准 |

`manifests/server-subset-summary.json`同时保存三份源清单SHA256、所有入选
`sample_id`和四份输出清单SHA256。四份清单从本地原样上传到服务器，不能在两端
分别随机生成，避免创建时间或抽样状态不同造成索引漂移。完整296页
`public-quality-hard.csv`继续保留，用于最终候选参数的质量/正确性复验。

服务器使用PyMuPDF 1.28.0重新生成扫描PDF后，完整
`public-matched-raster.csv`的SHA256为
`b22b55f5eed9efdca81af06a015a42232b36b8e442074c6826e79857593d7777`，
与本地预生成版不同。样本ID和页面内容不变，但派生PDF二进制及其
`source_sha256`会受生成库版本影响。已在服务器按实际文件重新生成30对清单，并
将扫描小清单和 `server-subset-summary.json`下载回本地；本地文件SHA256分别为
`5ebe41...cd52`和
`3e77b3009d4f0395dee5b7a9f1e79ba405da889656817b2b9b79a8cdd7accfc2`。

### 4.9 模型下载

MinerU 3.4.0实际帮助确认下载参数为：

```text
--source [auto|huggingface|modelscope]
--model_type [pipeline|vlm|all]
```

首次执行Hugging Face全模型下载时，`huggingface_hub`自动选择Xet/CAS通道，
平台代理访问 `cas-server.xethub.hf.co`返回 `401 Unauthorized`。公开仓库元数据
可访问，错误发生在Xet对象重建请求，并非模型私有或账号权限缺失。本次失败只写入
约52 KiB Hugging Face元数据。

修复：

- 保留首次完整Python堆栈到 `logs/model-download.log`；
- 设置Hugging Face Hub官方变量 `HF_HUB_DISABLE_XET=1`，强制使用普通HTTP/LFS；
- 继续使用平台 `/etc/network_turbo`访问Hugging Face；
- 以追加模式重启同一下载脚本，成功后生成文件大小清单和逐文件SHA256；
- 如果普通Hugging Face路径仍无法完成，才切换MinerU原生支持的ModelScope源，
  并在结论中明确记录源发生变化。

Pipeline模型下载完成后，MinerU把模型路径配置写到 `/root/mineru.json`，而不是
任务的XDG配置目录。这是MinerU 3.4.0的实际行为；文件很小且运行时需要，保留在
30 GB系统盘。模型权重仍全部位于50 GB数据盘。模型清单和SHA256范围已补充
`/root/mineru.json`，避免只归档权重而遗漏实际生效的路径配置。

### 4.10 首次结果回传工具修复

第一次调用 `server_remote.py get`准备把服务器派生清单同步回本地时，Paramiko
在传输前抛出：

```text
TypeError: SFTPClient.get() got an unexpected keyword argument 'confirm'
```

原因是 `SFTPClient.put()`支持 `confirm`，但 `get()`没有该参数。删除无效参数
后仍保留原有的双端字节数比较：下载前读取远端size，下载后读取本地size，不一致
即报错。因此修复没有降低回传完整性校验。

最终成功的依赖安装阶段：

```text
开始：2026-07-25T14:55:22+08:00
完成：2026-07-25T15:01:53+08:00
本阶段耗时：6分31秒
从首次尝试到完成：31分28秒（包含所有失败诊断和重试）
依赖解析：202个包，3.69秒
```

最终验证值：

```text
Python             3.10.12
PyTorch            2.8.0+cu128
torch.version.cuda 12.8
CUDA available     True
GPU                NVIDIA GeForce RTX 3090
vLLM               0.10.2
MinerU             3.4.0
```

安装完成时虚拟环境约9.7 GiB、uv缓存约9.8 GiB，数据盘已用约21 GiB。为在免费
50 GB数据盘内给模型和测试输出保留空间，完成版本验证和依赖freeze后执行
`uv cache clean`，删除46,562个可重新下载的文件、释放约9.7 GiB；清理后数据盘
约已用11 GiB、可用40 GiB。虚拟环境、模型、数据集和日志均未删除。

从Windows调用远端清理命令时，前两次因为PowerShell、uv子进程和argparse之间
的嵌套引号被错误拆分，只输出本地帮助/参数错误，没有建立SSH会话，也没有执行
清理。最终改用不包含嵌套引号的精确路径验证表达式后成功。远程复杂命令应优先
固化成已审查脚本上传执行；短命令也应避免在多层shell间混用 `\"`。

首次启动预加载API时，vLLM已经成功进入模型初始化，但Triton运行时用gcc编译
`cuda_utils.c`失败。只读核验结果：

```text
/usr/include/python3.10/Python.h = 缺失
gcc = 11.4.0，已安装
build-essential = 已安装
libcuda.so / libcuda.so.1 = 已存在
```

因此只需补装 `python3.10-dev`（会带入 `libpython3.10-dev`），不需要重装gcc、
CUDA Toolkit或NVIDIA驱动。启动脚本检测到API子进程退出后也随即退出；GPU显存
恢复到1 MiB，无遗留推理进程。首次完整失败堆栈保存在
`logs/api-3090-w64-c1.log`。

原生文字PDF测试又发现传递依赖的向前不兼容：

```text
MinerU 3.4.0声明：pdftext>=0.6.3、pypdfium2>=4.30.0
解析到：pdftext 0.7.1、pypdfium2 5.10.1
错误1：TypeError: 'PageChars' object is not iterable
错误2：'PdfImage' object has no attribute 'get_pos'
```

30份原生PDF诊断轮次只有13份成功、17份失败，成功率43.33%；预热也失败。图片
输入此前不触发原生文字抽取路径，因此3页冒烟和30页图片基线均未暴露该问题。

下载但不安装旧版官方轮子进行离线检查后确认：

- `pdftext 0.6.3`精确依赖 `pypdfium2==4.30.0`；
- 0.6.3的 `get_chars()`返回普通list，符合MinerU的迭代用法；
- pypdfium2 4.30.0的 `PdfImage.get_pos()`存在；
- 当前0.7.1/5.10.1恰好都移除了MinerU 3.4.0正在调用的接口。

修复目标因此锁定为 `pdftext==0.6.3`和 `pypdfium2==4.30.0`，并写入
`remote_bootstrap.sh`直接依赖。诊断轮次保留但标记为不兼容环境，不进入硬件
性能结论；修复后必须用完全相同的30份清单重跑。

### 4.11 模型下载结果

```text
开始：2026-07-25T15:05:05+08:00
完成：2026-07-25T15:14:49+08:00
耗时：9分44秒
来源：huggingface（HF_HUB_DISABLE_XET=1，走平台/etc/network_turbo）
```

实际落盘两个仓库：

| 仓库 | 用途 | 大小 |
|---|---|---:|
| `opendatalab/MinerU2.5-Pro-2605-1.2B` | VLM/hybrid后端 | 2.2 GiB |
| `opendatalab/PDF-Extract-Kit-1.0` | pipeline后端 | 2.5 GiB |

合计111个文件、4,923,650,000字节，缓存目录 `cache/huggingface`占4.6 GiB。
逐文件大小和SHA256分别记录在 `logs/model-inventory.tsv`和
`logs/model-sha256.txt`，路径配置在 `/root/mineru.json`。切换到ModelScope的
备用方案没有启用，本轮全部模型来自Hugging Face。

### 4.12 服务器派生测试数据

```text
完成：2026-07-25T15:11:35+08:00
ParseBench派生集 SHA256SUMS：307项
OmniDocBench派生集 SHA256SUMS：298项
```

日志为 `logs/derived-build.log`，逐文件校验结果分别在
`logs/derived-parsebench-sha256-check.log`和
`logs/derived-quality-sha256-check.log`。

### 4.13 冒烟测试

补装 `python3.10-dev`解决Triton编译 `cuda_utils.c`失败后，API首次健康启动，
冷启动约47～49秒（8次启动实测区间）。

| case | 文档 | 成功率 | 墙钟 | P50 |
|---|---:|---:|---:|---:|
| `3090-hybrid-medium-w64-c1-smoke3` | 3 | 100.00% | 48.25 s | 16.10 s |

冒烟使用图片输入，因此没有触发原生PDF文字抽取路径，这也是4.10中
`pdftext`不兼容问题直到30份原生PDF轮次才暴露的原因。

### 4.14 pdftext修复后的配对基线

同一份30页配对清单在修复前后的对比：

| case | 成功率 | 墙钟 | 说明 |
|---|---:|---:|---|
| `3090-hybrid-medium-w64-c1-native30` | 43.33% | 322.30 s | 诊断轮，环境不兼容，不进入结论 |
| `3090-hybrid-medium-w64-c1-native30-fixed` | 100.00% | 398.90 s | `pdftext==0.6.3`+`pypdfium2==4.30.0` |
| `3090-hybrid-medium-w64-c1-raster30-fixed` | 100.00% | 429.50 s | 同页200 DPI扫描版 |

配对结论：扫描版墙钟时间比原生版高7.67%，吞吐低7.12%；逐页耗时比中位数
1.0823x，24页更慢、6页更快。GPU平均利用率从1.48%升到8.98%。差距最大的一页
是 `pb-2669731236a4610f`（`text_dense__legalRef`），扫描版1.9968倍。明细见
`results/comparisons/native-vs-raster-c1/`。

注意：扫描清单缺少 `official_sample_id`字段，对比报告中的官方样本名由原生
清单补全，两侧 `sample_id`集合完全一致这一重校验仍然生效。

### 4.15 并发扫描（30页困难集）

manifest SHA256 `a98ff5677d2632da998aeefa8879be1dd74fe58962790f2c42cf836a90e4a622`，
后端 `hybrid-engine medium`，处理窗口64，渲染线程3，`repeats=1`、`warmup=1`。

| 并发 | 成功率 | 墙钟(s) | 页/s | 相对c1 | 逐档增益 | P50(s) | P95(s) | GPU均值 | CPU均值 | 千页成本 |
|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|
| 1 | 100.00% | 479.25 | 0.0626 | — | — | 15.57 | 20.00 | 10.96% | 30.55% | 6.5674 |
| 2 | 100.00% | 279.80 | 0.1072 | +71.28% | +71.28% | 17.85 | 23.66 | 17.52% | 43.32% | 3.8343 |
| 3 | 100.00% | 220.00 | 0.1364 | +117.84% | +27.18% | 20.57 | 28.97 | 18.72% | 54.26% | 3.0148 |
| 4 | 100.00% | 185.40 | 0.1618 | +158.49% | +18.66% | 23.02 | 32.62 | 23.42% | 63.12% | 2.5407 |
| 6 | 100.00% | 161.00 | 0.1863 | +197.67% | +15.16% | 29.96 | 41.12 | 23.39% | 72.38% | 2.2063 |

显存峰值全程在13,782～14,198 MiB，占24 GiB卡的56～58%，没有接近OOM。

按 `mineru-evaluation-plan.md` 第5节的拐点定义逐条核对到并发6：

```text
吞吐提升 < 10%        未触发（c4→c6仍有15.16%）
P95 延迟增加 > 50%    已触发（相对c1，c4为+63%、c6为+106%）
失败率 > 0.5%         未触发（全部100%成功）
OOM/服务重启          未发生
CPU 平均使用率 > 90%  未触发（c6为72.38%）
```

因此并发6不是用吞吐判据测到的拐点，而是主动停止加压的位置。GPU平均利用率
只有23%而CPU已到72%，说明瓶颈在20核CPU配额而不是3090，需要补一档更高并发
才能把拐点钉死。这一点在4.18补测。

### 4.16 50页长文档与处理窗口初测

首批长文档用例使用 `warmup=0`、`repeats=1`：

| case | 窗口 | 输入 | 成功率 | 墙钟(s) | 页/s | GPU均值 | CPU均值 | 千页成本 |
|---|---:|---|---:|---:|---:|---:|---:|---:|
| `w64-c1-long50-raster` | 64 | 扫描 | 100.00% | 135.29 | 0.3696 | 33.10% | 48.51% | 1.1124 |
| `w32-c1-long50-raster` | 32 | 扫描 | 100.00% | 117.36 | 0.4260 | 40.29% | 14.27% | 0.9650 |
| `w16-c1-long50-raster` | 16 | 扫描 | 100.00% | 132.34 | 0.3778 | 38.01% | 24.31% | 1.0881 |
| `w64-c1-long50-native` | 64 | 原生 | 100.00% | 56.45 | 0.8857 | 17.43% | 12.41% | 0.4642 |

两个重要观察：

- 50页单文档的页吞吐是30份单页文档的6～14倍（0.37～0.89 vs 0.0626 页/s）。
  单页文档的每请求固定开销占主导，因此容量结论必须按文档形态分别给出，不能
  用单页困难集的吞吐去推算长文档产能。
- 这一批不能用来定窗口。`warmup=0`意味着每个配置的第一份也是唯一一份文档
  承担了冷态代价；三个扫描配置的CPU均值相差3.4倍（14.27%～48.51%）而工作量
  完全相同，说明单次测量的噪声大于窗口本身的差异。原生用例还是在同一个API
  上热态执行的，与冷态的扫描用例不可直接比较。

因此窗口曲线在4.18用 `warmup=1`、`repeats=3`重测，原始四个用例保留为过程
记录，不进入参数结论。

### 4.17 批次执行器

逐个用例手工重启API容易漏掉停服校验，也无法在断开SSH后继续。新增
`scripts/remote_run_matrix.sh`：

- 输入是一份计划CSV，每行描述一组API参数和对应用例；
- 每步先停掉所有仍在运行的API（复用 `remote_stop_api.sh`的精确命令行校验），
  再按本行参数启动，健康检查通过后才执行用例；
- 停不掉或起不来时立即终止整批，不把用例记到错误的参数上；
- 结果目录已存在时跳过该步而不是覆盖；
- 批次日志、逐步状态和完成标记分别写入 `logs/batch-<id>.log`、
  `.state`和`.done`，批次ID不允许复用。

计划文件与脚本上传后两端SHA256一致才启动。

### 4.18 参数扫描的输入类型约束

`server-perf-30.csv`的30个输入全部是OmniDocBench的PNG页面图片，不是PDF。
因此 `MINERU_PDF_RENDER_THREADS`在这个子集上不参与工作，用它扫描渲染线程
只会得到全是噪声的曲线。同理，处理窗口对单页输入也几乎没有作用，这是4.16
把窗口曲线放在50页长文档上的原因。

约束记录如下，后续阶段D的单因素扫描按此选择子集：

| 参数 | 有效子集 | 无效子集 | 原因 |
|---|---|---|---|
| `MINERU_API_MAX_CONCURRENT_REQUESTS` | 全部 | — | 影响请求排队 |
| `MINERU_PROCESSING_WINDOW_SIZE` | 长文档 | 单页 | 窗口按页分批 |
| `MINERU_PDF_RENDER_THREADS` | PDF输入 | 图片输入 | 图片不经过PDF渲染 |

### 4.19 环境快照补齐API实际参数

`capture_environment.py`原来只记录benchmark进程自己的环境变量。API是由
`remote_start_api_baseline.sh`用 `env VAR=... mineru-api`单独启动的进程，
因此窗口、API并发和渲染线程从来没有进入过 `results/<case_id>/environment.json`，
只能靠 `case_id`字符串和服务器上的 `logs/api-<label>.env`反推。目录名是标签
不是证据，这是一个追溯缺口。

修复：

- `capture_environment.py`新增 `--api-url`，记录 `/health`返回的
  `processing_window_size`和`max_concurrent_requests`，这是运行时的权威值；
- 新增 `--api-env-file`，记录启动器写下的完整参数文件及其SHA256，覆盖
  `/health`不返回的渲染线程和线程池设置；
- `run_case.sh`默认传入 `--api-url`，批次执行器额外传入对应的
  `--api-env-file`；
- `remote_start_api_baseline.sh`支持 `MINERU_INTRA_OP_NUM_THREADS`和
  `MINERU_INTER_OP_NUM_THREADS`，未指定时写成
  `auto (not exported, runtime default)`，把"选择了默认值"和"设置了这个数"
  区分开。

批次01执行期间没有替换服务器上的脚本，避免同一批次内前后用例使用不同版本；
因此批次01的4个窗口用例的参数证据仍在 `logs/batch-batch01.log`和
`logs/api-<label>.env`中，批次结束后再上传新版本。

### 4.20 批次01结果

```text
开始：2026-07-25T17:29:46+08:00
完成：2026-07-25T18:00:35+08:00
5个用例全部退出码0
```

并发8补测结果：

| 并发 | 成功率 | 墙钟(s) | 页/s | 逐档增益 | P50(s) | P95(s) | GPU均值 | CPU均值 | 千页成本 |
|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|
| 8 | 100.00% | 142.85 | 0.2100 | +12.71% | 35.70 | 49.26 | 21.54% | 73.41% | 1.9576 |

吞吐增益12.71%仍高于10%阈值，因此按吞吐判据到并发8依然没有拐点。CPU平均从
并发6的72.38%只升到73.41%，GPU平均反而略降，说明继续加压不再换来资源占用的
提升。首个触发拐点条件的仍是并发4（P95相对基线+63.08%），按计划取前一档，
在线场景生产建议并发3。判据由 `summarize_concurrency_sweep.py`逐档核对后
自动写入报告，不再由人工在报告末尾叙述。

窗口曲线重测（`warmup=1`、`repeats=3`）：

| 窗口 | 单次均值(s) | 最小 | 最大 | 标准差 | 变异系数 | 页/s | 千页成本 |
|---:|---:|---:|---:|---:|---:|---:|---:|
| 16 | 77.43 | 75.94 | 79.10 | 1.58 | 2.05% | 0.6457 | 0.6367 |
| 32 | 70.78 | 69.80 | 71.50 | 0.88 | 1.24% | 0.7064 | 0.5820 |
| 48 | 69.03 | 68.50 | 69.30 | 0.46 | 0.67% | 0.7243 | 0.5676 |
| 64 | 66.23 | 65.54 | 67.05 | 0.76 | 1.15% | 0.7549 | 0.5446 |

结论与4.16的首批测量完全相反：

- 首批单次测量给出的排序是32 < 16 < 64（32最快），重测后的排序是
  64 < 48 < 32 < 16，且随窗口增大单调下降。
- 差异来自冷态代价。以窗口16为例，首批单次132.34秒，重测三次的均值77.43秒，
  单次测量比稳态高70.9%。`warmup=0`时唯一的那份文档同时承担了预热。
- 因此4.16的窗口结论作废，不进入参数结论；4.16的数据保留为过程记录。

窗口64与次优的48相差2.80秒。判定方法从"差值是否超过最大重复间标准差的两倍"
改为Welch检验：两组均值差的标准误为0.51秒，自由度3，95%半宽1.63秒，差值超出
该区间，差异可判定。前一种写法拿最吵一档的单次标准差和原始差值相比，会低估
显著性——三次重复时，均值的不确定度是标准误而不是单次波动。

本轮扫描到的最大窗口64仍是最快的一档，上界没有测到，批次02补测96和128。

### 4.21 质量评测环境

```text
OmniDocBench commit：c3e100b386d59b4ba1497786fb99b75220947c40
虚拟环境：/root/autodl-tmp/mineru-bench/venv-odb（Python 3.10.12）
依赖锁定：logs/omnidocbench-environment-lock.txt
完成：2026-07-25T18:09:06+08:00
```

评测器装在独立虚拟环境而不是MinerU环境里：OmniDocBench锁定
`numpy==1.24.4`和`pandas==2.0.3`，装到已经产出性能数据的PyTorch 2.8环境旁边
会改变那个环境本身。

从Windows打包上传的仓库带着不匹配的属主元数据，`git rev-parse`拒绝读取。
处理方式是解压后 `chown`取得属主，而不是加 `safe.directory`例外——后者只
掩盖症状。

服务器上的 `OmniDocBench.json`是296条的精简版，与 `public-quality-hard.csv`
的296个样本逐一对应，覆盖率296/296，图片296张。

`build_omnidocbench_predictions.py`把MinerU的
`outputs/<task_id>/<stem>/<backend>_auto/<stem>.md`导出为评测器要求的
`<官方图片名>.md`，并生成预测索引（`sample_id`、`task_id`、预测文件SHA256），
使质量分数可以反查到产生它的任务。后端目录名用通配匹配，预测集不会悄悄变成
只适用于某一个后端。用3页冒烟用例验证：导出3/3，文件名与GT的 `image_path`
一致。

本轮不做CDM公式指标：它需要单独的渲染环境。报告只包含文本/公式的编辑距离、
表格TEDS和阅读顺序编辑距离，CDM明确标为本轮不覆盖。

### 4.22 批次02结果

并发扫描补到16档后，两条拐点判据都有了答案：

| 并发 | 页/s | 逐档增益 | P95(s) | P95相对基线 | CPU均值 | 千页成本 |
|---:|---:|---:|---:|---:|---:|---:|
| 12 | 0.2252 | +7.25% | 68.79 | +243.89% | 78.95% | 1.8253 |
| 16 | 0.2413 | +7.12% | 85.38 | +326.83% | 80.95% | 1.7040 |

```text
P95 判据首次触发：并发4    -> 在线生产建议并发3
吞吐判据首次触发：并发12   -> 离线批处理建议并发8
```

全程成功率100%，显存峰值最高15,630 MiB（24 GiB卡的63.6%），没有OOM或服务
重启。CPU平均从并发8的73.41%只升到并发16的80.95%，GPU平均始终低于25%。

窗口扫描补测96和128后，出现一个可以证伪的预期。MinerU的实现是：

```python
configured_window_size = get_processing_window_size(default=64)
effective_window_size = min(page_count, configured_window_size)
```

对50页文档，配置64、96、128的**有效窗口都是50**，是同一个配置。实测：

| 配置 | 有效窗口 | 窗口数 | 均值(s) | 标准差 |
|---:|---:|---:|---:|---:|
| 16 | 16 | 4 | 77.43 | 1.58 |
| 32 | 32 | 2 | 70.78 | 0.88 |
| 48 | 48 | 2 | 69.03 | 0.46 |
| 64 | 50 | 1 | 66.23 | 0.76 |
| 96 | 50 | 1 | 66.73 | 1.81 |
| 128 | 50 | 1 | 66.61 | 0.35 |

后三档的9次测量极差3.30秒、合并标准差1.02秒，落在同一分布内，符合预期。这既
验证了对源码的读法，也是对测量体系本身的一致性检查——如果它们被判成"显著
不同"，说明测量有问题而不是参数有效。

因此 `summarize_param_sweep.py`改为按**有效窗口**分组：配置值≥页数的行是同一
配置的重复测量，不是竞争候选，不能互相比较。按有效窗口比较后，50（整篇一个
窗口）比48快2.51秒，95%半宽1.00秒，差异可判定。4.20写的"上界没有测到"因此
作废：50页文档的上界就是整篇一个窗口，要继续找上界必须换更长的文档，这是
批次03用200页文档的原因。

渲染线程扫描是阴性结果（w64、50页扫描PDF、并发1）：

| 渲染线程 | 均值(s) | 标准差 | 相对最优 |
|---:|---:|---:|---:|
| 2 | 65.88 | 0.74 | 0.00% |
| 3 | 66.23 | 0.76 | +0.53% |
| 6 | 66.86 | 0.46 | +1.49% |

最快的2与次优的3相差0.35秒，95%半宽1.96秒，不可判定。这个负载下GPU推理占
主导、PDF渲染不是瓶颈，调渲染线程没有收益。阴性结果照样写入报告，不因为
"没测出效果"就省略。

### 4.23 重复之间是交错的，不是分段的

给推荐配置补 `repeats=3` 时发现，按 `repeat`字段切分出来的三段时长是
622.99、592.20、624.75秒，而同一配置单次测量只要220秒。原因在
`run_benchmark.py`：

```python
for repeat in range(1, args.repeats + 1):
    for document in documents:
        benchmark_tasks.append(make_task(document, "benchmark", repeat, sequence))
random.Random(args.shuffle_seed).shuffle(benchmark_tasks)
with ThreadPoolExecutor(max_workers=args.concurrency) as executor:
    ...
```

所有 `(重复, 文档)`组合先合并再打散，进同一个线程池队列。`repeat`是复制标签，
不是时间上分段的阶段；多文档并发时三段的时间跨度几乎都等于整轮墙钟。

只有"单文档 + 并发1"时每个重复恰好一个任务，按重复切分才成立——本轮所有窗口
和渲染线程用例都满足这个条件，结论不受影响。为防止以后在多文档清单上悄悄算
错，`summarize_param_sweep.py`增加了守卫：检测到重复的时间区间重叠就直接报错
并说明该用哪个脚本，而不是给出一个看起来正常的错误数字。

推荐配置 `w64-c3`的三次重复共90个任务、墙钟631.00秒、页吞吐0.1426 pages/s，
对照单次测量的0.1364 pages/s高4.5%。90个任务的队列在两端的爬升和排空占比更
小，因此这一版更接近稳态吞吐。

### 4.24 质量评测：两次失败与最终结果

296页质量用例本身一次通过：296个任务全部成功，墙钟2,170.0秒，页吞吐
0.1364 pages/s，参数为 `hybrid-engine medium`、窗口64、API并发3。这也是第一个
把API参数写进自身环境快照的用例：

```text
api_health.parsed.max_concurrent_requests = 3
api_health.parsed.processing_window_size  = 64
api_launch_env.sha256 = e7e7e4ba43b7ac30ee83c9658654b407c8e7d7af2420126dc179143713b0f534
```

评测器则失败了两次。

第一次在页面匹配到27/296时中止：

```text
OSError: [Errno 24] Too many open files
ulimit -n = 1024（软限制），硬限制 1048576
```

评测器一边打开全部预测文件，一边为每个LaTeX片段fork一个带超时的子进程，
1024个描述符不够用。日志保留为
`quality-...-attempt1-fd-exhausted.log`。

第二次把软限制提到65536后不再崩溃，但出现341次以上：

```text
os.fork is unsafe while filelock is changing descriptor ownership
```

这一条比崩溃更危险，因为它不会让评测失败。`_latex_to_text_with_timeout`
fork失败后返回 `None`，`safe_latex_to_text`随即回退到**原始LaTeX字符串**，
于是这些公式是在未归一化的状态下参与编辑距离计算的。评测照常输出分数，只是
分数系统性偏差。日志保留为 `quality-...-attempt2-fork-guard.log`。

读源码后发现该行为由评测器自己的超时开关控制：

```python
def _latex_to_text_with_timeout(latex, timeout=None):
    timeout = _resolve_timeout(timeout)   # OMNIDOCBENCH_LATEX_TO_TEXT_TIMEOUT_SEC
    if timeout is None:
        return LatexNodes2Text().latex_to_text(latex)   # 进程内，不fork
    ...
    process = multiprocessing.Process(target=_latex_to_text_worker, ...)
```

`_resolve_timeout`在值 `<= 0`时返回 `None`。因此设置
`OMNIDOCBENCH_LATEX_TO_TEXT_TIMEOUT_SEC=0`即可走进程内路径，完全绕开fork，
这是评测器自带的开关而不是补丁。代价是失去单个片段的看门狗，因此该轮全程
监控。第三次执行：

```text
open_file_limit=65536
latex_to_text_timeout_sec=0 (0 = in-process, no fork)
latex_to_text failed 次数：0
开始：2026-07-25T19:41:56+08:00
完成：2026-07-25T19:45:13+08:00
耗时：3分17秒
```

预测集是用例输出的纯函数，重跑会得到完全相同的文件，因此脚本允许复用——但
只在预测集自己的meta文件证明它完整（导出数=清单数且无缺失）时才复用，否则
拒绝，避免拿一个残缺预测集去评测。

最终结果（OmniDocBench commit `c3e100b`，`quick_match`，296/296）：

| 元素 | 指标 | 页面平均 | 整体 | 样本平均 |
|---|---|---:|---:|---:|
| 文本块 | Edit_dist ↓ | 0.0743 | 0.0638 | 0.0818 |
| 行间公式 | Edit_dist ↓ | 0.1411 | 0.1493 | 0.1174 |
| 表格 | Edit_dist ↓ | 0.1060 | 0.1427 | 0.1029 |
| 表格 | TEDS ↑ | — | 0.8079 | — |
| 表格 | TEDS 仅结构 ↑ | — | 0.8351 | — |
| 阅读顺序 | Edit_dist ↓ | 0.2044 | 0.1283 | 0.2044 |

四项里阅读顺序最弱（0.2044），文本块最好（0.0743）。表格TEDS 0.8079、仅结构
0.8351，说明结构识别好于单元格内容。CDM按本轮约定不覆盖。

### 4.25 调用方式：本轮影响最大的变量

追查"单页文档为什么这么慢"时，把单页任务的时间按日志时间戳分成三段：

| 文档形态 | 进程启动→提交 | 提交→完成 | 完成→进程退出 | 总计 | 固定段占比 |
|---|---:|---:|---:|---:|---:|
| 单页原生PDF | 4.18 | 2.89 | 6.23 | 13.30 | 78.3% |
| 单页困难PNG | 4.11 | 5.82 | 6.05 | 15.97 | 63.6% |
| 50页扫描PDF | 4.07 | 55.92 | 6.24 | 66.23 | 15.6% |

首尾两段在1页和50页上完全相同，说明它们是**每个进程的固定成本**而不是随文档
规模变化的工作。原因在测试框架本身：`run_benchmark.py`为每个文档启动一个
`mineru` CLI进程，进程要付Python解释器启动、模块导入、可视化PDF生成和退出的
代价。查证据链：`Completed batch`日志之后客户端还要执行
`build_visualization_jobs`；轮询间隔只有1.0秒，解释不了6秒的尾段。

生产部署是常驻客户端直连HTTP API，不付这个代价。因此所有单页用例的数字都
不代表生产能力。为此给 `run_benchmark.py`增加 `--transport {cli,api}`：

- `api`模式每个worker线程一个常驻 `requests.Session`，直接 `POST /file_parse`，
  复用连接、不起进程；响应中的markdown按CLI的目录结构写盘，使质量适配器和
  全部下游汇总脚本无需改动；
- 默认仍是 `cli`，此前22个用例的行为一个字节没变，可比性保留；
- `transport`写入 `run_meta.json`，并由结论索引自动读取，任何一条结论都能看出
  它来自哪种调用方式；
- 计划CSV增加第14列 `transport`，旧的10列计划自动按 `cli`处理。

### 4.26 同参数下两种调用方式的实测差距

唯一变量是调用方式，清单、后端、窗口、渲染线程全部相同：

| 并发 | 页/s (CLI) | 页/s (API) | 倍数 | P50 (CLI/API) | P95 (CLI/API) | GPU均值 | GPU-P95 | CPU均值 | 千页成本 |
|---:|---:|---:|---:|---|---|---|---|---|---|
| 1 | 0.0626 | 0.1869 | 2.99x | 15.57 / 5.05 | 20.00 / 8.75 | 10.96% / 33.25% | 52% / 98% | 30.55% / 39.93% | 6.5674 / 2.1999 |
| 3 | 0.1364 | 0.3389 | 2.49x | 20.57 / 7.27 | 28.97 / 16.49 | 18.72% / 42.61% | 82% / 100% | 54.26% / 44.29% | 3.0148 / 1.2130 |
| 8 | 0.2100 | 0.4113 | 1.96x | 35.70 / 17.41 | 49.26 / 36.56 | 21.54% / 40.18% | 94% / 100% | 73.41% / 50.93% | 1.9576 / 0.9995 |

并发1时的P50差值10.52秒，与按日志分段算出的10.16秒（4.11+6.05）互相印证，
两种独立方法得到同一个量级。

**结论方向被改写的一条**：CLI组"GPU利用率低而CPU高"曾被记为"瓶颈在20核CPU
配额"。换成直连API后，同参数下GPU P95达100%、CPU平均降到50.93%。低GPU利用率
来自进程生命周期造成的GPU空闲，不是MinerU压不满GPU。扩容方向应为GPU而不是
CPU核数。原结论C005作废，以C019为准。

### 4.27 生产路径的并发曲线与判据标定问题

`api`组扫描并发1、2、3、4、6、8、12：

| 并发 | 页/s | 逐档增益 | P50(s) | P95(s) | GPU均值 | CPU均值 | 千页成本 |
|---:|---:|---:|---:|---:|---:|---:|---:|
| 1 | 0.1869 | — | 5.05 | 8.75 | 33.25% | 39.93% | 2.1999 |
| 2 | 0.2928 | +56.71% | 5.72 | 14.34 | 44.28% | 38.93% | 1.4038 |
| 3 | 0.3389 | +15.74% | 7.27 | 16.49 | 42.61% | 44.29% | 1.2130 |
| 4 | 0.3737 | +10.27% | 8.99 | 21.07 | 38.61% | 47.72% | 1.1002 |
| 6 | 0.4272 | +14.32% | 12.88 | 27.58 | 43.01% | 50.57% | 0.9624 |
| 8 | 0.4113 | −3.71% | 17.41 | 36.56 | 40.18% | 50.93% | 0.9995 |
| 12 | 0.4410 | +7.20% | 27.67 | 40.14 | 39.21% | 53.74% | 0.9323 |

吞吐在并发6之后进入饱和，0.41～0.44之间的起伏（含并发8的负增益）应视为单次
测量噪声，不足以支撑排序。

计划第5节的"P95相对基线增长超过50%"判据在这里会在**并发2**就触发，机械套用
会得出"生产建议并发1"。原因是该判据是相对百分比，而 `api`组的基线P95只有
8.75秒，任何排队都会超过+50%；这个阈值是按CLI那种20秒基线的延迟尺度标定的。
因此在报告中增加两个不依赖该阈值的读法：吞吐饱和点，以及"给定P95上限时可用的
最大并发"表。判据本身保留并照常输出，但不再作为唯一选型依据。

### 4.28 原生与扫描的差距被CLI开销掩盖了

两侧各自承担等额的约10.5秒进程开销，会把真实比值压向1。改用直连API重测同一份
30页配对清单：

| 调用方式 | 原生墙钟 | 扫描墙钟 | 吞吐变化 | 逐页耗时比中位数 | 更慢页数 |
|---|---:|---:|---:|---:|---:|
| CLI | 398.90 s | 429.50 s | −7.12% | 1.0823x | 24/30 |
| API | 75.26 s | 119.01 s | −36.76% | 1.5489x | 28/30 |

200页配对文档上差距进一步扩大到2.36倍（141.12 s vs 333.36 s，Welch 95%半宽
25.05秒，可判定）。原结论C007作废，以C021为准。

### 4.29 200页窗口曲线推翻了从50页外推的结论

| 配置 | 有效窗口 | 窗口数 | 均值(s) | 标准差 |
|---:|---:|---:|---:|---:|
| 64 | 64 | 4 | 356.89 | 6.64 |
| 128 | 128 | 2 | 330.19 | 3.77 |
| 256 | 200 | 1 | 333.36 | 7.54 |

- 4窗口→2窗口：快26.70秒，95%半宽14.02秒，**可判定**；
- 2窗口→1窗口：差3.17秒，95%半宽20.94秒，**不可判定**。

50页数据得出的"整篇一个窗口最快"只在那个量程成立。窗口收益存在饱和点，实践
取128即可，取256没有额外收益。`summarize_param_sweep.py`同时改为列出每一档
相对最优档的显著性，避免只比较最优与次优时漏掉曲线的其余部分。

### 4.30 释放服务器前的归档核对

服务器要释放（不是关机），因此逐项核对了哪些东西只存在于服务器上。核对发现两个
真实缺口：

- 本地 `manifests/public-matched-raster.csv`的SHA256是 `df2beb3a…`，而
  `server-subset-summary.json`记录的抽样输入是 `b22b55f5…`。本地那份是最早在
  Windows上预生成的版本，不是实际抽样用的那份。
- 本地 `datasets/derived/parsebench-2805a1d940f9/matched-raster-200dpi/`下的30份
  扫描PDF与清单里的 `source_sha256`**全部不一致**。原因见4.8：服务器用
  PyMuPDF 1.28.0重新生成过扫描PDF。也就是说，本地那份不是被测的输入。
- 本地完全缺少 `datasets/derived/aa1ee96d106d/`（188 MiB）和三份服务器清单
  （`server-long-native-200.csv`、`server-long-raster-200.csv`、
  `public-perf-pdf-single.csv`）。

处理：把服务器的 `manifests/`和 `datasets/derived/`整体取回覆盖。之后重新校验，
八份服务器清单引用的**97个输入文件全部哈希一致**，缺失0、不一致0。

归档回本地的内容：

```text
41 个用例结果（与服务器逐一比对，无缺失）
416 个日志文件 + /root/mineru.json
296 份质量预测 markdown（逐份通过索引 SHA256 校验）
1,140 份提取出的 markdown 与 content_list（21.6 MiB）
datasets/derived 全量 667 MiB
manifests 全量
```

未取回的只有 `results/*/outputs/`中的中间产物（9.3 GiB：可视化PDF、模型中间
JSON、切图）和可重新下载的模型权重、虚拟环境。

### 4.31 MinerU 的输出不是逐字节可复现的

准备释放前顺带验证了一件此前没验证的事：两种调用方式产出的内容是否相同。结果
30个共同样本里8个不同，于是进一步用**同一个case内部的三次重复**做隔离——相同
输入、相同参数、相同进程，唯一差别是运行时刻：

```text
可比样本          30
三次完全相同      20
存在差异          10  (33.33%)
最低相似度        0.9344
相似度中位        0.9948
```

差异形态是全角/半角标点（`(责任编辑：雪宁)` vs `（责任编辑：雪宁）`）和LaTeX
中的空格（`$u_{tt}(x, t)$` vs `$u_{tt}(x,t)$`）这一类，符合vLLM批处理下的采样
非确定性。

因此：

- 调用方式之间的8/30差异落在同一噪声范围内，不构成"传输方式改变了内容"的证据，
  4.26的吞吐对比仍然是同一件事的对比；
- 质量分来自单次运行，**小于该噪声的分差不能解释为后端或参数的优劣**。后续做
  三个后端的质量锚点时必须多次重复取均值，否则分不出真实差异；
- 不能用输出哈希做缓存命中或去重判断。

新增 `scripts/check_output_determinism.py`固化该检查。

## 5. 远端证据文件

| 文件 | 用途 |
|---|---|
| `logs/bundle-sha256-check.log` | 包内637个文件逐项校验结果 |
| `logs/bootstrap.log` | 完整环境安装输出 |
| `logs/system-python-install.log` | APT源刷新及Python 3.10安装输出 |
| `logs/bootstrap.pid` | 后台安装进程 |
| `logs/bootstrap.success` | 环境安装成功标记 |
| `logs/bootstrap-gpu.txt` | 安装时GPU快照 |
| `logs/python-environment-lock.txt` | Python依赖锁定清单 |
| `logs/model-download.log` | 模型下载完整输出 |
| `logs/model-inventory.tsv` | 111个模型文件的大小清单 |
| `logs/model-sha256.txt` | 111个模型文件的SHA256 |
| `/root/mineru.json` | MinerU实际生效的模型路径配置 |
| `logs/derived-build.log` | 服务器派生扫描PDF和长文档生成输出 |
| `logs/derived-parsebench-sha256-check.log` | ParseBench派生集307项校验 |
| `logs/derived-quality-sha256-check.log` | OmniDocBench派生集298项校验 |
| `logs/api-<label>.env` | 每次API启动的实际参数 |
| `logs/api-<label>-startup.log` | 冷启动耗时与健康检查响应 |
| `logs/api-<label>.log` | API服务运行日志 |
| `logs/case-<case_id>.log` | 单个用例的执行输出 |
| `logs/case-<case_id>.status` | 单个用例的退出码 |
| `logs/batch-<id>.log` | 批次执行器完整输出 |
| `logs/batch-<id>.state` | 批次内逐用例状态 |
| `results/<case_id>/` | 任务CSV、GPU与系统监控CSV、环境快照、汇总和报告 |

## 6. 待继续记录

- [x] 环境安装完成与版本核验
- [x] cgroup CPU和内存配额核验
- [x] 模型下载、来源、文件大小及哈希
- [x] 扫描PDF和50页长PDF生成
- [x] MinerU冒烟测试
- [x] API服务启动及健康检查
- [x] 单并发基线与并发扫描（CLI组 c1～c16）
- [x] 并发拐点确认与判据逐档核对
- [x] 处理窗口曲线复测（50页 w16～w128、200页 w64/w128/w256，均`repeats=3`）
- [x] 渲染线程单因素扫描（阴性结果）
- [x] 200页长文档压力集（原生与扫描配对）
- [x] OmniDocBench质量评测（hybrid-engine medium，296页）
- [x] 调用方式对照：CLI进程 vs 直连HTTP API（生产路径）
- [x] 生产路径并发曲线（api组 c1～c12）与推荐配置
- [x] 结果下载和本地索引更新（41个用例全部回传，与服务器一致）
- [x] 服务器日志、模型清单与哈希、环境锁、预测集归档回本地
- [ ] 质量锚点的另外三个后端（pipeline / vlm-engine / hybrid high）
- [ ] CPU线程参数（intra/inter op）单因素扫描
- [ ] `api`组的`repeats=3`去噪复测
- [ ] 500页压力集与`quality-full`完整集复验
- [ ] 长稳测试（2～4小时）
