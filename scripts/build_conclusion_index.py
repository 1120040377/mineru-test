#!/usr/bin/env python3
"""Build reports/conclusion-index.csv from evidence files.

Every metric value is resolved from a results file at build time instead of
being typed into the CSV. A conclusion whose evidence file is missing, or whose
pointer no longer resolves, fails the build rather than silently keeping a stale
number. `docs/result-traceability.md` defines the required columns.
"""

from __future__ import annotations

import argparse
import csv
import json
from pathlib import Path
from typing import Any


WORKSPACE = Path(__file__).resolve().parent.parent

FIELDNAMES = [
    "conclusion_id",
    "case_id",
    "comparison_case_id",
    "transport",
    "claim",
    "metric_name",
    "metric_value",
    "unit",
    "subset",
    "manifest_sha256",
    "evidence_file",
    "evidence_filter",
    "sample_ids",
    "notes",
]

# value: "<file>#<dotted.path>" resolved against the workspace root.
# Lists are indexed numerically, e.g. "runs.5.pages_per_s".
CONCLUSIONS: list[dict[str, Any]] = [
    {
        "conclusion_id": "C001",
        "case_id": "3090-hybrid-medium-w64-c1-perf30",
        "comparison_case_id": "",
        "claim": "RTX 3090 单卡 hybrid-engine medium 在 30 页困难集上的热态单并发页吞吐；该值用 CLI 调用方式测得，含每文档约 10.5 s 进程开销，不代表直连 API 的生产路径（见 C018）",
        "metric_name": "pages_per_s",
        "value": "results/3090-hybrid-medium-w64-c1-perf30/summary.json#task.pages_per_s",
        "unit": "pages/s",
        "subset": "server-perf-30",
        "manifest_from": "results/3090-hybrid-medium-w64-c1-perf30/summary.json",
        "evidence_file": "results/3090-hybrid-medium-w64-c1-perf30/summary.json",
        "evidence_filter": "task.pages_per_s",
        "sample_ids": "",
        "notes": "处理窗口64，渲染线程3，repeats=1，warmup=1，成功率100%；生产路径同参数为 0.1869 pages/s",
    },
    {
        "conclusion_id": "C002",
        "case_id": "3090-hybrid-medium-w64-c1-perf30",
        "comparison_case_id": "",
        "claim": "同一配置的单页文档 P95 延迟（CLI 调用方式）；直连 API 的同参数 P95 为 8.75 s",
        "metric_name": "latency_p95_s",
        "value": "results/3090-hybrid-medium-w64-c1-perf30/summary.json#task.latency_p95_s",
        "unit": "s",
        "subset": "server-perf-30",
        "manifest_from": "results/3090-hybrid-medium-w64-c1-perf30/summary.json",
        "evidence_file": "results/3090-hybrid-medium-w64-c1-perf30/summary.json",
        "evidence_filter": "task.latency_p95_s",
        "sample_ids": "",
        "notes": "作为 CLI 组并发扩展的 P95 基线；生产路径的基线见 concurrency-sweep-api",
    },
    {
        "conclusion_id": "C003",
        "case_id": "3090-hybrid-medium-w64-c8-perf30",
        "comparison_case_id": "3090-hybrid-medium-w64-c1-perf30",
        "claim": "CLI 调用方式下客户端并发提高到 8 的吞吐增幅；该组扫描到并发 8 仍未触发吞吐拐点判据",
        "metric_name": "throughput_vs_c1_pct",
        "value": "results/comparisons/concurrency-sweep-cli/summary.json#runs.5.throughput_vs_c1_pct",
        "unit": "%",
        "subset": "server-perf-30",
        "manifest_from": "results/3090-hybrid-medium-w64-c8-perf30/summary.json",
        "evidence_file": "results/comparisons/concurrency-sweep-cli/summary.json",
        "evidence_filter": "runs[concurrency=8].throughput_vs_c1_pct",
        "sample_ids": "",
        "notes": "c6→c8 逐档增益仍有 12.71%，未低于 10% 阈值",
    },
    {
        "conclusion_id": "C004",
        "case_id": "3090-hybrid-medium-w64-c4-perf30",
        "comparison_case_id": "3090-hybrid-medium-w64-c1-perf30",
        "claim": "CLI 调用方式下并发 4 是首个触发拐点判据的档位（P95 相对基线 +63%）；该结论只适用于每文档起一个进程的批处理方式，生产路径的拐点见 C020",
        "metric_name": "latency_p95_s",
        "value": "results/3090-hybrid-medium-w64-c4-perf30/summary.json#task.latency_p95_s",
        "unit": "s",
        "subset": "server-perf-30",
        "manifest_from": "results/3090-hybrid-medium-w64-c4-perf30/summary.json",
        "evidence_file": "results/comparisons/concurrency-sweep-cli/report.md",
        "evidence_filter": "容量拐点判据",
        "sample_ids": "",
        "notes": "按计划取前一档得并发 3；此建议随调用方式改变，直连 API 需按 C020 重新取值",
    },
    {
        "conclusion_id": "C005",
        "case_id": "3090-hybrid-medium-w64-c8-perf30",
        "comparison_case_id": "3090-hybrid-medium-w64-c8-perf30-api",
        "claim": "已作废：CLI 传输下并发 8 的 GPU 平均利用率低于 CPU，曾被解读为 CPU 配额是瓶颈。同参数改用直连 API 后 GPU 平均升到 40.18%、P95 达 100%，而 CPU 降到 50.93%，说明该现象来自每文档一个进程的调用方式，不是 MinerU 的资源特征。结论以 C019 为准",
        "metric_name": "gpu_util_mean_pct",
        "value": "results/3090-hybrid-medium-w64-c8-perf30/summary.json#gpus.0.gpu_util_mean_pct",
        "unit": "%",
        "subset": "server-perf-30",
        "manifest_from": "results/3090-hybrid-medium-w64-c8-perf30/summary.json",
        "evidence_file": "results/3090-hybrid-medium-w64-c8-perf30/summary.json",
        "evidence_filter": "gpus.*.gpu_util_mean_pct 与 system.cpu_mean_pct",
        "sample_ids": "",
        "notes": "作废原因见 C019；原记录保留以便审计，不作为结论使用",
    },
    {
        "conclusion_id": "C018",
        "case_id": "3090-hybrid-medium-w64-c1-perf30-api",
        "comparison_case_id": "3090-hybrid-medium-w64-c1-perf30",
        "claim": "生产调用方式（常驻 HTTP 会话直连 API）下的单并发页吞吐接近 CLI 方式的 3 倍；CLI 每个文档要付约 10.5 s 的进程启动与退出开销，该值由日志分段与 P50 差值两种方法独立得到",
        "metric_name": "pages_per_s",
        "value": "results/3090-hybrid-medium-w64-c1-perf30-api/summary.json#task.pages_per_s",
        "unit": "pages/s",
        "subset": "server-perf-30",
        "manifest_from": "results/3090-hybrid-medium-w64-c1-perf30-api/summary.json",
        "evidence_file": "results/comparisons/transport-perf30/report.md",
        "evidence_filter": "concurrency=1 的两种 transport",
        "sample_ids": "",
        "notes": "同一清单同一参数，唯一变量是 transport；CLI 为 0.0626 pages/s",
    },
    {
        "conclusion_id": "C019",
        "case_id": "3090-hybrid-medium-w64-c8-perf30-api",
        "comparison_case_id": "3090-hybrid-medium-w64-c8-perf30",
        "claim": "生产调用方式下瓶颈在 GPU 而不是 20 核 CPU 配额：并发 8 时 GPU P95 已达 100%，CPU 平均仅 50.93%",
        "metric_name": "gpu_util_p95_pct",
        "value": "results/3090-hybrid-medium-w64-c8-perf30-api/summary.json#gpus.0.gpu_util_p95_pct",
        "unit": "%",
        "subset": "server-perf-30",
        "manifest_from": "results/3090-hybrid-medium-w64-c8-perf30-api/summary.json",
        "evidence_file": "results/3090-hybrid-medium-w64-c8-perf30-api/summary.json",
        "evidence_filter": "gpus.*.gpu_util_p95_pct 与 system.cpu_mean_pct",
        "sample_ids": "",
        "notes": "取代 C005；扩容方向应为 GPU 而不是 CPU 配额",
    },
    {
        "conclusion_id": "C006",
        "case_id": "3090-hybrid-medium-w64-c8-perf30",
        "comparison_case_id": "3090-hybrid-medium-w64-c1-perf30",
        "claim": "CLI 调用方式下提高并发可显著降低单位成本；但换成直连 API 后同一并发档的成本还要再降约一半",
        "metric_name": "cost_per_1000_pages",
        "value": "results/3090-hybrid-medium-w64-c8-perf30/summary.json#cost.cost_per_1000_pages",
        "unit": "money/1000pages",
        "subset": "server-perf-30",
        "manifest_from": "results/3090-hybrid-medium-w64-c8-perf30/summary.json",
        "evidence_file": "results/3090-hybrid-medium-w64-c8-perf30/summary.json",
        "evidence_filter": "cost.cost_per_1000_pages",
        "sample_ids": "",
        "notes": "并发1为6.5674，按整机时价1.48计；直连 API 的并发 8 为 0.9995",
    },
    {
        "conclusion_id": "C007",
        "case_id": "3090-hybrid-medium-w64-c1-raster30-fixed",
        "comparison_case_id": "3090-hybrid-medium-w64-c1-native30-fixed",
        "claim": "已作废：CLI 调用方式下同页扫描 PDF 相对原生 PDF 仅慢 7.12%。两侧各自承担了约 10.5 s 的等额进程开销，把真实差距稀释了；200 页配对（C021）显示真实差距是 2.36 倍",
        "metric_name": "right_throughput_delta_pct",
        "value": "results/comparisons/native-vs-raster-c1/summary.json#right_throughput_delta_pct",
        "unit": "%",
        "subset": "server-matched-30",
        "manifest_from": "results/3090-hybrid-medium-w64-c1-raster30-fixed/summary.json",
        "evidence_file": "results/comparisons/native-vs-raster-c1/paired-results.csv",
        "evidence_filter": "30 组同 sample_id 配对",
        "sample_ids": "见 manifests/server-subset-summary.json 的 server-matched-native-30.csv",
        "notes": "作废原因见 C021；原记录保留以便审计，不作为结论使用",
    },
    {
        "conclusion_id": "C008",
        "case_id": "3090-hybrid-medium-w64-c1-long50-native",
        "comparison_case_id": "3090-hybrid-medium-w64-c1-perf30",
        "claim": "CLI 调用方式下 50 页长文档的页吞吐远高于单页文档，差距约 12 倍；其中大部分来自每文档进程开销在长文档上被摊薄，去掉该开销后差距降到约 3 倍",
        "metric_name": "pages_per_s",
        "value": "results/3090-hybrid-medium-w64-c1-long50-native/summary.json#task.pages_per_s",
        "unit": "pages/s",
        "subset": "server-long-native-50",
        "manifest_from": "results/3090-hybrid-medium-w64-c1-long50-native/summary.json",
        "evidence_file": "results/3090-hybrid-medium-w64-c1-long50-native/summary.json",
        "evidence_filter": "task.pages_per_s",
        "sample_ids": "matched-long-50-native",
        "notes": "对照 CLI 单页困难集 0.0626 pages/s；直连 API 单页为 0.1869、50 页扫描为 0.7549",
    },
    {
        "conclusion_id": "C010",
        "case_id": "3090-hybrid-medium-w64-c1-long50-raster-r3",
        "comparison_case_id": "3090-hybrid-medium-w48-c1-long50-raster-r3",
        "claim": "50 页扫描 PDF 的最快配置是整篇进入一个窗口（配置值 ≥ 页数），单次重复稳态均值 66.23 s；该结论只在 50 页这一量程成立，不能外推（见 C022）",
        "metric_name": "repeat_mean_s",
        "value": "results/comparisons/window-sweep-long50-raster/summary.json#runs.3.repeat_mean_s",
        "unit": "s",
        "subset": "server-long-raster-50",
        "manifest_from": "results/3090-hybrid-medium-w64-c1-long50-raster-r3/summary.json",
        "evidence_file": "results/comparisons/window-sweep-long50-raster/summary.json",
        "evidence_filter": "runs[parameter_value=64].repeat_mean_s",
        "sample_ids": "matched-long-50-raster",
        "notes": "窗口的可判定性结论见 C013，该条按有效窗口分组后重算",
    },
    {
        "conclusion_id": "C011",
        "case_id": "3090-hybrid-medium-w16-c1-long50-raster-r3",
        "comparison_case_id": "3090-hybrid-medium-w16-c1-long50-raster",
        "claim": "重启 API 后的首份文档承担冷态代价：同一窗口同一份 50 页文档，warmup=0 的单次测量比 warmup=1/repeats=3 的稳态均值高 70.9%",
        "metric_name": "repeat_mean_s",
        "value": "results/comparisons/window-sweep-long50-raster/summary.json#runs.0.repeat_mean_s",
        "unit": "s",
        "subset": "server-long-raster-50",
        "manifest_from": "results/3090-hybrid-medium-w16-c1-long50-raster-r3/summary.json",
        "evidence_file": "results/comparisons/window-sweep-long50-raster/param-sweep.csv",
        "evidence_filter": "parameter_value=16 的 repeat_durations_s",
        "sample_ids": "matched-long-50-raster",
        "notes": "对照 warmup=0 单次测量 132.34s；因此首批窗口曲线作废",
    },
    {
        "conclusion_id": "C012",
        "case_id": "3090-hybrid-medium-w64-c12-perf30",
        "comparison_case_id": "3090-hybrid-medium-w64-c8-perf30",
        "claim": "CLI 调用方式下并发 12 是首个触发吞吐拐点判据的档位（逐档增益低于 10%），按计划取前一档得离线建议并发 8；生产路径的拐点见 C020",
        "metric_name": "throughput_gain_vs_previous_pct",
        "value": "results/comparisons/concurrency-sweep-cli/summary.json#runs.6.throughput_gain_vs_previous_pct",
        "unit": "%",
        "subset": "server-perf-30",
        "manifest_from": "results/3090-hybrid-medium-w64-c12-perf30/summary.json",
        "evidence_file": "results/comparisons/concurrency-sweep-cli/report.md",
        "evidence_filter": "容量拐点判据",
        "sample_ids": "",
        "notes": "并发 16 的逐档增益 7.12%，同样低于阈值；P95 判据更早在并发 4 触发",
    },
    {
        "conclusion_id": "C013",
        "case_id": "3090-hybrid-medium-w64-c1-long50-raster-r3",
        "comparison_case_id": "3090-hybrid-medium-w48-c1-long50-raster-r3",
        "claim": "有效处理窗口为 min(文档页数, 配置值)；50 页文档整篇放进一个窗口最快，比切成两个窗口的 48 快 2.51 s，差异可判定",
        "metric_name": "gap_s",
        "value": "results/comparisons/window-sweep-long50-raster/summary.json#gap_s",
        "unit": "s",
        "subset": "server-long-raster-50",
        "manifest_from": "results/3090-hybrid-medium-w64-c1-long50-raster-r3/summary.json",
        "evidence_file": "results/comparisons/window-sweep-long50-raster/report.md",
        "evidence_filter": "decisive=true，95% 半宽 1.00s，自由度 8",
        "sample_ids": "matched-long-50-raster",
        "notes": "配置 64/96/128 的有效窗口都是 50，9 次测量极差 3.30s，作为一致性检查",
    },
    {
        "conclusion_id": "C014",
        "case_id": "3090-hybrid-medium-w64-rt2-c1-long50-raster-r3",
        "comparison_case_id": "3090-hybrid-medium-w64-c1-long50-raster-r3",
        "claim": "阴性结果：50 页扫描 PDF、并发 1 下，PDF 渲染线程 2/3/6 之间没有可判定的差异，GPU 推理占主导",
        "metric_name": "gap_s",
        "value": "results/comparisons/render-threads-long50-raster/summary.json#gap_s",
        "unit": "s",
        "subset": "server-long-raster-50",
        "manifest_from": "results/3090-hybrid-medium-w64-rt2-c1-long50-raster-r3/summary.json",
        "evidence_file": "results/comparisons/render-threads-long50-raster/report.md",
        "evidence_filter": "decisive=false，95% 半宽 1.96s",
        "sample_ids": "matched-long-50-raster",
        "notes": "渲染线程对纯图片输入的 perf-30 完全不适用，扫描必须放在 PDF 子集上",
    },
    {
        "conclusion_id": "C015",
        "case_id": "3090-hybrid-medium-w64-c3-quality296",
        "comparison_case_id": "",
        "claim": "hybrid-engine medium 在 OmniDocBench 296 页困难集上的文本块归一化编辑距离（越低越好）",
        "metric_name": "text_block_Edit_dist_page_avg",
        "value": "results/3090-hybrid-medium-w64-c3-quality296/quality/predictions-3090-hybrid-medium-w64-c3-quality296_quick_match_metric_result.json#text_block.all.Edit_dist.ALL_page_avg",
        "unit": "edit distance",
        "subset": "public-quality-hard",
        "manifest_from": "results/3090-hybrid-medium-w64-c3-quality296/summary.json",
        "evidence_file": "results/3090-hybrid-medium-w64-c3-quality296/quality/predictions-3090-hybrid-medium-w64-c3-quality296_quick_match_metric_result.json",
        "evidence_filter": "text_block.all.Edit_dist.ALL_page_avg",
        "sample_ids": "见 predictions-3090-hybrid-medium-w64-c3-quality296-index.csv",
        "notes": "296/296 成功，OmniDocBench commit c3e100b，quick_match；CDM 本轮不覆盖",
    },
    {
        "conclusion_id": "C016",
        "case_id": "3090-hybrid-medium-w64-c3-quality296",
        "comparison_case_id": "",
        "claim": "同一轮的表格 TEDS（越高越好）",
        "metric_name": "table_TEDS",
        "value": "results/3090-hybrid-medium-w64-c3-quality296/quality/predictions-3090-hybrid-medium-w64-c3-quality296_quick_match_metric_result.json#table.all.TEDS.all",
        "unit": "TEDS",
        "subset": "public-quality-hard",
        "manifest_from": "results/3090-hybrid-medium-w64-c3-quality296/summary.json",
        "evidence_file": "results/3090-hybrid-medium-w64-c3-quality296/quality/predictions-3090-hybrid-medium-w64-c3-quality296_quick_match_metric_result.json",
        "evidence_filter": "table.all.TEDS.all",
        "sample_ids": "见 predictions-3090-hybrid-medium-w64-c3-quality296-index.csv",
        "notes": "仅结构的 TEDS_structure_only 为 0.8351",
    },
    {
        "conclusion_id": "C017",
        "case_id": "3090-hybrid-medium-w64-c3-quality296",
        "comparison_case_id": "",
        "claim": "同一轮的阅读顺序编辑距离，是四项指标里最差的一项（越低越好）",
        "metric_name": "reading_order_Edit_dist_page_avg",
        "value": "results/3090-hybrid-medium-w64-c3-quality296/quality/predictions-3090-hybrid-medium-w64-c3-quality296_quick_match_metric_result.json#reading_order.all.Edit_dist.ALL_page_avg",
        "unit": "edit distance",
        "subset": "public-quality-hard",
        "manifest_from": "results/3090-hybrid-medium-w64-c3-quality296/summary.json",
        "evidence_file": "results/3090-hybrid-medium-w64-c3-quality296/quality/predictions-3090-hybrid-medium-w64-c3-quality296_quick_match_metric_result.json",
        "evidence_filter": "reading_order.all.Edit_dist.ALL_page_avg",
        "sample_ids": "见 predictions-3090-hybrid-medium-w64-c3-quality296-index.csv",
        "notes": "对照文本块 0.0743、公式 0.1411、表格 0.1060",
    },
    {
        "conclusion_id": "C020",
        "case_id": "3090-hybrid-medium-w64-c6-perf30-api",
        "comparison_case_id": "3090-hybrid-medium-w64-c1-perf30-api",
        "claim": "生产调用方式下吞吐在并发 6 之后进入饱和（0.4272 页/s），再加并发只增加排队；计划里"
        "“P95 相对基线 +50%”的判据在此延迟量级下会在并发 2 就触发，是按 CLI 的延迟尺度标定的，"
        "不能直接用于生产路径的选型",
        "metric_name": "pages_per_s",
        "value": "results/3090-hybrid-medium-w64-c6-perf30-api/summary.json#task.pages_per_s",
        "unit": "pages/s",
        "subset": "server-perf-30",
        "manifest_from": "results/3090-hybrid-medium-w64-c6-perf30-api/summary.json",
        "evidence_file": "results/comparisons/concurrency-sweep-api/report.md",
        "evidence_filter": "不依赖阈值的两个视角",
        "sample_ids": "",
        "notes": "按 P95 上限选型：≤10s 取并发1、≤15s 取2、≤20s 取3、≤30s 取6；每档单次测量",
    },
    {
        "conclusion_id": "C021",
        "case_id": "3090-hybrid-medium-w64-c1-raster30-api",
        "comparison_case_id": "3090-hybrid-medium-w64-c1-native30-api",
        "claim": "生产调用方式下同页 200 DPI 扫描 PDF 的吞吐比原生文字 PDF 低 36.76%，逐页耗时比中位数 1.55 倍，"
        "30 页中 28 页更慢；200 页长文档上的差距进一步扩大到 2.36 倍",
        "metric_name": "right_throughput_delta_pct",
        "value": "results/comparisons/native-vs-raster-c1-api/summary.json#right_throughput_delta_pct",
        "unit": "%",
        "subset": "server-matched-30",
        "manifest_from": "results/3090-hybrid-medium-w64-c1-raster30-api/summary.json",
        "evidence_file": "results/comparisons/native-vs-raster-c1-api/paired-results.csv",
        "evidence_filter": "30 组同 sample_id 配对",
        "sample_ids": "见 manifests/server-subset-summary.json 的 server-matched-native-30.csv",
        "notes": "取代 C007；200 页配对为 141.12s vs 333.36s，Welch 95% 半宽 25.05s，可判定",
    },
    {
        "conclusion_id": "C022",
        "case_id": "3090-hybrid-medium-w128-c1-long200-raster-r3",
        "comparison_case_id": "3090-hybrid-medium-w64-c1-long200-raster-r3",
        "claim": "200 页文档上把处理窗口从 64 提到 128（窗口数 4→2）可判定地快 26.70 s；"
        "再提到 256（窗口数 2→1）没有可判定收益，说明窗口收益存在饱和点而不是越大越好",
        "metric_name": "gap_s",
        "value": "results/comparisons/window-sweep-long200-raster/summary.json#gap_s",
        "unit": "s",
        "subset": "server-long-raster-200",
        "manifest_from": "results/3090-hybrid-medium-w128-c1-long200-raster-r3/summary.json",
        "evidence_file": "results/comparisons/window-sweep-long200-raster/report.md",
        "evidence_filter": "各档相对最优",
        "sample_ids": "matched-long-200-raster",
        "notes": "修正 C013 从 50 页数据外推的“整篇一个窗口最快”；实践取值 128 即可",
    },
    {
        "conclusion_id": "C023",
        "case_id": "3090-hybrid-medium-w64-c3-perf30-api",
        "comparison_case_id": "",
        "claim": "生产推荐配置（直连 HTTP API）：backend=hybrid-engine、effort=medium、"
        "MINERU_PROCESSING_WINDOW_SIZE=128、MINERU_PDF_RENDER_THREADS 保持默认 3、"
        "intra/inter op 线程不设置；并发按 P95 预算取值：≤10s 取 1、≤15s 取 2、≤20s 取 3、"
        "≤30s 取 6，吞吐在并发 6 之后饱和。回滚配置为窗口 64 + 并发 1",
        "metric_name": "pages_per_s",
        "value": "results/3090-hybrid-medium-w64-c3-perf30-api/summary.json#task.pages_per_s",
        "unit": "pages/s",
        "subset": "server-perf-30",
        "manifest_from": "results/3090-hybrid-medium-w64-c3-perf30-api/summary.json",
        "evidence_file": "reports/final-report.md",
        "evidence_filter": "第 10 节 推荐配置",
        "sample_ids": "",
        "notes": "指标值为 P95≤20s 档（并发 3）的吞吐；窗口取 128 的依据是 C022，"
        "渲染线程保持默认的依据是 C014；后端选择本轮未经质量对比验证",
    },
    {
        "conclusion_id": "C024",
        "case_id": "3090-hybrid-medium-w64-c1-perf30-r3",
        "comparison_case_id": "",
        "claim": "MinerU 的输出不是逐字节可复现的：同一 case、同一参数、同一份文档连续跑三次，"
        "30 个样本中有 10 个的 markdown 在重复之间不同（最低相似度 0.9344，中位 0.9964），"
        "差异多为全角/半角标点和 LaTeX 空格。因此不能用输出哈希做缓存或去重，"
        "质量分之间的小幅差异也必须先排除这一噪声",
        "metric_name": "differing_samples_of_30",
        "value": "results/comparisons/output-determinism/summary.json#differing_samples",
        "unit": "samples",
        "subset": "server-perf-30",
        "manifest_from": "results/3090-hybrid-medium-w64-c1-perf30-r3/summary.json",
        "evidence_file": "results/comparisons/output-determinism/summary.json",
        "evidence_filter": "同 case 内 repeat 1/2/3 的 markdown 比对",
        "sample_ids": "",
        "notes": "cli 与 api 两种调用方式之间的 8/30 差异落在同一噪声范围内，"
        "因此不构成传输方式导致内容不同的证据",
    },
    {
        "conclusion_id": "C009",
        "case_id": "3090-hybrid-medium-w64-c1-native30",
        "comparison_case_id": "3090-hybrid-medium-w64-c1-native30-fixed",
        "claim": "pdftext 0.7.1 / pypdfium2 5.10.1 与 MinerU 3.4.0 不兼容，导致原生 PDF 大量失败；降级到 pdftext 0.6.3 / pypdfium2 4.30.0 后同一清单全部成功",
        "metric_name": "success_rate",
        "value": "results/3090-hybrid-medium-w64-c1-native30/summary.json#task.success_rate",
        "unit": "ratio",
        "subset": "server-matched-native-30",
        "manifest_from": "results/3090-hybrid-medium-w64-c1-native30/summary.json",
        "evidence_file": "results/3090-hybrid-medium-w64-c1-native30/benchmark_results.csv",
        "evidence_filter": "success=False 共 17 个 task_id",
        "sample_ids": "",
        "notes": "修复后 native30-fixed 成功率为 1.0；诊断轮不进入硬件性能结论",
    },
]


