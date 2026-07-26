#!/usr/bin/env python3
"""Build traceable scanned-PDF corpora from an indexed page-image dataset.

The generated PDFs are intended for MinerU end-to-end performance testing.
They preserve page-to-source provenance but do not add a searchable text layer.
"""

from __future__ import annotations

import argparse
import csv
import hashlib
import io
import json
import random
import re
import shutil
import sys
from collections import defaultdict
from datetime import datetime, timezone
from pathlib import Path
from typing import BinaryIO, Iterable

from PIL import Image


SCRIPT_VERSION = "1.0"
DEFAULT_SEED = 20260724
JPEG_QUALITY = 95
JPEG_SUBSAMPLING = 0
PDF_LONG_EDGE_POINTS = 842.0

# The inputs are an official, commit-locked corpus whose files were already
# checked by Git LFS and indexed by SHA-256. Some valid pages exceed Pillow's
# conservative default warning threshold.
Image.MAX_IMAGE_PIXELS = None


def parse_args() -> argparse.Namespace:
    parser = argparse.ArgumentParser(
        description="Turn indexed page images into traceable scanned PDFs."
    )
    parser.add_argument(
        "--dataset-dir",
        type=Path,
        default=Path("datasets/source/OmniDocBench-aa1ee96d106d"),
    )
    parser.add_argument(
        "--sample-index",
        type=Path,
        default=Path("datasets/index/aa1ee96d106d/sample_index.csv"),
    )
    parser.add_argument(
        "--output-dir",
        type=Path,
        default=Path("datasets/derived/aa1ee96d106d"),
    )
    parser.add_argument(
        "--manifest-dir",
        type=Path,
        default=Path("manifests"),
    )
    parser.add_argument("--dataset-commit", default="aa1ee96d106dbe53d0ae59474d75c6e6d9b53fec")
    parser.add_argument("--seed", type=int, default=DEFAULT_SEED)
    parser.add_argument(
        "--single-limit",
        type=int,
        default=0,
        help="Only build the first N single-page PDFs; 0 means all.",
    )
    parser.add_argument(
        "--skip-long",
        action="store_true",
        help="Skip the 50/200/500-page stress PDFs.",
    )
    parser.add_argument(
        "--overwrite",
        action="store_true",
        help="Replace an existing output directory.",
    )
    return parser.parse_args()


def sha256_file(path: Path, chunk_size: int = 1024 * 1024) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as handle:
        for chunk in iter(lambda: handle.read(chunk_size), b""):
            digest.update(chunk)
    return digest.hexdigest()


def read_rows(path: Path) -> list[dict[str, str]]:
    with path.open("r", encoding="utf-8-sig", newline="") as handle:
        rows = list(csv.DictReader(handle))
    required = {
        "sample_id",
        "source_relpath",
        "source_sha256",
        "data_source",
    }
    missing = required.difference(rows[0].keys() if rows else ())
    if missing:
        raise ValueError(f"{path} is missing columns: {sorted(missing)}")
    if not rows:
        raise ValueError(f"{path} contains no samples")
    return rows


def write_csv(path: Path, fieldnames: list[str], rows: Iterable[dict[str, object]]) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    with path.open("w", encoding="utf-8-sig", newline="") as handle:
        writer = csv.DictWriter(handle, fieldnames=fieldnames, extrasaction="ignore")
        writer.writeheader()
        writer.writerows(rows)


def json_write(path: Path, payload: object) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(
        json.dumps(payload, ensure_ascii=False, indent=2) + "\n",
        encoding="utf-8",
    )


