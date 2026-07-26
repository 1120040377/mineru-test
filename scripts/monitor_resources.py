#!/usr/bin/env python3
"""Sample NVIDIA GPU and Linux system metrics into CSV files."""

from __future__ import annotations

import argparse
import csv
import os
import re
import signal
import subprocess
import time
from datetime import datetime, timezone
from pathlib import Path
from typing import Any


GPU_QUERY_FIELDS = [
    "index",
    "uuid",
    "name",
    "utilization.gpu",
    "utilization.memory",
    "memory.used",
    "memory.total",
    "power.draw",
    "power.limit",
    "temperature.gpu",
    "clocks.current.sm",
    "clocks.current.memory",
]

GPU_HEADERS = [
    "sample_epoch",
    "timestamp_utc",
    "gpu_index",
    "gpu_uuid",
    "gpu_name",
    "gpu_util_pct",
    "memory_util_pct",
    "memory_used_mib",
    "memory_total_mib",
    "power_draw_w",
    "power_limit_w",
    "temperature_c",
    "sm_clock_mhz",
    "memory_clock_mhz",
]

SYSTEM_HEADERS = [
    "sample_epoch",
    "timestamp_utc",
    "cpu_util_pct",
    "cpu_scope",
    "cpu_quota_cores",
    "host_cpu_util_pct",
    "load1",
    "load5",
    "load15",
    "mem_used_mib",
    "mem_available_mib",
    "mem_total_mib",
    "mem_used_pct",
    "swap_used_mib",
    "swap_total_mib",
    "memory_scope",
    "host_mem_used_mib",
    "host_mem_available_mib",
    "host_mem_total_mib",
    "host_mem_used_pct",
    "disk_read_bytes",
    "disk_write_bytes",
    "disk_scope",
    "host_disk_read_bytes",
    "host_disk_write_bytes",
]

PROCESS_HEADERS = [
    "sample_epoch",
    "timestamp_utc",
    "gpu_uuid",
    "pid",
    "process_name",
    "gpu_memory_mib",
    "rss_mib",
]

PHYSICAL_DISK = re.compile(
    r"^(?:sd[a-z]+|vd[a-z]+|xvd[a-z]+|nvme\d+n\d+|mmcblk\d+)$"
)


def utc_now() -> str:
    return datetime.now(timezone.utc).isoformat()


def clean_number(value: str) -> float | None:
    text = value.strip()
    if not text or "N/A" in text or "Not Supported" in text or text == "-":
        return None
    text = re.sub(r"\s*(?:MiB|W|C|MHz|%)\s*$", "", text)
    try:
        return float(text)
    except ValueError:
        return None


def run_csv_command(command: list[str], timeout: float) -> list[list[str]]:
    completed = subprocess.run(
        command,
        capture_output=True,
        text=True,
        errors="replace",
        timeout=max(2.0, timeout),
        check=False,
    )
    if completed.returncode != 0:
        error = completed.stderr.strip() or completed.stdout.strip()
        raise RuntimeError(error or f"command failed: {' '.join(command)}")
    if not completed.stdout.strip():
        return []
    return list(csv.reader(completed.stdout.splitlines()))


def sample_gpus(epoch: float, timestamp: str, timeout: float) -> list[list[Any]]:
    rows = run_csv_command(
        [
            "nvidia-smi",
            f"--query-gpu={','.join(GPU_QUERY_FIELDS)}",
            "--format=csv,noheader,nounits",
        ],
        timeout,
    )
    output: list[list[Any]] = []
    for row in rows:
        if len(row) != len(GPU_QUERY_FIELDS):
            continue
        output.append(
            [
                epoch,
                timestamp,
                row[0].strip(),
                row[1].strip(),
                row[2].strip(),
                clean_number(row[3]),
                clean_number(row[4]),
                clean_number(row[5]),
                clean_number(row[6]),
                clean_number(row[7]),
                clean_number(row[8]),
                clean_number(row[9]),
                clean_number(row[10]),
                clean_number(row[11]),
            ]
        )
    return output


