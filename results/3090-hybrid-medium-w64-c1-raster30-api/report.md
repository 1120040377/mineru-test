# MinerU 评测报告：3090-hybrid-medium-w64-c1-raster30-api

## 核心结果

| 指标 | 结果 |
|---|---:|
| 正式任务 | 30 |
| 成功任务 | 30 |
| 成功率 | 100.00% |
| 有效输出率 | 100.00% |
| 成功页数 | 30 |
| 墙钟时间 | 119.01 s |
| 页吞吐 | 0.25 pages/s |
| 每 GPU 页吞吐 | 0.25 pages/s/GPU |
| 文档吞吐 | 907.51 docs/h |
| P50 延迟 | 3.55 s |
| P95 延迟 | 5.82 s |
| P99 延迟 | 11.72 s |
| 本轮估算成本 | 0.0489 |
| 每单位货币页数 | 613.19 |
| 每千页成本 | 1.6308 |
| GPU 总能耗 | 0.0062 kWh |
| 页/千瓦时 | 4856.38 |

## 数据追溯

| 字段 | 值 |
|---|---|
| Manifest | `/root/autodl-tmp/mineru-bench/mineru-bench-slim/manifests/server-matched-raster-30.csv` |
| Manifest SHA256 | `5ebe41e9f913cffd4255238a3077765796be222faec704b319809815fbb2cd52` |
| Dataset commit | `2805a1d940f95a203e0ae4b88be9934f7765b3fc` |
| 唯一 sample_id | 30 |
| 唯一 source_sha256 | 30 |

## 按文档类别

| 类别 | 任务数 | 成功率 | 成功页数 | P50(s) | P95(s) | 平均任务页/s |
|---|---:|---:|---:|---:|---:|---:|
| matched-raster-dense | 2 | 100.00% | 2 | 9.84 | 13.66 | 0.12 |
| matched-raster-misc | 2 | 100.00% | 2 | 2.32 | 2.82 | 0.46 |
| matched-raster-multicolumns | 7 | 100.00% | 7 | 3.55 | 5.65 | 0.26 |
| matched-raster-multilang | 5 | 100.00% | 5 | 3.81 | 4.40 | 0.25 |
| matched-raster-simple | 13 | 100.00% | 13 | 3.23 | 5.16 | 0.31 |
| matched-raster-sparse | 1 | 100.00% | 1 | 2.23 | 2.23 | 0.45 |

## GPU

| GPU | 名称 | 平均利用率 | P95利用率 | 峰值显存 | 显存占比 | 平均功耗 | 峰值温度 | 能耗 |
|---:|---|---:|---:|---:|---:|---:|---:|---:|
| 0 | NVIDIA GeForce RTX 3090 | 33.98% | 100.00% | 13688.00 MiB | 55.70% | 188.29 W | 54.00°C | 0.0062 kWh |

## CPU、内存与磁盘

| 指标 | 结果 |
|---|---:|
| CPU 平均/P95/峰值 | 27.39% / 82.92% / 91.66% |
| 1分钟 Load 峰值 | 24.49 |
| 内存峰值 | 33764.68 MiB (36.64%) |
| Swap 峰值 | 0.00 MiB |
| 平均磁盘读取 | 0.00 MiB/s |
| 平均磁盘写入 | 0.21 MiB/s |

## 失败任务

无。

> 本报告只汇总性能和资源指标。质量指标需另行运行 OmniDocBench，
> 并与本 case_id 一起归档。
