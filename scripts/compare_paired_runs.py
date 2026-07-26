#!/usr/bin/env python3
"""Compare two benchmark runs whose benchmark rows share the same sample_id."""

from __future__ import annotations

import argparse
import csv
import json
import statistics
from pathlib import Path


def parse_args() -> argparse.Namespace:
    parser = argparse.ArgumentParser()
    parser.add_argument("--left-run", type=Path, required=True)
    parser.add_argument("--right-run", type=Path, required=True)
    parser.add_argument("--left-label", default="left")
    parser.add_argument("--right-label", default="right")
    parser.add_argument("--output-dir", type=Path, required=True)
    return parser.parse_args()


def load_rows(run_dir: Path) -> dict[str, dict[str, str]]:
    path = run_dir / "benchmark_results.csv"
    with path.open("r", encoding="utf-8-sig", newline="") as handle:
        rows = [
            row
            for row in csv.DictReader(handle)
            if row["phase"] == "benchmark"
        ]
    result: dict[str, dict[str, str]] = {}
    for row in rows:
        sample_id = row["sample_id"]
        if sample_id in result:
            raise ValueError(f"duplicate benchmark sample_id in {path}: {sample_id}")
        result[sample_id] = row
    return result


def load_summary(run_dir: Path) -> dict:
    return json.loads((run_dir / "summary.json").read_text(encoding="utf-8"))


def percentile(values: list[float], q: float) -> float:
    values = sorted(values)
    if not values:
        raise ValueError("cannot calculate a percentile of an empty list")
    position = (len(values) - 1) * q
    lower = int(position)
    upper = min(lower + 1, len(values) - 1)
    fraction = position - lower
    return values[lower] + (values[upper] - values[lower]) * fraction


def fmt(value: float) -> str:
    return f"{value:.4f}"


