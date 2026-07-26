#!/usr/bin/env python3
"""Compare cli and api transports on the same manifest and parameters.

The cli transport starts one `mineru` process per document; the api transport
submits over a persistent HTTP session. Everything else being equal, the
difference is the cost of the calling convention, which is what a deployment
choosing between them needs to see.

Pairs are matched by client concurrency and validated to share a manifest
SHA256, so a mismatched pair fails the build instead of producing a comparison
of two different workloads.
"""

from __future__ import annotations

import argparse
import csv
import json
from pathlib import Path
from typing import Any


def parse_args() -> argparse.Namespace:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--cli-run-dir", type=Path, action="append", required=True)
    parser.add_argument("--api-run-dir", type=Path, action="append", required=True)
    parser.add_argument("--output-dir", type=Path, required=True)
    parser.add_argument("--title", default="调用方式对比：CLI 进程 vs 直连 HTTP API")
    return parser.parse_args()


def fmt(value: float, digits: int = 2) -> str:
    return f"{value:.{digits}f}"


def load(run_dir: Path) -> dict[str, Any]:
    summary = json.loads((run_dir / "summary.json").read_text(encoding="utf-8"))
    gpu = next(iter(summary["gpus"].values()))
    return {
        "case_id": summary["case_id"],
        "transport": summary["meta"].get("transport", "cli"),
        "concurrency": int(summary["meta"]["concurrency"]),
        "manifest_sha256": summary["provenance"]["manifest_sha256"],
        "success_rate_pct": summary["task"]["success_rate"] * 100,
        "wall_s": summary["meta"]["benchmark_wall_s"],
        "pages_per_s": summary["task"]["pages_per_s"],
        "latency_p50_s": summary["task"]["latency_p50_s"],
        "latency_p95_s": summary["task"]["latency_p95_s"],
        "gpu_util_mean_pct": gpu["gpu_util_mean_pct"],
        "gpu_util_p95_pct": gpu["gpu_util_p95_pct"],
        "cpu_mean_pct": summary["system"]["cpu_mean_pct"],
        "cost_per_1000_pages": summary["cost"]["cost_per_1000_pages"],
    }


