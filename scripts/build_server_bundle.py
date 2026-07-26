#!/usr/bin/env python3
"""Build and verify a transfer-friendly MinerU benchmark bundle.

The archive keeps source files byte-for-byte intact. Large, reproducible raster
PDFs and long-document pairs are intentionally rebuilt after upload.
"""

from __future__ import annotations

import argparse
import csv
import hashlib
import io
import json
import shutil
import sys
import zipfile
from dataclasses import dataclass
from pathlib import Path
from typing import Iterable


SCRIPT_VERSION = "1.0"
ARCHIVE_ROOT = "mineru-bench-slim"
DEFAULT_MAX_BYTES = 500_000_000
FIXED_ZIP_TIME = (2026, 7, 24, 0, 0, 0)


@dataclass(frozen=True)
class Payload:
    path: str
    size: int
    sha256: str
    source: Path | None = None
    content: bytes | None = None


def parse_args() -> argparse.Namespace:
    parser = argparse.ArgumentParser(
        description="Build a verified sub-500 MB MinerU server transfer archive."
    )
    parser.add_argument(
        "--output",
        type=Path,
        default=Path("packages/mineru-bench-slim.zip"),
    )
    parser.add_argument("--max-bytes", type=int, default=DEFAULT_MAX_BYTES)
    parser.add_argument("--overwrite", action="store_true")
    return parser.parse_args()


def sha256_file(path: Path, chunk_size: int = 1024 * 1024) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as handle:
        for block in iter(lambda: handle.read(chunk_size), b""):
            digest.update(block)
    return digest.hexdigest()


def sha256_bytes(content: bytes) -> str:
    return hashlib.sha256(content).hexdigest()


def read_csv(path: Path) -> list[dict[str, str]]:
    with path.open("r", encoding="utf-8-sig", newline="") as handle:
        return list(csv.DictReader(handle))


def csv_bytes(fieldnames: list[str], rows: Iterable[dict[str, str]]) -> bytes:
    output = io.StringIO(newline="")
    writer = csv.DictWriter(output, fieldnames=fieldnames, extrasaction="ignore")
    writer.writeheader()
    writer.writerows(rows)
    return ("\ufeff" + output.getvalue()).encode("utf-8")


def json_bytes(payload: object) -> bytes:
    return (json.dumps(payload, ensure_ascii=False, indent=2) + "\n").encode("utf-8")


def relative_posix(path: Path, workspace: Path) -> str:
    return path.resolve().relative_to(workspace).as_posix()


def payload_from_file(path: Path, arc_path: str) -> Payload:
    return Payload(
        path=arc_path,
        size=path.stat().st_size,
        sha256=sha256_file(path),
        source=path,
    )


def payload_from_bytes(content: bytes, arc_path: str) -> Payload:
    return Payload(
        path=arc_path,
        size=len(content),
        sha256=sha256_bytes(content),
        content=content,
    )


def add_payload(payloads: dict[str, Payload], payload: Payload) -> None:
    if payload.path in payloads:
        raise ValueError(f"duplicate archive path: {payload.path}")
    payloads[payload.path] = payload


def zip_info(path: str) -> zipfile.ZipInfo:
    info = zipfile.ZipInfo(f"{ARCHIVE_ROOT}/{path}", FIXED_ZIP_TIME)
    info.compress_type = zipfile.ZIP_DEFLATED
    info.external_attr = 0o100644 << 16
    info.create_system = 3
    return info


def write_payload(archive: zipfile.ZipFile, payload: Payload) -> None:
    with archive.open(zip_info(payload.path), "w", force_zip64=True) as target:
        if payload.source is not None:
            with payload.source.open("rb") as source:
                shutil.copyfileobj(source, target, length=1024 * 1024)
        elif payload.content is not None:
            target.write(payload.content)
        else:
            raise ValueError(f"payload has no content: {payload.path}")


def verify_archive(
    output_path: Path,
    expected: dict[str, Payload],
    checksum_payload: Payload,
) -> None:
    expected_all = dict(expected)
    expected_all[checksum_payload.path] = checksum_payload
    with zipfile.ZipFile(output_path, "r") as archive:
        actual_names = set(archive.namelist())
        expected_names = {
            f"{ARCHIVE_ROOT}/{path}" for path in expected_all
        }
        if actual_names != expected_names:
            missing = sorted(expected_names - actual_names)
            extra = sorted(actual_names - expected_names)
            raise ValueError(f"archive entry mismatch; missing={missing}, extra={extra}")
        for index, payload in enumerate(expected_all.values(), start=1):
            digest = hashlib.sha256()
            size = 0
            with archive.open(f"{ARCHIVE_ROOT}/{payload.path}", "r") as handle:
                for block in iter(lambda: handle.read(1024 * 1024), b""):
                    digest.update(block)
                    size += len(block)
            if size != payload.size or digest.hexdigest() != payload.sha256:
                raise ValueError(f"archive verification failed: {payload.path}")
            if index % 100 == 0:
                print(f"verified archive entries: {index}/{len(expected_all)}", flush=True)