def process_rss_mib(pid: str) -> float | None:
    try:
        status = Path(f"/proc/{int(pid)}/status").read_text(
            encoding="utf-8", errors="replace"
        )
    except (OSError, ValueError):
        return None
    match = re.search(r"^VmRSS:\s+(\d+)\s+kB$", status, re.MULTILINE)
    return int(match.group(1)) / 1024 if match else None


def sample_gpu_processes(
    epoch: float, timestamp: str, timeout: float
) -> list[list[Any]]:
    try:
        rows = run_csv_command(
            [
                "nvidia-smi",
                "--query-compute-apps=gpu_uuid,pid,process_name,used_gpu_memory",
                "--format=csv,noheader,nounits",
            ],
            timeout,
        )
    except RuntimeError as exc:
        if "No running processes found" in str(exc):
            return []
        raise

    output: list[list[Any]] = []
    for row in rows:
        if len(row) != 4:
            continue
        pid = row[1].strip()
        output.append(
            [
                epoch,
                timestamp,
                row[0].strip(),
                pid,
                row[2].strip(),
                clean_number(row[3]),
                process_rss_mib(pid),
            ]
        )
    return output


class CpuSampler:
    def __init__(self) -> None:
        self.previous_host: tuple[int, int] | None = None
        self.previous_cgroup: tuple[int, float] | None = None
        self.cgroup_root = Path("/sys/fs/cgroup")
        self.quota_cores = self.read_quota_cores()

    def read_quota_cores(self) -> float | None:
        try:
            quota_text, period_text = (
                self.cgroup_root / "cpu.max"
            ).read_text().split()
            if quota_text == "max":
                return None
            quota = int(quota_text)
            period = int(period_text)
        except (OSError, ValueError):
            return None
        return quota / period if quota > 0 and period > 0 else None

    def sample_host(self) -> float | None:
        try:
            fields = Path("/proc/stat").read_text().splitlines()[0].split()[1:]
            counters = [int(value) for value in fields]
        except (OSError, ValueError, IndexError):
            return None
        total = sum(counters)
        idle = counters[3] + (counters[4] if len(counters) > 4 else 0)
        current = (total, idle)
        if self.previous_host is None:
            self.previous_host = current
            return None
        total_delta = total - self.previous_host[0]
        idle_delta = idle - self.previous_host[1]
        self.previous_host = current
        if total_delta <= 0:
            return None
        return max(0.0, min(100.0, 100.0 * (total_delta - idle_delta) / total_delta))

    def sample_cgroup(self) -> float | None:
        if self.quota_cores is None:
            return None
        try:
            values = {}
            for line in (self.cgroup_root / "cpu.stat").read_text().splitlines():
                name, value = line.split()
                values[name] = int(value)
            usage_usec = values["usage_usec"]
        except (OSError, ValueError, KeyError):
            return None
        now = time.monotonic()
        current = (usage_usec, now)
        if self.previous_cgroup is None:
            self.previous_cgroup = current
            return None
        usage_delta = usage_usec - self.previous_cgroup[0]
        elapsed = now - self.previous_cgroup[1]
        self.previous_cgroup = current
        if usage_delta < 0 or elapsed <= 0:
            return None
        return max(
            0.0,
            100.0 * usage_delta / (elapsed * 1_000_000 * self.quota_cores),
        )

    def sample(self) -> tuple[float | None, str, float | None, float | None]:
        host_util = self.sample_host()
        cgroup_util = self.sample_cgroup()
        if cgroup_util is not None or self.quota_cores is not None:
            return cgroup_util, "cgroup-v2", self.quota_cores, host_util
        return host_util, "host-proc", None, host_util


