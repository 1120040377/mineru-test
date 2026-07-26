#!/usr/bin/env python3
"""Assemble web/public/data.js from the recorded case results.

The Vue app under `web/` is a read-only viewer: this module only collects what is
already in `results/`, `reports/`, `manifests/` and `docs/` and writes a single
JavaScript file that the page loads with a plain `<script>` tag, so the viewer
can be built as a static site. Nothing here recomputes a metric or rewrites a
report; every number is copied from the artefact that produced it and every
prose block is the original Markdown rendered to HTML.

The scan is driven entirely by what is on disk — a new `results/<case_id>/` or a
new `results/comparisons/<name>/` shows up on the next build with no edits here.

    python scripts/build_site.py          # 生成静态快照 web/public/data.js
    python scripts/serve_site.py          # 本地起服务，每次刷新自动重新扫描

`serve_site.py` imports `build_payload()` from this module, so both entry points
read the same collectors.
"""

from __future__ import annotations

import csv
import html
import json
import os
import re
import shutil
import sys
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

WORKSPACE = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(WORKSPACE / "scripts"))

from build_final_report import api_parameters, case_dirs, load_json  # noqa: E402

RESULTS = WORKSPACE / "results"
COMPARISONS = RESULTS / "comparisons"
REPORTS = WORKSPACE / "reports"
MANIFESTS = WORKSPACE / "manifests"
DOCS = WORKSPACE / "docs"
SITE = WORKSPACE / "web" / "public"

SERIES_POINTS = 240
MAX_TASK_ROWS = 400


# --------------------------------------------------------------------------- #
# Markdown rendering
# --------------------------------------------------------------------------- #

INLINE_CODE = re.compile(r"`([^`]+)`")
BOLD = re.compile(r"\*\*([^*]+)\*\*")
LINK = re.compile(r"\[([^\]]+)\]\(([^)]+)\)")


def render_inline(text: str) -> str:
    out = html.escape(text)
    out = INLINE_CODE.sub(lambda m: f"<code>{m.group(1)}</code>", out)
    out = BOLD.sub(lambda m: f"<strong>{m.group(1)}</strong>", out)
    out = LINK.sub(lambda m: f'<a href="{m.group(2)}">{m.group(1)}</a>', out)
    return out


def split_row(line: str) -> list[str]:
    return [cell.strip() for cell in line.strip().strip("|").split("|")]


def is_align_row(line: str) -> bool:
    cells = split_row(line)
    return bool(cells) and all(re.fullmatch(r":?-{2,}:?", cell) for cell in cells)


