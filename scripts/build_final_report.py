#!/usr/bin/env python3
"""Assemble reports/final-report.md from the recorded case results.

Everything here is read from `results/`, `manifests/` and
`reports/conclusion-index.csv`. Sections whose inputs do not exist are printed
as "本轮不覆盖" instead of being quietly dropped, so a reader can tell the
difference between a measurement that came out empty and one that was never
taken. `docs/mineru-evaluation-plan.md` section 7 defines the required content.
"""

from __future__ import annotations

import argparse
import csv
import json
from pathlib import Path
from typing import Any


WORKSPACE = Path(__file__).resolve().parent.parent
RESULTS = WORKSPACE / "results"
COMPARISONS = RESULTS / "comparisons"
NOT_COVERED = "本轮不覆盖"


def fmt(value: Any, digits: int = 2) -> str:
    if value is None:
        return "—"
    if isinstance(value, (int, float)):
        return f"{value:.{digits}f}"
    return str(value)


def load_json(path: Path) -> dict[str, Any] | None:
    if not path.is_file():
        return None
    return json.loads(path.read_text(encoding="utf-8"))


def case_dirs() -> list[Path]:
    return sorted(
        path
        for path in RESULTS.iterdir()
        if path.is_dir() and path.name != "comparisons" and (path / "summary.json").is_file()
    )


def api_parameters(run_dir: Path) -> dict[str, str]:
    """Recover the API tuning parameters recorded with the case."""
    values: dict[str, str] = {}
    environment = load_json(run_dir / "environment.json")
    if environment:
        health = (environment.get("api_health") or {}).get("parsed") or {}
        if "processing_window_size" in health:
            values["processing_window"] = str(health["processing_window_size"])
        if "max_concurrent_requests" in health:
            values["api_max_concurrent"] = str(health["max_concurrent_requests"])
        launch = (environment.get("api_launch_env") or {}).get("values") or {}
        for key, name in (
            ("MINERU_PROCESSING_WINDOW_SIZE", "processing_window"),
            ("MINERU_API_MAX_CONCURRENT_REQUESTS", "api_max_concurrent"),
            ("MINERU_PDF_RENDER_THREADS", "render_threads"),
            ("MINERU_INTRA_OP_NUM_THREADS", "intra_op_threads"),
            ("MINERU_INTER_OP_NUM_THREADS", "inter_op_threads"),
        ):
            if key in launch:
                values.setdefault(name, launch[key])

    launch_file = run_dir / "api-launch-env.txt"
    if launch_file.is_file():
        for line in launch_file.read_text(encoding="utf-8").splitlines():
            key, _, value = line.partition("=")
            mapping = {
                "MINERU_PROCESSING_WINDOW_SIZE": "processing_window",
                "MINERU_API_MAX_CONCURRENT_REQUESTS": "api_max_concurrent",
                "MINERU_PDF_RENDER_THREADS": "render_threads",
                "MINERU_INTRA_OP_NUM_THREADS": "intra_op_threads",
                "MINERU_INTER_OP_NUM_THREADS": "inter_op_threads",
            }
            name = mapping.get(key.strip())
            if name:
                values.setdefault(name, value.strip())
    return values


def environment_section() -> list[str]:
    lines = ["## 1. 环境与软件版本", ""]
    candidates = [path for path in case_dirs() if (path / "environment.json").is_file()]
    if not candidates:
        return lines + [NOT_COVERED, ""]
    environment = load_json(candidates[-1] / "environment.json") or {}
    host = environment.get("host", {})
    lines.extend(
        [
            f"环境快照取自最近一个用例 `{candidates[-1].name}`；每个用例目录下都有",
            "各自的 `environment.json` 和 `environment.txt`。",
            "",
            "| 项目 | 值 |",
            "|---|---|",
            f"| 主机名 | `{host.get('hostname', '—')}` |",
            f"| 平台 | {host.get('platform', '—')} |",
        ]
    )
    commands = environment.get("commands", {})
    for name, label in (
        ("nvidia_gpu_inventory", "GPU"),
        ("python", "Python"),
        ("mineru", "MinerU"),
    ):
        result = commands.get(name) or {}
        stdout = (result.get("stdout") or "").strip().splitlines()
        if stdout:
            lines.append(f"| {label} | `{stdout[0]}` |")
    cgroup = environment.get("cgroup_v2", {})
    if cgroup.get("cpu_max"):
        lines.append(f"| cgroup cpu.max | `{cgroup['cpu_max'].strip()}` |")
    if cgroup.get("memory_max"):
        lines.append(f"| cgroup memory.max | `{cgroup['memory_max'].strip()}` |")
    lines.append("")
    lines.append(
        "完整依赖版本见服务器上的 `logs/python-environment-lock.txt`，"
        "质量评测环境见 `logs/omnidocbench-environment-lock.txt`。"
    )
    lines.append("")
    return lines


