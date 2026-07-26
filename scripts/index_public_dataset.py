#!/usr/bin/env python3
"""Build reproducible file, sample, subset, preview, and manifest indexes."""

from __future__ import annotations

import argparse
import csv
import hashlib
import html
import json
import os
import random
import subprocess
from collections import Counter
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Callable
from urllib.parse import quote


SCRIPT_VERSION = "1.0"
DEFAULT_SEED = 20260724

SAMPLE_INDEX_HEADERS = [
    "sample_id",
    "dataset_commit",
    "dataset_row",
    "official_sample_id",
    "source_relpath",
    "source_sha256",
    "source_bytes",
    "image_name",
    "page_no",
    "width",
    "height",
    "data_source",
    "language",
    "layout",
    "subset",
    "special_issues",
    "annotation_count",
    "text_block_count",
    "table_count",
    "display_formula_count",
    "inline_formula_count",
    "has_table",
    "has_formula",
    "scan_like",
    "in_quality_hard",
    "in_perf_mixed_300",
    "element_counts_json",
]

MANIFEST_HEADERS = [
    "id",
    "path",
    "category",
    "pages",
    "sample_id",
    "source_sha256",
    "dataset_commit",
    "source_relpath",
    "official_sample_id",
    "subset",
    "language",
    "layout",
    "special_issues",
]


def utc_now() -> str:
    return datetime.now(timezone.utc).isoformat()