def resolve(pointer: str) -> Any:
    file_part, _, dotted = pointer.partition("#")
    path = WORKSPACE / file_part
    if not path.is_file():
        raise FileNotFoundError(f"evidence file missing: {file_part}")
    document = json.loads(path.read_text(encoding="utf-8"))
    current: Any = document
    for key in dotted.split("."):
        if isinstance(current, list):
            current = current[int(key)]
        elif isinstance(current, dict):
            if key not in current:
                # gpus is keyed by device index as a string
                if key.isdigit() and str(key) in map(str, current.keys()):
                    current = current[str(key)]
                    continue
                raise KeyError(f"{pointer}: missing key {key}")
            current = current[key]
        else:
            raise KeyError(f"{pointer}: cannot descend into {type(current).__name__}")
    return current


def case_transport(case_id: str) -> str:
    """Read how the case reached MinerU, from the case's own record.

    Whether a number came through a per-document `mineru` process or a
    persistent HTTP session changes it by a factor of three, so no conclusion
    should be readable without it. Cases recorded before the option existed used
    the CLI path.
    """
    if not case_id:
        return ""
    path = WORKSPACE / "results" / case_id / "summary.json"
    if not path.is_file():
        return "unknown"
    summary = json.loads(path.read_text(encoding="utf-8"))
    return summary.get("meta", {}).get("transport", "cli")


