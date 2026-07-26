#!/usr/bin/env python3
"""Capture a reproducible MinerU benchmark environment snapshot."""

from __future__ import annotations

import argparse
import hashlib
import json
import os
import platform
import shutil
import socket
import subprocess
import urllib.error
import urllib.request
from datetime import datetime, timezone
from pathlib import Path
from typing import Any


COMMANDS: list[tuple[str, list[str]]] = [
    ("nvidia_smi", ["nvidia-smi"]),
    (
        "nvidia_gpu_inventory",
        [
            "nvidia-smi",
            "--query-gpu=index,uuid,name,driver_version,memory.total,power.limit,"
            "compute_cap,pcie.link.gen.current,pcie.link.width.current",
            "--format=csv,noheader,nounits",
        ],
    ),
    ("nvidia_topology", ["nvidia-smi", "topo", "-m"]),
    ("uname", ["uname", "-a"]),
    ("lscpu", ["lscpu"]),
    ("memory", ["free", "-b"]),
    ("block_devices", ["lsblk", "-b", "-o", "NAME,SIZE,TYPE,FSTYPE,MOUNTPOINTS,MODEL"]),
    ("filesystems", ["df", "-B1", "-T"]),
    ("python", ["python3", "--version"]),
    ("mineru", ["mineru", "--version"]),
    ("package_versions", ["python3", "-m", "pip", "show", "mineru", "torch", "torchvision", "vllm", "lmdeploy"]),
    ("pip_freeze", ["python3", "-m", "pip", "freeze"]),
    ("docker_version", ["docker", "version"]),
    ("docker_info", ["docker", "info"]),
]

SAFE_ENV_NAMES = {
    "CUDA_VISIBLE_DEVICES",
    "MINERU_MODEL_SOURCE",
    "MINERU_PROCESSING_WINDOW_SIZE",
    "MINERU_API_MAX_CONCURRENT_REQUESTS",
    "MINERU_PDF_RENDER_TIMEOUT",
    "MINERU_PDF_RENDER_THREADS",
    "MINERU_INTRA_OP_NUM_THREADS",
    "MINERU_INTER_OP_NUM_THREADS",
    "MINERU_HYBRID_BATCH_RATIO",
    "MINERU_TABLE_ENABLE",
    "MINERU_TABLE_MERGE_ENABLE",
    "MINERU_FORMULA_CH_SUPPORT",
    "MINERU_VL_MODEL_NAME",
    "VLLM_ATTENTION_BACKEND",
}

CGROUP_V2_FILES = {
    "cpu_max": Path("/sys/fs/cgroup/cpu.max"),
    "cpu_stat": Path("/sys/fs/cgroup/cpu.stat"),
    "cpuset_effective": Path("/sys/fs/cgroup/cpuset.cpus.effective"),
    "memory_current": Path("/sys/fs/cgroup/memory.current"),
    "memory_max": Path("/sys/fs/cgroup/memory.max"),
    "memory_swap_current": Path("/sys/fs/cgroup/memory.swap.current"),
    "memory_swap_max": Path("/sys/fs/cgroup/memory.swap.max"),
    "io_stat": Path("/sys/fs/cgroup/io.stat"),
}


def utc_now() -> str:
    return datetime.now(timezone.utc).isoformat()


def run_command(argv: list[str], timeout: int) -> dict[str, Any]:
    executable = shutil.which(argv[0])
    if executable is None:
        return {
            "command": argv,
            "available": False,
            "returncode": None,
            "stdout": "",
            "stderr": f"{argv[0]} not found",
        }

    try:
        completed = subprocess.run(
            argv,
            capture_output=True,
            text=True,
            errors="replace",
            timeout=timeout,
            check=False,
        )
        return {
            "command": argv,
            "available": True,
            "returncode": completed.returncode,
            "stdout": completed.stdout.strip(),
            "stderr": completed.stderr.strip(),
        }
    except subprocess.TimeoutExpired as exc:
        return {
            "command": argv,
            "available": True,
            "returncode": None,
            "stdout": (exc.stdout or "").strip() if isinstance(exc.stdout, str) else "",
            "stderr": f"timed out after {timeout}s",
        }
    except OSError as exc:
        return {
            "command": argv,
            "available": True,
            "returncode": None,
            "stdout": "",
            "stderr": str(exc),
        }


