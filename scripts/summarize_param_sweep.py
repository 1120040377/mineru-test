#!/usr/bin/env python3
"""Aggregate MinerU runs that differ in exactly one tuning parameter.

Unlike the concurrency sweep, these sweeps compare configurations whose expected
difference is small. A single measurement per setting cannot support a
recommendation, so this script reports the spread across repeats and refuses to
name a winner when the gap between the best two settings is not significant.

The parameter value is read from recorded evidence (the API health response or
the archived launch parameter file), never from the case id: a directory name is
a label, not proof of what the API actually ran with.
"""

from __future__ import annotations

import argparse
import csv
import json
import statistics
from pathlib import Path
from typing import Any


DIMENSIONS = {
    "processing_window": {
        "health_key": "processing_window_size",
        "env_key": "MINERU_PROCESSING_WINDOW_SIZE",
        "label": "窗口",
        "title": "RTX 3090 MinerU 处理窗口扫描结果",
    },
    "render_threads": {
        # Not reported by /health, so only the launch parameter file proves it.
        "health_key": None,
        "env_key": "MINERU_PDF_RENDER_THREADS",
        "label": "渲染线程",
        "title": "RTX 3090 MinerU PDF 渲染线程扫描结果",
    },
    "api_max_concurrent": {
        "health_key": "max_concurrent_requests",
        "env_key": "MINERU_API_MAX_CONCURRENT_REQUESTS",
        "label": "API并发",
        "title": "RTX 3090 MinerU API 并发扫描结果",
    },
}


def parse_args() -> argparse.Namespace:
    parser = argparse.ArgumentParser()
    parser.add_argument("--run-dir", type=Path, action="append", required=True)
    parser.add_argument("--output-dir", type=Path, required=True)
    parser.add_argument(
        "--dimension",
        choices=sorted(DIMENSIONS),
        default="processing_window",
        help="Which single parameter differs between the runs",
    )
    parser.add_argument("--title")
    return parser.parse_args()


def fmt(value: float, digits: int = 2) -> str:
    return f"{value:.{digits}f}"


# Two-sided 95% critical values of Student's t by degrees of freedom. A table
# avoids a SciPy dependency; df below 1 or above 30 fall back to the nearest
# tabulated value, which is conservative at the low end.
T_CRITICAL_95 = {
    1: 12.706, 2: 4.303, 3: 3.182, 4: 2.776, 5: 2.571,
    6: 2.447, 7: 2.365, 8: 2.306, 9: 2.262, 10: 2.228,
    11: 2.201, 12: 2.179, 13: 2.160, 14: 2.145, 15: 2.131,
    16: 2.120, 17: 2.110, 18: 2.101, 19: 2.093, 20: 2.086,
    21: 2.080, 22: 2.074, 23: 2.069, 24: 2.064, 25: 2.060,
    26: 2.056, 27: 2.052, 28: 2.048, 29: 2.045, 30: 2.042,
}


def welch_comparison(
    mean_a: float,
    stdev_a: float,
    n_a: int,
    mean_b: float,
    stdev_b: float,
    n_b: int,
) -> tuple[float, float, float, int]:
    """Compare two repeat means with Welch's t-test.

    Comparing the raw difference against a standard deviation would understate
    significance: with three repeats the uncertainty of a *mean* is the standard
    error, not the spread of individual runs.

    Returns (difference, standard error, 95% half-width, degrees of freedom).
    """
    var_a = stdev_a**2 / n_a if n_a else 0.0
    var_b = stdev_b**2 / n_b if n_b else 0.0
    standard_error = (var_a + var_b) ** 0.5
    if standard_error == 0:
        return mean_b - mean_a, 0.0, 0.0, 0
    numerator = (var_a + var_b) ** 2
    denominator = 0.0
    if n_a > 1:
        denominator += var_a**2 / (n_a - 1)
    if n_b > 1:
        denominator += var_b**2 / (n_b - 1)
    df = int(numerator / denominator) if denominator else 1
    df = max(1, min(df, 30))
    return mean_b - mean_a, standard_error, T_CRITICAL_95[df] * standard_error, df