def read_meminfo() -> dict[str, float | None]:
    values: dict[str, int] = {}
    try:
        for line in Path("/proc/meminfo").read_text().splitlines():
            name, remainder = line.split(":", 1)
            number = remainder.strip().split()[0]
            values[name] = int(number)
    except (OSError, ValueError, IndexError):
        return {
            "used_mib": None,
            "available_mib": None,
            "total_mib": None,
            "used_pct": None,
            "swap_used_mib": None,
            "swap_total_mib": None,
        }

    total = values.get("MemTotal", 0)
    available = values.get("MemAvailable", values.get("MemFree", 0))
    swap_total = values.get("SwapTotal", 0)
    swap_free = values.get("SwapFree", 0)
    return {
        "used_mib": (total - available) / 1024,
        "available_mib": available / 1024,
        "total_mib": total / 1024,
        "used_pct": 100.0 * (total - available) / total if total else None,
        "swap_used_mib": (swap_total - swap_free) / 1024,
        "swap_total_mib": swap_total / 1024,
    }


def read_cgroup_memory() -> dict[str, float | None] | None:
    root = Path("/sys/fs/cgroup")
    try:
        current = int((root / "memory.current").read_text().strip())
        maximum_text = (root / "memory.max").read_text().strip()
        if maximum_text == "max":
            return None
        maximum = int(maximum_text)
        swap_current = int((root / "memory.swap.current").read_text().strip())
        swap_maximum_text = (root / "memory.swap.max").read_text().strip()
        swap_maximum = (
            None if swap_maximum_text == "max" else int(swap_maximum_text)
        )
    except (OSError, ValueError):
        return None
    if maximum <= 0:
        return None
    return {
        "used_mib": current / 1024 / 1024,
        "available_mib": max(0, maximum - current) / 1024 / 1024,
        "total_mib": maximum / 1024 / 1024,
        "used_pct": 100.0 * current / maximum,
        "swap_used_mib": swap_current / 1024 / 1024,
        "swap_total_mib": (
            swap_maximum / 1024 / 1024 if swap_maximum is not None else None
        ),
    }


def read_loadavg() -> tuple[float | None, float | None, float | None]:
    try:
        values = Path("/proc/loadavg").read_text().split()
        return float(values[0]), float(values[1]), float(values[2])
    except (OSError, ValueError, IndexError):
        return None, None, None


def read_disk_bytes() -> tuple[int | None, int | None]:
    read_sectors = 0
    write_sectors = 0
    matched = False
    try:
        lines = Path("/proc/diskstats").read_text().splitlines()
    except OSError:
        return None, None
    for line in lines:
        fields = line.split()
        if len(fields) < 10 or not PHYSICAL_DISK.match(fields[2]):
            continue
        try:
            read_sectors += int(fields[5])
            write_sectors += int(fields[9])
            matched = True
        except ValueError:
            continue
    if not matched:
        return None, None
    return read_sectors * 512, write_sectors * 512


def read_cgroup_disk_bytes() -> tuple[int | None, int | None]:
    read_bytes = 0
    write_bytes = 0
    matched = False
    try:
        lines = Path("/sys/fs/cgroup/io.stat").read_text().splitlines()
    except OSError:
        return None, None
    for line in lines:
        values: dict[str, int] = {}
        for field in line.split()[1:]:
            if "=" not in field:
                continue
            name, value = field.split("=", 1)
            try:
                values[name] = int(value)
            except ValueError:
                continue
        if "rbytes" in values or "wbytes" in values:
            read_bytes += values.get("rbytes", 0)
            write_bytes += values.get("wbytes", 0)
            matched = True
    return (read_bytes, write_bytes) if matched else (None, None)