def sha256_file(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as handle:
        for block in iter(lambda: handle.read(1024 * 1024), b""):
            digest.update(block)
    return digest.hexdigest()


def git_commit(dataset_dir: Path) -> str:
    completed = subprocess.run(
        ["git", "-C", str(dataset_dir), "rev-parse", "HEAD"],
        capture_output=True,
        text=True,
        errors="replace",
        timeout=30,
        check=False,
    )
    if completed.returncode != 0:
        raise RuntimeError(
            completed.stderr.strip() or "unable to resolve dataset git commit"
        )
    return completed.stdout.strip()


def stable_sample_id(image_name: str) -> str:
    suffix = hashlib.sha256(image_name.encode("utf-8")).hexdigest()[:16]
    return f"odb-{suffix}"


def write_csv(path: Path, headers: list[str], rows: list[dict[str, Any]]) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    with path.open("w", newline="", encoding="utf-8-sig") as handle:
        writer = csv.DictWriter(handle, fieldnames=headers, extrasaction="ignore")
        writer.writeheader()
        writer.writerows(rows)


def relative_manifest_path(source: Path, manifests_dir: Path) -> str:
    return os.path.relpath(
        source.resolve(), manifests_dir.resolve()
    ).replace("\\", "/")


def select_mixed(
    records: list[dict[str, Any]], target: int, seed: int
) -> set[str]:
    if len(records) <= target:
        return {record["sample_id"] for record in records}

    rng = random.Random(seed)
    candidates = list(records)
    rng.shuffle(candidates)
    selected: list[dict[str, Any]] = []
    selected_ids: set[str] = set()

    predicates: list[tuple[str, int, Callable[[dict[str, Any]], bool]]] = [
        (
            "simplified_chinese",
            round(target * 0.20),
            lambda row: row["language"] == "simplified_chinese",
        ),
        (
            "english",
            round(target * 0.20),
            lambda row: row["language"] == "english",
        ),
        (
            "scan_like",
            round(target * 0.15),
            lambda row: bool(row["scan_like"]),
        ),
        (
            "table",
            round(target * 0.20),
            lambda row: bool(row["has_table"]),
        ),
        (
            "formula",
            round(target * 0.20),
            lambda row: bool(row["has_formula"]),
        ),
        (
            "complex_layout",
            round(target * 0.20),
            lambda row: row["layout"] != "single_column",
        ),
    ]

    counts = {name: 0 for name, _quota, _predicate in predicates}
    while len(selected) < target:
        unmet = [
            (name, quota, predicate)
            for name, quota, predicate in predicates
            if counts[name] < quota
        ]
        if not unmet:
            break
        best: dict[str, Any] | None = None
        best_score = -1.0
        for record in candidates:
            if record["sample_id"] in selected_ids:
                continue
            score = 0.0
            for name, quota, predicate in unmet:
                if predicate(record):
                    score += 1.0 + (quota - counts[name]) / max(quota, 1)
            if score > best_score:
                best = record
                best_score = score
        if best is None or best_score <= 0:
            break
        selected.append(best)
        selected_ids.add(best["sample_id"])
        for name, _quota, predicate in predicates:
            if predicate(best):
                counts[name] += 1

    data_source_counts: Counter[str] = Counter(
        record["data_source"] for record in selected
    )
    remaining = [
        record for record in candidates if record["sample_id"] not in selected_ids
    ]
    while len(selected) < target and remaining:
        best_index = min(
            range(len(remaining)),
            key=lambda index: (
                data_source_counts[remaining[index]["data_source"]],
                index,
            ),
        )
        record = remaining.pop(best_index)
        selected.append(record)
        selected_ids.add(record["sample_id"])
        data_source_counts[record["data_source"]] += 1

    if len(selected_ids) != target:
        raise RuntimeError(
            f"unable to select {target} mixed samples; selected {len(selected_ids)}"
        )
    return selected_ids


def build_preview(
    path: Path,
    records: list[dict[str, Any]],
    dataset_dir: Path,
    seed: int,
) -> None:
    rng = random.Random(seed)
    shuffled = list(records)
    rng.shuffle(shuffled)
    selected: list[dict[str, Any]] = []
    source_counts: Counter[str] = Counter()
    hard_counts: Counter[str] = Counter()

    for record in shuffled:
        source = record["data_source"]
        subset = record["subset"]
        if source_counts[source] < 3:
            selected.append(record)
            source_counts[source] += 1
        elif subset != "v1.5" and hard_counts[subset] < 2:
            selected.append(record)
            hard_counts[subset] += 1
        if len(selected) >= 36:
            break

    cards: list[str] = []
    for record in selected:
        image_path = dataset_dir / record["source_relpath"]
        relative = os.path.relpath(image_path, path.parent).replace("\\", "/")
        image_url = quote(relative, safe="/:._-")
        details = (
            f"{record['data_source']} · {record['language']} · "
            f"{record['layout']} · {record['subset']}"
        )
        cards.append(
            "<article class='card'>"
            f"<a href='{image_url}'><img loading='lazy' src='{image_url}' "
            f"alt='{html.escape(record['sample_id'])}'></a>"
            f"<h2>{html.escape(record['sample_id'])}</h2>"
            f"<p>{html.escape(details)}</p>"
            f"<code>{html.escape(record['image_name'])}</code>"
            "</article>"
        )

    document = f"""<!doctype html>
<html lang="zh-CN">
<head>
<meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1">
<title>OmniDocBench 本地样本预览</title>
<style>
body {{ margin: 24px; font: 14px/1.5 system-ui, sans-serif; background: #f4f5f7; color: #202124; }}
h1 {{ margin-bottom: 4px; }}
.meta {{ color: #5f6368; margin-bottom: 24px; }}
.grid {{ display: grid; grid-template-columns: repeat(auto-fill, minmax(240px, 1fr)); gap: 18px; }}
.card {{ min-width: 0; padding: 12px; background: white; border: 1px solid #dadce0; border-radius: 10px; }}
.card img {{ width: 100%; height: 310px; object-fit: contain; background: #eee; }}
.card h2 {{ margin: 10px 0 2px; font-size: 15px; }}
.card p {{ margin: 0 0 6px; color: #5f6368; }}
.card code {{ display: block; overflow-wrap: anywhere; font-size: 11px; }}
</style>
</head>
<body>
<h1>OmniDocBench 本地样本预览</h1>
<p class="meta">commit={html.escape(records[0]['dataset_commit'])} · 每个卡片的 sample_id 与 sample_index.csv 一致。</p>
<main class="grid">{''.join(cards)}</main>
</body>
</html>
"""
    path.write_text(document, encoding="utf-8")


def counter_dict(values: list[str]) -> dict[str, int]:
    return dict(sorted(Counter(values).items()))


def manifest_rows(
    records: list[dict[str, Any]], manifests_dir: Path, dataset_dir: Path
) -> list[dict[str, Any]]:
    output: list[dict[str, Any]] = []
    for record in records:
        source_path = dataset_dir / record["source_relpath"]
        output.append(
            {
                "id": record["sample_id"],
                "path": relative_manifest_path(source_path, manifests_dir),
                "category": record["data_source"],
                "pages": 1,
                "sample_id": record["sample_id"],
                "source_sha256": record["source_sha256"],
                "dataset_commit": record["dataset_commit"],
                "source_relpath": record["source_relpath"],
                "official_sample_id": record["official_sample_id"],
                "subset": record["subset"],
                "language": record["language"],
                "layout": record["layout"],
                "special_issues": record["special_issues"],
            }
        )
    return output


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--dataset-dir", required=True, type=Path)
    parser.add_argument("--index-dir", required=True, type=Path)
    parser.add_argument("--manifests-dir", required=True, type=Path)
    parser.add_argument("--expected-commit")
    parser.add_argument("--seed", type=int, default=DEFAULT_SEED)
    parser.add_argument("--mixed-size", type=int, default=300)
    args = parser.parse_args()

    dataset_dir = args.dataset_dir.resolve()
    index_dir = args.index_dir.resolve()
    manifests_dir = args.manifests_dir.resolve()
    annotations_path = dataset_dir / "OmniDocBench.json"
    images_dir = dataset_dir / "images"
    if not annotations_path.is_file() or not images_dir.is_dir():
        parser.error("dataset must contain OmniDocBench.json and images/")

    commit = git_commit(dataset_dir)
    if args.expected_commit and commit != args.expected_commit:
        parser.error(f"commit mismatch: expected {args.expected_commit}, got {commit}")

    index_dir.mkdir(parents=True, exist_ok=True)
    manifests_dir.mkdir(parents=True, exist_ok=True)

    inventory_rows: list[dict[str, Any]] = []
    inventory_hashes: dict[str, tuple[str, int]] = {}
    source_files = sorted(
        path
        for path in dataset_dir.rglob("*")
        if path.is_file() and ".git" not in path.relative_to(dataset_dir).parts
    )
    for number, source_file in enumerate(source_files, start=1):
        relative = source_file.relative_to(dataset_dir).as_posix()
        digest = sha256_file(source_file)
        size = source_file.stat().st_size
        inventory_hashes[relative] = (digest, size)
        role = relative.split("/", 1)[0] if "/" in relative else "metadata"
        inventory_rows.append(
            {
                "file_id": f"file-{number:05d}",
                "relative_path": relative,
                "role": role,
                "size_bytes": size,
                "sha256": digest,
            }
        )

    data = json.loads(annotations_path.read_text(encoding="utf-8"))
    if not isinstance(data, list):
        parser.error("OmniDocBench.json root must be a list")

    records: list[dict[str, Any]] = []
    seen_ids: set[str] = set()
    seen_images: set[str] = set()
    missing_images: list[str] = []
    for row_index, sample in enumerate(data):
        page_info = sample.get("page_info") or {}
        attributes = page_info.get("page_attribute") or {}
        image_name = str(page_info.get("image_path") or "").replace("\\", "/")
        if image_name.startswith("images/"):
            source_relpath = image_name
        else:
            source_relpath = f"images/{image_name}"
        source_relpath = Path(source_relpath).as_posix()
        source_path = dataset_dir / source_relpath
        if source_relpath not in inventory_hashes or not source_path.is_file():
            missing_images.append(source_relpath)
            continue

        sample_id = stable_sample_id(Path(image_name).name)
        if sample_id in seen_ids or source_relpath in seen_images:
            raise RuntimeError(f"duplicate sample/image: {sample_id} {source_relpath}")
        seen_ids.add(sample_id)
        seen_images.add(source_relpath)

        element_counts = Counter(
            str(item.get("category_type") or "unknown")
            for item in sample.get("layout_dets", [])
            if not item.get("ignore", False)
        )
        issues = [
            str(value)
            for value in attributes.get("special_issue", [])
            if str(value) != "None"
        ]
        data_source = str(attributes.get("data_source") or "unknown")
        scan_like = (
            data_source in {"note", "historical_document"}
            or any(
                marker in issue.lower()
                for issue in issues
                for marker in ("fuzzy", "handwriting", "deformation", "watermark")
            )
        )
        display_formula_count = element_counts.get("equation_isolated", 0)
        inline_formula_count = element_counts.get("equation_inline", 0)
        table_count = element_counts.get("table", 0)
        source_digest, source_bytes = inventory_hashes[source_relpath]
        official_id = page_info.get("sample_id")
        record = {
            "sample_id": sample_id,
            "dataset_commit": commit,
            "dataset_row": row_index,
            "official_sample_id": "" if official_id is None else official_id,
            "source_relpath": source_relpath,
            "source_sha256": source_digest,
            "source_bytes": source_bytes,
            "image_name": Path(image_name).name,
            "page_no": page_info.get("page_no", ""),
            "width": page_info.get("width", ""),
            "height": page_info.get("height", ""),
            "data_source": data_source,
            "language": str(attributes.get("language") or "unknown"),
            "layout": str(attributes.get("layout") or "unknown"),
            "subset": str(attributes.get("subset") or "unknown"),
            "special_issues": "|".join(sorted(issues)),
            "annotation_count": sum(element_counts.values()),
            "text_block_count": element_counts.get("text_block", 0),
            "table_count": table_count,
            "display_formula_count": display_formula_count,
            "inline_formula_count": inline_formula_count,
            "has_table": table_count > 0,
            "has_formula": display_formula_count + inline_formula_count > 0,
            "scan_like": scan_like,
            "element_counts_json": json.dumps(
                dict(sorted(element_counts.items())),
                ensure_ascii=False,
                separators=(",", ":"),
            ),
        }
        records.append(record)

    if missing_images:
        raise RuntimeError(
            f"{len(missing_images)} annotated images are missing; first={missing_images[0]}"
        )
    if len(records) != len(data):
        raise RuntimeError(f"indexed {len(records)} samples but JSON contains {len(data)}")

    mixed_ids = select_mixed(records, args.mixed_size, args.seed)
    hard_records = [record for record in records if record["subset"] != "v1.5"]
    for record in records:
        record["in_quality_hard"] = record["subset"] != "v1.5"
        record["in_perf_mixed_300"] = record["sample_id"] in mixed_ids

    write_csv(
        index_dir / "file_inventory.csv",
        ["file_id", "relative_path", "role", "size_bytes", "sha256"],
        inventory_rows,
    )
    write_csv(index_dir / "sample_index.csv", SAMPLE_INDEX_HEADERS, records)

    manifest_sets = {
        "public-quality-full.csv": records,
        "public-quality-hard.csv": hard_records,
        "public-perf-small.csv": records,
        "public-perf-mixed-300.csv": [
            record for record in records if record["sample_id"] in mixed_ids
        ],
    }
    for filename, subset_records in manifest_sets.items():
        write_csv(
            manifests_dir / filename,
            MANIFEST_HEADERS,
            manifest_rows(subset_records, manifests_dir, dataset_dir),
        )

    summary = {
        "schema_version": 1,
        "index_script_version": SCRIPT_VERSION,
        "created_utc": utc_now(),
        "dataset_repository": "https://huggingface.co/datasets/opendatalab/OmniDocBench",
        "dataset_commit": commit,
        "seed": args.seed,
        "source_directory": str(dataset_dir),
        "annotation_file": "OmniDocBench.json",
        "annotation_sha256": inventory_hashes["OmniDocBench.json"][0],
        "source_file_count": len(inventory_rows),
        "source_size_bytes": sum(row["size_bytes"] for row in inventory_rows),
        "sample_count": len(records),
        "hard_sample_count": len(hard_records),
        "mixed_sample_count": len(mixed_ids),
        "original_pdf_directory_present": (dataset_dir / "ori_pdfs").is_dir(),
        "distributions": {
            "data_source": counter_dict([row["data_source"] for row in records]),
            "language": counter_dict([row["language"] for row in records]),
            "layout": counter_dict([row["layout"] for row in records]),
            "subset": counter_dict([row["subset"] for row in records]),
            "special_issues": counter_dict(
                [
                    issue
                    for row in records
                    for issue in row["special_issues"].split("|")
                    if issue
                ]
            ),
        },
        "manifests": {},
    }
    for filename in manifest_sets:
        manifest_path = manifests_dir / filename
        summary["manifests"][filename] = {
            "path": str(manifest_path),
            "sha256": sha256_file(manifest_path),
            "rows": len(manifest_sets[filename]),
        }

    summary_path = index_dir / "dataset_summary.json"
    summary_path.write_text(
        json.dumps(summary, ensure_ascii=False, indent=2),
        encoding="utf-8",
    )
    (index_dir / "DATASET_COMMIT").write_text(commit + "\n", encoding="utf-8")
    with (index_dir / "SHA256SUMS").open("w", encoding="utf-8") as handle:
        for row in inventory_rows:
            handle.write(f"{row['sha256']}  {row['relative_path']}\n")

    markdown = [
        "# OmniDocBench 本地数据目录",
        "",
        f"- Commit：`{commit}`",
        f"- 原始文件：{len(inventory_rows):,}",
        f"- 标注样本：{len(records):,}",
        f"- 困难样本：{len(hard_records):,}",
        f"- 固定快速集：{len(mixed_ids):,}",
        f"- 原始 PDF 目录：{'存在' if summary['original_pdf_directory_present'] else '不存在'}",
        f"- OmniDocBench.json SHA256：`{summary['annotation_sha256']}`",
        "",
        "## 索引入口",
        "",
        "- `sample_index.csv`：sample_id 到原始图片、哈希和标注属性。",
        "- `file_inventory.csv`：所有非 Git 原始文件的大小和 SHA256。",
        "- `preview.html`：可视化抽样预览，卡片 sample_id 与 CSV 一致。",
        "- `SHA256SUMS`：原始数据完整性清单。",
        "- `dataset_summary.json`：数据分布和 manifest 哈希。",
        "",
        "## 子集",
        "",
        "| 子集 | 样本数 |",
        "|---|---:|",
    ]
    for filename, values in summary["manifests"].items():
        markdown.append(f"| {filename} | {values['rows']:,} |")
    markdown.extend(
        [
            "",
            "> 当前锁定 commit 未包含 `ori_pdfs` 目录。后续 PDF 压力集必须由",
            "> `sample_index.csv` 中的原始图片派生，并另存页面映射和 PDF SHA256。",
            "",
        ]
    )
    (index_dir / "README.md").write_text("\n".join(markdown), encoding="utf-8")
    build_preview(index_dir / "preview.html", records, dataset_dir, args.seed)

    generated_files = sorted(
        path
        for path in index_dir.iterdir()
        if path.is_file() and path.name != "index_manifest.json"
    )
    index_manifest = {
        "schema_version": 1,
        "created_utc": utc_now(),
        "dataset_commit": commit,
        "files": [
            {
                "path": path.name,
                "size_bytes": path.stat().st_size,
                "sha256": sha256_file(path),
            }
            for path in generated_files
        ],
    }
    (index_dir / "index_manifest.json").write_text(
        json.dumps(index_manifest, ensure_ascii=False, indent=2),
        encoding="utf-8",
    )

    print(index_dir / "README.md")
    print(index_dir / "preview.html")
    print(index_dir / "sample_index.csv")
    print(summary_path)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())

