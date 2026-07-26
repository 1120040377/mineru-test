# MinerU 性能评测与调参计划

版本：1.3  
适用对象：RTX 3090 单卡、RTX 2080 Ti 双卡  
目标环境：Linux、MinerU 3.x、CUDA 12.x（R570 驱动机器不使用 CUDA 13 默认镜像）

## 1. 评测目标与结论边界

本轮评测回答四个问题：

1. 不同硬件、后端和并发配置下，MinerU 的单任务延迟和整机吞吐是多少。
2. 11 GB 单卡显存下，双 RTX 2080 Ti 的安全参数上限在哪里。
3. 哪组参数在“不降低解析质量”的前提下获得最高吞吐。
4. RTX 3090 与双 RTX 2080 Ti 哪个方案的每元吞吐更好。

双 RTX 2080 Ti 的 22 GB 是两张卡显存之和。测试时应按两个 11 GB worker
理解，不能把它当作单个 22 GB 显存池。推荐让每张卡运行一个 MinerU worker，
由 `mineru-router` 分发独立文档。

## 2. 公平比较规则

必须固定以下条件，否则硬件比较无效：

- MinerU、PyTorch、vLLM/lmdeploy、模型权重及模型来源版本相同。
- 测试文件、文件顺序、后端、`effort`、处理窗口、并发和输出选项相同。
- 测试文件位于本地数据盘，不从网络盘或对象存储实时下载。
- 正式测试前完成模型下载和预热，避免把下载时间计入推理时间。
- 每个实验至少重复 3 次，报告中位数和 P95，不只报告最好一次。
- 比较总吞吐时同时报告每 GPU 吞吐和每元吞吐。
- 精度评测与性能评测分开运行，避免评测器抢占 CPU 和磁盘。
- 原生文本路径和 OCR 路径只能使用 `matched_pair_map.csv` 中同一个
  `sample_id` 的配对页面比较，不能拿两批不同内容的文档直接相除。
- 禁止一边测试一边安装依赖、解压数据或运行其他 GPU 任务。

当前优先租用的 RTX 3090 实例为 20 CPU 核、90 GB 内存；如果后续增加双
RTX 2080 Ti 对照，必须以实际租赁页和环境快照记录其 CPU/内存配额。因此报告
同时给出“整机结果”和“每 GPU 归一化结果”，并注明 CPU 配额差异。

## 3. 公开测试集方案

### 3.1 数据策略

当前没有自有测试集，本轮采用“两套公开基准 + 可复现配对派生集”的方案：

1. OmniDocBench：1,651 页，覆盖复杂版式、表格、公式和多语言，并提供完整
   质量标注；锁定版本只有页面图片，因此只承担质量与扫描/OCR类测试。
2. ParseBench：下载其 508 份文本 PDF，检测文字层后筛得 341 份原生文本 PDF；
   从中固定选择 300 份，并生成同页无文字层版本，承担原生与 OCR 路径对比。

本地已锁定两个 commit：

```text
OmniDocBench aa1ee96d106dbe53d0ae59474d75c6e6d9b53fec
ParseBench   2805a1d940f95a203e0ae4b88be9934f7765b3fc
```

该 commit 的 README 提到 PDF 格式，但实际 Git/LFS 文件树只有 `images/`
中的1,651张页面图片，并不存在 `ori_pdfs/`。本轮以实际文件树为准，不把
README 描述当成已经下载的文件。

公开集承担四类任务：

1. 使用官方标注测量解析质量。
2. 使用 ParseBench 原生 PDF 测量文字层解析路径。
3. 将相同 ParseBench 页面栅格化为 200 DPI、零文字层 PDF，与原生版成对比较。
4. 将固定页面合成为长 PDF，测量处理窗口、峰值内存和
   稳定性。

不再要求用户另行提供 100～150 份私有 PDF。本轮数据构成见
`configs/public-corpus-plan.csv`。

### 3.2 许可门禁

OmniDocBench 数据集页面声明数据仅用于研究用途、不可商用。执行前必须完成：