def main() -> int:
    args = parse_args()
    left_rows = load_rows(args.left_run)
    right_rows = load_rows(args.right_run)
    left_ids = set(left_rows)
    right_ids = set(right_rows)
    if left_ids != right_ids:
        raise ValueError(
            "paired sample_id mismatch: "
            f"left_only={sorted(left_ids - right_ids)} "
            f"right_only={sorted(right_ids - left_ids)}"
        )

    paired: list[dict[str, str | float]] = []
    for sample_id in sorted(left_ids):
        left = left_rows[sample_id]
        right = right_rows[sample_id]
        left_official_id = left["official_sample_id"].strip()
        right_official_id = right["official_sample_id"].strip()
        if (
            left_official_id
            and right_official_id
            and left_official_id != right_official_id
        ):
            raise ValueError(f"official_sample_id mismatch for {sample_id}")
        left_duration = float(left["duration_s"])
        right_duration = float(right["duration_s"])
        paired.append(
            {
                "sample_id": sample_id,
                "official_sample_id": left_official_id or right_official_id,
                "left_document_id": left["document_id"],
                "right_document_id": right["document_id"],
                "left_source_sha256": left["source_sha256"],
                "right_source_sha256": right["source_sha256"],
                "left_duration_s": left_duration,
                "right_duration_s": right_duration,
                "right_minus_left_s": right_duration - left_duration,
                "right_over_left": right_duration / left_duration,
                "left_success": left["success"],
                "right_success": right["success"],
            }
        )

    args.output_dir.mkdir(parents=True, exist_ok=True)
    csv_path = args.output_dir / "paired-results.csv"
    with csv_path.open("w", encoding="utf-8", newline="") as handle:
        writer = csv.DictWriter(handle, fieldnames=list(paired[0]))
        writer.writeheader()
        writer.writerows(paired)

    differences = [float(row["right_minus_left_s"]) for row in paired]
    ratios = [float(row["right_over_left"]) for row in paired]
    left_summary = load_summary(args.left_run)
    right_summary = load_summary(args.right_run)
    left_task = left_summary["task"]
    right_task = right_summary["task"]
    left_gpu = next(iter(left_summary["gpus"].values()))
    right_gpu = next(iter(right_summary["gpus"].values()))

    summary = {
        "left_case_id": left_summary["case_id"],
        "right_case_id": right_summary["case_id"],
        "left_label": args.left_label,
        "right_label": args.right_label,
        "pair_count": len(paired),
        "all_left_success": all(row["left_success"] == "True" for row in paired),
        "all_right_success": all(row["right_success"] == "True" for row in paired),
        "left_wall_s": left_task["benchmark_wall_s"],
        "right_wall_s": right_task["benchmark_wall_s"],
        "right_wall_delta_pct": (
            right_task["benchmark_wall_s"] / left_task["benchmark_wall_s"] - 1
        )
        * 100,
        "left_pages_per_s": left_task["pages_per_s"],
        "right_pages_per_s": right_task["pages_per_s"],
        "right_throughput_delta_pct": (
            right_task["pages_per_s"] / left_task["pages_per_s"] - 1
        )
        * 100,
        "left_latency_p50_s": left_task["latency_p50_s"],
        "right_latency_p50_s": right_task["latency_p50_s"],
        "paired_difference_mean_s": statistics.mean(differences),
        "paired_difference_median_s": statistics.median(differences),
        "paired_difference_p95_s": percentile(differences, 0.95),
        "paired_ratio_median": statistics.median(ratios),
        "right_slower_pairs": sum(value > 0 for value in differences),
        "right_faster_pairs": sum(value < 0 for value in differences),
        "equal_pairs": sum(value == 0 for value in differences),
        "left_gpu_util_mean_pct": left_gpu["gpu_util_mean_pct"],
        "right_gpu_util_mean_pct": right_gpu["gpu_util_mean_pct"],
        "left_gpu_energy_kwh": left_summary["energy"]["gpu_total_kwh"],
        "right_gpu_energy_kwh": right_summary["energy"]["gpu_total_kwh"],
        "left_cost_per_1000_pages": left_summary["cost"]["cost_per_1000_pages"],
        "right_cost_per_1000_pages": right_summary["cost"]["cost_per_1000_pages"],
    }
    (args.output_dir / "summary.json").write_text(
        json.dumps(summary, ensure_ascii=False, indent=2) + "\n",
        encoding="utf-8",
    )

    slowest = sorted(
        paired, key=lambda row: float(row["right_minus_left_s"]), reverse=True
    )[:5]
    lines = [
        f"# 配对性能对比：{args.left_label} vs {args.right_label}",
        "",
        "## 汇总结论",
        "",
        "| 指标 | 结果 |",
        "|---|---:|",
        f"| 配对页数 | {len(paired)} |",
        f"| {args.left_label} 墙钟时间 | {fmt(summary['left_wall_s'])} s |",
        f"| {args.right_label} 墙钟时间 | {fmt(summary['right_wall_s'])} s |",
        f"| {args.right_label} 墙钟时间变化 | {fmt(summary['right_wall_delta_pct'])}% |",
        f"| {args.right_label} 吞吐变化 | {fmt(summary['right_throughput_delta_pct'])}% |",
        f"| 配对耗时差中位数 | {fmt(summary['paired_difference_median_s'])} s |",
        f"| 配对耗时比中位数 | {fmt(summary['paired_ratio_median'])}x |",
        f"| {args.right_label} 更慢/更快/相同 | "
        f"{summary['right_slower_pairs']} / {summary['right_faster_pairs']} / "
        f"{summary['equal_pairs']} |",
        f"| GPU 平均利用率（{args.left_label} / {args.right_label}） | "
        f"{fmt(summary['left_gpu_util_mean_pct'])}% / "
        f"{fmt(summary['right_gpu_util_mean_pct'])}% |",
        f"| 千页成本（{args.left_label} / {args.right_label}） | "
        f"{fmt(summary['left_cost_per_1000_pages'])} / "
        f"{fmt(summary['right_cost_per_1000_pages'])} |",
        "",
        "## 扫描版相对原生版差距最大的 5 页",
        "",
        "| sample_id | 官方样本 | 左侧(s) | 右侧(s) | 差值(s) | 倍率 |",
        "|---|---|---:|---:|---:|---:|",
    ]
    for row in slowest:
        lines.append(
            f"| {row['sample_id']} | {row['official_sample_id']} | "
            f"{fmt(float(row['left_duration_s']))} | "
            f"{fmt(float(row['right_duration_s']))} | "
            f"{fmt(float(row['right_minus_left_s']))} | "
            f"{fmt(float(row['right_over_left']))}x |"
        )
    lines.extend(
        [
            "",
            "逐页明细见 `paired-results.csv`。左右两侧必须具有完全相同的 "
            "`sample_id` 集合；当两侧均提供 `official_sample_id` 时还会执行"
            "第二重校验。本轮扫描清单缺少该字段，报告中的官方样本名由原生"
            "清单补全。",
            "",
        ]
    )
    (args.output_dir / "report.md").write_text(
        "\n".join(lines), encoding="utf-8"
    )
    print(args.output_dir / "report.md")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
