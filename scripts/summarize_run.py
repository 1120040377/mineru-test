#!/usr/bin/env python3
"""Summarize MinerU benchmark, GPU, system, energy, and cost metrics."""

from __future__ import annotations

import argparse
import csv
import json
import math
import statistics
from collections import defaultdict
from pathlib import Path
from typing import Any, Iterable


def as_float(value: Any) -> float | None:
    if value is None:
        return None
    text = str(value).strip()
    if not text:
        return None
    try:
        number = float(text)
        return number if math.isfinite(number) else None
    except ValueError:
        return None


def as_bool(value: Any) -> bool:
    return str(value).strip().lower() in {"1", "true", "yes"}


def percentile(values: Iterable[float], p: float) -> float | None:
    ordered = sorted(value for value in values if math.isfinite(value))
    if not ordered:
        return None
    if len(ordered) == 1:
        return ordered[0]
    position = (len(ordered) - 1) * p
    lower = math.floor(position)
    upper = math.ceil(position)
    if lower == upper:
        return ordered[lower]
    fraction = position - lower
    return ordered[lower] * (1 - fraction) + ordered[upper] * fraction


def mean(values: Iterable[float | None]) -> float | None:
    cleaned = [value for value in values if value is not None]
    return statistics.fmean(cleaned) if cleaned else None


def maximum(values: Iterable[float | None]) -> float | None:
    cleaned = [value for value in values if value is not None]
    return max(cleaned) if cleaned else None


def read_csv(path: Path) -> list[dict[str, str]]:
    if not path.is_file():
        return []
    with path.open(newline="", encoding="utf-8-sig") as handle:
        return list(csv.DictReader(handle))


def in_window(row: dict[str, str], start: float, end: float) -> bool:
    epoch = as_float(row.get("sample_epoch"))
    return epoch is not None and start <= epoch <= end


def integrate_energy_kwh(rows: list[dict[str, str]]) -> float | None:
    points = sorted(
        (
            (epoch, power)
            for row in rows
            if (epoch := as_float(row.get("sample_epoch"))) is not None
            and (power := as_float(row.get("power_draw_w"))) is not None
        ),
        key=lambda item: item[0],
    )
    if len(points) < 2:
        return None
    intervals = [
        points[index][0] - points[index - 1][0]
        for index in range(1, len(points))
        if points[index][0] > points[index - 1][0]
    ]
    if not intervals:
        return None
    normal_interval = statistics.median(intervals)
    watt_seconds = 0.0
    for previous, current in zip(points, points[1:]):
        delta = current[0] - previous[0]
        if delta <= 0 or delta > normal_interval * 3:
            continue
        watt_seconds += (previous[1] + current[1]) / 2 * delta
    return watt_seconds / 3_600_000


def task_summary(rows: list[dict[str, str]], wall_s: float) -> dict[str, Any]:
    success_rows = [row for row in rows if as_bool(row.get("success"))]
    valid_rows = [row for row in rows if as_bool(row.get("valid_output"))]
    durations = [
        value
        for row in success_rows
        if (value := as_float(row.get("duration_s"))) is not None
    ]
    pages = sum(int(float(row["pages"])) for row in success_rows if row.get("pages"))
    all_pages = sum(int(float(row["pages"])) for row in rows if row.get("pages"))
    result: dict[str, Any] = {
        "tasks": len(rows),
        "successful_tasks": len(success_rows),
        "valid_output_tasks": len(valid_rows),
        "failed_tasks": len(rows) - len(success_rows),
        "timed_out_tasks": sum(as_bool(row.get("timed_out")) for row in rows),
        "success_rate": len(success_rows) / len(rows) if rows else None,
        "valid_output_rate": len(valid_rows) / len(rows) if rows else None,
        "successful_pages": pages,
        "scheduled_pages": all_pages,
        "benchmark_wall_s": wall_s,
        "pages_per_s": pages / wall_s if wall_s > 0 else None,
        "docs_per_hour": len(success_rows) * 3600 / wall_s if wall_s > 0 else None,
        "latency_p50_s": percentile(durations, 0.50),
        "latency_p95_s": percentile(durations, 0.95),
        "latency_p99_s": percentile(durations, 0.99),
        "latency_mean_s": mean(durations),
    }
    return result