- 保存下载时的数据集 README 和版权声明。
- 明确本轮测试用途是否满足数据集许可。
- 不对外重新分发原始 PDF、页面图片或标注。
- 对外报告只发布聚合指标和必要的样本 ID。

如果本轮属于商业用途且许可未经确认，质量评测暂停；硬件和采集链路可以先用
明确获准的数据执行冒烟测试，但不能把 OmniDocBench 数据直接纳入商业评测。

ParseBench 数据集页面声明许可证为 Apache-2.0。本地必须保存其锁定 commit、
README 和文件哈希；对外发布报告时仍只发布聚合指标和样本 ID，不重新打包分发
其来源文档。

### 3.3 版本锁定与数据落盘

下载必须在正式计时之前完成。不能直接记录 `main` 或“最新版”，必须保存实际
解析到的 Git commit/revision：

```text
/data/mineru-bench/datasets/
├── source/
│   ├── OmniDocBench-aa1ee96d106d/
│       ├── images/
│       ├── OmniDocBench.json
│       └── README_ZH.md
│   └── ParseBench-2805a1d940f9/
│       ├── docs/text/
│       ├── text_content.jsonl
│       └── text_formatting.jsonl
├── index/
│   ├── aa1ee96d106d/
│       ├── DATASET_COMMIT
│       ├── SHA256SUMS
│       ├── file_inventory.csv
│       ├── sample_index.csv
│       ├── dataset_summary.json
│       └── preview.html
│   └── parsebench-2805a1d940f9/
│       ├── DATASET_COMMIT
│       ├── pdf_index.csv
│       └── dataset_summary.json
└── derived/
    └── parsebench-2805a1d940f9/
        ├── matched-raster-200dpi/
        ├── matched-long/
        ├── matched_pair_map.csv
        ├── matched_long_page_map.csv
        └── SHA256SUMS
```

需要归档：

```text
数据仓库 URL
commit/revision
下载时间
OmniDocBench.json SHA256
ParseBench PDF SHA256和文字层检测结果
所有入选样本 ID
原生/扫描配对关系、DPI和两边的SHA256
派生长 PDF 的页面顺序和 SHA256
派生脚本版本
随机种子
```

推荐固定随机种子 `20260724`。下载目录、模型缓存、测试输出全部放在数据盘。

### 3.3.1 500 MB 内服务器传输模式

本地完整公开数据约 2.1 GB，不能靠 ZIP 无损压到 500 MB。服务器传输包采用
“固定原始子集 + 服务器重建派生文件”：

- 上传 296 页 `quality-hard` 官方原图，不缩放、不转 JPEG。
- 上传 300 份 `matched-native` 原生 PDF。
- 上传筛选后的标注、样本索引、SHA256 清单、评测脚本和配置。
- 300 份 raster PDF 与 50/200 页配对长文档在服务器正式计时前生成。
- 不上传本地已经生成的 raster/长 PDF，避免同一内容重复占传输容量。

具体内容与命令见 `docs/server-bundle-guide.md`，构建命令为：

```bash
python scripts/build_server_bundle.py
```

该模式用于第一轮硬件评测与调参，质量结论只能称为固定 296 页
`quality-hard` 回归结果，不能称为完整 1,651 页 `quality-full` 官方结果。最终
候选参数若需要全量质量复验，应在服务器直接下载同一锁定 commit 的剩余文件，
或另行上传完整集，不能对图片做有损压缩后冒充官方输入。

### 3.4 六类测试子集

