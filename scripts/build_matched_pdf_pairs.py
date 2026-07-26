#!/usr/bin/env python3
"""Create content-matched native-text and raster-only PDF benchmark pairs."""

from __future__ import annotations

import argparse
import csv
import hashlib
import io
import json
import os
import re
import shutil
import sys
from collections import Counter
from datetime import datetime, timezone
from pathlib import Path
from typing import Iterable

import fitz
from pypdf import PdfReader, PdfWriter


SCRIPT_VERSION = "1.0"
DEFAULT_COMMIT = "2805a1d940f95a203e0ae4b88be9934f7765b3fc"
DEFAULT_DPI = 200


def parse_args() -> argparse.Namespace:
    parser = argparse.ArgumentParser(
        description=(
            "Rasterize native PDFs and keep one-to-one provenance for fair "
            "native-text versus OCR performance comparisons."
        )
    )
    parser.add_argument(
        "--native-manifest",
        type=Path,
        default=Path("manifests/public-native-text-balanced.csv"),
    )
    parser.add_argument(
        "--native-index",
        type=Path,
        default=Path("datasets/index/parsebench-2805a1d940f9/pdf_index.csv"),
    )
    parser.add_argument(
        "--output-dir",
        type=Path,
        default=Path("datasets/derived/parsebench-2805a1d940f9"),
    )
    parser.add_argument(
        "--manifest-dir",
        type=Path,
        default=Path("manifests"),
    )
    parser.add_argument("--dataset-commit", default=DEFAULT_COMMIT)
    parser.add_argument("--dpi", type=int, default=DEFAULT_DPI)
    parser.add_argument(
        "--bundle-pages",
        type=int,
        nargs="*",
        default=[50, 200],
    )
    parser.add_argument("--overwrite", action="store_true")
    return parser.parse_args()


def native_path(path: Path) -> str:
    resolved = str(path.resolve())
    if os.name == "nt" and not resolved.startswith("\\\\?\\"):
        return "\\\\?\\" + resolved
    return resolved


def read_bytes(path: Path) -> bytes:
    with open(native_path(path), "rb") as handle:
        return handle.read()


def sha256_file(path: Path, chunk_size: int = 1024 * 1024) -> str:
    digest = hashlib.sha256()
    with open(native_path(path), "rb") as handle:
        for chunk in iter(lambda: handle.read(chunk_size), b""):
            digest.update(chunk)
    return digest.hexdigest()


def read_csv(path: Path) -> list[dict[str, str]]:
    with path.open("r", encoding="utf-8-sig", newline="") as handle:
        return list(csv.DictReader(handle))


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


def meaningful_text_chars(pdf_path: Path) -> int:
    reader = PdfReader(io.BytesIO(read_bytes(pdf_path)), strict=False)
    total = 0
    for page in reader.pages:
        try:
            total += len(re.sub(r"\s+", "", page.extract_text() or ""))
        except Exception:
            continue
    return total


def page_count(pdf_path: Path) -> int:
    return len(PdfReader(io.BytesIO(read_bytes(pdf_path)), strict=False).pages)


def rasterize_pdf(source_path: Path, output_path: Path, dpi: int) -> int:
    output_path.parent.mkdir(parents=True, exist_ok=True)
    with fitz.open(stream=read_bytes(source_path), filetype="pdf") as source:
        with fitz.open() as output:
            for source_page in source:
                pixmap = source_page.get_pixmap(
                    dpi=dpi,
                    colorspace=fitz.csRGB,
                    alpha=False,
                )
                target_page = output.new_page(
                    width=source_page.rect.width,
                    height=source_page.rect.height,
                )
                target_page.insert_image(
                    target_page.rect,
                    stream=pixmap.tobytes("png"),
                )
            output.save(
                str(output_path),
                garbage=4,
                deflate=True,
                clean=True,
            )
        return len(source)


def relative_posix(path: Path, workspace: Path) -> str:
    return path.resolve().relative_to(workspace).as_posix()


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

PAIR_FIELDS = [
    "pair_id",
    "sample_id",
    "primary_tag",
    "pages",
    "native_relpath",
    "native_sha256",
    "native_bytes",
    "native_text_chars",
    "raster_relpath",
    "raster_sha256",
    "raster_bytes",
    "raster_text_chars",
    "raster_dpi",
    "dataset_commit",
]

