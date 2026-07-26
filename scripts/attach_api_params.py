#!/usr/bin/env python3
"""Attach the API launch parameters to cases that ran before they were recorded.

Cases executed before `capture_environment.py` learned to record the API
configuration have no parameter evidence inside their result directory. The case
id is not evidence — it is a label someone typed. What *is* evidence is when each
API was started (`logs/api-<label>.env`, written at launch) and when each case
ran (`run_meta.json`).

For each case this picks the API whose launch is the latest one at or before the
benchmark start, and requires that no other API was launched before the
benchmark finished. If a case cannot be attributed unambiguously it is skipped
and reported, never guessed.
"""

from __future__ import annotations

import argparse
import json
import shutil
from pathlib import Path


def parse_args() -> argparse.Namespace:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--bench-root", type=Path, required=True)
    parser.add_argument("--results-root", type=Path, required=True)
    parser.add_argument("--apply", action="store_true", help="Write the files")
    return parser.parse_args()


def main() -> int:
    args = parse_args()
    log_dir = args.bench_root / "logs"

    launches = sorted(
        ((path.stat().st_mtime, path) for path in log_dir.glob("api-*.env")),
        key=lambda item: item[0],
    )
    if not launches:
        print("no api-*.env files found")
        return 1

    attached = skipped = existing = 0
    for run_dir in sorted(args.results_root.iterdir()):
        meta_path = run_dir / "run_meta.json"
        if not meta_path.is_file():
            continue
        target = run_dir / "api-launch-env.txt"
        if target.exists():
            existing += 1
            continue

        meta = json.loads(meta_path.read_text(encoding="utf-8"))
        start = float(meta["benchmark_start_epoch"])
        end = float(meta["benchmark_end_epoch"])

        before = [item for item in launches if item[0] <= start]
        if not before:
            print(f"SKIP {run_dir.name}: no API launch at or before benchmark start")
            skipped += 1
            continue
        chosen_mtime, chosen_path = before[-1]

        later = [item for item in launches if chosen_mtime < item[0] < end]
        if later:
            names = ", ".join(path.name for _, path in later)
            print(f"SKIP {run_dir.name}: another API started mid-run ({names})")
            skipped += 1
            continue

        print(
            f"{'ATTACH' if args.apply else 'WOULD ATTACH'} {run_dir.name} "
            f"<- {chosen_path.name} (launch {chosen_mtime:.0f} <= start {start:.0f})"
        )
        if args.apply:
            shutil.copyfile(chosen_path, target)
            evidence = {
                "source": str(chosen_path),
                "source_mtime_epoch": chosen_mtime,
                "benchmark_start_epoch": start,
                "benchmark_end_epoch": end,
                "rule": "latest API launch at or before benchmark start, "
                "with no other launch before benchmark end",
            }
            (run_dir / "api-launch-env-provenance.json").write_text(
                json.dumps(evidence, ensure_ascii=False, indent=2) + "\n",
                encoding="utf-8",
            )
        attached += 1

    print(
        f"attached={attached} skipped={skipped} already_present={existing} "
        f"apply={args.apply}"
    )
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