class PdfWriter:
    """Minimal PDF 1.4 writer with one JPEG image XObject per page."""

    def __init__(self, path: Path, page_count: int):
        self.path = path
        self.page_count = page_count
        self.max_object = 2 + page_count * 3
        self.offsets = [0] * (self.max_object + 1)
        path.parent.mkdir(parents=True, exist_ok=True)
        self.handle: BinaryIO = path.open("wb")
        self.handle.write(b"%PDF-1.4\n%\xe2\xe3\xcf\xd3\n")
        self._write_object(1, b"<< /Type /Catalog /Pages 2 0 R >>")
        kids = " ".join(f"{3 + index * 3} 0 R" for index in range(page_count))
        self._write_object(
            2,
            f"<< /Type /Pages /Kids [{kids}] /Count {page_count} >>".encode("ascii"),
        )

    def _write_object(self, object_number: int, body: bytes) -> None:
        self.offsets[object_number] = self.handle.tell()
        self.handle.write(f"{object_number} 0 obj\n".encode("ascii"))
        self.handle.write(body)
        self.handle.write(b"\nendobj\n")

    def _write_stream_object(
        self,
        object_number: int,
        dictionary: bytes,
        data: bytes,
    ) -> None:
        self.offsets[object_number] = self.handle.tell()
        self.handle.write(f"{object_number} 0 obj\n".encode("ascii"))
        self.handle.write(dictionary)
        self.handle.write(b"\nstream\n")
        self.handle.write(data)
        self.handle.write(b"\nendstream\nendobj\n")

    def add_page(
        self,
        page_index: int,
        jpeg_bytes: bytes,
        pixel_width: int,
        pixel_height: int,
        width_points: float,
        height_points: float,
    ) -> None:
        page_object = 3 + page_index * 3
        content_object = page_object + 1
        image_object = page_object + 2
        width_text = f"{width_points:.3f}"
        height_text = f"{height_points:.3f}"

        page_body = (
            f"<< /Type /Page /Parent 2 0 R "
            f"/MediaBox [0 0 {width_text} {height_text}] "
            f"/Resources << /XObject << /Im0 {image_object} 0 R >> >> "
            f"/Contents {content_object} 0 R >>"
        ).encode("ascii")
        self._write_object(page_object, page_body)

        content = (
            f"q\n{width_text} 0 0 {height_text} 0 0 cm\n/Im0 Do\nQ\n"
        ).encode("ascii")
        content_dict = f"<< /Length {len(content)} >>".encode("ascii")
        self._write_stream_object(content_object, content_dict, content)

        image_dict = (
            f"<< /Type /XObject /Subtype /Image "
            f"/Width {pixel_width} /Height {pixel_height} "
            f"/ColorSpace /DeviceRGB /BitsPerComponent 8 "
            f"/Filter /DCTDecode /Length {len(jpeg_bytes)} >>"
        ).encode("ascii")
        self._write_stream_object(image_object, image_dict, jpeg_bytes)

    def close(self) -> None:
        xref_offset = self.handle.tell()
        self.handle.write(f"xref\n0 {self.max_object + 1}\n".encode("ascii"))
        self.handle.write(b"0000000000 65535 f \n")
        for object_number in range(1, self.max_object + 1):
            self.handle.write(
                f"{self.offsets[object_number]:010d} 00000 n \n".encode("ascii")
            )
        trailer = (
            f"trailer\n<< /Size {self.max_object + 1} /Root 1 0 R >>\n"
            f"startxref\n{xref_offset}\n%%EOF\n"
        ).encode("ascii")
        self.handle.write(trailer)
        self.handle.close()

    def __enter__(self) -> "PdfWriter":
        return self

    def __exit__(self, exc_type, exc_value, traceback) -> None:
        if exc_type is None:
            self.close()
        else:
            self.handle.close()


def image_payload(path: Path) -> tuple[bytes, int, int, str, str]:
    with Image.open(path) as image:
        pixel_width, pixel_height = image.size
        source_format = image.format or "UNKNOWN"
        if source_format == "JPEG" and image.mode == "RGB":
            return (
                path.read_bytes(),
                pixel_width,
                pixel_height,
                "jpeg_passthrough",
                source_format,
            )
        converted = image.convert("RGB")
        buffer = io.BytesIO()
        converted.save(
            buffer,
            format="JPEG",
            quality=JPEG_QUALITY,
            subsampling=JPEG_SUBSAMPLING,
            optimize=False,
        )
        return (
            buffer.getvalue(),
            pixel_width,
            pixel_height,
            f"{source_format.lower()}_to_jpeg_q{JPEG_QUALITY}_s{JPEG_SUBSAMPLING}",
            source_format,
        )