def render_markdown(text: str) -> str:
    """Render the Markdown dialect the generators emit: headings, pipe tables,
    fenced code, blockquotes, bullet lists and paragraphs."""
    lines = text.replace("\r\n", "\n").split("\n")
    out: list[str] = []
    index = 0
    while index < len(lines):
        line = lines[index]
        stripped = line.strip()

        if stripped.startswith("```"):
            index += 1
            block: list[str] = []
            while index < len(lines) and not lines[index].strip().startswith("```"):
                block.append(lines[index])
                index += 1
            index += 1
            out.append(f"<pre><code>{html.escape(chr(10).join(block))}</code></pre>")
            continue

        heading = re.match(r"^(#{1,6})\s+(.*)$", stripped)
        if heading:
            level = len(heading.group(1))
            title = render_inline(heading.group(2))
            slug = re.sub(r"[^\w一-鿿]+", "-", heading.group(2)).strip("-")
            out.append(f'<h{level} id="md-{slug}">{title}</h{level}>')
            index += 1
            continue

        if stripped.startswith("|") and index + 1 < len(lines) and is_align_row(lines[index + 1]):
            header = split_row(stripped)
            aligns = []
            for cell in split_row(lines[index + 1]):
                if cell.endswith(":") and cell.startswith(":"):
                    aligns.append("center")
                elif cell.endswith(":"):
                    aligns.append("right")
                else:
                    aligns.append("left")
            index += 2
            body: list[list[str]] = []
            while index < len(lines) and lines[index].strip().startswith("|"):
                body.append(split_row(lines[index].strip()))
                index += 1
            head_html = "".join(
                f'<th style="text-align:{aligns[i] if i < len(aligns) else "left"}">'
                f"{render_inline(cell)}</th>"
                for i, cell in enumerate(header)
            )
            rows_html = []
            for row in body:
                cells = "".join(
                    f'<td style="text-align:{aligns[i] if i < len(aligns) else "left"}">'
                    f"{render_inline(cell)}</td>"
                    for i, cell in enumerate(row)
                )
                rows_html.append(f"<tr>{cells}</tr>")
            out.append(
                '<div class="md-table-wrap"><table class="md-table"><thead><tr>'
                f"{head_html}</tr></thead><tbody>{''.join(rows_html)}</tbody></table></div>"
            )
            continue

        if stripped.startswith(">"):
            quote: list[str] = []
            while index < len(lines) and lines[index].strip().startswith(">"):
                quote.append(lines[index].strip().lstrip(">").strip())
                index += 1
            out.append(f"<blockquote>{render_inline(' '.join(quote))}</blockquote>")
            continue

        if re.match(r"^[-*]\s+", stripped) or re.match(r"^\d+\.\s+", stripped):
            ordered = bool(re.match(r"^\d+\.\s+", stripped))
            items: list[str] = []
            while index < len(lines):
                current = lines[index].strip()
                if re.match(r"^[-*]\s+", current) or re.match(r"^\d+\.\s+", current):
                    items.append(re.sub(r"^([-*]|\d+\.)\s+", "", current))
                elif current and lines[index].startswith(("  ", "\t")) and items:
                    items[-1] += " " + current
                else:
                    break
                index += 1
            tag = "ol" if ordered else "ul"
            body_html = "".join(f"<li>{render_inline(item)}</li>" for item in items)
            out.append(f"<{tag}>{body_html}</{tag}>")
            continue

        if not stripped:
            index += 1
            continue

        paragraph: list[str] = []
        while index < len(lines) and lines[index].strip() and not re.match(
            r"^(#{1,6}\s|\||>|```|[-*]\s|\d+\.\s)", lines[index].strip()
        ):
            paragraph.append(lines[index].strip())
            index += 1
        out.append(f"<p>{render_inline(' '.join(paragraph))}</p>")

    return "\n".join(out)


def render_markdown_file(path: Path) -> str:
    if not path.is_file():
        return ""
    return render_markdown(path.read_text(encoding="utf-8"))


# --------------------------------------------------------------------------- #
# Helpers
# --------------------------------------------------------------------------- #


def to_float(value: Any) -> float | None:
    if value is None or value == "":
        return None
    try:
        return float(value)
    except (TypeError, ValueError):
        return None


def rnd(value: Any, digits: int = 3) -> Any:
    number = to_float(value)
    if number is None:
        return None
    return round(number, digits)


def truthy(value: Any) -> bool:
    return str(value).strip().lower() in {"true", "1", "yes"}


def read_csv_rows(path: Path) -> list[dict[str, str]]:
    if not path.is_file():
        return []
    with path.open(encoding="utf-8", newline="") as handle:
        return list(csv.DictReader(handle))