| 子集 | 组成 | 规模 | 用途 | 是否用于质量评分 |
|---|---|---:|---|---|
| `quality-full` | 官方完整标注集 | 1,651页 | 最终质量基线与复验 | 是 |
| `quality-hard` | `equation_hard` + `layout_hard` + `table_hard` | 296页 | 复杂表格、密集公式、非常规版式 | 是 |
| `perf-small-files` | 官方单页 PDF/图片 | 全量或至少1,000个任务 | 小文件、router、并发吞吐 | 否 |
| `perf-mixed-300` | 按文档类型/语言/版式分层抽样 | 300页 | 快速调参和重复实验 | 可做快速回归 |
| `native-text-full` | ParseBench 中验证有文字层且排除 OCR/手写标签 | 341份 | 原生 PDF 覆盖性检查 | 可选 |
| `matched-native/raster` | 同一300页的原生版与200 DPI扫描版 | 300对 | 直接比较文字层和OCR路径 | 否 |

困难集已从固定版本 `page_attribute.subset` 精确生成：

```text
equation_hard = 100
layout_hard   = 99
table_hard    = 97
合计          = 296
```

后续硬件和参数比较复用同一份样本 ID，不能每轮重新随机抽样。

`perf-mixed-300` 应覆盖：

| 类别 | 最低占比 |
|---|---:|
| 中文页面 | 20% |
| 英文页面 | 20% |
| 扫描/低清页面 | 15% |
| 表格页面 | 20% |
| 公式页面 | 20% |
| 多栏或复杂阅读顺序 | 20% |

上述标签允许重叠，因此占比之和可以超过 100%。最终实际分布必须写入报告。

### 3.5 原生文本与扫描路径的同页配对

直接拿 OmniDocBench 图片和另一批原生 PDF 比速度会引入内容、版式和文件大小
差异，不能回答“文字层是否更快”。本轮使用以下配对设计：

```text
ParseBench原生PDF
  -> 验证可提取文字 >= 40字符、至少1个字体资源、非OCR/手写标签
  -> 固定种子分层选择300份
  -> 原件作为native输入
  -> 同一页固定200 DPI无损栅格化，生成零文字层raster输入
```

配对验证条件：

- 原生版和扫描版的 `sample_id`、页面数、页面尺寸和可见内容一致。
- 扫描版可提取文字数必须为 0。
- 每份文件分别保存 SHA256，不能把原生文件哈希当成配对共同哈希。
- 同一硬件、后端、参数和并发下，先后顺序交叉执行，避免温度和缓存偏差。
- 比较 `native_pages_per_s / raster_pages_per_s`、P50/P95、CPU时间、GPU利用率、
  峰值显存和峰值内存；同时报告两组文件总字节数，避免隐藏 I/O 差异。

生成文件：

```text
manifests/public-matched-native.csv
manifests/public-matched-raster.csv
manifests/public-matched-native-long.csv
manifests/public-matched-raster-long.csv
datasets/derived/parsebench-2805a1d940f9/matched_pair_map.csv
datasets/derived/parsebench-2805a1d940f9/matched_long_page_map.csv
```

其中 50 页和 200 页各生成一对长 PDF。它们的页面序列严格一致，用于处理窗口、
内存和长文档吞吐对比。

### 3.6 合成长文档压力集

固定 commit 没有原始 PDF。使用 `sample_index.csv` 对应的官方图片，先转换为
单页 PDF，再按固定样本 ID 顺序合成：

| 子集 | 生成数量 | 单文档页数 | 总页数 | 用途 |
|---|---:|---:|---:|---|
| `perf-long-50` | 4 | 50 | 200 | 中等长文档基线 |
| `perf-long-200` | 2 | 200 | 400 | 窗口和内存压力 |
| `perf-long-500` | 1 | 500 | 500 | 极限与长稳验证 |

合成规则：

- 页面来源按文档类别和语言分层选择。
- 固定随机种子、页面顺序和生成工具版本。
- 保存图片转单页 PDF 的分辨率、色彩模式和压缩参数。
- 每个派生 PDF 保存源页面列表和 SHA256。
- 合成过程在测试前完成，不把合成耗时计入 MinerU 性能。
- 3090 与双 2080 Ti 使用完全相同的派生文件。

这些合成长文档可以测量 PDF 渲染、处理窗口、内存、吞吐、超时和 OOM，但页面
之间没有天然语义连续性。因此不得用它们评价跨页表格合并、跨页段落连接或真实
长文档阅读顺序。当前没有自有数据时，这三项标为“本轮不覆盖”，不能从合成集
推导质量结论。