def page_dimensions(pixel_width: int, pixel_height: int) -> tuple[float, float]:
    if pixel_width >= pixel_height:
        width = PDF_LONG_EDGE_POINTS
        height = PDF_LONG_EDGE_POINTS * pixel_height / pixel_width
    else:
        height = PDF_LONG_EDGE_POINTS
        width = PDF_LONG_EDGE_POINTS * pixel_width / pixel_height
    return width, height


def write_pdf(
    path: Path,
    rows: list[dict[str, str]],
    dataset_dir: Path,
) -> list[dict[str, object]]:
    page_rows: list[dict[str, object]] = []
    with PdfWriter(path, len(rows)) as writer:
        for page_index, row in enumerate(rows):
            source_path = dataset_dir / row["source_relpath"]
            if not source_path.is_file():
                raise FileNotFoundError(source_path)
            jpeg_bytes, pixel_width, pixel_height, encoding_mode, source_format = (
                image_payload(source_path)
            )
            width_points, height_points = page_dimensions(pixel_width, pixel_height)
            writer.add_page(
                page_index,
                jpeg_bytes,
                pixel_width,
                pixel_height,
                width_points,
                height_points,
            )
            page_rows.append(
                {
                    "page_number": page_index + 1,
                    "sample_id": row["sample_id"],
                    "source_relpath": row["source_relpath"],
                    "source_sha256": row["source_sha256"],
                    "data_source": row["data_source"],
                    "source_format": source_format,
                    "encoding_mode": encoding_mode,
                    "pixel_width": pixel_width,
                    "pixel_height": pixel_height,
                    "pdf_width_points": f"{width_points:.3f}",
                    "pdf_height_points": f"{height_points:.3f}",
                }
            )
    return page_rows


def count_page_objects(path: Path) -> int:
    pattern = re.compile(rb"/Type\s*/Page\b")
    overlap = b""
    count = 0
    with path.open("rb") as handle:
        for chunk in iter(lambda: handle.read(1024 * 1024), b""):
            data = overlap + chunk
            count += len(pattern.findall(data))
            overlap = data[-32:]
    return count


def validate_pdf(path: Path, expected_pages: int) -> None:
    with path.open("rb") as handle:
        if handle.read(8) != b"%PDF-1.4":
            raise ValueError(f"{path}: invalid PDF header")
        handle.seek(-16, 2)
        if b"%%EOF" not in handle.read():
            raise ValueError(f"{path}: missing PDF EOF marker")
    actual_pages = count_page_objects(path)
    if actual_pages != expected_pages:
        raise ValueError(
            f"{path}: expected {expected_pages} page objects, found {actual_pages}"
        )


def balanced_order(rows: list[dict[str, str]], seed: int) -> list[dict[str, str]]:
    grouped: dict[str, list[dict[str, str]]] = defaultdict(list)
    for row in rows:
        grouped[row["data_source"] or "(unknown)"].append(row)
    rng = random.Random(seed)
    for group in grouped.values():
        rng.shuffle(group)

    categories = sorted(grouped)
    ordered: list[dict[str, str]] = []
    while categories:
        next_categories: list[str] = []
        for category in categories:
            group = grouped[category]
            if group:
                ordered.append(group.pop())
            if group:
                next_categories.append(category)
        categories = next_categories
    return ordered


def relative_posix(path: Path, base: Path) -> str:
    return path.resolve().relative_to(base.resolve()).as_posix()


def build_manifest_row(
    case_id: str,
    path: Path,
    workspace: Path,
    sha256: str,
    dataset_commit: str,
    pages: int,
    category: str,
    sample_id: str,
) -> dict[str, object]:
    return {
        "case_id": case_id,
        "path": relative_posix(path, workspace),
        "category": category,
        "pages": pages,
        "sample_id": sample_id,
        "source_relpath": relative_posix(path, workspace),
        "source_sha256": sha256,
        "dataset_commit": dataset_commit,
        "official_sample_id": "",
    }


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

