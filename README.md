# MinerU 性能评测工具包

### 结果网站 → <https://1120040377.github.io/mineru-test/>

MinerU 的基线测试、容量测试与参数调优工具包，附一轮完整的实测结果。

**本轮实测只覆盖单卡 RTX 3090**（AutoDL 容器，CPU 配额 20 核、内存 90 GiB），
后端为 `hybrid-engine` + `effort=medium`。`docs/mineru-evaluation-plan.md` 中
关于双卡 RTX 2080 Ti 的对照、`configs/experiment-matrix.csv` 里的 `2080ti*`
行，以及 `pipeline`／`vlm-engine`／`hybrid high` 三个后端的质量锚点，都属于
**计划内但本轮未执行**的部分，仓库中没有对应结果。

完整计划见 [docs/mineru-evaluation-plan.md](docs/mineru-evaluation-plan.md)。
500 MB 内服务器传输与重建步骤见
[docs/server-bundle-guide.md](docs/server-bundle-guide.md)。
服务器实际部署过程见
[docs/server-deployment-log.md](docs/server-deployment-log.md)，可复用步骤见
[docs/server-deployment-guide.md](docs/server-deployment-guide.md)。

最终结论见 [reports/final-report.md](reports/final-report.md)，每条结论到原始
文件的反查见 [reports/conclusion-index.csv](reports/conclusion-index.csv)。

## 仓库里有什么、没有什么

仓库只包含自有代码与可对外发布的证据，约 13 MB。以下内容按许可或体积原因
不入库，需要时按下面的方式重建：

| 未入库 | 原因 | 重建方式 |
|---|---|---|
| `datasets/` | OmniDocBench 声明仅供研究、不可商用且不得重新分发；ParseBench 为 Apache-2.0 | `scripts/index_public_dataset.py`、`scripts/index_parsebench_text.py`、`scripts/build_matched_pdf_pairs.py`，按 `docs/mineru-evaluation-plan.md` 记录的锁定 commit |
| `tools/OmniDocBench/` | 第三方 Apache-2.0 项目，不并入本仓库 | `git clone` 后 checkout 到 `c3e100b386d59b4ba1497786fb99b75220947c40` |
| `packages/*.zip` | 体积大且可再生 | `scripts/build_server_bundle.py` |
| `results/*/outputs/`、`task_logs/` | MinerU 中间产物，可重跑再生 | 重新执行对应 case |
| `results/*/quality/predictions-*` | OmniDocBench 页面的抽取结果，属数据集派生内容 | `scripts/build_omnidocbench_predictions.py` |
| `web/public/samples/`、`web/public/data.js` | 前者是数据集页面图片，后者由结果生成 | `cd web && npm run data` |

已入库的 `results/` 是每个用例的 `summary.json`、`report.md`、`run_meta.json`、
`environment.json`、任务 CSV 与逐秒 GPU/系统监控 CSV，以及全部对比分析产出——
足以复现报告中的每一个数字并重建网站。

许可见 [LICENSE](LICENSE)：MIT 只覆盖本仓库自有内容，不覆盖上述第三方项目与
数据集。

## 结果网站

<https://1120040377.github.io/mineru-test/>

`web/` 是一个只读的结果浏览器，数据全部由 `scripts/build_site.py` 从 `results/`
扫描生成，前端不手写任何指标。四个页面分别是总览（推荐配置与调用方式对比）、
实验用例、对比分析、容量规划（按文档构成实时算产能）与结论报告。

推送到 `main` 或 `master` 后由
[.github/workflows/pages.yml](.github/workflows/pages.yml) 在 CI 里重建并部署，
构建产物不入库。本地预览：

```bash
cd web
npm install
npm run dev
```

站点默认**不包含**任何数据集页面：样本库需要 `datasets/`（未入库）且需要显式
设置 `MINERU_SITE_PUBLISH_SAMPLES=1` 才会生成，流水线两者都不满足，并在部署前
再校验一次。

## 目录