### 3.7 质量指标与使用方式

质量评测使用官方 OmniDocBench 评测器，并固定数据集和评测代码版本。核心指标：

- 文本：Normalized Edit Distance。
- 表格：TEDS、Edit Distance。
- 公式：CDM、Edit Distance。
- 阅读顺序：Edit Distance。
- 综合质量：OmniDocBench Overall。

ParseBench 的原生文本子集还提供 Content Faithfulness 和 Semantic Formatting
确定性规则。接入其 MinerU 输出适配器后，可以报告内容遗漏/幻觉/阅读顺序和
语义格式得分；在适配器完成并验证前，这些得分不写入正式结论。

调参阶段先在 `quality-hard` 或 `perf-mixed-300` 上做快速回归。默认基线与最终
候选配置必须执行 `quality-full`。性能最优参数只有在质量没有超过回退阈值时
才能入选：

```text
Overall 相对基线下降不超过 0.5 分
单项质量指标下降不超过 1.0 分
```

### 3.8 清单要求

为各子集分别生成清单：

```text
manifests/public-quality-full.csv
manifests/public-quality-hard.csv
manifests/public-perf-small.csv
manifests/public-perf-mixed-300.csv
manifests/public-long-50.csv
manifests/public-long-200.csv
manifests/public-long-500.csv
manifests/public-native-text-full.csv
manifests/public-native-text-balanced.csv
manifests/public-matched-native.csv
manifests/public-matched-raster.csv
manifests/public-matched-native-long.csv
manifests/public-matched-raster-long.csv
```

OmniDocBench 的前四份清单和 ParseBench 原生/扫描配对清单均已根据锁定 commit
生成。清单格式见
`manifests/manifest.example.csv`。每行包含 `sample_id`、`source_sha256`、
`dataset_commit` 和 `source_relpath`。`pages` 必须填写；脚本会在 Linux 上
尝试用 `pdfinfo` 补全空值，但正式报告不依赖自动猜测。

## 4. 指标、口径与采集方式

### 4.1 业务性能指标

| 指标 | 统一口径 | 获取手段 | 产物 |
|---|---|---|---|
| 冷启动时间 | 进程启动至 `/health` 可用 | `time`、服务日志、轮询 `/health` | 单独记录 |
| 首任务延迟 | 服务首次健康至首份文档完成 | `run_benchmark.py`，不计入热态统计 | CSV warmup 行 |
| 端到端延迟 | 客户端提交前至结果落盘后 | Python `time.monotonic()` | `duration_s` |
| P50/P95/P99 | 成功任务端到端延迟的分位数 | `summarize_run.py` | report/JSON |
| 页吞吐 | 成功页数 ÷ 整轮墙钟时间 | 清单页数 + run wall time | `pages_per_s` |
| 原生/扫描吞吐比 | 同页原生组页吞吐 ÷ 扫描组页吞吐 | 两份 matched manifest 的成对 case | `native_raster_throughput_ratio` |
| 原生路径加速比 | 扫描组耗时 ÷ 原生组耗时；大于1表示原生更快 | 同 `sample_id` 的配对耗时 | 配对统计表 |
| 文档吞吐 | 成功文档数 ÷ 整轮墙钟时间 | 基准脚本 | `docs_per_hour` |
| 单任务速度 | 文档页数 ÷ 该任务耗时 | 基准脚本 | `task_pages_per_s` |
| 成功率 | exit code 0 的任务 ÷ 总任务 | 基准脚本 | `success_rate` |
| 有效输出率 | exit code 0 且输出目录非空 | 基准脚本 | `valid_output_rate` |
| 超时率 | 超过 `--timeout` 的任务比例 | 基准脚本 | `timed_out` |
| 每元吞吐 | 成功页数 ÷ 本轮租金 | 小时单价 + 墙钟时间 | `pages_per_cost` |