BUNDLE_PAGE_FIELDS = [
    "bundle_pair_id",
    "bundle_page_number",
    "sample_id",
    "source_page_number",
    "primary_tag",
    "native_source_relpath",
    "native_source_sha256",
    "raster_source_relpath",
    "raster_source_sha256",
]


def manifest_row(
    case_id: str,
    path: Path,
    workspace: Path,
    category: str,
    pages: int,
    sha256: str,
    dataset_commit: str,
    sample_id: str,
    official_sample_id: str = "",
) -> dict[str, object]:
    relpath = relative_posix(path, workspace)
    return {
        "case_id": case_id,
        "path": relpath,
        "category": category,
        "pages": pages,
        "sample_id": sample_id,
        "source_relpath": relpath,
        "source_sha256": sha256,
        "dataset_commit": dataset_commit,
        "official_sample_id": official_sample_id,
    }


def build_bundle_pair(
    pair_rows: list[dict[str, object]],
    target_pages: int,
    native_path_out: Path,
    raster_path_out: Path,
) -> list[dict[str, object]]:
    native_writer = PdfWriter()
    raster_writer = PdfWriter()
    mapping: list[dict[str, object]] = []
    bundle_page = 0
    for pair in pair_rows:
        native_reader = PdfReader(
            io.BytesIO(read_bytes(Path(str(pair["native_abs_path"])))),
            strict=False,
        )
        raster_reader = PdfReader(
            io.BytesIO(read_bytes(Path(str(pair["raster_abs_path"])))),
            strict=False,
        )
        if len(native_reader.pages) != len(raster_reader.pages):
            raise ValueError(f"page mismatch for {pair['sample_id']}")
        for source_page_index in range(len(native_reader.pages)):
            if bundle_page >= target_pages:
                break
            native_writer.add_page(native_reader.pages[source_page_index])
            raster_writer.add_page(raster_reader.pages[source_page_index])
            bundle_page += 1
            mapping.append(
                {
                    "bundle_page_number": bundle_page,
                    "sample_id": pair["sample_id"],
                    "source_page_number": source_page_index + 1,
                    "primary_tag": pair["primary_tag"],
                    "native_source_relpath": pair["native_relpath"],
                    "native_source_sha256": pair["native_sha256"],
                    "raster_source_relpath": pair["raster_relpath"],
                    "raster_source_sha256": pair["raster_sha256"],
                }
            )
        if bundle_page >= target_pages:
            break
    if bundle_page != target_pages:
        raise ValueError(f"needed {target_pages} pages, collected {bundle_page}")
    native_path_out.parent.mkdir(parents=True, exist_ok=True)
    raster_path_out.parent.mkdir(parents=True, exist_ok=True)
    with native_path_out.open("wb") as handle:
        native_writer.write(handle)
    with raster_path_out.open("wb") as handle:
        raster_writer.write(handle)
    return mapping