def sample_system(
    epoch: float, timestamp: str, cpu_sampler: CpuSampler
) -> list[Any]:
    cpu, cpu_scope, cpu_quota_cores, host_cpu = cpu_sampler.sample()
    load1, load5, load15 = read_loadavg()
    host_memory = read_meminfo()
    cgroup_memory = read_cgroup_memory()
    memory = cgroup_memory or host_memory
    memory_scope = "cgroup-v2" if cgroup_memory is not None else "host-proc"
    host_disk_read, host_disk_write = read_disk_bytes()
    cgroup_disk_read, cgroup_disk_write = read_cgroup_disk_bytes()
    if cgroup_disk_read is not None or cgroup_disk_write is not None:
        disk_read, disk_write = cgroup_disk_read, cgroup_disk_write
        disk_scope = "cgroup-v2"
    else:
        disk_read, disk_write = host_disk_read, host_disk_write
        disk_scope = "host-proc"
    return [
        epoch,
        timestamp,
        cpu,
        cpu_scope,
        cpu_quota_cores,
        host_cpu,
        load1,
        load5,
        load15,
        memory["used_mib"],
        memory["available_mib"],
        memory["total_mib"],
        memory["used_pct"],
        memory["swap_used_mib"],
        memory["swap_total_mib"],
        memory_scope,
        host_memory["used_mib"],
        host_memory["available_mib"],
        host_memory["total_mib"],
        host_memory["used_pct"],
        disk_read,
        disk_write,
        disk_scope,
        host_disk_read,
        host_disk_write,
    ]


def append_error(path: Path, message: str) -> None:
    with path.open("a", encoding="utf-8") as handle:
        handle.write(f"{utc_now()} {message}\n")


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--output-dir", required=True, type=Path)
    parser.add_argument("--interval", type=float, default=1.0)
    parser.add_argument(
        "--duration",
        type=float,
        default=0,
        help="Seconds to run; 0 means until SIGINT/SIGTERM.",
    )
    args = parser.parse_args()
    if args.interval < 0.2:
        parser.error("--interval must be >= 0.2 seconds")

    args.output_dir.mkdir(parents=True, exist_ok=True)
    gpu_path = args.output_dir / "gpu_metrics.csv"
    system_path = args.output_dir / "system_metrics.csv"
    process_path = args.output_dir / "gpu_process_metrics.csv"
    error_path = args.output_dir / "monitor_errors.log"

    stop = False

    def request_stop(_signum: int, _frame: object) -> None:
        nonlocal stop
        stop = True

    signal.signal(signal.SIGINT, request_stop)
    signal.signal(signal.SIGTERM, request_stop)

    cpu_sampler = CpuSampler()
    started = time.monotonic()
    next_sample = started

    with (
        gpu_path.open("w", newline="", encoding="utf-8") as gpu_handle,
        system_path.open("w", newline="", encoding="utf-8") as system_handle,
        process_path.open("w", newline="", encoding="utf-8") as process_handle,
    ):
        gpu_writer = csv.writer(gpu_handle)
        system_writer = csv.writer(system_handle)
        process_writer = csv.writer(process_handle)
        gpu_writer.writerow(GPU_HEADERS)
        system_writer.writerow(SYSTEM_HEADERS)
        process_writer.writerow(PROCESS_HEADERS)

        while not stop:
            now_monotonic = time.monotonic()
            if args.duration > 0 and now_monotonic - started >= args.duration:
                break
            if now_monotonic < next_sample:
                time.sleep(min(0.1, next_sample - now_monotonic))
                continue

            epoch = time.time()
            timestamp = utc_now()
            try:
                gpu_writer.writerows(sample_gpus(epoch, timestamp, args.interval))
            except (OSError, subprocess.SubprocessError, RuntimeError) as exc:
                append_error(error_path, f"GPU sample failed: {exc}")
            try:
                process_writer.writerows(
                    sample_gpu_processes(epoch, timestamp, args.interval)
                )
            except (OSError, subprocess.SubprocessError, RuntimeError) as exc:
                append_error(error_path, f"GPU process sample failed: {exc}")

            system_writer.writerow(sample_system(epoch, timestamp, cpu_sampler))
            gpu_handle.flush()
            system_handle.flush()
            process_handle.flush()
            next_sample += args.interval
            if next_sample < time.monotonic() - args.interval:
                next_sample = time.monotonic()

    print(gpu_path)
    print(system_path)
    print(process_path)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
