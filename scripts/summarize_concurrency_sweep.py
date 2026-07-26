#!/usr/bin/env python3
"""Aggregate MinerU summary.json files from a concurrency sweep."""

from __future__ import annotations

import argparse
import csv
import json
from pathlib import Path


def parse_args() -> argparse.Namespace:
    parser = argparse.ArgumentParser()
    parser.add_argument("--run-dir", type=Path, action="append", required=True)
    parser.add_argument("--output-dir", type=Path, required=True)
    return parser.parse_args()


def fmt(value: float, digits: int = 2) -> str:
    return f"{value:.{digits}f}"


def main() -> int:
    args = parse_args()
    rows: list[dict[str, int | float | str]] = []
    manifest_sha: str | None = None
    transport: str | None = None
    for run_dir in args.run_dir:
        summary = json.loads(
            (run_dir / "summary.json").read_text(encoding="utf-8")
        )
        current_manifest_sha = summary["provenance"]["manifest_sha256"]
        if manifest_sha is None:
            manifest_sha = current_manifest_sha
        elif current_manifest_sha != manifest_sha:
            raise ValueError("runs do not use the same manifest SHA256")

        # Cases recorded before the transport option defaulted to the CLI path.
        # Mixing the two in one curve would compare a per-document process
        # against a persistent HTTP session and call the difference concurrency.
        current_transport = summary["meta"].get("transport", "cli")
        if transport is None:
            transport = current_transport
        elif current_transport != transport:
            raise ValueError(
                "runs mix transports: "
                f"{transport} and {current_transport}. "
                "Summarise each transport separately."
            )
        task = summary["task"]
        gpu = next(iter(summary["gpus"].values()))
        system = summary["system"]
        rows.append(
            {
                "case_id": summary["case_id"],
                "concurrency": int(summary["meta"]["concurrency"]),
                "success_rate_pct": task["success_rate"] * 100,
                "wall_s": task["benchmark_wall_s"],
                "pages_per_s": task["pages_per_s"],
                "docs_per_hour": task["docs_per_hour"],
                "latency_p50_s": task["latency_p50_s"],
                "latency_p95_s": task["latency_p95_s"],
                "latency_p99_s": task["latency_p99_s"],
                "gpu_util_mean_pct": gpu["gpu_util_mean_pct"],
                "gpu_util_p95_pct": gpu["gpu_util_p95_pct"],
                "gpu_memory_peak_mib": gpu["memory_peak_mib"],
                "gpu_power_mean_w": gpu["power_mean_w"],
                "gpu_temperature_peak_c": gpu["temperature_peak_c"],
                "cpu_mean_pct": system["cpu_mean_pct"],
                "memory_peak_mib": system["memory_peak_mib"],
                "cost_per_1000_pages": summary["cost"]["cost_per_1000_pages"],
                "pages_per_kwh": summary["energy"]["pages_per_kwh"],
            }
        )
    rows.sort(key=lambda row: int(row["concurrency"]))
    baseline = rows[0]
    previous: dict[str, int | float | str] | None = None
    for row in rows:
        row["throughput_vs_c1_pct"] = (
            float(row["pages_per_s"]) / float(baseline["pages_per_s"]) - 1
        ) * 100
        row["wall_reduction_vs_c1_pct"] = (
            1 - float(row["wall_s"]) / float(baseline["wall_s"])
        ) * 100
        row["p50_vs_c1_pct"] = (
            float(row["latency_p50_s"]) / float(baseline["latency_p50_s"]) - 1
        ) * 100
        if previous is None:
            row["throughput_gain_vs_previous_pct"] = 0.0
        else:
            row["throughput_gain_vs_previous_pct"] = (
                float(row["pages_per_s"]) / float(previous["pages_per_s"]) - 1
            ) * 100
        previous = row

    args.output_dir.mkdir(parents=True, exist_ok=True)
    csv_path = args.output_dir / "concurrency-sweep.csv"
    with csv_path.open("w", encoding="utf-8", newline="") as handle:
        writer = csv.DictWriter(handle, fieldnames=list(rows[0]))
        writer.writeheader()
        writer.writerows(rows)

    payload = {
        "manifest_sha256": manifest_sha,
        "transport": transport,
        "runs": rows,
    }
    (args.output_dir / "summary.json").write_text(
        json.dumps(payload, ensure_ascii=False, indent=2) + "\n",
        encoding="utf-8",
    )

    lines = [
        "# RTX 3090 MinerU 并发扫描结果",
        "",
        f"所有实验使用同一份 30 页困难集，Manifest SHA256：`{manifest_sha}`；"
        f"调用方式：`{transport}`"
        + (
            "（每个文档启动一个 mineru 进程，约 10 秒进程开销计入延迟）。"
            if transport == "cli"
            else "（常驻 HTTP 会话直连 API，与生产调用方式一致）。"
        ),
        "",
        "| 并发 | 成功率 | 墙钟(s) | 页/s | 相对c1吞吐 | P50(s) | P95(s) | "
        "GPU均值 | 显存峰值(MiB) | CPU均值 | 千页成本 |",
        "|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|",
    ]
    for row in rows:
        lines.append(
            f"| {row['concurrency']} | {fmt(float(row['success_rate_pct']))}% | "
            f"{fmt(float(row['wall_s']))} | {fmt(float(row['pages_per_s']), 4)} | "
            f"{fmt(float(row['throughput_vs_c1_pct']))}% | "
            f"{fmt(float(row['latency_p50_s']))} | "
            f"{fmt(float(row['latency_p95_s']))} | "
            f"{fmt(float(row['gpu_util_mean_pct']))}% | "
            f"{fmt(float(row['gpu_memory_peak_mib']), 0)} | "
            f"{fmt(float(row['cpu_mean_pct']))}% | "
            f"{fmt(float(row['cost_per_1000_pages']), 4)} |"
        )
    lines.extend(["", "## 容量拐点判据", "", "逐档核对 `mineru-evaluation-plan.md`", "第 5 节阶段 E 的拐点条件：", ""])
    knee: dict[str, int | float | str] | None = None
    for index, row in enumerate(rows):
        triggers = []
        if index > 0 and float(row["throughput_gain_vs_previous_pct"]) < 10:
            triggers.append(
                f"吞吐提升 {fmt(float(row['throughput_gain_vs_previous_pct']))}% < 10%"
            )
        p95_growth = (
            float(row["latency_p95_s"]) / float(baseline["latency_p95_s"]) - 1
        ) * 100
        if index > 0 and p95_growth > 50:
            triggers.append(f"P95 相对基线 +{fmt(p95_growth)}% > 50%")
        if float(row["success_rate_pct"]) < 99.5:
            triggers.append(f"失败率 {fmt(100 - float(row['success_rate_pct']))}% > 0.5%")
        if float(row["cpu_mean_pct"]) > 90:
            triggers.append(f"CPU 平均 {fmt(float(row['cpu_mean_pct']))}% > 90%")
        status = "、".join(triggers) if triggers else "未触发任何条件"
        lines.append(f"- 并发 {row['concurrency']}：{status}。")
        if triggers and knee is None:
            knee = row

    lines.append("")
    if knee is None:
        lines.append(
            f"- 扫描到并发 {rows[-1]['concurrency']} 仍未触发任何拐点条件，"
            "本轮没有测到容量拐点，不能给出生产并发建议。"
        )
    else:
        knee_index = rows.index(knee)
        if knee_index == 0:
            lines.append("- 基线档即触发拐点条件，需要先排查配置再重测。")
        else:
            lines.append(
                f"- 首个触发拐点条件的档位是并发 {knee['concurrency']}，"
                f"按计划取前一档，生产建议并发为 {rows[knee_index - 1]['concurrency']}。"
            )
    lines.extend(
        [
            "- OOM 与服务重启不由本脚本判定，需核对 "
            "`logs/api-<label>.log` 与 `results/<case_id>/monitor.stderr.log`。",
            "",
            "## 不依赖阈值的两个视角",
            "",
            "P95 判据是相对基线的百分比，基线延迟越低，同样的绝对排队时间越容易越线。"
            "因此再给出两个不受该标定影响的读法。",
            "",
        ]
    )

    peak = max(rows, key=lambda row: float(row["pages_per_s"]))
    saturation = None
    for index, row in enumerate(rows[1:], start=1):
        if float(row["throughput_gain_vs_previous_pct"]) < 10:
            saturation = rows[index - 1]
            break
    lines.append(
        f"- 吞吐峰值出现在并发 {peak['concurrency']}"
        f"（{fmt(float(peak['pages_per_s']), 4)} 页/s，"
        f"千页成本 {fmt(float(peak['cost_per_1000_pages']), 4)}）。"
    )
    if saturation is not None:
        lines.append(
            f"- 吞吐在并发 {saturation['concurrency']} 之后进入饱和"
            "（下一档增益低于 10%），再加并发主要增加排队而不是产能。"
        )
    else:
        lines.append("- 扫描范围内吞吐尚未进入饱和。")

    lines.extend(["", "按 P95 延迟上限可选的最大并发：", "", "| P95 上限 | 可用最大并发 | 该档页/s | 该档千页成本 |", "|---:|---:|---:|---:|"])
    for budget in (10, 15, 20, 30, 60):
        affordable = [row for row in rows if float(row["latency_p95_s"]) <= budget]
        if not affordable:
            lines.append(f"| {budget} s | 无 | — | — |")
            continue
        best_row = max(affordable, key=lambda row: float(row["pages_per_s"]))
        lines.append(
            f"| {budget} s | {best_row['concurrency']} | "
            f"{fmt(float(best_row['pages_per_s']), 4)} | "
            f"{fmt(float(best_row['cost_per_1000_pages']), 4)} |"
        )
    lines.extend(
        [
            "",
            "每档均为单次测量（repeats=1），相邻档之间几个百分点的差异应视为噪声，"
            "不足以支撑排序。",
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
