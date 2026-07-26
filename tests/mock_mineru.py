#!/usr/bin/env python3
"""Tiny MinerU CLI stand-in used to smoke-test the benchmark harness."""

from __future__ import annotations

import argparse
import time
from pathlib import Path


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("-p", "--path", required=True, type=Path)
    parser.add_argument("-o", "--output", required=True, type=Path)
    parser.add_argument("--api-url")
    parser.add_argument("-b", "--backend")
    parser.add_argument("--effort")
    args = parser.parse_args()

    args.output.mkdir(parents=True, exist_ok=True)
    time.sleep(0.05)
    (args.output / "result.md").write_text(
        f"# mock result\n\ninput={args.path.name}\n",
        encoding="utf-8",
    )
    return 0


if __name__ == "__main__":
    raise SystemExit(main())