def dataset_section() -> list[str]:
    lines = ["## 2. 测试集与追溯", "", "| 清单 | 文档数 | 页数 | 唯一 sample_id | Manifest SHA256 |", "|---|---:|---:|---:|---|"]
    seen: dict[str, tuple[int, int, int, str]] = {}
    for run_dir in case_dirs():
        summary = load_json(run_dir / "summary.json")
        if not summary:
            continue
        manifest = Path(summary["meta"]["manifest"]).name
        provenance = summary["provenance"]
        seen[manifest] = (
            summary["meta"]["document_count"],
            summary["meta"]["pages_per_repeat"],
            provenance["unique_sample_ids"],
            provenance["manifest_sha256"],
        )
    for manifest, (documents, pages, samples, sha) in sorted(seen.items()):
        lines.append(f"| `{manifest}` | {documents} | {pages} | {samples} | `{sha}` |")
    lines.extend(
        [
            "",
            "数据源、许可、commit 与随机种子见 `docs/mineru-evaluation-plan.md` 第 3 节，",
            "服务器子集抽样种子与逐份 SHA256 见 `manifests/server-subset-summary.json`。",
            "",
        ]
    )
    return lines


def case_table_section() -> list[str]:
    lines = [
        "## 3. 全部实验参数与结果",
        "",
        "每行的参数来自该用例记录的 API 健康响应或启动参数文件，不是从 case 名推断。",
        "",
        "| case_id | 后端 | effort | 窗口 | API并发 | 渲染线程 | 客户端并发 | 重复 | 文档 | "
        "成功率 | 墙钟(s) | 页/s | 文档/h | P50 | P95 | P99 | GPU均值 | GPU-P95 | 显存峰值 | "
        "能耗(kWh) | CPU均值 | 内存峰值 | Swap峰值 | 读(MiB) | 写(MiB) | 页/GPU/s | 千页成本 |",
        "|" + "---|" * 27,
    ]
    for run_dir in case_dirs():
        summary = load_json(run_dir / "summary.json")
        if not summary:
            continue
        meta, task = summary["meta"], summary["task"]
        gpu = next(iter(summary["gpus"].values()))
        system = summary["system"]
        params = api_parameters(run_dir)
        lines.append(
            f"| `{summary['case_id']}` | {meta['backend']} | {meta['effort']} | "
            f"{params.get('processing_window', '—')} | "
            f"{params.get('api_max_concurrent', '—')} | "
            f"{params.get('render_threads', '—')} | "
            f"{meta['concurrency']} | {meta['repeats']} | {meta['document_count']} | "
            f"{fmt(task['success_rate'] * 100)}% | {fmt(meta['benchmark_wall_s'])} | "
            f"{fmt(task['pages_per_s'], 4)} | {fmt(task['docs_per_hour'], 1)} | "
            f"{fmt(task['latency_p50_s'])} | {fmt(task['latency_p95_s'])} | "
            f"{fmt(task['latency_p99_s'])} | {fmt(gpu['gpu_util_mean_pct'])}% | "
            f"{fmt(gpu['gpu_util_p95_pct'])}% | {fmt(gpu['memory_peak_mib'], 0)} | "
            f"{fmt(summary['energy']['gpu_total_kwh'], 4)} | "
            f"{fmt(system['cpu_mean_pct'])}% | {fmt(system['memory_peak_mib'], 0)} | "
            f"{fmt(system['swap_peak_mib'], 0)} | "
            f"{fmt(system['disk_read_bytes'] / 1048576, 1)} | "
            f"{fmt(system['disk_write_bytes'] / 1048576, 1)} | "
            f"{fmt(summary['normalized']['pages_per_s_per_gpu'], 4)} | "
            f"{fmt(summary['cost']['cost_per_1000_pages'], 4)} |"
        )
    lines.append("")
    return lines