def read_parameter(run_dir: Path, dimension: str) -> int:
    """Resolve one tuning parameter from recorded evidence only."""
    spec = DIMENSIONS[dimension]
    health_key = spec["health_key"]
    env_key = spec["env_key"]

    environment_path = run_dir / "environment.json"
    if environment_path.is_file():
        environment = json.loads(environment_path.read_text(encoding="utf-8"))
        health = environment.get("api_health", {}).get("parsed") or {}
        if health_key and health_key in health:
            return int(health[health_key])
        launch = environment.get("api_launch_env", {}).get("values") or {}
        if env_key in launch:
            return int(launch[env_key])

    launch_path = run_dir / "api-launch-env.txt"
    if launch_path.is_file():
        for line in launch_path.read_text(encoding="utf-8").splitlines():
            name, _, value = line.partition("=")
            if name.strip() == env_key:
                return int(value.strip())

    raise ValueError(
        f"{run_dir}: no recorded {dimension} "
        "(expected environment.json api_health/api_launch_env "
        "or api-launch-env.txt)"
    )


def repeat_durations(run_dir: Path) -> list[float]:
    """Wall time of each measured repeat, in repeat order.

    Warmup rows are excluded: on a freshly restarted API the first document
    absorbs the cold-start cost and is not part of the measurement.

    `run_benchmark.py` pools every (repeat, document) pair into one shuffled
    queue, so a repeat is a replication label rather than a time-separated
    phase. Per-repeat wall time only means something when the repeats happen to
    not overlap — one document at concurrency 1. Overlapping repeats are
    rejected instead of being reported as if each repeat had been timed
    separately.
    """
    per_repeat: dict[int, list[tuple[float, float]]] = {}
    with (run_dir / "benchmark_results.csv").open(encoding="utf-8") as handle:
        for row in csv.DictReader(handle):
            if row["phase"] != "benchmark":
                continue
            index = int(row["repeat"])
            per_repeat.setdefault(index, []).append(
                (float(row["start_epoch"]), float(row["end_epoch"]))
            )

    spans = []
    for index in sorted(per_repeat):
        entries = per_repeat[index]
        spans.append(
            (
                index,
                min(start for start, _ in entries),
                max(end for _, end in entries),
            )
        )

    ordered = sorted(spans, key=lambda item: item[1])
    for (index_a, _, end_a), (index_b, start_b, _) in zip(ordered, ordered[1:]):
        if start_b < end_a:
            raise ValueError(
                f"{run_dir}: repeats {index_a} and {index_b} overlap in time. "
                "run_benchmark.py interleaves repeats through one queue, so "
                "per-repeat wall time is undefined here. Use a single-document "
                "manifest at concurrency 1 for repeat-level timing, or compare "
                "these runs with summarize_concurrency_sweep.py instead."
            )

    return [end - start for _, start, end in spans]


