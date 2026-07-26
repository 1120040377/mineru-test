#!/usr/bin/env python3
"""Measure whether MinerU returns the same markdown when a document is re-run.

Two things depend on the answer. Quality scores are computed from one run, so
any comparison smaller than this spread is noise. And a deployment cannot use an
output hash for caching or deduplication if the same input does not produce the
same bytes.

Repeats inside one case are the cleanest probe available: identical input,
parameters, backend and process, differing only in when they ran.
"""

from __future__ import annotations

import argparse
import collections
import csv
import difflib
import json
import statistics
from pathlib import Path


def parse_args() -> argparse.Namespace:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--run-dir", type=Path, required=True)
    parser.add_argument("--output-dir", type=Path, required=True)
    parser.add_argument(
        "--cross-run-dir",
        type=Path,
        action="append",
        default=[],
        help="Optional second case to compare against by sample_id",
    )
    return parser.parse_args()


def markdown_by_sample(run_dir: Path) -> dict[str, dict[int, Path]]:
    found: dict[str, dict[int, Path]] = collections.defaultdict(dict)
    with (run_dir / "benchmark_results.csv").open(encoding="utf-8") as handle:
        for row in csv.DictReader(handle):
            if row["phase"] != "benchmark":
                continue
            output_dir = Path(row["output_dir"])
            if not output_dir.is_absolute() or not output_dir.exists():
                # Results copied off the server keep absolute remote paths.
                output_dir = run_dir / "outputs" / Path(row["output_dir"]).name
            hits = sorted(output_dir.glob("*/*auto*/*.md"))
            if hits:
                found[row["sample_id"]][int(row["repeat"])] = hits[0]
    return found


def read(path: Path) -> str:
    return path.read_text(encoding="utf-8", errors="replace")


def main() -> int:
    args = parse_args()
    per_sample = markdown_by_sample(args.run_dir)

    identical = 0
    differing = []
    for sample_id, repeats in per_sample.items():
        if len(repeats) < 2:
            continue
        texts = [read(path) for _, path in sorted(repeats.items())]
        if all(text == texts[0] for text in texts):
            identical += 1
            continue
        similarity = min(
            difflib.SequenceMatcher(None, texts[0], other).ratio()
            for other in texts[1:]
        )
        differing.append({"sample_id": sample_id, "min_similarity": similarity})

    comparable = identical + len(differing)
    payload = {
        "run_dir": str(args.run_dir),
        "comparable_samples": comparable,
        "identical_samples": identical,
        "differing_samples": len(differing),
        "differing_ratio": len(differing) / comparable if comparable else 0.0,
        "min_similarity": min(
            (item["min_similarity"] for item in differing), default=None
        ),
        "median_similarity": (
            statistics.median(item["min_similarity"] for item in differing)
            if differing
            else None
        ),
        "differing": sorted(differing, key=lambda item: item["min_similarity"]),
        "cross_run": [],
    }

    for other_dir in args.cross_run_dir:
        other = markdown_by_sample(other_dir)
        shared = set(per_sample) & set(other)
        same = 0
        for sample_id in shared:
            left = read(sorted(per_sample[sample_id].items())[0][1])
            right = read(sorted(other[sample_id].items())[0][1])
            if left == right:
                same += 1
        payload["cross_run"].append(
            {
                "run_dir": str(other_dir),
                "shared_samples": len(shared),
                "identical_samples": same,
                "differing_samples": len(shared) - same,
            }
        )

    args.output_dir.mkdir(parents=True, exist_ok=True)
    (args.output_dir / "summary.json").write_text(
        json.dumps(payload, ensure_ascii=False, indent=2) + "\n", encoding="utf-8"
    )

    lines = [
        "# MinerU 输出可复现性",
        "",
        f"用例：`{args.run_dir.name}`，比较同一 case 内每个样本的多次重复。",
        "",
        "| 项目 | 值 |",
        "|---|---:|",
        f"| 可比样本 | {comparable} |",
        f"| 多次重复完全相同 | {identical} |",
        f"| 存在差异 | {len(differing)} |",
        f"| 差异占比 | {payload['differing_ratio'] * 100:.2f}% |",
    ]
    if differing:
        lines.extend(
            [
                f"| 差异样本最低相似度 | {payload['min_similarity']:.4f} |",
                f"| 差异样本相似度中位 | {payload['median_similarity']:.4f} |",
            ]
        )
    for entry in payload["cross_run"]:
        lines.extend(
            [
                "",
                f"与 `{Path(entry['run_dir']).name}` 的交叉比较："
                f"共同样本 {entry['shared_samples']}，"
                f"完全相同 {entry['identical_samples']}，"
                f"不同 {entry['differing_samples']}。",
            ]
        )
    lines.extend(
        [
            "",
            "## 影响",
            "",
            "- 质量分来自单次运行，小于该噪声的差距不可解释为后端或参数的优劣；",
            "- 不能用输出哈希做缓存命中或去重判断；",
            "- 不同调用方式之间的内容差异，只有超出该范围才说明是调用方式造成的。",
            "",
        ]
    )
    (args.output_dir / "report.md").write_text("\n".join(lines), encoding="utf-8")
    print(args.output_dir / "report.md")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