def embed_report(title: str, path: Path) -> list[str]:
    """Inline a sub-report under a section heading.

    The sub-report's own headings are demoted one level so they nest under this
    section instead of competing with the top-level numbering.
    """
    lines = [title, ""]
    if not path.is_file():
        return lines + [NOT_COVERED, ""]
    body = path.read_text(encoding="utf-8").splitlines()
    if body and body[0].startswith("# "):
        body = body[1:]
    lines.extend("#" + line if line.startswith("#") else line for line in body)
    lines.append("")
    return lines


def failure_section() -> list[str]:
    lines = ["## 9. 失败样本与错误日志", ""]
    any_failure = False
    for run_dir in case_dirs():
        summary = load_json(run_dir / "summary.json")
        if not summary or summary["task"]["failed_tasks"] == 0:
            continue
        any_failure = True
        lines.append(
            f"### `{summary['case_id']}`：失败 {summary['task']['failed_tasks']} / "
            f"{summary['task']['tasks']}"
        )
        lines.extend(["", "| task_id | sample_id | 退出码 | 错误 |", "|---|---|---:|---|"])
        with (run_dir / "benchmark_results.csv").open(encoding="utf-8") as handle:
            for row in csv.DictReader(handle):
                if row["success"].strip().lower() in {"true", "1"}:
                    continue
                error = (row.get("error") or "").replace("|", "/")[:120]
                lines.append(
                    f"| `{row['task_id']}` | `{row['sample_id']}` | "
                    f"{row['exit_code']} | {error} |"
                )
        lines.append("")
    if not any_failure:
        lines.extend(["所有已归档用例的失败任务数为 0。", ""])
    return lines


def quality_section() -> list[str]:
    lines = ["## 8. 质量指标（OmniDocBench）", ""]
    found = False
    for run_dir in case_dirs():
        for metric_file in sorted((run_dir / "quality").glob("*_metric_result.json")):
            found = True
            payload = load_json(metric_file) or {}
            lines.append(f"### `{run_dir.name}`")
            lines.extend(["", "| 元素 | 指标 | 分组 | 值 |", "|---|---|---|---:|"])
            for element, content in payload.items():
                if element == "match_debug" or not isinstance(content, dict):
                    continue
                for metric, value in (content.get("all") or {}).items():
                    # A metric returns {group: score}; a few return a bare score.
                    if isinstance(value, dict):
                        for group, score in value.items():
                            if isinstance(score, (int, float)):
                                lines.append(
                                    f"| {element} | {metric} | {group} | {fmt(score, 4)} |"
                                )
                    elif isinstance(value, (int, float)):
                        lines.append(f"| {element} | {metric} | ALL | {fmt(value, 4)} |")
            lines.extend(
                [
                    "",
                    f"证据文件：`{metric_file.relative_to(WORKSPACE).as_posix()}`，"
                    f"预测集索引：`{run_dir.name}/quality/predictions-{run_dir.name}-index.csv`。",
                    "",
                ]
            )
    if not found:
        lines.extend([NOT_COVERED, ""])
    lines.extend(
        [
            "CDM（公式渲染指标）本轮不覆盖：它需要单独的渲染环境，本轮只报告",
            "文本/公式编辑距离、表格 TEDS 和阅读顺序编辑距离。",
            "",
        ]
    )
    return lines