def downsample(points: list[tuple[float, dict[str, float | None]]], target: int) -> dict[str, list]:
    """Bucket a per-second series into at most `target` points.

    Means carry the level, maxima carry the spikes; the viewer plots the mean and
    keeps the max available so a 100% burst between two samples is not erased.
    """
    if not points:
        return {}
    keys = list(points[0][1].keys())
    step = max(1, (len(points) + target - 1) // target)
    result: dict[str, list] = {"t": []}
    for key in keys:
        result[key] = []
        result[f"{key}_max"] = []
    for start in range(0, len(points), step):
        bucket = points[start : start + step]
        result["t"].append(round(bucket[len(bucket) // 2][0], 1))
        for key in keys:
            values = [row[1][key] for row in bucket if row[1][key] is not None]
            if values:
                result[key].append(round(sum(values) / len(values), 2))
                result[f"{key}_max"].append(round(max(values), 2))
            else:
                result[key].append(None)
                result[f"{key}_max"].append(None)
    return result


# --------------------------------------------------------------------------- #
# Per-case collection
# --------------------------------------------------------------------------- #


def collect_tasks(run_dir: Path, t0: float | None) -> dict[str, Any]:
    rows = read_csv_rows(run_dir / "benchmark_results.csv")
    tasks: list[dict[str, Any]] = []
    failures: list[dict[str, Any]] = []
    for row in rows:
        start = to_float(row.get("start_epoch"))
        end = to_float(row.get("end_epoch"))
        base = t0 if t0 is not None else start
        entry = {
            "phase": row.get("phase", ""),
            "task_id": row.get("task_id", ""),
            "sample_id": row.get("sample_id", ""),
            "official_sample_id": row.get("official_sample_id", "") or "",
            "category": row.get("category", "") or "—",
            "repeat": to_float(row.get("repeat")),
            "pages": to_float(row.get("pages")),
            "input_kb": rnd((to_float(row.get("input_bytes")) or 0) / 1024, 1),
            "output_kb": rnd((to_float(row.get("output_bytes")) or 0) / 1024, 1),
            "duration_s": rnd(row.get("duration_s"), 3),
            "task_pages_per_s": rnd(row.get("task_pages_per_s"), 4),
            "success": truthy(row.get("success")),
            "valid_output": truthy(row.get("valid_output")),
            "timed_out": truthy(row.get("timed_out")),
            "exit_code": row.get("exit_code", ""),
            "start_rel_s": rnd((start - base) if (start is not None and base is not None) else None, 2),
            "end_rel_s": rnd((end - base) if (end is not None and base is not None) else None, 2),
            "error": (row.get("error") or "").strip()[:400],
        }
        tasks.append(entry)
        if not entry["success"] or not entry["valid_output"]:
            failures.append(entry)
    truncated = len(tasks) > MAX_TASK_ROWS
    return {
        "tasks": tasks[:MAX_TASK_ROWS],
        "task_total": len(tasks),
        "tasks_truncated": truncated,
        "failures": failures[:80],
        "failure_total": len(failures),
    }


def collect_series(run_dir: Path, t0: float | None) -> dict[str, Any]:
    gpu_rows = read_csv_rows(run_dir / "gpu_metrics.csv")
    sys_rows = read_csv_rows(run_dir / "system_metrics.csv")

    gpu_points: list[tuple[float, dict[str, float | None]]] = []
    base = t0
    for row in gpu_rows:
        if row.get("gpu_index") not in {"0", 0, None, ""}:
            continue
        stamp = to_float(row.get("sample_epoch"))
        if stamp is None:
            continue
        if base is None:
            base = stamp
        gpu_points.append(
            (
                stamp - base,
                {
                    "gpu_util": to_float(row.get("gpu_util_pct")),
                    "gpu_mem_mib": to_float(row.get("memory_used_mib")),
                    "gpu_power_w": to_float(row.get("power_draw_w")),
                    "gpu_temp_c": to_float(row.get("temperature_c")),
                },
            )
        )

    sys_points: list[tuple[float, dict[str, float | None]]] = []
    for row in sys_rows:
        stamp = to_float(row.get("sample_epoch"))
        if stamp is None:
            continue
        if base is None:
            base = stamp
        sys_points.append(
            (
                stamp - base,
                {
                    "cpu_util": to_float(row.get("cpu_util_pct")),
                    "mem_used_mib": to_float(row.get("mem_used_mib")),
                    "load1": to_float(row.get("load1")),
                },
            )
        )

    return {
        "gpu": downsample(gpu_points, SERIES_POINTS),
        "system": downsample(sys_points, SERIES_POINTS),
        "gpu_samples": len(gpu_points),
        "system_samples": len(sys_points),
    }


def subset_of(meta: dict[str, Any]) -> str:
    manifest = str(meta.get("manifest") or "")
    return Path(manifest).name or "—"


def collect_runs() -> list[dict[str, Any]]:
    runs: list[dict[str, Any]] = []
    for run_dir in case_dirs():
        summary = load_json(run_dir / "summary.json") or {}
        meta = summary.get("meta", {})
        params = api_parameters(run_dir)
        t0 = to_float(meta.get("benchmark_start_epoch"))
        monitor_start = None
        gpu_rows = read_csv_rows(run_dir / "gpu_metrics.csv")
        if gpu_rows:
            monitor_start = to_float(gpu_rows[0].get("sample_epoch"))
        timeline_base = monitor_start if monitor_start is not None else t0

        entry: dict[str, Any] = {
            "case_id": summary.get("case_id", run_dir.name),
            "meta": meta,
            # Cases recorded before the transport option existed all used the
            # per-document CLI process. Throughput differs by ~3x between the
            # two, so every view has to be able to tell them apart.
            "transport": meta.get("transport", "cli"),
            "subset": subset_of(meta),
            "params": params,
            "task": summary.get("task", {}),
            "categories": summary.get("categories", {}),
            "gpus": summary.get("gpus", {}),
            "system": summary.get("system", {}),
            "normalized": summary.get("normalized", {}),
            "energy": summary.get("energy", {}),
            "cost": summary.get("cost", {}),
            "provenance": summary.get("provenance", {}),
            "report_html": render_markdown_file(run_dir / "report.md"),
            "benchmark_start_rel_s": rnd(
                (t0 - timeline_base) if (t0 is not None and timeline_base is not None) else 0, 2
            ),
        }
        entry.update(collect_tasks(run_dir, timeline_base))
        entry["series"] = collect_series(run_dir, timeline_base)
        runs.append(entry)
    return runs


# --------------------------------------------------------------------------- #
# Comparisons, conclusions, docs, environment
# --------------------------------------------------------------------------- #


def collect_comparisons() -> list[dict[str, Any]]:
    if not COMPARISONS.is_dir():
        return []
    out: list[dict[str, Any]] = []
    for directory in sorted(path for path in COMPARISONS.iterdir() if path.is_dir()):
        summary = load_json(directory / "summary.json")
        if summary is None:
            continue
        kind = "unknown"
        rows: list[dict[str, str]] = []
        if (directory / "concurrency-sweep.csv").is_file():
            kind = "concurrency"
            rows = read_csv_rows(directory / "concurrency-sweep.csv")
        elif (directory / "param-sweep.csv").is_file():
            kind = "param-sweep"
            rows = read_csv_rows(directory / "param-sweep.csv")
        elif (directory / "paired-results.csv").is_file():
            kind = "paired"
            rows = read_csv_rows(directory / "paired-results.csv")
        elif (directory / "transport-comparison.csv").is_file():
            kind = "transport"
            rows = read_csv_rows(directory / "transport-comparison.csv")
        elif "differing_samples" in summary:
            kind = "determinism"
        out.append(
            {
                "id": directory.name,
                "kind": kind,
                # A concurrency curve is only meaningful within one transport;
                # the field lets the UI label and separate the two curves.
                "transport": summary.get("transport"),
                "summary": summary,
                "rows": rows,
                "report_html": render_markdown_file(directory / "report.md"),
            }
        )
    return out


def collect_recommendation(comparisons: list[dict[str, Any]]) -> dict[str, Any]:
    """Derive the production recommendation from the api-transport sweep.

    The same numbers appear in `reports/final-report.md` section 10. Deriving
    them here from the same source, rather than restating them in the UI, keeps
    the site from drifting away from the report.
    """
    sweep = next(
        (
            item
            for item in comparisons
            if item["kind"] == "concurrency" and item.get("transport") == "api"
        ),
        None,
    )
    if sweep is None:
        return {}

    runs = sorted(sweep["summary"].get("runs", []), key=lambda row: row["concurrency"])
    if not runs:
        return {}

    baseline = runs[0]
    peak = max(runs, key=lambda row: row["pages_per_s"])
    saturation = None
    for index, row in enumerate(runs[1:], start=1):
        if row["throughput_gain_vs_previous_pct"] < 10:
            saturation = runs[index - 1]
            break

    latency_budgets = []
    for budget in (10, 15, 20, 30, 60):
        affordable = [row for row in runs if row["latency_p95_s"] <= budget]
        if not affordable:
            latency_budgets.append({"budget_s": budget, "concurrency": None})
            continue
        best = max(affordable, key=lambda row: row["pages_per_s"])
        latency_budgets.append(
            {
                "budget_s": budget,
                "concurrency": best["concurrency"],
                "pages_per_s": rnd(best["pages_per_s"], 4),
                "latency_p95_s": rnd(best["latency_p95_s"], 2),
                "cost_per_1000_pages": rnd(best["cost_per_1000_pages"], 4),
                "gain_vs_baseline_pct": rnd(
                    (best["pages_per_s"] / baseline["pages_per_s"] - 1) * 100, 2
                ),
            }
        )

    return {
        "transport": "api",
        "source_comparison": sweep["id"],
        "parameters": [
            {"name": "backend", "value": "hybrid-engine", "why": "本轮唯一完成完整调参与质量评测的后端"},
            {"name": "effort", "value": "medium", "why": "同上；high 未测"},
            {
                "name": "MINERU_PROCESSING_WINDOW_SIZE",
                "value": "128",
                "why": "200 页文档上 64→128 可判定地快 26.70 s；128→256 无可判定收益",
            },
            {
                "name": "MINERU_PDF_RENDER_THREADS",
                "value": "3（默认）",
                "why": "2/3/6 之间无可判定差异，调它没有收益",
            },
            {
                "name": "MINERU_INTRA/INTER_OP_NUM_THREADS",
                "value": "不设置",
                "why": "本轮未扫描，保持运行时默认",
            },
        ],
        "latency_budgets": latency_budgets,
        "peak": {
            "concurrency": peak["concurrency"],
            "pages_per_s": rnd(peak["pages_per_s"], 4),
            "pages_per_hour": rnd(peak["pages_per_s"] * 3600, 0),
        },
        "saturation_concurrency": saturation["concurrency"] if saturation else None,
        "rollback": {
            "MINERU_PROCESSING_WINDOW_SIZE": "64",
            "MINERU_API_MAX_CONCURRENT_REQUESTS": "1",
            "MINERU_PDF_RENDER_THREADS": "3",
            "pdftext": "0.6.3",
            "pypdfium2": "4.30.0",
        },
        "caveats": [
            "pipeline / vlm-engine / hybrid high 三个后端没有质量锚点，"
            "“hybrid-engine medium 最优”本轮无法证明",
            "没有做 2～4 小时长稳测试",
            "api 组每档只有单次测量，相邻档几个百分点的差异是噪声",
            "并发建议基于 30 页单页困难集，真实文档形态分布不同会改变取值",
        ],
    }


CAPACITY_TYPES = [
    {
        "key": "single-native",
        "label": "单页原生 PDF",
        "case_id": "3090-hybrid-medium-w64-c1-native30-api",
        "pages": 1,
        "group": "short",
    },
    {
        "key": "single-raster",
        "label": "单页扫描 PDF",
        "case_id": "3090-hybrid-medium-w64-c1-raster30-api",
        "pages": 1,
        "group": "short",
    },
    {
        "key": "single-hard",
        "label": "单页困难图片",
        "case_id": "3090-hybrid-medium-w64-c1-perf30-api",
        "pages": 1,
        "group": "short",
        "note": "公式/表格/版面难页，最慢的一类单页输入",
    },
    {
        "key": "long50-raster",
        "label": "50 页扫描 PDF",
        "case_id": "3090-hybrid-medium-w64-c1-long50-raster-r3",
        "pages": 50,
        "group": "long",
    },
    {
        "key": "long200-native",
        "label": "200 页原生 PDF",
        "case_id": "3090-hybrid-medium-w256-c1-long200-native-r3",
        "pages": 200,
        "group": "long",
    },
    {
        "key": "long200-raster",
        "label": "200 页扫描 PDF",
        "case_id": "3090-hybrid-medium-w128-c1-long200-raster-r3",
        "pages": 200,
        "group": "long",
    },
]


def benchmark_mean_duration(run_dir: Path) -> float | None:
    values = [
        to_float(row.get("duration_s"))
        for row in read_csv_rows(run_dir / "benchmark_results.csv")
        if row.get("phase") == "benchmark"
    ]
    values = [value for value in values if value is not None]
    return sum(values) / len(values) if values else None


def collect_capacity_model(comparisons: list[dict[str, Any]]) -> dict[str, Any]:
    """Per-document-type service rates plus the concurrency scaling that applies.

    Single-page rates come from api-transport cases directly. Long-document cases
    only exist on the cli transport, so their measured duration has the measured
    per-document process overhead subtracted to reach an api-equivalent estimate.
    Every row carries which of the two it is, because the planning margin should
    differ.
    """
    transport = next(
        (item for item in comparisons if item["kind"] == "transport"), None
    )
    overhead = None
    if transport:
        single = next(
            (
                row
                for row in transport["summary"].get("runs", [])
                if int(row["concurrency"]) == 1
            ),
            None,
        )
        overhead = to_float(single.get("per_document_overhead_s")) if single else None
    if overhead is None:
        return {}

    sweep = next(
        (
            item
            for item in comparisons
            if item["kind"] == "concurrency" and item.get("transport") == "api"
        ),
        None,
    )
    if sweep is None:
        return {}
    sweep_runs = {
        int(row["concurrency"]): row for row in sweep["summary"].get("runs", [])
    }
    baseline_rate = sweep_runs.get(1, {}).get("pages_per_s")
    if not baseline_rate:
        return {}
    scaling = {
        str(level): rnd(sweep_runs[level]["pages_per_s"] / baseline_rate, 3)
        for level in sorted(sweep_runs)
    }

    types: list[dict[str, Any]] = []
    long_ceiling = None
    for spec in CAPACITY_TYPES:
        run_dir = RESULTS / spec["case_id"]
        summary = load_json(run_dir / "summary.json")
        if summary is None:
            continue
        measured_transport = summary.get("meta", {}).get("transport", "cli")
        duration = benchmark_mean_duration(run_dir)
        if duration is None:
            continue

        if measured_transport == "api":
            effective = duration
            basis = "measured"
        else:
            # The cli process cost is per document and independent of page count.
            effective = duration - overhead
            basis = "estimated"

        gpu = next(iter(summary.get("gpus", {}).values()), {})
        gpu_mean = to_float(gpu.get("gpu_util_mean_pct"))
        if spec["group"] == "long" and gpu_mean and duration:
            # Utilisation was averaged over the cli window, which includes the
            # idle process overhead; rescale it onto the api-equivalent window to
            # see how much GPU headroom concurrency could still claim.
            adjusted = gpu_mean * duration / effective
            ceiling = 100 / adjusted if adjusted > 0 else None
            if ceiling:
                long_ceiling = min(long_ceiling or ceiling, ceiling)

        types.append(
            {
                **{k: v for k, v in spec.items() if k != "case_id"},
                "case_id": spec["case_id"],
                "basis": basis,
                "transport": measured_transport,
                "document_seconds": rnd(effective, 2),
                "seconds_per_page": rnd(effective / spec["pages"], 3),
                "gpu_util_mean_pct": rnd(gpu_mean, 1) if gpu_mean else None,
            }
        )

    return {
        "overhead_s": rnd(overhead, 2),
        "scaling": scaling,
        "short_gain": scaling.get("3"),
        "long_gain_ceiling": rnd(long_ceiling, 3) if long_ceiling else None,
        "types": types,
        "queue": {
            "total_slots": 3,
            "interactive_slots": 2,
            "background_slots": 1,
            "split_pages": 10,
        },
        "confidence": [
            {"level": "实测", "text": "单页三类的耗时与延迟直接来自 api 用例"},
            {
                "level": "折算",
                "text": f"长文档为 cli 实测减去实测的每文档开销 {rnd(overhead, 2)} s",
            },
            {
                "level": "推算",
                "text": "长文档的并发放大没有实测，按 GPU 利用率倒推的上限取值，属乐观估计",
            },
            {"level": "外推", "text": "交互队列 P95 用单页困难图片的劣化比例套到其他类型"},
        ],
    }


def collect_conclusions() -> list[dict[str, Any]]:
    """Load the conclusion index and flag the ones that were retracted.

    Two conclusions were superseded once the transport overhead was measured.
    They stay in the index for audit, so the viewer needs to be able to keep
    them out of anything that reads as current advice.
    """
    rows: list[dict[str, Any]] = []
    for row in read_csv_rows(REPORTS / "conclusion-index.csv"):
        entry = dict(row)
        entry["retracted"] = row.get("claim", "").startswith("已作废")
        rows.append(entry)
    return rows


def collect_docs() -> list[dict[str, str]]:
    docs: list[dict[str, str]] = []
    final = REPORTS / "final-report.md"
    if final.is_file():
        docs.append(
            {
                "id": "final-report",
                "title": "最终评测报告",
                "path": "reports/final-report.md",
                "html": render_markdown_file(final),
            }
        )
    readme = REPORTS / "README.md"
    if readme.is_file():
        docs.append(
            {
                "id": "reports-readme",
                "title": "结论目录说明",
                "path": "reports/README.md",
                "html": render_markdown_file(readme),
            }
        )
    titles = {
        "mineru-evaluation-plan.md": "评测方案",
        "result-traceability.md": "结果反查规则",
        "server-deployment-guide.md": "服务器部署指南",
        "server-deployment-log.md": "部署与执行日志",
        "server-bundle-guide.md": "打包分发指南",
    }
    if DOCS.is_dir():
        for path in sorted(DOCS.glob("*.md")):
            docs.append(
                {
                    "id": path.stem,
                    "title": titles.get(path.name, path.stem),
                    "path": f"docs/{path.name}",
                    "html": render_markdown_file(path),
                }
            )
    return docs


def collect_environment(runs: list[dict[str, Any]]) -> dict[str, Any]:
    candidates = [path for path in case_dirs() if (path / "environment.json").is_file()]
    if not candidates:
        return {}
    source = candidates[-1]
    environment = load_json(source / "environment.json") or {}
    commands = environment.get("commands", {})

    def stdout_of(name: str) -> str:
        entry = commands.get(name) or {}
        return (entry.get("stdout") or "").strip()

    cgroup = environment.get("cgroup_v2", {})
    cpu_max = (cgroup.get("cpu_max") or "").strip()
    quota_cores = None
    if cpu_max and " " in cpu_max:
        quota, period = cpu_max.split()[:2]
        if quota.isdigit() and period.isdigit() and int(period):
            quota_cores = int(quota) / int(period)
    memory_max = to_float((cgroup.get("memory_max") or "").strip())

    return {
        "source_case": source.name,
        "captured_utc": environment.get("captured_utc"),
        "host": environment.get("host", {}),
        "gpu_inventory": stdout_of("nvidia_gpu_inventory"),
        "mineru_version": stdout_of("mineru"),
        "python_version": stdout_of("python"),
        "driver_line": next(
            (line for line in stdout_of("nvidia_smi").splitlines() if "Driver Version" in line), ""
        ),
        "api_health": (environment.get("api_health") or {}).get("parsed") or {},
        "cpu_quota_cores": quota_cores,
        "memory_max_gib": rnd(memory_max / (1024**3) if memory_max else None, 1),
    }


def collect_manifests() -> dict[str, Any]:
    subset = load_json(MANIFESTS / "server-subset-summary.json") or {}
    outputs = subset.get("outputs", {})
    table = []
    for name, info in sorted(outputs.items()):
        table.append(
            {
                "name": name,
                "rows": info.get("rows"),
                "sha256": info.get("sha256"),
                "sample_count": len(info.get("sample_ids") or []),
            }
        )
    return {
        "seed": subset.get("seed"),
        "created_utc": subset.get("created_utc"),
        "subsets": table,
        "perf_samples": collect_perf_samples(),
        "samples_published": samples_enabled(),
    }


def publish_sample_asset(source: Path, sample_id: str) -> tuple[str, str]:
    """Publish the exact benchmark input plus a clearly-labelled PDF derivative."""
    target_dir = SITE / "samples" / "server-perf-30"
    target_dir.mkdir(parents=True, exist_ok=True)
    source_target = target_dir / f"{sample_id}{source.suffix.lower()}"
    pdf_target = target_dir / f"{sample_id}.pdf"

    if (
        not source_target.is_file()
        or source_target.stat().st_size != source.stat().st_size
        or source_target.stat().st_mtime < source.stat().st_mtime
    ):
        shutil.copy2(source, source_target)

    if not pdf_target.is_file() or pdf_target.stat().st_mtime < source.stat().st_mtime:
        from PIL import Image

        with Image.open(source) as image:
            if image.mode in {"RGBA", "LA"}:
                background = Image.new("RGB", image.size, "white")
                background.paste(image, mask=image.getchannel("A"))
                pdf_image = background
            else:
                pdf_image = image.convert("RGB")
            pdf_image.save(pdf_target, "PDF", resolution=150.0)

    relative = "samples/server-perf-30"
    return (
        f"./{relative}/{source_target.name}",
        f"./{relative}/{pdf_target.name}",
    )


def samples_enabled() -> bool:
    """Whether to copy dataset pages into the published site.

    OmniDocBench is licensed for research use and forbids redistributing its
    pages, so a site that will be deployed publicly must not carry them. The
    default is therefore off, and the local opt-in has to be explicit; a build
    machine that never sets the variable cannot publish them by accident.
    """
    return os.getenv("MINERU_SITE_PUBLISH_SAMPLES", "").strip().lower() in {
        "1",
        "true",
        "yes",
        "on",
    }


def collect_perf_samples() -> list[dict[str, Any]]:
    if not samples_enabled():
        return []
    manifest = MANIFESTS / "server-perf-30.csv"
    samples: list[dict[str, Any]] = []
    for row in read_csv_rows(manifest):
        source = (manifest.parent / row.get("path", "")).resolve()
        if not source.is_file():
            continue
        sample_id = row.get("sample_id") or row.get("id") or source.stem
        source_url, pdf_url = publish_sample_asset(source, sample_id)
        samples.append(
            {
                "id": row.get("id") or sample_id,
                "sample_id": sample_id,
                "category": row.get("category") or "—",
                "pages": int(to_float(row.get("pages")) or 0),
                "subset": row.get("subset") or "—",
                "language": row.get("language") or "—",
                "layout": row.get("layout") or "—",
                "special_issues": row.get("special_issues") or "",
                "source_sha256": row.get("source_sha256") or "",
                "source_relpath": row.get("source_relpath") or source.name,
                "source_bytes": source.stat().st_size,
                "source_type": source.suffix.lstrip(".").upper(),
                "source_url": source_url,
                "pdf_url": pdf_url,
                "pdf_is_derivative": True,
            }
        )
    return samples


# --------------------------------------------------------------------------- #
# Main
# --------------------------------------------------------------------------- #


SOURCE_DIRS = (RESULTS, REPORTS, MANIFESTS, DOCS)


def source_fingerprint() -> tuple[int, float]:
    """Cheap change detector: (file count, newest mtime) over the inputs.

    `serve_site.py` compares this between requests, so a case that finished after
    the server started is picked up on the next refresh without a restart.
    """
    count = 0
    newest = 0.0
    for root in SOURCE_DIRS:
        if not root.is_dir():
            continue
        for path in root.rglob("*"):
            if path.is_dir():
                continue
            if path.suffix in {".log", ".stdout", ".stderr"}:
                continue
            count += 1
            try:
                newest = max(newest, path.stat().st_mtime)
            except OSError:
                continue
    return count, round(newest, 3)


def build_payload() -> dict[str, Any]:
    """Scan every input directory and return the whole viewer payload."""
    runs = collect_runs()
    comparisons = collect_comparisons()
    return {
        "generated_utc": datetime.now(timezone.utc).isoformat(timespec="seconds"),
        "workspace": WORKSPACE.name,
        "environment": collect_environment(runs),
        "manifests": collect_manifests(),
        "runs": runs,
        "comparisons": comparisons,
        "recommendation": collect_recommendation(comparisons),
        "capacity": collect_capacity_model(comparisons),
        "conclusions": collect_conclusions(),
        "docs": collect_docs(),
    }


def serialize(payload: dict[str, Any]) -> str:
    body = json.dumps(payload, ensure_ascii=False, separators=(",", ":"))
    return f"window.BENCH_DATA = {body};\n"


def write_data_js(payload: dict[str, Any] | None = None) -> Path:
    payload = payload if payload is not None else build_payload()
    SITE.mkdir(parents=True, exist_ok=True)
    target = SITE / "data.js"
    target.write_text(serialize(payload), encoding="utf-8")
    return target


def summarize(payload: dict[str, Any], target: Path | None = None) -> None:
    if target is not None:
        size_kb = target.stat().st_size / 1024
        print(f"wrote {target.relative_to(WORKSPACE)}  ({size_kb:.0f} KiB)")
    print(f"  cases        : {len(payload['runs'])}")
    print(f"  comparisons  : {len(payload['comparisons'])}")
    print(f"  conclusions  : {len(payload['conclusions'])}")
    print(f"  capacity     : {len(payload.get('capacity', {}).get('types', []))} 类文档")
    print(f"  documents    : {len(payload['docs'])}")


def main() -> int:
    payload = build_payload()
    target = write_data_js(payload)
    summarize(payload, target)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
