#!/usr/bin/env python3
"""Build deterministic small server manifests with full source traceability."""

from __future__ import annotations

import argparse
import csv
import hashlib
import json
import random
from collections import defaultdict
from datetime import datetime, timezone
from pathlib import Path


def read_csv(path: Path) -> tuple[list[str], list[dict[str, str]]]:
    with path.open(newline="", encoding="utf-8-sig") as handle:
        reader = csv.DictReader(handle)
        return list(reader.fieldnames or []), list(reader)


def write_csv(
    path: Path,
    fieldnames: list[str],
    rows: list[dict[str, str]],
) -> None:
    with path.open("w", newline="", encoding="utf-8") as handle:
        writer = csv.DictWriter(handle, fieldnames=fieldnames)
        writer.writeheader()
        writer.writerows(rows)


def sha256_file(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as handle:
        for block in iter(lambda: handle.read(1024 * 1024), b""):
            digest.update(block)
    return digest.hexdigest()


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--manifest-dir", type=Path, default=Path("manifests"))
    parser.add_argument("--seed", type=int, default=20260724)
    parser.add_argument("--quality-per-subset", type=int, default=10)
    parser.add_argument("--matched-count", type=int, default=30)
    args = parser.parse_args()

    manifest_dir = args.manifest_dir.resolve()
    quality_path = manifest_dir / "public-quality-hard.csv"
    native_path = manifest_dir / "public-matched-native.csv"
    raster_path = manifest_dir / "public-matched-raster.csv"
    native_long_path = manifest_dir / "public-matched-native-long.csv"
    raster_long_path = manifest_dir / "public-matched-raster-long.csv"

    quality_fields, quality_rows = read_csv(quality_path)
    groups: dict[str, list[dict[str, str]]] = defaultdict(list)
    for row in quality_rows:
        groups[row["subset"]].append(row)

    expected_groups = ["equation_hard", "layout_hard", "table_hard"]
    rng = random.Random(args.seed)
    selected_by_group: dict[str, list[dict[str, str]]] = {}
    for group in expected_groups:
        candidates = sorted(groups[group], key=lambda row: row["sample_id"])
        if len(candidates) < args.quality_per_subset:
            raise ValueError(
                f"{group} has {len(candidates)} rows, "
                f"need {args.quality_per_subset}"
            )
        selected_by_group[group] = sorted(
            rng.sample(candidates, args.quality_per_subset),
            key=lambda row: row["sample_id"],
        )

    smoke_rows = [
        selected_by_group[group][0]
        for group in expected_groups
    ]
    perf_rows = [
        row
        for group in expected_groups
        for row in selected_by_group[group]
    ]

    native_fields, native_rows = read_csv(native_path)
    raster_fields, raster_rows = read_csv(raster_path)
    native_by_id = {row["sample_id"]: row for row in native_rows}
    raster_by_id = {row["sample_id"]: row for row in raster_rows}
    common_ids = sorted(native_by_id.keys() & raster_by_id.keys())
    if len(common_ids) < args.matched_count:
        raise ValueError(
            f"only {len(common_ids)} matched ids, need {args.matched_count}"
        )
    selected_ids = sorted(rng.sample(common_ids, args.matched_count))
    selected_native = [native_by_id[sample_id] for sample_id in selected_ids]
    selected_raster = [raster_by_id[sample_id] for sample_id in selected_ids]

    native_long_fields, native_long_rows = read_csv(native_long_path)
    raster_long_fields, raster_long_rows = read_csv(raster_long_path)
    native_long_by_pages = {int(row["pages"]): row for row in native_long_rows}
    raster_long_by_pages = {int(row["pages"]): row for row in raster_long_rows}
    for pages in (50, 200):
        if pages not in native_long_by_pages or pages not in raster_long_by_pages:
            raise ValueError(f"missing matched long-document pair for {pages} pages")

    outputs = {
        "server-smoke-3.csv": (quality_fields, smoke_rows),
        "server-perf-30.csv": (quality_fields, perf_rows),
        "server-matched-native-30.csv": (native_fields, selected_native),
        "server-matched-raster-30.csv": (raster_fields, selected_raster),
        "server-long-native-50.csv": (
            native_long_fields,
            [native_long_by_pages[50]],
        ),
        "server-long-raster-50.csv": (
            raster_long_fields,
            [raster_long_by_pages[50]],
        ),
        "server-long-native-200.csv": (
            native_long_fields,
            [native_long_by_pages[200]],
        ),
        "server-long-raster-200.csv": (
            raster_long_fields,
            [raster_long_by_pages[200]],
        ),
    }
    for name, (fieldnames, rows) in outputs.items():
        write_csv(manifest_dir / name, fieldnames, rows)

    summary = {
        "created_utc": datetime.now(timezone.utc).isoformat(),
        "seed": args.seed,
        "source_manifests": {
            path.name: sha256_file(path)
            for path in (
                quality_path,
                native_path,
                raster_path,
                native_long_path,
                raster_long_path,
            )
        },
        "outputs": {
            name: {
                "rows": len(rows),
                "sha256": sha256_file(manifest_dir / name),
                "sample_ids": [row["sample_id"] for row in rows],
            }
            for name, (_, rows) in outputs.items()
        },
    }
    summary_path = manifest_dir / "server-subset-summary.json"
    summary_path.write_text(
        json.dumps(summary, ensure_ascii=False, indent=2) + "\n",
        encoding="utf-8",
    )
    print(summary_path)
    for name in outputs:
        print(manifest_dir / name)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