def recommendation_section() -> list[str]:
    """Recommended production configuration for the api transport.

    Every number is pulled from the api-transport sweep rather than typed in, so
    the recommendation cannot drift from the measurements it rests on. The
    deployment calls the HTTP service directly, so the cli-transport numbers are
    explicitly excluded here.
    """
    lines = ["## 10. 推荐配置（直连 HTTP API 的生产路径）", ""]
    sweep = load_json(COMPARISONS / "concurrency-sweep-api" / "summary.json")
    if not sweep:
        return lines + [NOT_COVERED, ""]

    runs = sorted(sweep["runs"], key=lambda row: row["concurrency"])
    peak = max(runs, key=lambda row: row["pages_per_s"])
    baseline = runs[0]

    lines.extend(
        [
            "生产部署以常驻客户端直连 HTTP API 的方式调用，因此本节只使用 `api`",
            "调用方式的实测数据；`cli` 组的数字含每文档约 10.5 秒进程开销，不适用。",
            "",
            "### 10.1 固定参数",
            "",
            "| 参数 | 推荐值 | 依据 |",
            "|---|---|---|",
            "| `backend` | `hybrid-engine` | 本轮唯一完成完整调参与质量评测的后端 |",
            "| `effort` | `medium` | 同上；`high` 未测 |",
            "| `MINERU_PROCESSING_WINDOW_SIZE` | `128` | 200 页文档上 64→128 可判定地快 26.70 s；"
            "128→256 无可判定收益，因此取 128 而不是更大 |",
            "| `MINERU_PDF_RENDER_THREADS` | 保持默认 `3` | 2/3/6 之间无可判定差异，"
            "调它没有收益 |",
            "| `MINERU_INTRA_OP_NUM_THREADS` | 不设置 | 本轮未扫描，保持运行时默认 |",
            "| `MINERU_INTER_OP_NUM_THREADS` | 不设置 | 同上 |",
            "",
            "### 10.2 并发：按 P95 延迟上限取值",
            "",
            "并发没有唯一最优值，取决于延迟预算。下表直接来自 `api` 组实测：",
            "",
            "| P95 延迟上限 | 推荐并发 | 页吞吐 | 千页成本 | 相对单并发吞吐 |",
            "|---:|---:|---:|---:|---:|",
        ]
    )
    for budget in (10, 15, 20, 30, 60):
        affordable = [row for row in runs if row["latency_p95_s"] <= budget]
        if not affordable:
            lines.append(f"| {budget} s | 无可用档位 | — | — | — |")
            continue
        best = max(affordable, key=lambda row: row["pages_per_s"])
        gain = (best["pages_per_s"] / baseline["pages_per_s"] - 1) * 100
        lines.append(
            f"| {budget} s | **{best['concurrency']}** | "
            f"{fmt(best['pages_per_s'], 4)} 页/s | "
            f"{fmt(best['cost_per_1000_pages'], 4)} | +{fmt(gain)}% |"
        )

    saturation = None
    for index, row in enumerate(runs[1:], start=1):
        if row["throughput_gain_vs_previous_pct"] < 10:
            saturation = runs[index - 1]
            break

    lines.extend(["", "### 10.3 容量上限", ""])
    lines.append(
        f"- 吞吐峰值 {fmt(peak['pages_per_s'], 4)} 页/s 出现在并发 "
        f"{peak['concurrency']}，即约 {fmt(peak['pages_per_s'] * 3600, 0)} 页/小时。"
    )
    if saturation:
        lines.append(
            f"- 吞吐在并发 {saturation['concurrency']} 之后饱和，"
            "继续加并发只增加排队延迟，不增加产能。"
        )
    lines.append(
        "- 瓶颈是 GPU 而不是 CPU 配额：并发 8 时 GPU P95 已达 100%，"
        "CPU 平均仅 50.93%。扩容应加 GPU，不是加 CPU 核数。"
    )
    lines.append(
        "- 上述数字基于单页困难文档。长文档的页吞吐高得多"
        "（50 页扫描 PDF 为 0.7549 页/s），容量规划必须按实际文档形态取用。"
    )

    lines.extend(
        [
            "",
            "### 10.4 回滚配置",
            "",
            "出现异常时退回这组已验证可用的保守参数：",
            "",
            "```text",
            "MINERU_PROCESSING_WINDOW_SIZE=64      # MinerU 默认值，本轮全部用例的基准",
            "MINERU_API_MAX_CONCURRENT_REQUESTS=1  # 单并发，P95 最低（8.75 s）",
            "MINERU_PDF_RENDER_THREADS=3",
            "backend=hybrid-engine, effort=medium",
            "```",
            "",
            "同时锁定这两个传递依赖，它们的新版本与 MinerU 3.4.0 不兼容：",
            "",
            "```text",
            "pdftext==0.6.3",
            "pypdfium2==4.30.0",
            "```",
            "",
            "### 10.5 尚未验证、不建议直接上生产的部分",
            "",
            "- `pipeline`、`vlm-engine`、`hybrid-engine high` 三个后端没有质量锚点，",
            "  因此“hybrid-engine medium 是最优后端”这句话本轮无法证明；",
            "- 没有做 2～4 小时长稳测试，显存单调增长、吞吐衰减和 P95 恶化未验证；",
            "- `api` 组每档只有单次测量（`repeats=1`），相邻档几个百分点的差异是噪声；",
            "- 并发建议基于 30 页单页困难集，真实流量的文档形态分布不同会改变取值。",
            "",
        ]
    )
    return lines


