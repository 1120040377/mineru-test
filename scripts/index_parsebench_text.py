#!/usr/bin/env python3
"""Index ParseBench text PDFs and classify their text-layer characteristics."""

from __future__ import annotations

import argparse
import csv
import hashlib
import json
import logging
import os
import random
import re
import subprocess
import sys
from collections import Counter, defaultdict
from datetime import datetime, timezone
from pathlib import Path
from typing import Iterable

from pypdf import PdfReader


SCRIPT_VERSION = "1.0"
DEFAULT_COMMIT = "2805a1d940f95a203e0ae4b88be9934f7765b3fc"
DEFAULT_SEED = 20260724
MIN_NATIVE_TEXT_CHARS = 40

logging.getLogger("pypdf").setLevel(logging.ERROR)


def parse_args() -> argparse.Namespace:
    parser = argparse.ArgumentParser(
        description="Create a traceable native-text PDF index from ParseBench."
    )
    parser.add_argument(
        "--dataset-dir",
        type=Path,
        default=Path("datasets/source/ParseBench-2805a1d940f9"),
    )
    parser.add_argument(
        "--output-dir",
        type=Path,
        default=Path("datasets/index/parsebench-2805a1d940f9"),
    )
    parser.add_argument(
        "--manifest-dir",
        type=Path,
        default=Path("manifests"),
    )
    parser.add_argument("--dataset-commit", default=DEFAULT_COMMIT)
    parser.add_argument("--seed", type=int, default=DEFAULT_SEED)
    parser.add_argument("--balanced-size", type=int, default=300)
    return parser.parse_args()


def sha256_file(path: Path, chunk_size: int = 1024 * 1024) -> str:
    digest = hashlib.sha256()
    with open(native_path(path), "rb") as handle:
        for chunk in iter(lambda: handle.read(chunk_size), b""):
            digest.update(chunk)
    return digest.hexdigest()


def native_path(path: Path) -> str:
    """Return a Windows extended-length path when the normal path is too long."""
    resolved = str(path.resolve())
    if os.name == "nt" and not resolved.startswith("\\\\?\\"):
        return "\\\\?\\" + resolved
    return resolved


def write_csv(
    path: Path,
    fieldnames: list[str],
    rows: Iterable[dict[str, object]],
) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    with path.open("w", encoding="utf-8-sig", newline="") as handle:
        writer = csv.DictWriter(handle, fieldnames=fieldnames, extrasaction="ignore")
        writer.writeheader()
        writer.writerows(rows)


def load_rules(paths: list[Path]) -> dict[str, dict[str, object]]:
    documents: dict[str, dict[str, object]] = {}
    for path in paths:
        with path.open("r", encoding="utf-8") as handle:
            for line_number, line in enumerate(handle, start=1):
                if not line.strip():
                    continue
                try:
                    row = json.loads(line)
                except json.JSONDecodeError as exc:
                    raise ValueError(f"{path}:{line_number}: {exc}") from exc
                relpath = str(row["pdf"]).replace("\\", "/")
                entry = documents.setdefault(
                    relpath,
                    {
                        "rule_count": 0,
                        "content_rule_count": 0,
                        "formatting_rule_count": 0,
                        "tags": set(),
                    },
                )
                entry["rule_count"] = int(entry["rule_count"]) + 1
                if row.get("category") == "text_content":
                    entry["content_rule_count"] = int(entry["content_rule_count"]) + 1
                if row.get("category") == "text_formatting":
                    entry["formatting_rule_count"] = (
                        int(entry["formatting_rule_count"]) + 1
                    )
                entry["tags"].update(str(item) for item in row.get("tags") or [])
    return documents