端到端延迟包含客户端、排队、解析和结果写盘，是容量规划的主指标。MinerU
异步 API 返回的 `queued_ahead` 可以辅助判断排队，但不同版本的状态字段可能
变化，因此本工具不把它作为跨版本强制指标。

### 4.2 GPU 指标

由 `monitor_resources.py` 每秒调用 `nvidia-smi` 采集：

| 指标 | `nvidia-smi` 字段 | 用途 |
|---|---|---|
| GPU 利用率 | `utilization.gpu` | 判断 GPU 是否吃满 |
| 显存控制器利用率 | `utilization.memory` | 判断内存访问瓶颈 |
| 已用/总显存 | `memory.used/total` | 找 OOM 边界 |
| 功耗/功耗上限 | `power.draw/limit` | 判断功耗墙及能效 |
| 温度 | `temperature.gpu` | 判断散热降频 |
| SM/显存时钟 | `clocks.current.*` | 发现降频 |
| GPU 进程显存 | `query-compute-apps` | 确认 worker 与 GPU 绑定 |

派生指标：

```text
峰值显存 = max(memory.used)
显存余量 = memory.total - 峰值显存
平均 GPU 利用率 = mean(utilization.gpu)
GPU 能耗(kWh) ≈ Σ(power.draw × 采样间隔) / 3,600,000
页/千瓦时 = 成功页数 / GPU 能耗
```

2080 Ti 单卡的建议安全线：

```text
峰值显存 <= 单卡总显存的 92%
长稳测试不出现 OOM
GPU 温度持续低于 85°C
```

### 4.3 CPU、内存和磁盘指标

`monitor_resources.py` 优先读取cgroup v2，并保留带 `host_`前缀的Linux
`/proc`诊断字段，不依赖 `psutil`：

| 指标 | 数据源 | 重点判断 |
|---|---|---|
| CPU 使用率 | `cpu.stat` + `cpu.max` | 相对实例CPU配额是否长期超过90% |
| Load 1/5/15 | `/proc/loadavg` | 排队是否超过 CPU 配额 |
| 可用/已用内存 | `memory.current` + `memory.max` | 是否逼近实例内存配额 |
| Swap 使用 | `memory.swap.current/max` | 正式测试应接近0 |
| 磁盘累计读写量 | `io.stat` | 输出和渲染是否成为瓶颈 |

如果平台没有cgroup v2对应控制文件，脚本才回退到 `/proc`，并把scope标成
`host-proc`。容器内直接使用宿主机 `/proc/stat`和`/proc/meminfo`会把宿主机
192核/约755 GiB误当成本实例资源，因此不能用 `host_`字段计算租用实例的CPU、
内存饱和度。本机已验证的配额为20核和90 GiB。

如果平均 GPU 利用率偏低而 CPU 长期超过 90%，先调 CPU/渲染并发，而不是继续
提高 API 并发。如果 GPU 利用率高、CPU 有余量，则优先调整处理窗口和任务并发。

### 4.4 质量与正确性指标

质量指标通过 OmniDocBench 官方评测器获得，不从运行时间脚本推断。建议将
MinerU 每页 Markdown 转换为 OmniDocBench 要求的预测目录后，使用官方 Docker
评测环境执行。固定 Docker 镜像 digest 或 Git commit，并保存：

```text
OmniDocBench 版本/commit
评测配置 YAML
原始预测 Markdown
评测结果 JSON
聚合得分表
```

另外从性能集抽样 30 页人工复核：

- 标题层级与阅读顺序。
- 表格行列、合并单元格。
- 行内和块级公式。
- 图片、图注、表注匹配。
- 跨页表格合并。

质量集建议把 OmniDocBench 的每个页面图片作为一个独立 MinerU 输入。每个预测
Markdown 的文件名必须与页面图片名一致，仅把扩展名替换成 `.md`。整理完成后，
使用本仓库的 `configs/omnidocbench-end2end.yaml`：