def main() -> int:
    args = parse_args()
    workspace = Path.cwd().resolve()
    output_dir = args.output_dir.resolve()
    manifest_dir = args.manifest_dir.resolve()

    if output_dir.exists():
        if not args.overwrite:
            raise FileExistsError(
                f"{output_dir} already exists; pass --overwrite to replace it"
            )
        if output_dir == workspace or workspace not in output_dir.parents:
            raise ValueError(f"unsafe output path: {output_dir}")
        shutil.rmtree(output_dir)
    output_dir.mkdir(parents=True)

    native_manifest_rows = read_csv(args.native_manifest.resolve())
    index_rows = read_csv(args.native_index.resolve())
    index_by_id = {row["sample_id"]: row for row in index_rows}
    if not native_manifest_rows:
        raise ValueError("native manifest is empty")

    pair_rows: list[dict[str, object]] = []
    native_matched_manifest: list[dict[str, object]] = []
    raster_matched_manifest: list[dict[str, object]] = []
    raster_dir = output_dir / f"matched-raster-{args.dpi}dpi"
    for index, native_row in enumerate(native_manifest_rows, start=1):
        sample_id = native_row["sample_id"]
        metadata = index_by_id[sample_id]
        native_pdf = workspace / native_row["path"]
        raster_pdf = raster_dir / f"{sample_id}-raster.pdf"
        source_pages = int(native_row["pages"])
        written_pages = rasterize_pdf(native_pdf, raster_pdf, args.dpi)
        if written_pages != source_pages:
            raise ValueError(
                f"{sample_id}: expected {source_pages} pages, rasterized {written_pages}"
            )
        raster_pages = page_count(raster_pdf)
        raster_chars = meaningful_text_chars(raster_pdf)
        if raster_pages != source_pages or raster_chars != 0:
            raise ValueError(
                f"{sample_id}: raster validation failed "
                f"(pages={raster_pages}, text_chars={raster_chars})"
            )
        native_sha256 = native_row["source_sha256"]
        raster_sha256 = sha256_file(raster_pdf)
        native_relpath = native_row["path"]
        raster_relpath = relative_posix(raster_pdf, workspace)
        pair_id = f"pair-{sample_id}"
        pair = {
            "pair_id": pair_id,
            "sample_id": sample_id,
            "primary_tag": metadata["primary_tag"],
            "pages": source_pages,
            "native_relpath": native_relpath,
            "native_sha256": native_sha256,
            "native_bytes": os.stat(native_path(native_pdf)).st_size,
            "native_text_chars": metadata["extracted_text_chars"],
            "raster_relpath": raster_relpath,
            "raster_sha256": raster_sha256,
            "raster_bytes": raster_pdf.stat().st_size,
            "raster_text_chars": 0,
            "raster_dpi": args.dpi,
            "dataset_commit": args.dataset_commit,
            "native_abs_path": str(native_pdf),
            "raster_abs_path": str(raster_pdf),
        }
        pair_rows.append(pair)
        native_matched_manifest.append(
            {
                **native_row,
                "case_id": f"{pair_id}-native",
                "category": f"matched-native-{metadata['primary_tag']}",
            }
        )
        raster_matched_manifest.append(
            manifest_row(
                case_id=f"{pair_id}-raster",
                path=raster_pdf,
                workspace=workspace,
                category=f"matched-raster-{metadata['primary_tag']}",
                pages=source_pages,
                sha256=raster_sha256,
                dataset_commit=args.dataset_commit,
                sample_id=sample_id,
                official_sample_id=native_row.get("official_sample_id", ""),
            )
        )
        if index % 25 == 0 or index == len(native_manifest_rows):
            print(f"matched raster PDFs: {index}/{len(native_manifest_rows)}", flush=True)

    pair_map_path = output_dir / "matched_pair_map.csv"
    write_csv(pair_map_path, PAIR_FIELDS, pair_rows)
    native_manifest_path = manifest_dir / "public-matched-native.csv"
    raster_manifest_path = manifest_dir / "public-matched-raster.csv"
    write_csv(native_manifest_path, MANIFEST_FIELDS, native_matched_manifest)
    write_csv(raster_manifest_path, MANIFEST_FIELDS, raster_matched_manifest)

    bundle_page_rows: list[dict[str, object]] = []
    native_bundle_manifest: list[dict[str, object]] = []
    raster_bundle_manifest: list[dict[str, object]] = []
    bundle_dir = output_dir / "matched-long"
    for target_pages in sorted(set(args.bundle_pages)):
        bundle_pair_id = f"matched-long-{target_pages}"
        native_bundle = bundle_dir / f"{bundle_pair_id}-native.pdf"
        raster_bundle = bundle_dir / f"{bundle_pair_id}-raster.pdf"
        mapping = build_bundle_pair(
            pair_rows,
            target_pages,
            native_bundle,
            raster_bundle,
        )
        native_chars = meaningful_text_chars(native_bundle)
        raster_chars = meaningful_text_chars(raster_bundle)
        if (
            page_count(native_bundle) != target_pages
            or page_count(raster_bundle) != target_pages
            or native_chars == 0
            or raster_chars != 0
        ):
            raise ValueError(f"{bundle_pair_id}: bundle validation failed")
        native_sha = sha256_file(native_bundle)
        raster_sha = sha256_file(raster_bundle)
        for page_row in mapping:
            page_row["bundle_pair_id"] = bundle_pair_id
        bundle_page_rows.extend(mapping)
        native_bundle_manifest.append(
            manifest_row(
                case_id=f"{bundle_pair_id}-native",
                path=native_bundle,
                workspace=workspace,
                category="matched-long-native",
                pages=target_pages,
                sha256=native_sha,
                dataset_commit=args.dataset_commit,
                sample_id=f"{bundle_pair_id}-native",
            )
        )
        raster_bundle_manifest.append(
            manifest_row(
                case_id=f"{bundle_pair_id}-raster",
                path=raster_bundle,
                workspace=workspace,
                category="matched-long-raster",
                pages=target_pages,
                sha256=raster_sha,
                dataset_commit=args.dataset_commit,
                sample_id=f"{bundle_pair_id}-raster",
            )
        )
        print(
            f"matched long pair: {target_pages} pages "
            f"(native={native_bundle.stat().st_size / 1024 / 1024:.1f} MiB, "
            f"raster={raster_bundle.stat().st_size / 1024 / 1024:.1f} MiB)",
            flush=True,
        )

    bundle_map_path = output_dir / "matched_long_page_map.csv"
    native_bundle_manifest_path = manifest_dir / "public-matched-native-long.csv"
    raster_bundle_manifest_path = manifest_dir / "public-matched-raster-long.csv"
    write_csv(bundle_map_path, BUNDLE_PAGE_FIELDS, bundle_page_rows)
    write_csv(
        native_bundle_manifest_path,
        MANIFEST_FIELDS,
        native_bundle_manifest,
    )
    write_csv(
        raster_bundle_manifest_path,
        MANIFEST_FIELDS,
        raster_bundle_manifest,
    )

    tag_counts = Counter(str(row["primary_tag"]) for row in pair_rows)
    total_raster_bytes = sum(int(row["raster_bytes"]) for row in pair_rows)
    summary = {
        "schema_version": 1,
        "script_version": SCRIPT_VERSION,
        "created_at_utc": datetime.now(timezone.utc).isoformat(),
        "dataset": "llamaindex/ParseBench",
        "dataset_commit": args.dataset_commit,
        "matched_pair_count": len(pair_rows),
        "matched_page_count": sum(int(row["pages"]) for row in pair_rows),
        "raster_dpi": args.dpi,
        "raster_encoding": "lossless PNG image XObject",
        "native_text_requirement": "preclassified native_text",
        "raster_text_requirement": "zero extractable text characters",
        "primary_tag_counts": dict(sorted(tag_counts.items())),
        "raster_pdf_bytes": total_raster_bytes,
        "bundle_page_sizes": sorted(set(args.bundle_pages)),
        "intended_comparison": (
            "Same visual page and page size; original text-layer PDF versus "
            "200-DPI raster-only derivative."
        ),
        "comparison_limitations": [
            "Rasterization changes file size and PDF object structure by design.",
            "Long bundles concatenate unrelated one-page documents and are for "
            "throughput/stability, not cross-page semantic quality.",
        ],
        "generated_indexes": {
            relative_posix(pair_map_path, workspace): sha256_file(pair_map_path),
            relative_posix(bundle_map_path, workspace): sha256_file(bundle_map_path),
            relative_posix(native_manifest_path, workspace): sha256_file(
                native_manifest_path
            ),
            relative_posix(raster_manifest_path, workspace): sha256_file(
                raster_manifest_path
            ),
            relative_posix(native_bundle_manifest_path, workspace): sha256_file(
                native_bundle_manifest_path
            ),
            relative_posix(raster_bundle_manifest_path, workspace): sha256_file(
                raster_bundle_manifest_path
            ),
        },
    }
    summary_path = output_dir / "matched_pair_summary.json"
    summary_path.write_text(
        json.dumps(summary, ensure_ascii=False, indent=2) + "\n",
        encoding="utf-8",
    )

    checksums = []
    for path in sorted(output_dir.rglob("*")):
        if path.is_file() and path.name != "SHA256SUMS":
            checksums.append(
                f"{sha256_file(path)}  {path.relative_to(output_dir).as_posix()}"
            )
    (output_dir / "SHA256SUMS").write_text(
        "\n".join(checksums) + "\n",
        encoding="utf-8",
    )
    print(json.dumps(summary, ensure_ascii=False), flush=True)
    return 0


if __name__ == "__main__":
    try:
        raise SystemExit(main())
    except Exception as exc:
        print(f"ERROR: {type(exc).__name__}: {exc}", file=sys.stderr)
        raise