def git_lfs_oids(dataset_dir: Path) -> dict[str, str]:
    result = subprocess.run(
        [
            "git",
            "-C",
            str(dataset_dir),
            "lfs",
            "ls-files",
            "-l",
            "--include=docs/text/**",
        ],
        check=True,
        capture_output=True,
        text=True,
        encoding="utf-8",
        errors="replace",
    )
    oids: dict[str, str] = {}
    pattern = re.compile(r"^([0-9a-f]{64})\s+[-*]\s+(.+)$")
    for line in result.stdout.splitlines():
        match = pattern.match(line.strip())
        if match:
            oids[match.group(2).replace("\\", "/")] = match.group(1)
    return oids


def dereference(value):
    return value.get_object() if hasattr(value, "get_object") else value


def resource_counts(page) -> tuple[int, int]:
    resources = dereference(page.get("/Resources") or {})
    fonts = dereference(resources.get("/Font") or {})
    xobjects = dereference(resources.get("/XObject") or {})
    font_count = len(fonts)
    image_count = 0
    for value in xobjects.values():
        try:
            obj = dereference(value)
            if obj.get("/Subtype") == "/Image":
                image_count += 1
        except Exception:
            continue
    return font_count, image_count


def inspect_pdf(path: Path) -> dict[str, object]:
    result: dict[str, object] = {
        "pdf_valid": False,
        "encrypted": False,
        "page_count": 0,
        "pages_with_text": 0,
        "extracted_text_chars": 0,
        "font_resource_count": 0,
        "image_xobject_count": 0,
        "read_error": "",
    }
    try:
        with open(native_path(path), "rb") as handle:
            if not handle.read(5).startswith(b"%PDF"):
                raise ValueError("missing PDF header")
            handle.seek(0)
            reader = PdfReader(handle, strict=False)
            result["encrypted"] = bool(reader.is_encrypted)
            if reader.is_encrypted:
                try:
                    reader.decrypt("")
                except Exception:
                    pass
            result["page_count"] = len(reader.pages)
            for page in reader.pages:
                font_count, image_count = resource_counts(page)
                result["font_resource_count"] = (
                    int(result["font_resource_count"]) + font_count
                )
                result["image_xobject_count"] = (
                    int(result["image_xobject_count"]) + image_count
                )
                try:
                    text = page.extract_text() or ""
                except Exception:
                    text = ""
                meaningful = re.sub(r"\s+", "", text)
                text_chars = len(meaningful)
                result["extracted_text_chars"] = (
                    int(result["extracted_text_chars"]) + text_chars
                )
                if text_chars >= 10:
                    result["pages_with_text"] = int(result["pages_with_text"]) + 1
        result["pdf_valid"] = True
    except Exception as exc:
        result["read_error"] = f"{type(exc).__name__}: {exc}"
    return result


def primary_tag(relpath: str, tags: set[str]) -> str:
    filename = Path(relpath).name
    match = re.match(r"text_([^_]+)__", filename)
    if match:
        return match.group(1)
    for candidate in (
        "simple",
        "multicolumns",
        "multilang",
        "dense",
        "sparse",
        "misc",
        "ocr",
        "handwritting",
        "handwriting",
    ):
        if candidate in tags:
            return candidate
    return "other"


def classify_pdf(info: dict[str, object], tags: set[str], main_tag: str) -> str:
    declared_scan = bool(
        {"ocr", "handwritting", "handwriting"}.intersection(tags | {main_tag})
    )
    has_text_layer = (
        bool(info["pdf_valid"])
        and int(info["extracted_text_chars"]) >= MIN_NATIVE_TEXT_CHARS
        and int(info["pages_with_text"]) > 0
        and int(info["font_resource_count"]) > 0
    )
    if declared_scan:
        return "declared_scan_or_handwriting"
    if has_text_layer:
        return "native_text"
    if bool(info["pdf_valid"]):
        return "no_or_insufficient_text_layer"
    return "invalid_or_unreadable"