```bash
mkdir -p quality/results
docker pull ghcr.io/zeng-weijun/omnidocbench-eval:repro-ubuntu2204
docker run --rm \
  --entrypoint python \
  -v "$PWD/quality/OmniDocBench.json:/workspace/gt/OmniDocBench.json:ro" \
  -v "$PWD/quality/predictions:/workspace/data_md/predictions:ro" \
  -v "$PWD/quality/results:/workspace/result" \
  -v "$PWD/configs/omnidocbench-end2end.yaml:/workspace/configs/mineru-custom.yaml:ro" \
  ghcr.io/zeng-weijun/omnidocbench-eval:repro-ubuntu2204 \
  pdf_validation.py --config configs/mineru-custom.yaml
```

评测完成后将 `quality/results` 与对应性能实验的 `case_id` 一起归档。首次运行先
使用 OmniDocBench demo 数据验证文件名映射；如果官方镜像或配置字段升级，以
所固定版本的官方 README 为准。

## 5. 实验矩阵

建议矩阵已落在 `configs/experiment-matrix.csv`。实验分为六阶段。

### 阶段 A：环境与可用性

1. 执行 `capture_environment.py` 固化硬件、驱动、包版本和 MinerU 参数。
2. 确认两张 2080 Ti 均可见且拓扑符合租赁描述。
3. 确认模型和 Docker 缓存位于数据盘。
4. 确认空闲态无其他 GPU 进程。
5. 确认公开集许可门禁已经通过。
6. 下载并锁定 OmniDocBench 与 ParseBench commit，生成索引和 `SHA256SUMS`。
7. 检测 ParseBench 文字层，生成300组同页原生/扫描 PDF 和50/200页配对长文档。
8. 生成 OmniDocBench 分层抽样清单和50/200/500页扫描压力 PDF。
9. 用 3 对 matched PDF 完成冒烟测试，确认扫描版提取文字数为零。

本轮使用赠送的 30 GB 系统盘和 50 GB 数据盘，不要求付费扩容。Python 环境、
模型缓存、测试集、输出、临时目录和日志全部放数据盘；不使用体积较大的默认
CUDA 13 Docker 镜像。测试过程中至少保留 8～10 GB 空闲空间，并在汇总后清理
可再生的 MinerU 中间图片。

### 阶段 B：质量锚点

固定默认参数，分别测试 `pipeline`、`vlm-engine`、`hybrid-engine medium` 和
`hybrid-engine high`。先运行 `quality-hard`，再对默认基线运行
`quality-full`。此阶段决定后续要调优的后端，不混合比较不同质量档位。

### 阶段 C：热态单并发基线

每组先预热 1 次，然后正式重复 3 次：

- 3090：1 个 worker、并发 1、处理窗口 32，作为同参数硬件对比。
- 双 2080 Ti：先只开放 GPU 0、并发 1。
- 双 2080 Ti：开放两个 worker，但总并发仍为 1。

这一步区分单卡速度、router 开销和硬件差异。
完成同参数比较后，再分别使用各自最优参数比较“可交付的最佳配置”。

### 阶段 D：处理窗口与 CPU 参数

对双 2080 Ti，建议从以下参数开始：

```bash
export MINERU_PROCESSING_WINDOW_SIZE=32
export MINERU_API_MAX_CONCURRENT_REQUESTS=1
export MINERU_PDF_RENDER_THREADS=4
export MINERU_INTRA_OP_NUM_THREADS=4
export MINERU_INTER_OP_NUM_THREADS=1
```

单因素调节顺序：

1. `MINERU_PROCESSING_WINDOW_SIZE`：16、32、48、64。
2. `MINERU_PDF_RENDER_THREADS`：2、4、6。
3. `MINERU_INTRA_OP_NUM_THREADS`：2、4、6。
4. `MINERU_API_MAX_CONCURRENT_REQUESTS`：1、2。

每次只改变一个参数。出现 OOM、显存超过 92%、失败率上升或 P95 恶化超过
20%，停止继续放大该参数。

### 阶段 E：并发容量

