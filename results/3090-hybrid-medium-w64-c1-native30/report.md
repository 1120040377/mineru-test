# MinerU 评测报告：3090-hybrid-medium-w64-c1-native30

## 核心结果

| 指标 | 结果 |
|---|---:|
| 正式任务 | 30 |
| 成功任务 | 13 |
| 成功率 | 43.33% |
| 有效输出率 | 43.33% |
| 成功页数 | 13 |
| 墙钟时间 | 322.30 s |
| 页吞吐 | 0.04 pages/s |
| 每 GPU 页吞吐 | 0.04 pages/s/GPU |
| 文档吞吐 | 145.21 docs/h |
| P50 延迟 | 14.65 s |
| P95 延迟 | 19.79 s |
| P99 延迟 | 23.32 s |
| 本轮估算成本 | 0.1325 |
| 每单位货币页数 | 98.11 |
| 每千页成本 | 10.1924 |
| GPU 总能耗 | 0.0118 kWh |
| 页/千瓦时 | 1100.17 |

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
| matched-native-dense | 2 | 100.00% | 2 | 20.53 | 23.83 | 0.05 |
| matched-native-misc | 2 | 50.00% | 1 | 12.35 | 12.35 | 0.08 |
| matched-native-multicolumns | 7 | 57.14% | 4 | 14.03 | 14.95 | 0.07 |
| matched-native-multilang | 5 | 60.00% | 3 | 14.70 | 15.06 | 0.07 |
| matched-native-simple | 13 | 23.08% | 3 | 14.15 | 15.95 | 0.07 |
| matched-native-sparse | 1 | 0.00% | 0 | N/A | N/A | N/A |

## GPU

| GPU | 名称 | 平均利用率 | P95利用率 | 峰值显存 | 显存占比 | 平均功耗 | 峰值温度 | 能耗 |
|---:|---|---:|---:|---:|---:|---:|---:|---:|
| 0 | NVIDIA GeForce RTX 3090 | 7.51% | 50.70% | 14296.00 MiB | 58.17% | 132.07 W | 48.00°C | 0.0118 kWh |

## CPU、内存与磁盘

| 指标 | 结果 |
|---|---:|
| CPU 平均/P95/峰值 | 27.55% / 88.67% / 101.82% |
| 1分钟 Load 峰值 | 53.34 |
| 内存峰值 | 14901.59 MiB (16.17%) |
| Swap 峰值 | 0.00 MiB |
| 平均磁盘读取 | 0.01 MiB/s |
| 平均磁盘写入 | 0.09 MiB/s |

## 失败任务