def category_summaries(
    rows: list[dict[str, str]],
) -> dict[str, dict[str, Any]]:
    groups: dict[str, list[dict[str, str]]] = defaultdict(list)
    for row in rows:
        groups[row.get("category") or "uncategorized"].append(row)
    output: dict[str, dict[str, Any]] = {}
    for category, category_rows in sorted(groups.items()):
        success_rows = [
            row for row in category_rows if as_bool(row.get("success"))
        ]
        durations = [
            value
            for row in success_rows
            if (value := as_float(row.get("duration_s"))) is not None
        ]
        output[category] = {
            "tasks": len(category_rows),
            "success_rate": (
                len(success_rows) / len(category_rows) if category_rows else None
            ),
            "successful_pages": sum(
                int(float(row["pages"]))
                for row in success_rows
                if row.get("pages")
            ),
            "latency_p50_s": percentile(durations, 0.50),
            "latency_p95_s": percentile(durations, 0.95),
            "mean_task_pages_per_s": mean(
                as_float(row.get("task_pages_per_s")) for row in success_rows
            ),
        }
    return output


def gpu_summaries(rows: list[dict[str, str]]) -> dict[str, dict[str, Any]]:
    groups: dict[str, list[dict[str, str]]] = defaultdict(list)
    for row in rows:
        groups[row.get("gpu_index") or "unknown"].append(row)
    output: dict[str, dict[str, Any]] = {}
    for gpu_index, gpu_rows in sorted(groups.items()):
        util = [as_float(row.get("gpu_util_pct")) for row in gpu_rows]
        memory = [as_float(row.get("memory_used_mib")) for row in gpu_rows]
        total_memory = [as_float(row.get("memory_total_mib")) for row in gpu_rows]
        power = [as_float(row.get("power_draw_w")) for row in gpu_rows]
        output[gpu_index] = {
            "name": next(
                (row["gpu_name"] for row in gpu_rows if row.get("gpu_name")),
                None,
            ),
            "samples": len(gpu_rows),
            "gpu_util_mean_pct": mean(util),
            "gpu_util_p95_pct": percentile(
                [value for value in util if value is not None], 0.95
            ),
            "memory_peak_mib": maximum(memory),
            "memory_total_mib": maximum(total_memory),
            "memory_peak_pct": (
                100 * maximum(memory) / maximum(total_memory)
                if maximum(memory) is not None
                and maximum(total_memory) not in {None, 0}
                else None
            ),
            "power_mean_w": mean(power),
            "power_p95_w": percentile(
                [value for value in power if value is not None], 0.95
            ),
            "temperature_peak_c": maximum(
                as_float(row.get("temperature_c")) for row in gpu_rows
            ),
            "sm_clock_mean_mhz": mean(
                as_float(row.get("sm_clock_mhz")) for row in gpu_rows
            ),
            "energy_kwh": integrate_energy_kwh(gpu_rows),
        }
    return output


def system_summary(rows: list[dict[str, str]], wall_s: float) -> dict[str, Any]:
    disk_read = [as_float(row.get("disk_read_bytes")) for row in rows]
    disk_write = [as_float(row.get("disk_write_bytes")) for row in rows]
    read_values = [value for value in disk_read if value is not None]
    write_values = [value for value in disk_write if value is not None]
    cpu_values = [
        value
        for row in rows
        if (value := as_float(row.get("cpu_util_pct"))) is not None
    ]
    return {
        "samples": len(rows),
        "cpu_mean_pct": mean(cpu_values),
        "cpu_p95_pct": percentile(cpu_values, 0.95),
        "cpu_peak_pct": maximum(cpu_values),
        "load1_peak": maximum(as_float(row.get("load1")) for row in rows),
        "memory_peak_mib": maximum(
            as_float(row.get("mem_used_mib")) for row in rows
        ),
        "memory_peak_pct": maximum(
            as_float(row.get("mem_used_pct")) for row in rows
        ),
        "swap_peak_mib": maximum(
            as_float(row.get("swap_used_mib")) for row in rows
        ),
        "disk_read_bytes": (
            max(read_values) - min(read_values) if len(read_values) >= 2 else None
        ),
        "disk_write_bytes": (
            max(write_values) - min(write_values)
            if len(write_values) >= 2
            else None
        ),
        "disk_read_mib_s": (
            (max(read_values) - min(read_values)) / 1024 / 1024 / wall_s
            if len(read_values) >= 2 and wall_s > 0
            else None
        ),
        "disk_write_mib_s": (
            (max(write_values) - min(write_values)) / 1024 / 1024 / wall_s
            if len(write_values) >= 2 and wall_s > 0
            else None
        ),
    }


def fmt(value: Any, digits: int = 2) -> str:
    if value is None:
        return "N/A"
    if isinstance(value, float):
        return f"{value:.{digits}f}"
    return str(value)


