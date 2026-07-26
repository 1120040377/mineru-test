#!/usr/bin/env python3
"""Run a reproducible MinerU benchmark against a persistent API/router.

Two transports are supported. `cli` spawns one `mineru` process per document,
which is what every case before 2026-07-25 used; that process costs roughly ten
seconds of Python startup and teardown regardless of document size, so it
dominates single-page measurements. `api` submits over one persistent HTTP
session per worker thread, matching a deployment that calls the service
directly. The transport is recorded in run_meta.json.
"""

from __future__ import annotations

import argparse
import csv
import hashlib
import json
import os
import random
import re
import shlex
import shutil
import subprocess
import threading
import time
from concurrent.futures import ThreadPoolExecutor, as_completed
from datetime import datetime, timezone
from pathlib import Path
from typing import Any


RESULT_HEADERS = [
    "phase",
    "sequence",
    "task_id",
    "document_id",
    "repeat",
    "category",
    "input_path",
    "sample_id",
    "source_relpath",
    "source_sha256",
    "dataset_commit",
    "official_sample_id",
    "pages",
    "input_bytes",
    "start_epoch",
    "end_epoch",
    "start_utc",
    "end_utc",
    "duration_s",
    "task_pages_per_s",
    "exit_code",
    "success",
    "valid_output",
    "timed_out",
    "output_bytes",
    "output_dir",
    "stdout_log",
    "stderr_log",
    "command",
    "error",
]


def utc_now() -> str:
    return datetime.now(timezone.utc).isoformat()


def safe_name(value: str) -> str:
    cleaned = re.sub(r"[^A-Za-z0-9._-]+", "-", value).strip("-")
    return cleaned or "document"