```text
.
├── configs/
│   ├── experiment-matrix.csv       # 建议执行的实验矩阵
│   ├── public-corpus-plan.csv      # 公开数据集与派生子集规划
│   └── omnidocbench-end2end.yaml   # OmniDocBench 质量评测配置
├── docs/
│   ├── mineru-evaluation-plan.md   # 指标口径、采集方法和执行步骤
│   └── result-traceability.md      # 结论到原始文件的追溯规范
├── datasets/
│   ├── source/                     # 锁定 commit 的官方原始数据
│   ├── index/                      # 文件哈希、样本索引和预览
│   └── derived/                    # 可复现的扫描 PDF 与原生/扫描配对集
├── manifests/
│   ├── manifest.example.csv        # 测试集清单示例
│   └── public-*.csv                # 已生成的公开测试集清单
└── scripts/
    ├── capture_environment.py      # 固化软硬件环境
    ├── index_public_dataset.py     # 生成公开集索引、预览与清单
    ├── index_parsebench_text.py    # 检测 ParseBench PDF 文字层
    ├── build_matched_pdf_pairs.py  # 生成同页原生/扫描 PDF 配对集
    ├── build_pdf_corpus.py         # 从页面图片生成可追溯 PDF
    ├── build_server_test_manifests.py # 生成服务器冒烟/调参/配对小清单
    ├── monitor_resources.py        # 逐秒采集 GPU/CPU/内存/磁盘
    ├── run_benchmark.py            # 并发执行任务并统计延迟、吞吐和失败
    ├── run_case.sh                 # 串联一次完整实验
    ├── summarize_run.py            # 生成 summary.json 和 report.md
    ├── summarize_concurrency_sweep.py # 汇总并发扫描并逐档核对拐点判据
    ├── summarize_param_sweep.py     # 单参数扫描：重复间方差 + Welch 判定
    ├── compare_paired_runs.py      # 同 sample_id 的两次运行做配对对比
    ├── build_conclusion_index.py   # 从证据文件生成 conclusion-index.csv
    ├── build_final_report.py       # 汇总全部实测数据生成最终报告
    ├── build_omnidocbench_predictions.py # MinerU 输出转 OmniDocBench 预测集
    ├── attach_api_params.py        # 按时间戳把 API 启动参数归属到历史 case
    ├── server_remote.py            # 通过 SSH/SFTP 执行命令与传文件
    ├── remote_start_api_baseline.sh # 按指定参数启动 API 并做健康检查
    ├── remote_case_runner.sh       # 在服务器上执行单个 case 并记录状态
    ├── remote_run_matrix.sh        # 按计划 CSV 无人值守跑参数矩阵
    ├── remote_setup_omnidocbench.sh # 安装 OmniDocBench 评测环境（独立 venv）
    └── remote_run_omnidocbench.sh  # 对某个 case 执行 end2end 质量评测
```

## 最短使用路径

以下命令应在租用的 Linux GPU 机器上执行。

1. 当前没有自有测试集，已在本地锁定两套公开数据：

   - OmniDocBench `aa1ee96d106dbe53d0ae59474d75c6e6d9b53fec`：
     用于复杂版面、表格、公式和 OCR 质量。
   - ParseBench `2805a1d940f95a203e0ae4b88be9934f7765b3fc`：
     用于原生文字层 PDF，并生成同页扫描版做路径对比。

   查看：

   ```text
   datasets/index/aa1ee96d106d/preview.html
   datasets/index/aa1ee96d106d/sample_index.csv
   datasets/index/parsebench-2805a1d940f9/pdf_index.csv
   datasets/derived/parsebench-2805a1d940f9/matched_pair_map.csv
   datasets/derived/parsebench-2805a1d940f9/matched_pair_summary.json
   ```

   路径对比使用 `public-matched-native*.csv` 和
   `public-matched-raster*.csv`；两组必须成对运行。

2. 启动 MinerU。本轮实测使用的单卡配置：

   ```bash
   CUDA_VISIBLE_DEVICES=0 \
   MINERU_MODEL_SOURCE=local \
   MINERU_PROCESSING_WINDOW_SIZE=128 \
   MINERU_API_MAX_CONCURRENT_REQUESTS=3 \
   mineru-api --host 127.0.0.1 --port 8000 --enable-vlm-preload true
   ```

   `--enable-vlm-preload true` 必须开，否则首个请求要承担约 48 秒冷启动。
   多卡的 `mineru-router` 路径见 `docs/mineru-evaluation-plan.md`，本轮未验证。

3. 执行一个测试用例：

   ```bash
   bash scripts/run_case.sh \
     --case-id 3090-hybrid-medium-w128-c3-demo \
     --manifest manifests/server-perf-30.csv \
     --api-url http://127.0.0.1:8000 \
     --backend hybrid-engine \
     --effort medium \
     --concurrency 3 \
     --repeats 3 \
     --transport api \
     --hourly-cost 0
   ```

   `--transport api` 走常驻 HTTP 会话，与生产调用方式一致；默认的 `cli` 每个
   文档启动一个 `mineru` 进程，会额外计入约 10.5 秒开销（见
   `results/comparisons/transport-perf30/report.md`）。

4. 查看结果：

   ```text
   results/<case-id>/report.md
   results/<case-id>/summary.json
   results/<case-id>/benchmark_results.csv
   results/<case-id>/gpu_metrics.csv
   results/<case-id>/system_metrics.csv
   ```

`--hourly-cost` 使用该实例每小时的实际租金；不知道时填 `0`，后续可重新执行
`summarize_run.py` 补算成本指标。

脚本自检（不需要安装 MinerU）：

```bash
python3 -m py_compile scripts/*.py tests/mock_mineru.py
python3 scripts/run_benchmark.py \
  --manifest tests/manifest.csv \
  --output-dir /tmp/mineru-harness-smoke \
  --concurrency 2 \
  --repeats 2 \
  --warmup 1 \
  --command-template \
  'python3 tests/mock_mineru.py -p {input} -o {output}'
python3 scripts/summarize_run.py \
  --run-dir /tmp/mineru-harness-smoke
```