def render_report(summary: dict[str, Any], failures: list[dict[str, str]]) -> str:
    task = summary["task"]
    cost = summary["cost"]
    lines = [
        f"# MinerU 评测报告：{summary['case_id']}",
        "",
        "## 核心结果",
        "",
        "| 指标 | 结果 |",
        "|---|---:|",
        f"| 正式任务 | {task['tasks']} |",
        f"| 成功任务 | {task['successful_tasks']} |",
        f"| 成功率 | {fmt(task['success_rate'] * 100 if task['success_rate'] is not None else None)}% |",
        f"| 有效输出率 | {fmt(task['valid_output_rate'] * 100 if task['valid_output_rate'] is not None else None)}% |",
        f"| 成功页数 | {task['successful_pages']} |",
        f"| 墙钟时间 | {fmt(task['benchmark_wall_s'])} s |",
        f"| 页吞吐 | {fmt(task['pages_per_s'])} pages/s |",
        f"| 每 GPU 页吞吐 | {fmt(summary['normalized']['pages_per_s_per_gpu'])} pages/s/GPU |",
        f"| 文档吞吐 | {fmt(task['docs_per_hour'])} docs/h |",
        f"| P50 延迟 | {fmt(task['latency_p50_s'])} s |",
        f"| P95 延迟 | {fmt(task['latency_p95_s'])} s |",
        f"| P99 延迟 | {fmt(task['latency_p99_s'])} s |",
        f"| 本轮估算成本 | {fmt(cost['run_cost'], 4)} |",
        f"| 每单位货币页数 | {fmt(cost['pages_per_cost'])} |",
        f"| 每千页成本 | {fmt(cost['cost_per_1000_pages'], 4)} |",
        f"| GPU 总能耗 | {fmt(summary['energy']['gpu_total_kwh'], 4)} kWh |",
        f"| 页/千瓦时 | {fmt(summary['energy']['pages_per_kwh'])} |",
        "",
        "## 数据追溯",
        "",
        "| 字段 | 值 |",
        "|---|---|",
        f"| Manifest | `{summary['provenance']['manifest']}` |",
        f"| Manifest SHA256 | `{summary['provenance']['manifest_sha256']}` |",
        f"| Dataset commit | `{summary['provenance']['dataset_commits']}` |",
        f"| 唯一 sample_id | {summary['provenance']['unique_sample_ids']} |",
        f"| 唯一 source_sha256 | {summary['provenance']['unique_source_sha256']} |",
        "",
        "## 按文档类别",
        "",
        "| 类别 | 任务数 | 成功率 | 成功页数 | P50(s) | P95(s) | 平均任务页/s |",
        "|---|---:|---:|---:|---:|---:|---:|",
    ]
    for category, values in summary["categories"].items():
        lines.append(
            f"| {category} | {values['tasks']} | "
            f"{fmt(values['success_rate'] * 100 if values['success_rate'] is not None else None)}% | "
            f"{values['successful_pages']} | {fmt(values['latency_p50_s'])} | "
            f"{fmt(values['latency_p95_s'])} | "
            f"{fmt(values['mean_task_pages_per_s'])} |"
        )

    lines.extend(
        [
            "",
            "## GPU",
            "",
            "| GPU | 名称 | 平均利用率 | P95利用率 | 峰值显存 | 显存占比 | 平均功耗 | 峰值温度 | 能耗 |",
            "|---:|---|---:|---:|---:|---:|---:|---:|---:|",
        ]
    )
    for index, values in summary["gpus"].items():
        lines.append(
            f"| {index} | {values['name'] or 'N/A'} | "
            f"{fmt(values['gpu_util_mean_pct'])}% | "
            f"{fmt(values['gpu_util_p95_pct'])}% | "
            f"{fmt(values['memory_peak_mib'])} MiB | "
            f"{fmt(values['memory_peak_pct'])}% | "
            f"{fmt(values['power_mean_w'])} W | "
            f"{fmt(values['temperature_peak_c'])}°C | "
            f"{fmt(values['energy_kwh'], 4)} kWh |"
        )

    system = summary["system"]
    lines.extend(
        [
            "",
            "## CPU、内存与磁盘",
            "",
            "| 指标 | 结果 |",
            "|---|---:|",
            f"| CPU 平均/P95/峰值 | {fmt(system['cpu_mean_pct'])}% / {fmt(system['cpu_p95_pct'])}% / {fmt(system['cpu_peak_pct'])}% |",
            f"| 1分钟 Load 峰值 | {fmt(system['load1_peak'])} |",
            f"| 内存峰值 | {fmt(system['memory_peak_mib'])} MiB ({fmt(system['memory_peak_pct'])}%) |",
            f"| Swap 峰值 | {fmt(system['swap_peak_mib'])} MiB |",
            f"| 平均磁盘读取 | {fmt(system['disk_read_mib_s'])} MiB/s |",
            f"| 平均磁盘写入 | {fmt(system['disk_write_mib_s'])} MiB/s |",
            "",
            "## 失败任务",
            "",
        ]
    )
    if not failures:
        lines.append("无。")
    else:
        lines.extend(
            [
                "| task_id | exit_code | timed_out | stderr | error |",
                "|---|---:|---:|---|---|",
            ]
        )
        for row in failures:
            lines.append(
                f"| {row.get('task_id', '')} | {row.get('exit_code', '')} | "
                f"{row.get('timed_out', '')} | {row.get('stderr_log', '')} | "
                f"{row.get('error', '').replace('|', '/')} |"
            )
    lines.extend(
        [
            "",
            "> 本报告只汇总性能和资源指标。质量指标需另行运行 OmniDocBench，",
            "> 并与本 case_id 一起归档。",
            "",
        ]
    )
    return "\n".join(lines)


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--run-dir", required=True, type=Path)
    parser.add_argument(
        "--hourly-cost",
        type=float,
        default=0,
        help="Whole-instance cost per hour in the desired currency.",
    )
    args = parser.parse_args()
    if args.hourly_cost < 0:
        parser.error("--hourly-cost must be >= 0")

    meta_path = args.run_dir / "run_meta.json"
    results_path = args.run_dir / "benchmark_results.csv"
    if not meta_path.is_file() or not results_path.is_file():
        parser.error("run_meta.json and benchmark_results.csv are required")

    meta = json.loads(meta_path.read_text(encoding="utf-8"))
    all_tasks = read_csv(results_path)
    tasks = [row for row in all_tasks if row.get("phase") == "benchmark"]
    wall_s = float(meta["benchmark_wall_s"])
    start = float(meta["benchmark_start_epoch"])
    end = float(meta["benchmark_end_epoch"])

    gpu_rows = [
        row
        for row in read_csv(args.run_dir / "gpu_metrics.csv")
        if in_window(row, start, end)
    ]
    system_rows = [
        row
        for row in read_csv(args.run_dir / "system_metrics.csv")
        if in_window(row, start, end)
    ]
    task = task_summary(tasks, wall_s)
    gpus = gpu_summaries(gpu_rows)
    gpu_total_kwh = sum(
        values["energy_kwh"]
        for values in gpus.values()
        if values["energy_kwh"] is not None
    )
    gpu_count = len(gpus)
    run_cost = args.hourly_cost * wall_s / 3600 if args.hourly_cost > 0 else None
    successful_pages = task["successful_pages"]

    summary: dict[str, Any] = {
        "case_id": args.run_dir.resolve().name,
        "meta": meta,
        "task": task,
        "categories": category_summaries(tasks),
        "gpus": gpus,
        "system": system_summary(system_rows, wall_s),
        "normalized": {
            "observed_gpu_count": gpu_count if gpu_count > 0 else None,
            "pages_per_s_per_gpu": (
                task["pages_per_s"] / gpu_count
                if gpu_count > 0 and task["pages_per_s"] is not None
                else None
            ),
            "pages_per_gpu_hour": (
                task["pages_per_s"] * 3600 / gpu_count
                if gpu_count > 0 and task["pages_per_s"] is not None
                else None
            ),
        },
        "energy": {
            "gpu_total_kwh": gpu_total_kwh if gpus else None,
            "pages_per_kwh": (
                successful_pages / gpu_total_kwh if gpu_total_kwh > 0 else None
            ),
        },
        "cost": {
            "hourly_cost": args.hourly_cost if args.hourly_cost > 0 else None,
            "run_cost": run_cost,
            "pages_per_cost": (
                successful_pages / run_cost if run_cost and run_cost > 0 else None
            ),
            "cost_per_1000_pages": (
                1000 * run_cost / successful_pages
                if run_cost and successful_pages > 0
                else None
            ),
        },
        "provenance": {
            "manifest": meta.get("manifest"),
            "manifest_sha256": meta.get("manifest_sha256"),
            "dataset_commits": ",".join(
                sorted(
                    {
                        row.get("dataset_commit", "")
                        for row in tasks
                        if row.get("dataset_commit")
                    }
                )
            )
            or None,
            "unique_sample_ids": len(
                {
                    row.get("sample_id", "")
                    for row in tasks
                    if row.get("sample_id")
                }
            ),
            "unique_source_sha256": len(
                {
                    row.get("source_sha256", "")
                    for row in tasks
                    if row.get("source_sha256")
                }
            ),
        },
    }

    failures = [row for row in tasks if not as_bool(row.get("success"))]
    summary_path = args.run_dir / "summary.json"
    report_path = args.run_dir / "report.md"
    summary_path.write_text(
        json.dumps(summary, ensure_ascii=False, indent=2),
        encoding="utf-8",
    )
    report_path.write_text(render_report(summary, failures), encoding="utf-8")
    print(summary_path)
    print(report_path)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