def balanced_sample(
    rows: list[dict[str, object]],
    size: int,
    seed: int,
) -> list[dict[str, object]]:
    grouped: dict[str, list[dict[str, object]]] = defaultdict(list)
    for row in rows:
        grouped[str(row["primary_tag"])].append(row)
    rng = random.Random(seed)
    for values in grouped.values():
        values.sort(key=lambda item: str(item["sample_id"]))
        rng.shuffle(values)
    selected: list[dict[str, object]] = []
    active = sorted(grouped)
    target = min(size, len(rows))
    while active and len(selected) < target:
        remaining = []
        for name in active:
            if grouped[name] and len(selected) < target:
                selected.append(grouped[name].pop())
            if grouped[name]:
                remaining.append(name)
        active = remaining
    return selected


INDEX_FIELDS = [
    "sample_id",
    "source_relpath",
    "source_sha256",
    "storage_kind",
    "git_lfs_oid_sha256",
    "lfs_hash_match",
    "dataset_commit",
    "file_bytes",
    "primary_tag",
    "tags",
    "classification",
    "pdf_valid",
    "encrypted",
    "page_count",
    "pages_with_text",
    "extracted_text_chars",
    "font_resource_count",
    "image_xobject_count",
    "rule_count",
    "content_rule_count",
    "formatting_rule_count",
    "read_error",
]

MANIFEST_FIELDS = [
    "case_id",
    "path",
    "category",
    "pages",
    "sample_id",
    "source_relpath",
    "source_sha256",
    "dataset_commit",
    "official_sample_id",
]


def manifest_row(row: dict[str, object]) -> dict[str, object]:
    return {
        "case_id": row["sample_id"],
        "path": row["source_relpath"],
        "category": f"parsebench-native-{row['primary_tag']}",
        "pages": row["page_count"],
        "sample_id": row["sample_id"],
        "source_relpath": row["source_relpath"],
        "source_sha256": row["source_sha256"],
        "dataset_commit": row["dataset_commit"],
        "official_sample_id": Path(str(row["source_relpath"])).stem,
    }