def format_value(value: Any) -> str:
    if isinstance(value, float):
        return f"{value:.4f}".rstrip("0").rstrip(".")
    return str(value)


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        "--output",
        type=Path,
        default=WORKSPACE / "reports" / "conclusion-index.csv",
    )
    args = parser.parse_args()

    rows = []
    for conclusion in CONCLUSIONS:
        value = resolve(conclusion["value"])
        manifest_sha = resolve(
            conclusion["manifest_from"] + "#provenance.manifest_sha256"
        )
        evidence = WORKSPACE / conclusion["evidence_file"]
        if not evidence.exists():
            raise FileNotFoundError(
                f"{conclusion['conclusion_id']}: missing {conclusion['evidence_file']}"
            )
        rows.append(
            {
                "conclusion_id": conclusion["conclusion_id"],
                "case_id": conclusion["case_id"],
                "comparison_case_id": conclusion["comparison_case_id"],
                "transport": case_transport(conclusion["case_id"]),
                "claim": conclusion["claim"],
                "metric_name": conclusion["metric_name"],
                "metric_value": format_value(value),
                "unit": conclusion["unit"],
                "subset": conclusion["subset"],
                "manifest_sha256": manifest_sha,
                "evidence_file": conclusion["evidence_file"],
                "evidence_filter": conclusion["evidence_filter"],
                "sample_ids": conclusion["sample_ids"],
                "notes": conclusion["notes"],
            }
        )

    rows.sort(key=lambda row: row["conclusion_id"])
    args.output.parent.mkdir(parents=True, exist_ok=True)
    with args.output.open("w", encoding="utf-8", newline="") as handle:
        writer = csv.DictWriter(handle, fieldnames=FIELDNAMES)
        writer.writeheader()
        writer.writerows(rows)
    print(f"{args.output} rows={len(rows)}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