PAGE_MAP_FIELDS = [
    "derived_pdf_id",
    "derived_relpath",
    "derived_pdf_sha256",
    "derived_pdf_bytes",
    "page_number",
    "sample_id",
    "source_relpath",
    "source_sha256",
    "data_source",
    "source_format",
    "encoding_mode",
    "pixel_width",
    "pixel_height",
    "pdf_width_points",
    "pdf_height_points",
]


def main() -> int:
    args = parse_args()
    workspace = Path.cwd()
    dataset_dir = args.dataset_dir.resolve()
    sample_index = args.sample_index.resolve()
    output_dir = args.output_dir.resolve()
    manifest_dir = args.manifest_dir.resolve()

    if output_dir.exists():
        if not args.overwrite:
            raise FileExistsError(
                f"{output_dir} already exists; pass --overwrite to replace it"
            )
        workspace_resolved = workspace.resolve()
        if output_dir == workspace_resolved or workspace_resolved not in output_dir.parents:
            raise ValueError(f"refusing to replace unsafe output path: {output_dir}")
        shutil.rmtree(output_dir)

    rows = read_rows(sample_index)
    rows.sort(key=lambda item: item["sample_id"])
    single_rows = rows[: args.single_limit] if args.single_limit > 0 else rows
    output_dir.mkdir(parents=True, exist_ok=False)

    single_map: list[dict[str, object]] = []
    single_manifest: list[dict[str, object]] = []
    single_dir = output_dir / "single-page"
    for index, row in enumerate(single_rows, start=1):
        derived_pdf_id = f"pdf-{row['sample_id']}"
        pdf_path = single_dir / f"{derived_pdf_id}.pdf"
        page_map = write_pdf(pdf_path, [row], dataset_dir)
        validate_pdf(pdf_path, 1)
        pdf_sha256 = sha256_file(pdf_path)
        pdf_bytes = pdf_path.stat().st_size
        derived_relpath = relative_posix(pdf_path, workspace)
        page_map[0].update(
            {
                "derived_pdf_id": derived_pdf_id,
                "derived_relpath": derived_relpath,
                "derived_pdf_sha256": pdf_sha256,
                "derived_pdf_bytes": pdf_bytes,
            }
        )
        single_map.extend(page_map)
        single_manifest.append(
            build_manifest_row(
                case_id=derived_pdf_id,
                path=pdf_path,
                workspace=workspace,
                sha256=pdf_sha256,
                dataset_commit=args.dataset_commit,
                pages=1,
                category="omnidocbench-scanned-single",
                sample_id=row["sample_id"],
            )
        )
        if index % 100 == 0 or index == len(single_rows):
            print(f"single-page PDFs: {index}/{len(single_rows)}", flush=True)

    single_map_path = output_dir / "single_page_map.csv"
    write_csv(single_map_path, PAGE_MAP_FIELDS, single_map)
    single_manifest_path = manifest_dir / "public-perf-pdf-single.csv"
    write_csv(single_manifest_path, MANIFEST_FIELDS, single_manifest)

    long_map: list[dict[str, object]] = []
    long_manifests: dict[int, list[dict[str, object]]] = defaultdict(list)
    long_specs = [(50, 4), (200, 2), (500, 1)]
    if not args.skip_long:
        required_pages = sum(page_count * file_count for page_count, file_count in long_specs)
        if len(rows) < required_pages:
            raise ValueError(
                f"need {required_pages} indexed pages for long PDFs, found {len(rows)}"
            )
        ordered = balanced_order(rows, args.seed)
        cursor = 0
        long_dir = output_dir / "long"
        for page_count, file_count in long_specs:
            for file_index in range(1, file_count + 1):
                selected = ordered[cursor : cursor + page_count]
                cursor += page_count
                derived_pdf_id = f"perf-long-{page_count}-{file_index:02d}"
                pdf_path = long_dir / f"{derived_pdf_id}.pdf"
                page_map = write_pdf(pdf_path, selected, dataset_dir)
                validate_pdf(pdf_path, page_count)
                pdf_sha256 = sha256_file(pdf_path)
                pdf_bytes = pdf_path.stat().st_size
                derived_relpath = relative_posix(pdf_path, workspace)
                for page_row in page_map:
                    page_row.update(
                        {
                            "derived_pdf_id": derived_pdf_id,
                            "derived_relpath": derived_relpath,
                            "derived_pdf_sha256": pdf_sha256,
                            "derived_pdf_bytes": pdf_bytes,
                        }
                    )
                long_map.extend(page_map)
                long_manifests[page_count].append(
                    build_manifest_row(
                        case_id=derived_pdf_id,
                        path=pdf_path,
                        workspace=workspace,
                        sha256=pdf_sha256,
                        dataset_commit=args.dataset_commit,
                        pages=page_count,
                        category=f"omnidocbench-scanned-long-{page_count}",
                        sample_id=derived_pdf_id,
                    )
                )
                print(
                    f"long PDF: {derived_pdf_id} ({page_count} pages, "
                    f"{pdf_bytes / 1024 / 1024:.1f} MiB)",
                    flush=True,
                )

        write_csv(output_dir / "long_page_map.csv", PAGE_MAP_FIELDS, long_map)
        for page_count, manifest_rows in long_manifests.items():
            write_csv(
                manifest_dir / f"public-perf-pdf-long-{page_count}.csv",
                MANIFEST_FIELDS,
                manifest_rows,
            )

    tracked_files = [
        single_map_path,
        single_manifest_path,
    ]
    if not args.skip_long:
        tracked_files.append(output_dir / "long_page_map.csv")
        tracked_files.extend(
            manifest_dir / f"public-perf-pdf-long-{page_count}.csv"
            for page_count, _ in long_specs
        )

    total_pdf_files = len(single_manifest) + sum(
        len(value) for value in long_manifests.values()
    )
    total_pdf_bytes = sum(
        path.stat().st_size for path in output_dir.rglob("*.pdf")
    )
    encoding_counts: dict[str, int] = defaultdict(int)
    for row in single_map + long_map:
        encoding_counts[str(row["encoding_mode"])] += 1

    summary = {
        "schema_version": 1,
        "script_version": SCRIPT_VERSION,
        "created_at_utc": datetime.now(timezone.utc).isoformat(),
        "dataset_commit": args.dataset_commit,
        "dataset_dir": relative_posix(dataset_dir, workspace),
        "sample_index": relative_posix(sample_index, workspace),
        "sample_index_sha256": sha256_file(sample_index),
        "seed": args.seed,
        "pillow_version": Image.__version__,
        "pdf_profile": {
            "pdf_version": "1.4",
            "page_content": "one raster image per page",
            "searchable_text_layer": False,
            "quality_ground_truth": False,
            "intended_use": [
                "MinerU end-to-end PDF ingestion",
                "OCR-path throughput",
                "GPU/CPU/RAM/VRAM utilization",
                "single-file concurrency",
                "long-document stability",
            ],
            "not_valid_for": [
                "native-text extraction-path performance",
                "digital PDF font/reading-order fidelity",
                "quality comparison against original PDF rendering",
            ],
            "jpeg_quality_for_non_jpeg_sources": JPEG_QUALITY,
            "jpeg_subsampling_for_non_jpeg_sources": JPEG_SUBSAMPLING,
            "page_long_edge_points": PDF_LONG_EDGE_POINTS,
        },
        "single_page_pdf_count": len(single_manifest),
        "long_pdf_count": sum(len(value) for value in long_manifests.values()),
        "long_pdf_page_count": len(long_map),
        "total_pdf_files": total_pdf_files,
        "total_pdf_bytes": total_pdf_bytes,
        "encoding_counts": dict(sorted(encoding_counts.items())),
        "tracked_index_files": {
            relative_posix(path, workspace): sha256_file(path)
            for path in tracked_files
        },
    }
    summary_path = output_dir / "pdf_corpus_summary.json"
    json_write(summary_path, summary)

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

    print(
        json.dumps(
            {
                "output_dir": relative_posix(output_dir, workspace),
                "single_page_pdf_count": len(single_manifest),
                "long_pdf_count": sum(len(value) for value in long_manifests.values()),
                "long_pdf_pages": len(long_map),
                "total_pdf_bytes": total_pdf_bytes,
                "summary": relative_posix(summary_path, workspace),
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
        print(f"ERROR: {exc}", file=sys.stderr)
        raise