def main() -> int:
    args = parse_args()
    workspace = Path.cwd().resolve()
    dataset_dir = args.dataset_dir.resolve()
    output_dir = args.output_dir.resolve()
    manifest_dir = args.manifest_dir.resolve()
    output_dir.mkdir(parents=True, exist_ok=True)

    rule_paths = [
        dataset_dir / "text_content.jsonl",
        dataset_dir / "text_formatting.jsonl",
    ]
    documents = load_rules(rule_paths)
    lfs_oids = git_lfs_oids(dataset_dir)
    pdf_paths = sorted((dataset_dir / "docs" / "text").glob("*.pdf"))
    if not pdf_paths:
        raise ValueError(f"no PDFs found under {dataset_dir / 'docs' / 'text'}")

    rows: list[dict[str, object]] = []
    for index, path in enumerate(pdf_paths, start=1):
        source_relpath = path.relative_to(workspace).as_posix()
        dataset_relpath = path.relative_to(dataset_dir).as_posix()
        sha256 = sha256_file(path)
        lfs_oid = lfs_oids.get(dataset_relpath, "")
        rules = documents.get(
            dataset_relpath,
            {
                "rule_count": 0,
                "content_rule_count": 0,
                "formatting_rule_count": 0,
                "tags": set(),
            },
        )
        tags = set(rules["tags"])
        main_tag = primary_tag(dataset_relpath, tags)
        info = inspect_pdf(path)
        classification = classify_pdf(info, tags, main_tag)
        rows.append(
            {
                "sample_id": f"pb-{sha256[:16]}",
                "source_relpath": source_relpath,
                "source_sha256": sha256,
                "storage_kind": "git-lfs" if lfs_oid else "git-blob",
                "git_lfs_oid_sha256": lfs_oid,
                "lfs_hash_match": (lfs_oid == sha256) if lfs_oid else "",
                "dataset_commit": args.dataset_commit,
                "file_bytes": os.stat(native_path(path)).st_size,
                "primary_tag": main_tag,
                "tags": "|".join(sorted(tags)),
                "classification": classification,
                **info,
                "rule_count": rules["rule_count"],
                "content_rule_count": rules["content_rule_count"],
                "formatting_rule_count": rules["formatting_rule_count"],
            }
        )
        if index % 50 == 0 or index == len(pdf_paths):
            print(f"inspected PDFs: {index}/{len(pdf_paths)}", flush=True)

    if len({row["sample_id"] for row in rows}) != len(rows):
        raise ValueError("sample_id collision detected")

    index_path = output_dir / "pdf_index.csv"
    write_csv(index_path, INDEX_FIELDS, rows)
    native_rows = [row for row in rows if row["classification"] == "native_text"]
    native_rows.sort(key=lambda item: str(item["sample_id"]))
    balanced_rows = balanced_sample(native_rows, args.balanced_size, args.seed)

    full_manifest_path = manifest_dir / "public-native-text-full.csv"
    balanced_manifest_path = manifest_dir / "public-native-text-balanced.csv"
    write_csv(
        full_manifest_path,
        MANIFEST_FIELDS,
        (manifest_row(row) for row in native_rows),
    )
    write_csv(
        balanced_manifest_path,
        MANIFEST_FIELDS,
        (manifest_row(row) for row in balanced_rows),
    )

    classification_counts = Counter(str(row["classification"]) for row in rows)
    tag_counts = Counter(str(row["primary_tag"]) for row in rows)
    native_tag_counts = Counter(str(row["primary_tag"]) for row in native_rows)
    summary = {
        "schema_version": 1,
        "script_version": SCRIPT_VERSION,
        "created_at_utc": datetime.now(timezone.utc).isoformat(),
        "dataset": "llamaindex/ParseBench",
        "dataset_commit": args.dataset_commit,
        "license_declared_by_dataset": "apache-2.0",
        "dataset_dir": dataset_dir.relative_to(workspace).as_posix(),
        "source_pdf_count": len(rows),
        "source_pdf_bytes": sum(int(row["file_bytes"]) for row in rows),
        "classification_counts": dict(sorted(classification_counts.items())),
        "primary_tag_counts": dict(sorted(tag_counts.items())),
        "native_text_tag_counts": dict(sorted(native_tag_counts.items())),
        "native_text_criteria": {
            "minimum_extracted_non_whitespace_chars": MIN_NATIVE_TEXT_CHARS,
            "minimum_pages_with_text": 1,
            "minimum_font_resource_count": 1,
            "excluded_declared_tags": ["ocr", "handwriting", "handwritting"],
        },
        "git_lfs": {
            "tracked_pdf_count": sum(
                row["storage_kind"] == "git-lfs" for row in rows
            ),
            "matched_pdf_count": sum(row["lfs_hash_match"] is True for row in rows),
            "mismatched_pdf_count": sum(
                row["lfs_hash_match"] is False for row in rows
            ),
            "regular_git_blob_pdf_count": sum(
                row["storage_kind"] == "git-blob" for row in rows
            ),
        },
        "rule_files": {
            path.relative_to(workspace).as_posix(): sha256_file(path)
            for path in rule_paths
        },
        "generated_files": {
            index_path.relative_to(workspace).as_posix(): sha256_file(index_path),
            full_manifest_path.relative_to(workspace).as_posix(): sha256_file(
                full_manifest_path
            ),
            balanced_manifest_path.relative_to(workspace).as_posix(): sha256_file(
                balanced_manifest_path
            ),
        },
        "balanced_manifest_seed": args.seed,
        "balanced_manifest_size": len(balanced_rows),
    }
    summary_path = output_dir / "dataset_summary.json"
    summary_path.write_text(
        json.dumps(summary, ensure_ascii=False, indent=2) + "\n",
        encoding="utf-8",
    )
    (output_dir / "DATASET_COMMIT").write_text(
        args.dataset_commit + "\n",
        encoding="ascii",
    )
    print(json.dumps(summary, ensure_ascii=False), flush=True)
    return 0


if __name__ == "__main__":
    try:
        raise SystemExit(main())
    except Exception as exc:
        print(f"ERROR: {type(exc).__name__}: {exc}", file=sys.stderr)
        raise