def sha256_file(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as handle:
        for block in iter(lambda: handle.read(1024 * 1024), b""):
            digest.update(block)
    return digest.hexdigest()


def parse_int(value: str | None) -> int | None:
    if value is None or not value.strip():
        return None
    try:
        return int(value)
    except ValueError:
        return None


def pdf_pages(path: Path) -> int | None:
    if shutil.which("pdfinfo") is None or path.suffix.lower() != ".pdf":
        return None
    try:
        completed = subprocess.run(
            ["pdfinfo", str(path)],
            capture_output=True,
            text=True,
            errors="replace",
            timeout=30,
            check=False,
        )
    except (OSError, subprocess.SubprocessError):
        return None
    if completed.returncode != 0:
        return None
    match = re.search(r"^Pages:\s+(\d+)\s*$", completed.stdout, re.MULTILINE)
    return int(match.group(1)) if match else None


def load_manifest(path: Path) -> list[dict[str, Any]]:
    base_dir = path.resolve().parent
    workspace_dir = Path.cwd().resolve()
    documents: list[dict[str, Any]] = []
    with path.open(newline="", encoding="utf-8-sig") as handle:
        reader = csv.DictReader(handle)
        fieldnames = set(reader.fieldnames or [])
        required = {"path", "category", "pages"}
        missing = required - set(reader.fieldnames or [])
        if missing:
            raise ValueError(f"manifest missing columns: {', '.join(sorted(missing))}")
        if not {"id", "case_id"}.intersection(fieldnames):
            raise ValueError("manifest must contain either id or case_id")
        for row_number, row in enumerate(reader, start=2):
            raw_path = Path((row.get("path") or "").strip())
            if not raw_path.is_absolute():
                manifest_relative = (base_dir / raw_path).resolve()
                workspace_relative = (workspace_dir / raw_path).resolve()
                if manifest_relative.is_file():
                    raw_path = manifest_relative
                elif workspace_relative.is_file():
                    raw_path = workspace_relative
                else:
                    raw_path = manifest_relative
            if not raw_path.is_file():
                raise FileNotFoundError(
                    f"manifest row {row_number} input does not exist: {raw_path}"
                )
            pages = parse_int(row.get("pages")) or pdf_pages(raw_path)
            if pages is None or pages <= 0:
                raise ValueError(
                    f"manifest row {row_number} has no valid page count: {raw_path}"
                )
            documents.append(
                {
                    "document_id": (
                        row.get("id") or row.get("case_id") or raw_path.stem
                    ).strip(),
                    "input_path": raw_path,
                    "category": (row.get("category") or "uncategorized").strip(),
                    "sample_id": (
                        row.get("sample_id") or row.get("id") or ""
                    ).strip(),
                    "source_relpath": (row.get("source_relpath") or "").strip(),
                    "source_sha256": (row.get("source_sha256") or "").strip(),
                    "dataset_commit": (row.get("dataset_commit") or "").strip(),
                    "official_sample_id": (
                        row.get("official_sample_id") or ""
                    ).strip(),
                    "pages": pages,
                    "input_bytes": raw_path.stat().st_size,
                }
            )
    if not documents:
        raise ValueError("manifest contains no documents")
    return documents


def directory_size(path: Path) -> int:
    if not path.exists():
        return 0
    total = 0
    for candidate in path.rglob("*"):
        try:
            if candidate.is_file():
                total += candidate.stat().st_size
        except OSError:
            continue
    return total


def build_command(
    args: argparse.Namespace, input_path: Path, output_dir: Path
) -> list[str]:
    if args.command_template:
        rendered = args.command_template.format(
            input=str(input_path),
            output=str(output_dir),
            api_url=args.api_url,
            backend=args.backend,
            effort=args.effort,
        )
        return shlex.split(rendered, posix=os.name != "nt")

    command = [
        args.mineru_bin,
        "-p",
        str(input_path),
        "-o",
        str(output_dir),
        "--api-url",
        args.api_url,
        "-b",
        args.backend,
    ]
    if args.backend.startswith("hybrid"):
        command.extend(["--effort", args.effort])
    return command


def command_text(command: list[str]) -> str:
    if hasattr(shlex, "join"):
        return shlex.join(command)
    return subprocess.list2cmdline(command)


_SESSIONS = threading.local()


def api_session() -> Any:
    """One persistent HTTP session per worker thread.

    The point of the api transport is to measure MinerU without the per-document
    process cost, so the connection must be reused across tasks. requests
    Sessions are not safe to share between threads, hence one per thread.
    """
    session = getattr(_SESSIONS, "session", None)
    if session is None:
        import requests

        session = requests.Session()
        _SESSIONS.session = session
    return session


def find_markdown_in_response(payload: Any) -> str | None:
    """Locate md_content anywhere in the response body.

    The exact nesting of the result map is an implementation detail of the API
    version in use; searching for the field keeps this working if it moves.
    """
    if isinstance(payload, dict):
        if isinstance(payload.get("md_content"), str):
            return payload["md_content"]
        for value in payload.values():
            found = find_markdown_in_response(value)
            if found is not None:
                return found
    elif isinstance(payload, list):
        for value in payload:
            found = find_markdown_in_response(value)
            if found is not None:
                return found
    return None


def run_task_via_api(
    task: dict[str, Any],
    args: argparse.Namespace,
    output_dir: Path,
    stdout_path: Path,
    stderr_path: Path,
) -> tuple[int | None, bool, str, str]:
    """Submit one document over the persistent HTTP session.

    Returns (exit_code, timed_out, error, request_description). The exit code is
    0 for HTTP 200 and the status code otherwise, so downstream success handling
    stays identical to the CLI transport.
    """
    import requests

    input_path = Path(task["input_path"])
    url = args.api_url.rstrip("/") + "/file_parse"
    data = {
        "backend": args.backend,
        "return_md": "true",
        "return_content_list": "true",
        "return_middle_json": "false",
        "return_model_output": "false",
        "return_images": "false",
        "response_format_zip": "false",
        "return_original_file": "false",
    }
    if args.backend.startswith("hybrid"):
        data["effort"] = args.effort

    description = f"POST {url} file={input_path.name} " + " ".join(
        f"{key}={value}" for key, value in sorted(data.items())
    )

    try:
        with input_path.open("rb") as handle:
            response = api_session().post(
                url,
                files={"files": (input_path.name, handle, "application/octet-stream")},
                data=data,
                timeout=args.timeout,
            )
    except requests.exceptions.Timeout:
        stderr_path.write_text("request timed out\n", encoding="utf-8")
        return None, True, f"task timed out after {args.timeout}s", description
    except requests.exceptions.RequestException as exc:
        stderr_path.write_text(f"{type(exc).__name__}: {exc}\n", encoding="utf-8")
        return None, False, f"{type(exc).__name__}: {exc}", description

    if response.status_code != 200:
        body = response.text[:2000]
        stderr_path.write_text(body, encoding="utf-8")
        return response.status_code, False, f"HTTP {response.status_code}", description

    try:
        payload = response.json()
    except ValueError as exc:
        stderr_path.write_text(response.text[:2000], encoding="utf-8")
        return 0, False, f"invalid JSON response: {exc}", description

    markdown = find_markdown_in_response(payload)
    if markdown is None:
        stderr_path.write_text(
            json.dumps(payload, ensure_ascii=False)[:2000], encoding="utf-8"
        )
        return 0, False, "response contained no md_content", description

    # Mirror the directory layout the CLI writes so that the prediction adapter
    # and every downstream summary keep working unchanged.
    stem = input_path.stem
    parse_dir = output_dir / stem / "api_auto"
    parse_dir.mkdir(parents=True, exist_ok=True)
    (parse_dir / f"{stem}.md").write_text(markdown, encoding="utf-8")
    (output_dir / "api_response.json").write_text(
        json.dumps(payload, ensure_ascii=False, indent=2), encoding="utf-8"
    )
    stdout_path.write_text(
        f"http_status={response.status_code} md_bytes={len(markdown.encode('utf-8'))}\n",
        encoding="utf-8",
    )
    return 0, False, "", description


def run_task(
    task: dict[str, Any],
    args: argparse.Namespace,
    outputs_root: Path,
    logs_root: Path,
) -> dict[str, Any]:
    task_id = task["task_id"]
    output_dir = outputs_root / task_id
    stdout_path = logs_root / f"{task_id}.stdout.log"
    stderr_path = logs_root / f"{task_id}.stderr.log"
    output_dir.mkdir(parents=True, exist_ok=False)
    command = build_command(args, task["input_path"], output_dir)

    start_epoch = time.time()
    start_utc = utc_now()
    started = time.monotonic()
    exit_code: int | None = None
    timed_out = False
    error = ""

    if args.transport == "api":
        exit_code, timed_out, error, description = run_task_via_api(
            task, args, output_dir, stdout_path, stderr_path
        )
        duration = time.monotonic() - started
        end_epoch = time.time()
        end_utc = utc_now()
        output_bytes = directory_size(output_dir)
        success = exit_code == 0 and not timed_out and not error
        return {
            "phase": task["phase"],
            "sequence": task["sequence"],
            "task_id": task_id,
            "document_id": task["document_id"],
            "repeat": task["repeat"],
            "category": task["category"],
            "input_path": str(task["input_path"]),
            "sample_id": task["sample_id"],
            "source_relpath": task["source_relpath"],
            "source_sha256": task["source_sha256"],
            "dataset_commit": task["dataset_commit"],
            "official_sample_id": task["official_sample_id"],
            "pages": task["pages"],
            "input_bytes": task["input_bytes"],
            "start_epoch": start_epoch,
            "end_epoch": end_epoch,
            "start_utc": start_utc,
            "end_utc": end_utc,
            "duration_s": duration,
            "task_pages_per_s": task["pages"] / duration if duration > 0 else None,
            "exit_code": exit_code,
            "success": success,
            "valid_output": success and output_bytes > 0,
            "timed_out": timed_out,
            "output_bytes": output_bytes,
            "output_dir": str(output_dir),
            "stdout_log": str(stdout_path),
            "stderr_log": str(stderr_path),
            "command": description,
            "error": error,
        }

    try:
        with (
            stdout_path.open("w", encoding="utf-8") as stdout_handle,
            stderr_path.open("w", encoding="utf-8") as stderr_handle,
        ):
            completed = subprocess.run(
                command,
                stdout=stdout_handle,
                stderr=stderr_handle,
                text=True,
                timeout=args.timeout,
                check=False,
            )
            exit_code = completed.returncode
    except subprocess.TimeoutExpired:
        timed_out = True
        error = f"task timed out after {args.timeout}s"
    except OSError as exc:
        error = str(exc)

    duration = time.monotonic() - started
    end_epoch = time.time()
    end_utc = utc_now()
    output_bytes = directory_size(output_dir)
    success = exit_code == 0 and not timed_out
    valid_output = success and output_bytes > 0

    return {
        "phase": task["phase"],
        "sequence": task["sequence"],
        "task_id": task_id,
        "document_id": task["document_id"],
        "repeat": task["repeat"],
        "category": task["category"],
        "input_path": str(task["input_path"]),
        "sample_id": task["sample_id"],
        "source_relpath": task["source_relpath"],
        "source_sha256": task["source_sha256"],
        "dataset_commit": task["dataset_commit"],
        "official_sample_id": task["official_sample_id"],
        "pages": task["pages"],
        "input_bytes": task["input_bytes"],
        "start_epoch": start_epoch,
        "end_epoch": end_epoch,
        "start_utc": start_utc,
        "end_utc": end_utc,
        "duration_s": duration,
        "task_pages_per_s": task["pages"] / duration if duration > 0 else None,
        "exit_code": exit_code,
        "success": success,
        "valid_output": valid_output,
        "timed_out": timed_out,
        "output_bytes": output_bytes,
        "output_dir": str(output_dir),
        "stdout_log": str(stdout_path),
        "stderr_log": str(stderr_path),
        "command": command_text(command),
        "error": error,
    }


def make_task(
    document: dict[str, Any],
    phase: str,
    repeat: int,
    sequence: int,
) -> dict[str, Any]:
    task = dict(document)
    task.update(
        {
            "phase": phase,
            "repeat": repeat,
            "sequence": sequence,
            "task_id": safe_name(
                f"{phase}-{sequence:05d}-{document['document_id']}-r{repeat}"
            ),
        }
    )
    return task


def write_results(path: Path, rows: list[dict[str, Any]]) -> None:
    with path.open("w", newline="", encoding="utf-8") as handle:
        writer = csv.DictWriter(handle, fieldnames=RESULT_HEADERS)
        writer.writeheader()
        writer.writerows(rows)


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--manifest", required=True, type=Path)
    parser.add_argument("--output-dir", required=True, type=Path)
    parser.add_argument("--api-url", default="http://127.0.0.1:8002")
    parser.add_argument("--backend", default="hybrid-engine")
    parser.add_argument("--effort", choices=["medium", "high"], default="medium")
    parser.add_argument("--concurrency", type=int, default=1)
    parser.add_argument("--repeats", type=int, default=3)
    parser.add_argument("--warmup", type=int, default=1)
    parser.add_argument("--timeout", type=float, default=3600)
    parser.add_argument("--shuffle-seed", type=int, default=20260724)
    parser.add_argument("--mineru-bin", default="mineru")
    parser.add_argument(
        "--transport",
        choices=["cli", "api"],
        default="cli",
        help=(
            "cli spawns one mineru process per document (default, kept for "
            "comparability with earlier cases); api submits over one persistent "
            "HTTP session per worker thread"
        ),
    )
    parser.add_argument(
        "--command-template",
        help=(
            "Advanced override with {input}, {output}, {api_url}, {backend}, "
            "and {effort} placeholders."
        ),
    )
    args = parser.parse_args()

    if args.concurrency < 1 or args.repeats < 1 or args.warmup < 0:
        parser.error("concurrency/repeats must be >= 1 and warmup must be >= 0")
    if args.timeout <= 0:
        parser.error("--timeout must be > 0")
    if (
        args.transport == "cli"
        and not args.command_template
        and shutil.which(args.mineru_bin) is None
    ):
        parser.error(f"MinerU executable not found: {args.mineru_bin}")
    if args.transport == "api":
        try:
            import requests  # noqa: F401
        except ImportError:
            parser.error("--transport api requires the requests package")
        if args.command_template:
            parser.error("--command-template only applies to --transport cli")

    documents = load_manifest(args.manifest)
    args.output_dir.mkdir(parents=True, exist_ok=True)
    results_path = args.output_dir / "benchmark_results.csv"
    meta_path = args.output_dir / "run_meta.json"
    if results_path.exists() or meta_path.exists():
        parser.error(
            f"benchmark files already exist in {args.output_dir}; use a new case id"
        )
    outputs_root = args.output_dir / "outputs"
    logs_root = args.output_dir / "task_logs"
    outputs_root.mkdir(parents=True, exist_ok=True)
    logs_root.mkdir(parents=True, exist_ok=True)

    meta: dict[str, Any] = {
        "created_utc": utc_now(),
        "manifest": str(args.manifest.resolve()),
        "manifest_sha256": sha256_file(args.manifest.resolve()),
        "api_url": args.api_url,
        "transport": args.transport,
        "backend": args.backend,
        "effort": args.effort,
        "concurrency": args.concurrency,
        "repeats": args.repeats,
        "warmup": args.warmup,
        "timeout_s": args.timeout,
        "shuffle_seed": args.shuffle_seed,
        "document_count": len(documents),
        "pages_per_repeat": sum(doc["pages"] for doc in documents),
    }

    rows: list[dict[str, Any]] = []
    sequence = 0
    for warmup_index in range(args.warmup):
        document = documents[warmup_index % len(documents)]
        task = make_task(document, "warmup", warmup_index + 1, sequence)
        sequence += 1
        print(f"[warmup] {task['document_id']}", flush=True)
        rows.append(run_task(task, args, outputs_root, logs_root))

    benchmark_tasks: list[dict[str, Any]] = []
    for repeat in range(1, args.repeats + 1):
        for document in documents:
            benchmark_tasks.append(
                make_task(document, "benchmark", repeat, sequence)
            )
            sequence += 1
    random.Random(args.shuffle_seed).shuffle(benchmark_tasks)

    benchmark_start_epoch = time.time()
    benchmark_started = time.monotonic()
    with ThreadPoolExecutor(max_workers=args.concurrency) as executor:
        futures = {
            executor.submit(run_task, task, args, outputs_root, logs_root): task
            for task in benchmark_tasks
        }
        completed_count = 0
        for future in as_completed(futures):
            task = futures[future]
            try:
                result = future.result()
            except Exception as exc:  # Preserve unexpected harness failures.
                result = {
                    key: "" for key in RESULT_HEADERS
                }
                result.update(
                    {
                        "phase": task["phase"],
                        "sequence": task["sequence"],
                        "task_id": task["task_id"],
                        "document_id": task["document_id"],
                        "repeat": task["repeat"],
                        "category": task["category"],
                        "input_path": str(task["input_path"]),
                        "sample_id": task["sample_id"],
                        "source_relpath": task["source_relpath"],
                        "source_sha256": task["source_sha256"],
                        "dataset_commit": task["dataset_commit"],
                        "official_sample_id": task["official_sample_id"],
                        "pages": task["pages"],
                        "input_bytes": task["input_bytes"],
                        "success": False,
                        "valid_output": False,
                        "timed_out": False,
                        "error": f"harness exception: {exc}",
                    }
                )
            rows.append(result)
            completed_count += 1
            print(
                f"[{completed_count}/{len(benchmark_tasks)}] "
                f"{task['document_id']} success={result['success']} "
                f"duration={result.get('duration_s', '')}",
                flush=True,
            )

    meta["benchmark_start_epoch"] = benchmark_start_epoch
    meta["benchmark_end_epoch"] = time.time()
    meta["benchmark_wall_s"] = time.monotonic() - benchmark_started
    meta["completed_utc"] = utc_now()

    rows.sort(key=lambda row: int(row["sequence"]))
    write_results(results_path, rows)
    meta_path.write_text(
        json.dumps(meta, ensure_ascii=False, indent=2),
        encoding="utf-8",
    )
    print(results_path)
    print(meta_path)

    benchmark_rows = [row for row in rows if row["phase"] == "benchmark"]
    return 0 if all(bool(row["success"]) for row in benchmark_rows) else 2


if __name__ == "__main__":
    raise SystemExit(main())