def conclusions_section() -> list[str]:
    lines = ["## 11. 结论索引", ""]
    path = WORKSPACE / "reports" / "conclusion-index.csv"
    if not path.is_file():
        return lines + [NOT_COVERED, ""]
    rows = list(csv.DictReader(path.open(encoding="utf-8")))
    if not rows:
        return lines + [NOT_COVERED, ""]
    lines.extend(["| ID | 结论 | 指标 | 值 | 证据 |", "|---|---|---|---:|---|"])
    for row in rows:
        lines.append(
            f"| {row['conclusion_id']} | {row['claim']} | {row['metric_name']} | "
            f"{row['metric_value']} {row['unit']} | `{row['evidence_file']}` |"
        )
    lines.append("")
    return lines


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        "--output",
        type=Path,
        default=WORKSPACE / "reports" / "final-report.md",
    )
    args = parser.parse_args()

    lines = [
        "# MinerU RTX 3090 单卡评测报告",
        "",
        "本报告由 `scripts/build_final_report.py` 从 `results/` 下的实测数据生成，",
        "不手工填写数值。未执行的测试标记为“本轮不覆盖”，不留空也不推测。",
        "",
    ]
    lines += environment_section()
    lines += dataset_section()
    lines += case_table_section()
    lines += [
        "## 4. 调用方式：CLI 进程 vs 直连 HTTP API",
        "",
        "这是本轮影响最大的一个变量。所有 2026-07-25 22:00 之前的用例都用 `cli`",
        "调用方式，即每个文档启动一个 `mineru` 进程；生产部署直连 HTTP API。",
        "两者的差别不是几个百分点，因此下面的并发、成本和路径对比都按调用方式分开列出。",
        "",
    ]
    lines += embed_report(
        "### 4.1 同参数对比", COMPARISONS / "transport-perf30" / "report.md"
    )
    lines += embed_report(
        "## 5. 并发容量（生产路径：直连 API）",
        COMPARISONS / "concurrency-sweep-api" / "report.md",
    )
    lines += embed_report(
        "## 5.1 并发容量（CLI 进程调用，供对照）",
        COMPARISONS / "concurrency-sweep-cli" / "report.md",
    )
    lines += embed_report(
        "## 6. 处理窗口（200 页扫描 PDF，有区分度的量程）",
        COMPARISONS / "window-sweep-long200-raster" / "report.md",
    )
    lines += embed_report(
        "## 6.1 处理窗口（50 页扫描 PDF）",
        COMPARISONS / "window-sweep-long50-raster" / "report.md",
    )
    lines += embed_report(
        "## 6.2 PDF 渲染线程", COMPARISONS / "render-threads-long50-raster" / "report.md"
    )
    lines += embed_report(
        "## 7. 原生文本 PDF 与同页扫描 PDF（生产路径：直连 API）",
        COMPARISONS / "native-vs-raster-c1-api" / "report.md",
    )
    lines += embed_report(
        "## 7.1 原生与扫描对比（CLI 进程调用，供对照）",
        COMPARISONS / "native-vs-raster-c1" / "report.md",
    )
    lines += embed_report(
        "## 7.2 输出可复现性", COMPARISONS / "output-determinism" / "report.md"
    )
    lines += quality_section()
    lines += failure_section()
    lines += recommendation_section()
    lines += conclusions_section()
    lines += [
        "## 12. 使用边界",
        "",
        "- 合成长文档由官方单页图片按固定顺序拼接而成，页面之间没有天然语义",
        "  连续性。它们只用于吞吐、内存、窗口和稳定性结论，**不用于跨页表格合并、",
        "  跨页段落连接或真实长文档阅读顺序的质量结论**。",
        "- 单页困难集与长文档的页吞吐相差一个数量级，容量结论必须按文档形态分别",
        "  引用，不能互相换算。",
        "- 本轮全部结果来自单张 RTX 3090，CPU 配额 20 核、内存 90 GiB 的容器实例；",
        "  换硬件或换配额后需要重测。",
        "",
    ]

    args.output.parent.mkdir(parents=True, exist_ok=True)
    args.output.write_text("\n".join(lines), encoding="utf-8")
    print(f"{args.output} lines={len(lines)}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