def main() -> int:
    args = parse_args()
    workspace = Path.cwd().resolve()
    output_path = args.output.resolve()
    if workspace != output_path.parent and workspace not in output_path.parents:
        raise ValueError(f"output must stay inside workspace: {output_path}")
    if output_path.exists() and not args.overwrite:
        raise FileExistsError(f"{output_path} exists; pass --overwrite to replace it")
    if args.max_bytes <= 0:
        raise ValueError("--max-bytes must be positive")

    quality_manifest_path = workspace / "manifests/public-quality-hard.csv"
    omni_index_path = workspace / "datasets/index/aa1ee96d106d/sample_index.csv"
    omni_json_path = (
        workspace
        / "datasets/source/OmniDocBench-aa1ee96d106d/OmniDocBench.json"
    )
    native_manifest_path = workspace / "manifests/public-native-text-balanced.csv"
    parse_index_path = (
        workspace / "datasets/index/parsebench-2805a1d940f9/pdf_index.csv"
    )

    quality_rows = read_csv(quality_manifest_path)
    omni_rows = read_csv(omni_index_path)
    omni_by_id = {row["sample_id"]: row for row in omni_rows}
    selected_omni_rows = [omni_by_id[row["sample_id"]] for row in quality_rows]
    if len(selected_omni_rows) != 296:
        raise ValueError(
            f"quality-hard must contain 296 unique pages, got {len(selected_omni_rows)}"
        )
    if len({row["sample_id"] for row in selected_omni_rows}) != 296:
        raise ValueError("quality-hard contains duplicate sample_id values")

    omni_annotations = json.loads(omni_json_path.read_text(encoding="utf-8"))
    selected_dataset_rows = {int(row["dataset_row"]) for row in selected_omni_rows}
    selected_annotations = [
        annotation
        for dataset_row, annotation in enumerate(omni_annotations)
        if dataset_row in selected_dataset_rows
    ]
    if len(selected_annotations) != len(selected_omni_rows):
        raise ValueError("filtered OmniDocBench annotations do not match selected pages")

    native_rows = read_csv(native_manifest_path)
    parse_rows = read_csv(parse_index_path)
    parse_by_id = {row["sample_id"]: row for row in parse_rows}
    selected_parse_rows = [parse_by_id[row["sample_id"]] for row in native_rows]
    if len(selected_parse_rows) != 300:
        raise ValueError(
            f"matched native selection must contain 300 PDFs, got {len(selected_parse_rows)}"
        )
    if len({row["sample_id"] for row in selected_parse_rows}) != 300:
        raise ValueError("matched native selection contains duplicate sample_id values")

    payloads: dict[str, Payload] = {}

    small_roots = [
        workspace / "configs",
        workspace / "docs",
        workspace / "scripts",
        workspace / "tests",
    ]
    for root in small_roots:
        for path in sorted(root.rglob("*")):
            if not path.is_file() or "__pycache__" in path.parts:
                continue
            add_payload(
                payloads,
                payload_from_file(path, relative_posix(path, workspace)),
            )
    for path in [
        workspace / "README.md",
        workspace / "datasets/README.md",
        workspace / "reports/README.md",
        workspace / "reports/conclusion-index.csv",
        quality_manifest_path,
        native_manifest_path,
        workspace / "manifests/public-matched-native.csv",
        workspace / "manifests/manifest.example.csv",
    ]:
        add_payload(payloads, payload_from_file(path, relative_posix(path, workspace)))

    for row in selected_omni_rows:
        source_path = (
            workspace
            / "datasets/source/OmniDocBench-aa1ee96d106d"
            / row["source_relpath"]
        )
        actual_sha256 = sha256_file(source_path)
        if actual_sha256 != row["source_sha256"]:
            raise ValueError(f"OmniDocBench hash mismatch: {source_path}")
        add_payload(
            payloads,
            Payload(
                path=relative_posix(source_path, workspace),
                size=source_path.stat().st_size,
                sha256=actual_sha256,
                source=source_path,
            ),
        )

    for row in selected_parse_rows:
        source_path = workspace / row["source_relpath"]
        actual_sha256 = sha256_file(source_path)
        if actual_sha256 != row["source_sha256"]:
            raise ValueError(f"ParseBench hash mismatch: {source_path}")
        add_payload(
            payloads,
            Payload(
                path=relative_posix(source_path, workspace),
                size=source_path.stat().st_size,
                sha256=actual_sha256,
                source=source_path,
            ),
        )

    for path in [
        workspace / "datasets/source/OmniDocBench-aa1ee96d106d/README.md",
        workspace / "datasets/source/OmniDocBench-aa1ee96d106d/README_ZH.md",
        workspace / "datasets/source/OmniDocBench-aa1ee96d106d/.gitattributes",
        workspace / "datasets/source/ParseBench-2805a1d940f9/README.md",
        workspace / "datasets/source/ParseBench-2805a1d940f9/.gitattributes",
        workspace / "datasets/index/aa1ee96d106d/DATASET_COMMIT",
        workspace / "datasets/index/parsebench-2805a1d940f9/DATASET_COMMIT",
    ]:
        add_payload(payloads, payload_from_file(path, relative_posix(path, workspace)))

    omni_index_fields = list(selected_omni_rows[0])
    parse_index_fields = list(selected_parse_rows[0])
    add_payload(
        payloads,
        payload_from_bytes(
            csv_bytes(omni_index_fields, selected_omni_rows),
            "datasets/index/aa1ee96d106d/sample_index.csv",
        ),
    )
    add_payload(
        payloads,
        payload_from_bytes(
            csv_bytes(parse_index_fields, selected_parse_rows),
            "datasets/index/parsebench-2805a1d940f9/pdf_index.csv",
        ),
    )
    add_payload(
        payloads,
        payload_from_bytes(
            json_bytes(selected_annotations),
            "datasets/source/OmniDocBench-aa1ee96d106d/OmniDocBench.json",
        ),
    )

    source_bytes = sum(payload.size for payload in payloads.values())
    summary = {
        "bundle_format_version": 1,
        "builder_version": SCRIPT_VERSION,
        "archive_root": ARCHIVE_ROOT,
        "purpose": "MinerU hardware benchmarking and parameter tuning",
        "transfer_strategy": (
            "Keep selected source files byte-identical; rebuild raster and long PDFs "
            "on the server."
        ),
        "scope": {
            "omnidocbench_quality_hard_pages": len(selected_omni_rows),
            "parsebench_matched_native_pdfs": len(selected_parse_rows),
            "omnidocbench_commit": selected_omni_rows[0]["dataset_commit"],
            "parsebench_commit": selected_parse_rows[0]["dataset_commit"],
            "uncompressed_payload_bytes_before_metadata": source_bytes,
        },
        "excluded_reproducible_or_large_items": [
            "OmniDocBench pages outside quality-hard",
            "prebuilt raster-only PDFs",
            "prebuilt 50/200-page matched long PDFs",
            "OmniDocBench full-set and 500-page stress inputs",
            "model weights and MinerU environment",
        ],
        "quality_boundary": (
            "This bundle supports fixed quality-hard regression, not a final "
            "quality-full score over all 1,651 OmniDocBench pages."
        ),
        "server_entrypoint": "docs/server-bundle-guide.md",
    }
    add_payload(
        payloads,
        payload_from_bytes(json_bytes(summary), "bundle_summary.json"),
    )

    inventory_output = io.StringIO(newline="")
    inventory_writer = csv.writer(inventory_output)
    inventory_writer.writerow(["path", "bytes", "sha256"])
    for payload in sorted(payloads.values(), key=lambda item: item.path):
        inventory_writer.writerow([payload.path, payload.size, payload.sha256])
    add_payload(
        payloads,
        payload_from_bytes(
            ("\ufeff" + inventory_output.getvalue()).encode("utf-8"),
            "bundle_inventory.csv",
        ),
    )

    checksum_text = "".join(
        f"{payload.sha256}  {payload.path}\n"
        for payload in sorted(payloads.values(), key=lambda item: item.path)
    ).encode("utf-8")
    checksum_payload = payload_from_bytes(checksum_text, "BUNDLE_SHA256SUMS")

    output_path.parent.mkdir(parents=True, exist_ok=True)
    if output_path.exists():
        output_path.unlink()
    print(
        f"building {output_path.name}: {len(payloads) + 1} entries, "
        f"{sum(p.size for p in payloads.values()) / 1024 / 1024:.1f} MiB raw",
        flush=True,
    )
    with zipfile.ZipFile(
        output_path,
        mode="w",
        compression=zipfile.ZIP_DEFLATED,
        compresslevel=6,
        allowZip64=True,
    ) as archive:
        for index, payload in enumerate(
            sorted(payloads.values(), key=lambda item: item.path),
            start=1,
        ):
            write_payload(archive, payload)
            if index % 100 == 0:
                print(f"archived entries: {index}/{len(payloads) + 1}", flush=True)
        write_payload(archive, checksum_payload)

    archive_bytes = output_path.stat().st_size
    if archive_bytes > args.max_bytes:
        output_path.unlink()
        raise ValueError(
            f"archive exceeded limit: {archive_bytes} > {args.max_bytes} bytes"
        )

    print("verifying every archived entry...", flush=True)
    verify_archive(output_path, payloads, checksum_payload)
    archive_sha256 = sha256_file(output_path)
    sidecar_path = output_path.with_suffix(output_path.suffix + ".sha256")
    sidecar_path.write_bytes(
        f"{archive_sha256}  {output_path.name}\n".encode("ascii"),
    )
    print(
        json.dumps(
            {
                "archive": relative_posix(output_path, workspace),
                "archive_bytes": archive_bytes,
                "archive_mib": round(archive_bytes / 1024 / 1024, 1),
                "max_bytes": args.max_bytes,
                "sha256": archive_sha256,
                "sidecar": relative_posix(sidecar_path, workspace),
                "entries_verified": len(payloads) + 1,
            },
            ensure_ascii=False,
        ),
        flush=True,
    )
    return 0


if __name__ == "__main__":
    try:
        raise SystemExit(main())
    except Exception as exc:
        print(f"error: {exc}", file=sys.stderr)
        raise