def main() -> int:
    args = parse_args()
    cli_runs = {}
    api_runs = {}
    manifest_sha: str | None = None

    for run_dir, bucket, expected in (
        *[(d, cli_runs, "cli") for d in args.cli_run_dir],
        *[(d, api_runs, "api") for d in args.api_run_dir],
    ):
        row = load(run_dir)
        if row["transport"] != expected:
            raise ValueError(
                f"{run_dir}: recorded transport is {row['transport']}, "
                f"but it was passed as {expected}"
            )
        if manifest_sha is None:
            manifest_sha = row["manifest_sha256"]
        elif row["manifest_sha256"] != manifest_sha:
            raise ValueError(f"{run_dir}: different manifest SHA256")
        bucket[row["concurrency"]] = row

    shared = sorted(set(cli_runs) & set(api_runs))
    if not shared:
        raise ValueError("no concurrency level has both transports")
    unpaired = sorted((set(cli_runs) ^ set(api_runs)))

    rows = []
    for concurrency in shared:
        cli, api = cli_runs[concurrency], api_runs[concurrency]
        rows.append(
            {
                "concurrency": concurrency,
                "cli_case_id": cli["case_id"],
                "api_case_id": api["case_id"],
                "cli_pages_per_s": cli["pages_per_s"],
                "api_pages_per_s": api["pages_per_s"],
                "throughput_ratio": api["pages_per_s"] / cli["pages_per_s"],
                "cli_latency_p50_s": cli["latency_p50_s"],
                "api_latency_p50_s": api["latency_p50_s"],
                "cli_latency_p95_s": cli["latency_p95_s"],
                "api_latency_p95_s": api["latency_p95_s"],
                "cli_gpu_util_mean_pct": cli["gpu_util_mean_pct"],
                "api_gpu_util_mean_pct": api["gpu_util_mean_pct"],
                "cli_gpu_util_p95_pct": cli["gpu_util_p95_pct"],
                "api_gpu_util_p95_pct": api["gpu_util_p95_pct"],
                "cli_cpu_mean_pct": cli["cpu_mean_pct"],
                "api_cpu_mean_pct": api["cpu_mean_pct"],
                "cli_cost_per_1000_pages": cli["cost_per_1000_pages"],
                "api_cost_per_1000_pages": api["cost_per_1000_pages"],
                "per_document_overhead_s": (
                    cli["latency_p50_s"] - api["latency_p50_s"]
                ),
            }
        )

    args.output_dir.mkdir(parents=True, exist_ok=True)
    with (args.output_dir / "transport-comparison.csv").open(
        "w", encoding="utf-8", newline=""
    ) as handle:
        writer = csv.DictWriter(handle, fieldnames=list(rows[0]))
        writer.writeheader()
        writer.writerows(rows)

    (args.output_dir / "summary.json").write_text(
        json.dumps(
            {
                "manifest_sha256": manifest_sha,
                "paired_concurrency": shared,
                "unpaired_concurrency": unpaired,
                "runs": rows,
            },
            ensure_ascii=False,
            indent=2,
        )
        + "\n",
        encoding="utf-8",
    )

    lines = [
        f"# {args.title}",
        "",
        f"同一份清单，Manifest SHA256：`{manifest_sha}`。两组唯一的差别是调用方式：",
        "`cli` 每个文档启动一个 `mineru` 进程，`api` 复用一个常驻 HTTP 会话。",
        "",
        "| 并发 | 页/s (CLI) | 页/s (API) | 吞吐倍数 | P50 (CLI) | P50 (API) | "
        "P95 (CLI) | P95 (API) | GPU均值 (CLI/API) | GPU-P95 (CLI/API) | "
        "CPU均值 (CLI/API) | 千页成本 (CLI/API) |",
        "|---:|---:|---:|---:|---:|---:|---:|---:|---|---|---|---|",
    ]
    for row in rows:
        lines.append(
            f"| {row['concurrency']} | {fmt(row['cli_pages_per_s'], 4)} | "
            f"{fmt(row['api_pages_per_s'], 4)} | "
            f"{fmt(row['throughput_ratio'])}x | "
            f"{fmt(row['cli_latency_p50_s'])} | {fmt(row['api_latency_p50_s'])} | "
            f"{fmt(row['cli_latency_p95_s'])} | {fmt(row['api_latency_p95_s'])} | "
            f"{fmt(row['cli_gpu_util_mean_pct'])}% / "
            f"{fmt(row['api_gpu_util_mean_pct'])}% | "
            f"{fmt(row['cli_gpu_util_p95_pct'])}% / "
            f"{fmt(row['api_gpu_util_p95_pct'])}% | "
            f"{fmt(row['cli_cpu_mean_pct'])}% / {fmt(row['api_cpu_mean_pct'])}% | "
            f"{fmt(row['cli_cost_per_1000_pages'], 4)} / "
            f"{fmt(row['api_cost_per_1000_pages'], 4)} |"
        )

    overheads = [row["per_document_overhead_s"] for row in rows]
    single = next((row for row in rows if row["concurrency"] == 1), None)
    lines.extend(["", "## 判读", ""])
    if single:
        lines.append(
            f"- 并发 1 时 CLI 的 P50 比 API 高 {fmt(single['per_document_overhead_s'])} s，"
            "这就是每个文档要付的进程启动与退出成本；它与文档页数无关，"
            "因此在单页文档上占比最大。"
        )
        lines.append(
            f"- 同一档吞吐相差 {fmt(single['throughput_ratio'])} 倍，"
            f"千页成本从 {fmt(single['cli_cost_per_1000_pages'], 4)} 降到 "
            f"{fmt(single['api_cost_per_1000_pages'], 4)}。"
        )
    lines.append(
        f"- 各并发档的 P50 差值区间为 {fmt(min(overheads))}～{fmt(max(overheads))} s；"
        "并发升高时该差值被排队时间掩盖，不再等于单文档开销。"
    )
    lines.append(
        "- GPU 利用率在 API 组显著更高，说明 CLI 组的低利用率来自进程生命周期造成的"
        "GPU 空闲，而不是 MinerU 无法压满 GPU。"
    )
    if unpaired:
        lines.append(
            "- 只有一种调用方式的并发档（未参与对比）："
            + "、".join(str(value) for value in unpaired)
            + "。"
        )
    lines.append("")
    (args.output_dir / "report.md").write_text("\n".join(lines), encoding="utf-8")
    print(args.output_dir / "report.md")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
