# MinerU 评测报告：3090-hybrid-medium-w64-c1-native30-api

## 核心结果

| 指标 | 结果 |
|---|---:|
| 正式任务 | 30 |
| 成功任务 | 30 |
| 成功率 | 100.00% |
| 有效输出率 | 100.00% |
| 成功页数 | 30 |
| 墙钟时间 | 75.26 s |
| 页吞吐 | 0.40 pages/s |
| 每 GPU 页吞吐 | 0.40 pages/s/GPU |
| 文档吞吐 | 1434.95 docs/h |
| P50 延迟 | 2.13 s |
| P95 延迟 | 4.15 s |
| P99 延迟 | 5.21 s |
| 本轮估算成本 | 0.0309 |
| 每单位货币页数 | 969.56 |
| 每千页成本 | 1.0314 |
| GPU 总能耗 | 0.0028 kWh |
| 页/千瓦时 | 10694.00 |

## 数据追溯

| 字段 | 值 |
|---|---|
| Manifest | `/root/autodl-tmp/mineru-bench/mineru-bench-slim/manifests/server-matched-native-30.csv` |
| Manifest SHA256 | `c882eeb300764229d2b3a59e8b3a93f7d0f66e3cfae57df7526c514152cfab98` |
| Dataset commit | `2805a1d940f95a203e0ae4b88be9934f7765b3fc` |
| 唯一 sample_id | 30 |
| 唯一 source_sha256 | 30 |

## 按文档类别

| 类别 | 任务数 | 成功率 | 成功页数 | P50(s) | P95(s) | 平均任务页/s |
|---|---:|---:|---:|---:|---:|---:|
| matched-native-dense | 2 | 100.00% | 2 | 2.70 | 3.50 | 0.42 |
| matched-native-misc | 2 | 100.00% | 2 | 3.07 | 4.02 | 0.37 |
| matched-native-multicolumns | 7 | 100.00% | 7 | 2.36 | 2.87 | 0.42 |
| matched-native-multilang | 5 | 100.00% | 5 | 2.98 | 4.09 | 0.37 |
| matched-native-simple | 13 | 100.00% | 13 | 2.05 | 3.70 | 0.48 |
| matched-native-sparse | 1 | 100.00% | 1 | 2.12 | 2.12 | 0.47 |

## GPU

| GPU | 名称 | 平均利用率 | P95利用率 | 峰值显存 | 显存占比 | 平均功耗 | 峰值温度 | 能耗 |
|---:|---|---:|---:|---:|---:|---:|---:|---:|
| 0 | NVIDIA GeForce RTX 3090 | 10.95% | 64.00% | 14288.00 MiB | 58.14% | 134.68 W | 48.00°C | 0.0028 kWh |

## CPU、内存与磁盘

| 指标 | 结果 |
|---|---:|
| CPU 平均/P95/峰值 | 33.77% / 86.06% / 90.47% |
| 1分钟 Load 峰值 | 17.47 |
| 内存峰值 | 33122.07 MiB (35.94%) |
| Swap 峰值 | 0.00 MiB |
| 平均磁盘读取 | 0.00 MiB/s |
| 平均磁盘写入 | 0.10 MiB/s |

## 失败任务

无。

> 本报告只汇总性能和资源指标。质量指标需另行运行 OmniDocBench，
> 并与本 case_id 一起归档。