def sha256_file(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as handle:
        for block in iter(lambda: handle.read(1024 * 1024), b""):
            digest.update(block)
    return digest.hexdigest()


def read_optional_file(path: Path) -> str | None:
    try:
        return path.read_text(encoding="utf-8", errors="replace")
    except OSError:
        return None


def fetch_api_health(api_url: str, timeout: int) -> dict[str, Any]:
    """Read the API's own view of its tuning parameters.

    The API runs as a separate process started with its own environment, so the
    benchmark shell cannot see MINERU_PROCESSING_WINDOW_SIZE or
    MINERU_API_MAX_CONCURRENT_REQUESTS. The health endpoint reports the values
    actually in effect, which is what a result must be traceable to.
    """
    url = api_url.rstrip("/") + "/health"
    result: dict[str, Any] = {"url": url}
    try:
        with urllib.request.urlopen(url, timeout=timeout) as response:
            body = response.read().decode("utf-8", errors="replace")
        result["status_code"] = 200
        result["raw"] = body
        result["parsed"] = json.loads(body)
    except (urllib.error.URLError, OSError, ValueError) as error:
        result["error"] = f"{type(error).__name__}: {error}"
    return result


def read_api_launch_env(path: Path) -> dict[str, Any]:
    """Record the parameters the API launcher was asked to apply.

    Complements the health endpoint: render threads and thread-pool settings are
    not reported by /health, so without this file a case cannot prove which
    CPU-side parameters produced it.
    """
    result: dict[str, Any] = {"path": str(path)}
    if not path.is_file():
        result["error"] = "file not found"
        return result
    text = path.read_text(encoding="utf-8", errors="replace")
    values: dict[str, str] = {}
    for line in text.splitlines():
        line = line.strip()
        if not line or line.startswith("#") or "=" not in line:
            continue
        name, _, value = line.partition("=")
        values[name.strip()] = value.strip()
    result["sha256"] = sha256_file(path)
    result["values"] = values
    return result


def render_text(snapshot: dict[str, Any]) -> str:
    lines = [
        "# MinerU benchmark environment",
        "",
        f"Captured UTC: {snapshot['captured_utc']}",
        f"Hostname: {snapshot['host']['hostname']}",
        f"Platform: {snapshot['host']['platform']}",
        "",
        "## Selected environment variables",
        "",
    ]
    selected_env = snapshot["selected_environment"]
    if selected_env:
        lines.extend(f"{name}={value}" for name, value in sorted(selected_env.items()))
    else:
        lines.append("(none set)")

    api_health = snapshot.get("api_health")
    if api_health:
        lines.extend(["", "## API reported parameters", "", f"url={api_health['url']}"])
        parsed = api_health.get("parsed")
        if parsed:
            lines.extend(f"{name}={value}" for name, value in sorted(parsed.items()))
        else:
            lines.append(f"error={api_health.get('error')}")

    launch_env = snapshot.get("api_launch_env")
    if launch_env:
        lines.extend(
            ["", "## API launch parameters", "", f"path={launch_env['path']}"]
        )
        values = launch_env.get("values")
        if values:
            lines.append(f"sha256={launch_env['sha256']}")
            lines.extend(f"{name}={value}" for name, value in sorted(values.items()))
        else:
            lines.append(f"error={launch_env.get('error')}")

    for name, result in snapshot["commands"].items():
        lines.extend(
            [
                "",
                f"## {name}",
                "",
                f"$ {' '.join(result['command'])}",
                f"returncode={result['returncode']}",
                result["stdout"] or "(no stdout)",
            ]
        )
        if result["stderr"]:
            lines.extend(["", "stderr:", result["stderr"]])

    return "\n".join(lines) + "\n"


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--output-dir", required=True, type=Path)
    parser.add_argument("--manifest", type=Path)
    parser.add_argument("--timeout", type=int, default=30)
    parser.add_argument(
        "--api-url",
        help="Record the tuning parameters the running API reports at /health",
    )
    parser.add_argument(
        "--api-env-file",
        type=Path,
        help="Record the parameter file written when the API was launched",
    )
    args = parser.parse_args()

    args.output_dir.mkdir(parents=True, exist_ok=True)
    snapshot: dict[str, Any] = {
        "captured_utc": utc_now(),
        "host": {
            "hostname": socket.gethostname(),
            "platform": platform.platform(),
            "python_runtime": platform.python_version(),
            "processor": platform.processor(),
            "machine": platform.machine(),
        },
        "selected_environment": {
            name: os.environ[name]
            for name in SAFE_ENV_NAMES
            if name in os.environ
        },
        "os_release": read_optional_file(Path("/etc/os-release")),
        "cgroup_v2": {
            name: read_optional_file(path)
            for name, path in CGROUP_V2_FILES.items()
        },
        "commands": {},
    }

    if args.api_url:
        snapshot["api_health"] = fetch_api_health(args.api_url, args.timeout)
    if args.api_env_file:
        snapshot["api_launch_env"] = read_api_launch_env(args.api_env_file)

    if args.manifest:
        manifest = args.manifest.resolve()
        snapshot["manifest"] = {
            "path": str(manifest),
            "exists": manifest.exists(),
            "sha256": sha256_file(manifest) if manifest.is_file() else None,
        }

    for name, command in COMMANDS:
        snapshot["commands"][name] = run_command(command, args.timeout)

    json_path = args.output_dir / "environment.json"
    text_path = args.output_dir / "environment.txt"
    json_path.write_text(
        json.dumps(snapshot, ensure_ascii=False, indent=2),
        encoding="utf-8",
    )
    text_path.write_text(render_text(snapshot), encoding="utf-8")
    print(json_path)
    print(text_path)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
