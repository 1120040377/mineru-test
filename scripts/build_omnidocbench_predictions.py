#!/usr/bin/env python3
"""Turn one benchmark case's MinerU outputs into an OmniDocBench prediction set.

OmniDocBench end2end matches a prediction to a ground-truth page by file name:
for ground-truth `image_path` `page-<uuid>.png` it expects `page-<uuid>.md` in
the prediction directory. MinerU writes
`outputs/<task_id>/<stem>/<backend>_auto/<stem>.md`, so this script resolves
each benchmark task's markdown and copies it under the name the evaluator expects.

It also writes a prediction index so a quality score can be traced back to the
task that produced it, which `docs/result-traceability.md` requires.
"""

from __future__ import annotations

import argparse
import csv
import hashlib
import json
import shutil
from pathlib import Path


def parse_args() -> argparse.Namespace:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--run-dir", type=Path, required=True)
    parser.add_argument("--manifest", type=Path, required=True)
    parser.add_argument("--output-dir", type=Path, required=True)
    parser.add_argument(
        "--repeat",
        type=int,
        default=1,
        help="Which benchmark repeat to export (default: 1)",
    )
    parser.add_argument(
        "--allow-missing",
        action="store_true",
        help="Report manifest samples without a prediction instead of failing",
    )
    return parser.parse_args()


def sha256_file(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as handle:
        for block in iter(lambda: handle.read(1024 * 1024), b""):
            digest.update(block)
    return digest.hexdigest()


def find_markdown(output_dir: Path, stem: str) -> Path | None:
    """Locate the markdown MinerU wrote for one input.

    The backend name is part of the directory (`auto`, `vlm_auto`,
    `hybrid_auto`), so it is globbed rather than hard-coded: a prediction set
    must not silently become backend-specific.
    """
    candidates = sorted(output_dir.glob(f"{stem}/*auto*/{stem}.md"))
    if not candidates:
        candidates = sorted(output_dir.glob(f"**/{stem}.md"))
    return candidates[0] if candidates else None


def main() -> int:
    args = parse_args()

    manifest_rows = list(
        csv.DictReader(args.manifest.open(encoding="utf-8-sig"))
    )
    if not manifest_rows:
        raise ValueError(f"empty manifest: {args.manifest}")

    expected: dict[str, str] = {}
    for row in manifest_rows:
        source = row.get("source_relpath") or row["path"]
        expected[row["sample_id"]] = Path(source).stem

    results_path = args.run_dir / "benchmark_results.csv"
    tasks: dict[str, dict[str, str]] = {}
    with results_path.open(encoding="utf-8") as handle:
        for row in csv.DictReader(handle):
            if row["phase"] != "benchmark":
                continue
            if int(row["repeat"]) != args.repeat:
                continue
            if row["success"].strip().lower() not in {"true", "1"}:
                continue
            tasks[row["sample_id"]] = row

    args.output_dir.mkdir(parents=True, exist_ok=True)
    index_rows = []
    missing: list[str] = []

    for sample_id, stem in expected.items():
        row = tasks.get(sample_id)
        if row is None:
            missing.append(f"{sample_id}: no successful benchmark task")
            continue
        output_dir = Path(row["output_dir"])
        if not output_dir.is_absolute():
            output_dir = (args.run_dir / output_dir).resolve()
        markdown = find_markdown(output_dir, stem)
        if markdown is None:
            missing.append(f"{sample_id}: no markdown under {output_dir}")
            continue
        target = args.output_dir / f"{stem}.md"
        shutil.copyfile(markdown, target)
        index_rows.append(
            {
                "sample_id": sample_id,
                "official_sample_id": row.get("official_sample_id", ""),
                "prediction_file": target.name,
                "prediction_sha256": sha256_file(target),
                "prediction_bytes": target.stat().st_size,
                "task_id": row["task_id"],
                "source_sha256": row.get("source_sha256", ""),
                "source_markdown": str(markdown),
            }
        )

    index_path = args.output_dir.parent / f"{args.output_dir.name}-index.csv"
    with index_path.open("w", encoding="utf-8", newline="") as handle:
        writer = csv.DictWriter(
            handle,
            fieldnames=[
                "sample_id",
                "official_sample_id",
                "prediction_file",
                "prediction_sha256",
                "prediction_bytes",
                "task_id",
                "source_sha256",
                "source_markdown",
            ],
        )
        writer.writeheader()
        writer.writerows(index_rows)

    meta = {
        "run_dir": str(args.run_dir),
        "manifest": str(args.manifest),
        "manifest_samples": len(expected),
        "exported_predictions": len(index_rows),
        "missing": missing,
        "repeat": args.repeat,
        "index_file": str(index_path),
    }
    (args.output_dir.parent / f"{args.output_dir.name}-meta.json").write_text(
        json.dumps(meta, ensure_ascii=False, indent=2) + "\n",
        encoding="utf-8",
    )

    print(
        f"exported={len(index_rows)} manifest_samples={len(expected)} "
        f"missing={len(missing)}"
    )
    for entry in missing[:10]:
        print(f"  missing: {entry}")
    if missing and not args.allow_missing:
        print(
            "refusing to report a partial prediction set as complete; "
            "rerun with --allow-missing to accept it",
        )
        return 1
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