| task_id | exit_code | timed_out | stderr | error |
|---|---:|---:|---|---|
| benchmark-00001-pair-pb-02d937a5556fb6ad-native-r1 | 1 | False | /root/autodl-tmp/mineru-bench/mineru-bench-slim/results/3090-hybrid-medium-w64-c1-native30/task_logs/benchmark-00001-pair-pb-02d937a5556fb6ad-native-r1.stderr.log |  |
| benchmark-00003-pair-pb-1079e61a29a6ea86-native-r1 | 1 | False | /root/autodl-tmp/mineru-bench/mineru-bench-slim/results/3090-hybrid-medium-w64-c1-native30/task_logs/benchmark-00003-pair-pb-1079e61a29a6ea86-native-r1.stderr.log |  |
| benchmark-00004-pair-pb-122bf7e68d565c98-native-r1 | 1 | False | /root/autodl-tmp/mineru-bench/mineru-bench-slim/results/3090-hybrid-medium-w64-c1-native30/task_logs/benchmark-00004-pair-pb-122bf7e68d565c98-native-r1.stderr.log |  |
| benchmark-00005-pair-pb-1e0245a6253e6a53-native-r1 | 1 | False | /root/autodl-tmp/mineru-bench/mineru-bench-slim/results/3090-hybrid-medium-w64-c1-native30/task_logs/benchmark-00005-pair-pb-1e0245a6253e6a53-native-r1.stderr.log |  |
| benchmark-00006-pair-pb-1fd460403d1c73e1-native-r1 | 1 | False | /root/autodl-tmp/mineru-bench/mineru-bench-slim/results/3090-hybrid-medium-w64-c1-native30/task_logs/benchmark-00006-pair-pb-1fd460403d1c73e1-native-r1.stderr.log |  |
| benchmark-00007-pair-pb-23d02123e2a185ac-native-r1 | 1 | False | /root/autodl-tmp/mineru-bench/mineru-bench-slim/results/3090-hybrid-medium-w64-c1-native30/task_logs/benchmark-00007-pair-pb-23d02123e2a185ac-native-r1.stderr.log |  |
| benchmark-00012-pair-pb-4740b12eeeb140c6-native-r1 | 1 | False | /root/autodl-tmp/mineru-bench/mineru-bench-slim/results/3090-hybrid-medium-w64-c1-native30/task_logs/benchmark-00012-pair-pb-4740b12eeeb140c6-native-r1.stderr.log |  |
| benchmark-00013-pair-pb-5d80ea1050034be5-native-r1 | 1 | False | /root/autodl-tmp/mineru-bench/mineru-bench-slim/results/3090-hybrid-medium-w64-c1-native30/task_logs/benchmark-00013-pair-pb-5d80ea1050034be5-native-r1.stderr.log |  |
| benchmark-00015-pair-pb-753ee96c3fe4b64c-native-r1 | 1 | False | /root/autodl-tmp/mineru-bench/mineru-bench-slim/results/3090-hybrid-medium-w64-c1-native30/task_logs/benchmark-00015-pair-pb-753ee96c3fe4b64c-native-r1.stderr.log |  |
| benchmark-00016-pair-pb-807d60b9c8d26f4b-native-r1 | 1 | False | /root/autodl-tmp/mineru-bench/mineru-bench-slim/results/3090-hybrid-medium-w64-c1-native30/task_logs/benchmark-00016-pair-pb-807d60b9c8d26f4b-native-r1.stderr.log |  |
| benchmark-00021-pair-pb-b9b52c0839038cbf-native-r1 | 1 | False | /root/autodl-tmp/mineru-bench/mineru-bench-slim/results/3090-hybrid-medium-w64-c1-native30/task_logs/benchmark-00021-pair-pb-b9b52c0839038cbf-native-r1.stderr.log |  |
| benchmark-00024-pair-pb-dc999fc455560530-native-r1 | 1 | False | /root/autodl-tmp/mineru-bench/mineru-bench-slim/results/3090-hybrid-medium-w64-c1-native30/task_logs/benchmark-00024-pair-pb-dc999fc455560530-native-r1.stderr.log |  |
| benchmark-00025-pair-pb-de24a9c6e284c92d-native-r1 | 1 | False | /root/autodl-tmp/mineru-bench/mineru-bench-slim/results/3090-hybrid-medium-w64-c1-native30/task_logs/benchmark-00025-pair-pb-de24a9c6e284c92d-native-r1.stderr.log |  |
| benchmark-00026-pair-pb-e318911b22a4a804-native-r1 | 1 | False | /root/autodl-tmp/mineru-bench/mineru-bench-slim/results/3090-hybrid-medium-w64-c1-native30/task_logs/benchmark-00026-pair-pb-e318911b22a4a804-native-r1.stderr.log |  |
| benchmark-00027-pair-pb-ed624d4ef2992dfe-native-r1 | 1 | False | /root/autodl-tmp/mineru-bench/mineru-bench-slim/results/3090-hybrid-medium-w64-c1-native30/task_logs/benchmark-00027-pair-pb-ed624d4ef2992dfe-native-r1.stderr.log |  |
| benchmark-00029-pair-pb-f7a42d6b41f27e45-native-r1 | 1 | False | /root/autodl-tmp/mineru-bench/mineru-bench-slim/results/3090-hybrid-medium-w64-c1-native30/task_logs/benchmark-00029-pair-pb-f7a42d6b41f27e45-native-r1.stderr.log |  |
| benchmark-00030-pair-pb-fd36b5c11955a811-native-r1 | 1 | False | /root/autodl-tmp/mineru-bench/mineru-bench-slim/results/3090-hybrid-medium-w64-c1-native30/task_logs/benchmark-00030-pair-pb-fd36b5c11955a811-native-r1.stderr.log |  |

> 本报告只汇总性能和资源指标。质量指标需另行运行 OmniDocBench，
> 并与本 case_id 一起归档。