def main() -> int:
    args = parse_args()
    spec = DIMENSIONS[args.dimension]
    label = spec["label"]
    title = args.title or spec["title"]
    rows: list[dict[str, Any]] = []
    manifest_sha: str | None = None
    pages: int | None = None

    for run_dir in args.run_dir:
        summary = json.loads((run_dir / "summary.json").read_text(encoding="utf-8"))
        current_sha = summary["provenance"]["manifest_sha256"]
        if manifest_sha is None:
            manifest_sha = current_sha
        elif current_sha != manifest_sha:
            raise ValueError("runs do not use the same manifest SHA256")

        task = summary["task"]
        gpu = next(iter(summary["gpus"].values()))
        system = summary["system"]
        durations = repeat_durations(run_dir)
        if not durations:
            raise ValueError(f"{run_dir}: no benchmark repeats found")
        pages_per_repeat = int(summary["meta"]["pages_per_repeat"])
        pages = pages_per_repeat if pages is None else pages
        mean_duration = statistics.fmean(durations)
        stdev_duration = statistics.stdev(durations) if len(durations) > 1 else 0.0

        rows.append(
            {
                "case_id": summary["case_id"],
                "parameter_value": read_parameter(run_dir, args.dimension),
                "repeats": len(durations),
                "success_rate_pct": task["success_rate"] * 100,
                "repeat_mean_s": mean_duration,
                "repeat_min_s": min(durations),
                "repeat_max_s": max(durations),
                "repeat_stdev_s": stdev_duration,
                "repeat_cv_pct": (stdev_duration / mean_duration * 100)
                if mean_duration
                else 0.0,
                "mean_pages_per_s": pages_per_repeat / mean_duration,
                "latency_p50_s": task["latency_p50_s"],
                "latency_p95_s": task["latency_p95_s"],
                "gpu_util_mean_pct": gpu["gpu_util_mean_pct"],
                "gpu_memory_peak_mib": gpu["memory_peak_mib"],
                "cpu_mean_pct": system["cpu_mean_pct"],
                "memory_peak_mib": system["memory_peak_mib"],
                "cost_per_1000_pages": summary["cost"]["cost_per_1000_pages"],
                "repeat_durations_s": ";".join(fmt(value) for value in durations),
                # Keep full precision for pooling; the string column above is
                # rounded for display and must not be parsed back.
                "_durations": durations,
            }
        )

    rows.sort(key=lambda row: int(row["parameter_value"]))
    # MinerU clamps the processing window with min(page_count, configured), so
    # every configured value at or above the document's page count produces the
    # same single window. Those rows are repeats of one configuration, not
    # competing candidates, and comparing them against each other would report a
    # tie where no choice exists. Group by the effective value instead.
    for row in rows:
        row["effective_value"] = (
            min(int(row["parameter_value"]), pages or int(row["parameter_value"]))
            if args.dimension == "processing_window"
            else int(row["parameter_value"])
        )

    groups: dict[int, dict[str, Any]] = {}
    for row in rows:
        group = groups.setdefault(
            row["effective_value"],
            {"effective_value": row["effective_value"], "durations": [], "configs": []},
        )
        group["durations"].extend(row["_durations"])
        group["configs"].append(int(row["parameter_value"]))
    for group in groups.values():
        durations = group["durations"]
        group["repeat_mean_s"] = statistics.fmean(durations)
        group["repeat_stdev_s"] = (
            statistics.stdev(durations) if len(durations) > 1 else 0.0
        )
        group["repeats"] = len(durations)

    collapsed = {
        value: group for value, group in groups.items() if len(group["configs"]) > 1
    }

    ranked = sorted(groups.values(), key=lambda group: float(group["repeat_mean_s"]))
    best, runner_up = ranked[0], ranked[1] if len(ranked) > 1 else None
    gap_s = standard_error = half_width = 0.0
    degrees_freedom = 0
    if runner_up:
        gap_s, standard_error, half_width, degrees_freedom = welch_comparison(
            float(best["repeat_mean_s"]),
            float(best["repeat_stdev_s"]),
            int(best["repeats"]),
            float(runner_up["repeat_mean_s"]),
            float(runner_up["repeat_stdev_s"]),
            int(runner_up["repeats"]),
        )
    decisive = bool(runner_up) and gap_s > half_width

    ordered_by_effective = [
        float(groups[value]["repeat_mean_s"]) for value in sorted(groups)
    ]
    monotonic = len(ordered_by_effective) > 2 and all(
        later < earlier
        for earlier, later in zip(ordered_by_effective, ordered_by_effective[1:])
    )

    for row in rows:
        row["vs_best_pct"] = (
            float(row["repeat_mean_s"]) / float(best["repeat_mean_s"]) - 1
        ) * 100

    args.output_dir.mkdir(parents=True, exist_ok=True)
    csv_path = args.output_dir / "param-sweep.csv"
    public_rows = [
        {key: value for key, value in row.items() if not key.startswith("_")}
        for row in rows
    ]
    with csv_path.open("w", encoding="utf-8", newline="") as handle:
        writer = csv.DictWriter(handle, fieldnames=list(public_rows[0]))
        writer.writeheader()
        writer.writerows(public_rows)

    payload = {
        "manifest_sha256": manifest_sha,
        "pages_per_repeat": pages,
        "dimension": args.dimension,
        "best_effective_value": best["effective_value"],
        "runner_up_effective_value": (
            runner_up["effective_value"] if runner_up else None
        ),
        "collapsed_groups": {
            str(value): group["configs"] for value, group in collapsed.items()
        },
        "gap_s": gap_s,
        "gap_standard_error_s": standard_error,
        "gap_95_half_width_s": half_width,
        "welch_degrees_of_freedom": degrees_freedom,
        "decisive": decisive,
        "monotonic_in_parameter": monotonic,
        "runs": public_rows,
    }
    (args.output_dir / "summary.json").write_text(
        json.dumps(payload, ensure_ascii=False, indent=2) + "\n",
        encoding="utf-8",
    )

    lines = [
        f"# {title}",
        "",
        f"同一份清单，Manifest SHA256：`{manifest_sha}`；每次重复 {pages} 页。",
        "",
        "| " + label + " | 重复 | 成功率 | 单次均值(s) | 最小 | 最大 | 标准差 | 变异系数 | "
        "页/s | 相对最优 | GPU均值 | 显存峰值(MiB) | CPU均值 | 千页成本 |",
        "|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|",
    ]
    for row in rows:
        lines.append(
            f"| {row['parameter_value']} | {row['repeats']} | "
            f"{fmt(float(row['success_rate_pct']))}% | "
            f"{fmt(float(row['repeat_mean_s']))} | "
            f"{fmt(float(row['repeat_min_s']))} | "
            f"{fmt(float(row['repeat_max_s']))} | "
            f"{fmt(float(row['repeat_stdev_s']))} | "
            f"{fmt(float(row['repeat_cv_pct']))}% | "
            f"{fmt(float(row['mean_pages_per_s']), 4)} | "
            f"{fmt(float(row['vs_best_pct']))}% | "
            f"{fmt(float(row['gpu_util_mean_pct']))}% | "
            f"{fmt(float(row['gpu_memory_peak_mib']), 0)} | "
            f"{fmt(float(row['cpu_mean_pct']))}% | "
            f"{fmt(float(row['cost_per_1000_pages']), 4)} |"
        )

    lines.extend(["", "## 判读", ""])
    if runner_up and decisive:
        lines.append(
            f"- 最快的有效{label}为 {best['effective_value']}，比次优的 "
            f"{runner_up['effective_value']} 快 {fmt(gap_s)} s；"
            f"Welch 检验的 95% 半宽为 {fmt(half_width)} s"
            f"（标准误 {fmt(standard_error)} s，自由度 {degrees_freedom}），"
            "差值超出该区间，差异可判定。"
        )
    elif runner_up:
        lines.append(
            f"- 最快的有效{label}为 {best['effective_value']}，与次优的 "
            f"{runner_up['effective_value']} 相差 {fmt(gap_s)} s，"
            f"没有超过 Welch 检验的 95% 半宽 {fmt(half_width)} s"
            f"（标准误 {fmt(standard_error)} s，自由度 {degrees_freedom}）。"
            "本轮数据不足以判定该参数的最优值，不写入参数结论。"
        )
    else:
        lines.append(f"- 只有一个{label}配置，无法比较。")
    # Best-vs-runner-up alone hides the rest of the curve: a setting can be
    # decisively worse than the best even when the top two are tied. Report every
    # configuration against the best one.
    others = [group for group in ranked[1:]]
    if others:
        lines.append(f"- 各档相对最优（有效{label} {best['effective_value']}）：")
        for group in others:
            gap, _, half, group_df = welch_comparison(
                float(best["repeat_mean_s"]),
                float(best["repeat_stdev_s"]),
                int(best["repeats"]),
                float(group["repeat_mean_s"]),
                float(group["repeat_stdev_s"]),
                int(group["repeats"]),
            )
            verdict = "可判定更慢" if gap > half else "与最优无可判定差异"
            lines.append(
                f"  - {label} {group['effective_value']}：慢 {fmt(gap)} s，"
                f"95% 半宽 {fmt(half)} s（自由度 {group_df}）→ {verdict}"
            )

    for value, group in sorted(collapsed.items()):
        configs = "、".join(str(config) for config in sorted(group["configs"]))
        spread = max(group["durations"]) - min(group["durations"])
        lines.append(
            f"- 配置值 {configs} 的有效{label}都是 {value}"
            f"（MinerU 取 `min(页数, 配置值)`），它们是同一个配置的 "
            f"{group['repeats']} 次独立测量而不是不同候选。"
            f"极差 {fmt(spread)} s、合并标准差 {fmt(group['repeat_stdev_s'])} s，"
            "可作为测量体系的一致性检查。"
        )
    if monotonic:
        saturated = (
            args.dimension == "processing_window" and pages and max(groups) >= pages
        )
        ceiling = (
            f"最大有效{label} {max(groups)} 已经等于文档页数，"
            "即整篇一个窗口，再增大配置值不会有任何变化；"
            "要继续找上界必须换更长的文档。"
            if saturated
            else f"本轮扫描到的最大{label}仍是最快的一档，上界没有测到。"
        )
        lines.append(
            f"- 单次均值随{label}增大单调下降，说明这不是单点噪声，"
            f"而是{label}越大越快的趋势；{ceiling}"
        )
    lines.extend(
        [
            "- 单次均值按每次重复的墙钟时间计算，不含预热文档。",
            "- 逐次重复耗时见 `param-sweep.csv` 的 `repeat_durations_s` 列。",
            "",
        ]
    )
    (args.output_dir / "report.md").write_text("\n".join(lines), encoding="utf-8")
    print(args.output_dir / "report.md")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