双 2080 Ti 使用两个独立 worker，测试总客户端并发 1、2、4、6。单 3090
测试 1、2、3、4。每档至少处理 50 份混合文档。

容量拐点定义为首次出现任一条件：

```text
吞吐提升 < 10%
P95 延迟增加 > 50%
失败率 > 0.5%
发生 OOM/服务重启
CPU 平均使用率 > 90%
```

生产建议并发取容量拐点的前一档。

### 阶段 F：长稳与复验

候选最优参数执行 2～4 小时长稳测试，数据集循环使用，但每轮输出到独立目录。
检查：

- 无 OOM、worker 重启、CUDA error。
- 成功率至少 99.5%。
- 前后半程吞吐下降不超过 10%。
- 显存没有持续单调增长。
- P95 延迟没有持续恶化。

最后用完整质量集复验，并将候选参数与默认基线进行成对比较。

## 6. 一次实验的标准操作

### 6.1 启动前

```bash
nvidia-smi
curl -fsS http://127.0.0.1:8002/health
df -h
```

确保其他 GPU 任务已停止，环境变量已经设置，再启动或重启 MinerU 服务。
环境变量在 worker 启动之后修改不会影响已经运行的 worker。

### 6.2 执行

推荐使用封装脚本：

```bash
bash scripts/run_case.sh \
  --case-id 2080ti2-hybrid-medium-c2-w32 \
  --manifest manifests/manifest.csv \
  --api-url http://127.0.0.1:8002 \
  --backend hybrid-engine \
  --effort medium \
  --concurrency 2 \
  --repeats 3 \
  --hourly-cost <实例每小时价格>
```

脚本执行顺序：

1. 保存环境快照。
2. 后台启动逐秒资源监控。
3. 执行一次预热。
4. 并发执行正式任务。
5. 停止监控并生成 Markdown/JSON 汇总。

### 6.3 结果判读

按以下顺序选择配置：

1. 先淘汰质量回退超过阈值的配置。
2. 再淘汰失败率、OOM、温度和显存不满足安全线的配置。
3. 在线服务优先选择满足 P95 SLA 的最高吞吐配置。
4. 离线批处理优先选择每元页吞吐最高的配置。
5. 如果两个配置吞吐差异小于 5%，选择显存余量更大、参数更保守者。

## 7. 最终报告必须包含

- 环境快照和所有软件版本。
- 测试集文件数、页数和类别分布。
- 数据源 URL、许可快照、commit、SHA256、随机种子和派生清单。
- 每个实验的完整参数，不使用“默认值”代替。
- P50/P95/P99、页/秒、文档/小时、成功率。
- 每 GPU 峰值显存、平均/P95 GPU 利用率、能耗。
- CPU、内存、Swap、磁盘读写。
- 每元页吞吐及每 GPU 归一化吞吐。
- OmniDocBench Overall 和各单项质量指标。
- 原生文本与同页扫描 PDF 的吞吐比、配对加速比分布及两组输入总字节数。
- 失败样本清单与错误日志。
- 推荐配置、容量上限和回滚配置。
- 明确声明“合成长文档不用于跨页语义质量结论”。

## 8. 官方参考

- MinerU 快速入门：<https://opendatalab.github.io/MinerU/quick_start/>
- MinerU 多 GPU/router：<https://opendatalab.github.io/MinerU/usage/quick_usage/>
- MinerU 高级参数：<https://opendatalab.github.io/MinerU/usage/advanced_cli_parameters/>
- MinerU 环境变量：<https://opendatalab.github.io/MinerU/usage/cli_tools/>
- MinerU Docker：<https://opendatalab.github.io/MinerU/quick_start/docker_deployment/>
- OmniDocBench：<https://github.com/opendatalab/OmniDocBench>
- OmniDocBench 数据：<https://huggingface.co/datasets/opendatalab/OmniDocBench>
- ParseBench：<https://github.com/run-llama/ParseBench>
- ParseBench 数据：<https://huggingface.co/datasets/llamaindex/ParseBench>
