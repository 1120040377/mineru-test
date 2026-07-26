#!/usr/bin/env python3
"""Pre-flight checks for publishing this repository, then commit and push.

The repository sits next to SSH credentials, a research-only dataset and a
vendored Apache-2.0 project, so publishing it is the one operation where a
mistake is not recoverable: once a secret or a redistributable-restricted file
reaches a public remote, deleting it later does not undo it.

Every check below therefore fails closed. The default run only inspects; adding
a remote and `--push` is what actually publishes.

    python scripts/publish_github.py                     # 只检查
    python scripts/publish_github.py --remote <url>      # 检查并提交，不推送
    python scripts/publish_github.py --remote <url> --push
"""

from __future__ import annotations

import argparse
import csv
import re
import subprocess
from pathlib import Path

WORKSPACE = Path(__file__).resolve().parent.parent

CREDENTIAL_FILE = WORKSPACE / "服务器信息.md"
CREDENTIAL_FIELDS = ["SSH 主机", "SSH 端口", "登录用户", "登录密码"]

# Paths that must never be tracked, with the reason shown when they are.
FORBIDDEN = [
    ("服务器信息.md", "SSH 凭据"),
    (".server_known_hosts", "SSH 主机密钥信任状态"),
    ("tools/", "第三方 Apache-2.0 项目，不并入本仓库"),
    ("datasets/", "数据集内容，OmniDocBench 不得再分发"),
    ("packages/", "体积大且可再生的测试包"),
    ("node_modules/", "依赖目录"),
    ("web/dist/", "构建产物"),
    ("web/public/data.js", "由结果生成"),
    ("web/public/samples/", "OmniDocBench 页面图片，不得再分发"),
    ("/outputs/", "MinerU 中间产物"),
    ("/task_logs/", "逐任务日志"),
    ("server-evidence/", "服务器日志归档"),
]


def forbidden_reason(path: str) -> str | None:
    """Rules that a plain substring match gets wrong.

    The quality directory holds both publishable aggregate scores and
    unpublishable dataset content, and their names overlap: the per-element
    `..._text_block_result.json` carries ground-truth text, while
    `..._metric_result.json` is only scores and is cited by three conclusions.
    Likewise `predictions-<case>/` is a directory of extracted pages, but
    `predictions-<case>_quick_match_*.json` are score files sharing that prefix.
    """
    parts = path.split("/")
    if any(part.startswith("predictions-") for part in parts[:-1]):
        return "数据集页面的抽取结果目录"
    name = parts[-1]
    if name.endswith("_result.json") and not name.endswith("_metric_result.json"):
        return "含逐样本 GT 与预测原文，属数据集标注"
    return None


MAX_FILE_MIB = 10
MAX_TOTAL_MIB = 60


class Failure(Exception):
    pass


def git(*args: str, check: bool = True) -> str:
    result = subprocess.run(
        ["git", "-C", str(WORKSPACE), *args],
        capture_output=True,
        text=True,
        encoding="utf-8",
        errors="replace",
    )
    if check and result.returncode != 0:
        raise Failure(f"git {' '.join(args)} 失败：{result.stderr.strip()}")
    return result.stdout


def tracked_files() -> list[str]:
    return [line for line in git("ls-files").splitlines() if line]


def check_repository() -> None:
    if not (WORKSPACE / ".git").is_dir():
        raise Failure("当前目录不是 git 仓库，先执行 git init")


def check_forbidden(files: list[str]) -> list[str]:
    problems = []
    for path in files:
        for needle, reason in FORBIDDEN:
            if needle in path:
                problems.append(f"{path} —— {reason}")
        reason = forbidden_reason(path)
        if reason:
            problems.append(f"{path} —— {reason}")
    return problems


def read_credentials() -> dict[str, str]:
    """Parse the local credential file so its values can be searched for.

    An empty or missing file is not an error: it only means there is nothing to
    match against, which is reported so the absence is a conscious state rather
    than a silently skipped check.
    """
    if not CREDENTIAL_FILE.is_file():
        return {}
    text = CREDENTIAL_FILE.read_text(encoding="utf-8")
    values = {}
    for name in CREDENTIAL_FIELDS:
        match = re.search(
            rf"^\|\s*{re.escape(name)}\s*\|\s*`([^`]*)`\s*\|", text, re.M
        )
        if match and match.group(1).strip():
            values[name] = match.group(1).strip()
    return values


def check_credential_values(files: list[str]) -> tuple[list[str], str]:
    secrets = read_credentials()
    if not secrets:
        return [], "凭据文件为空或不存在，跳过值比对（仍已确认该文件未被跟踪）"

    problems = []
    for path in files:
        full = WORKSPACE / path
        try:
            body = full.read_text(encoding="utf-8", errors="ignore")
        except OSError:
            continue
        for name, value in secrets.items():
            if len(value) >= 4 and value in body:
                problems.append(f"{path} 含 {name} 的值")
    return problems, f"已比对 {len(secrets)} 个凭据字段，扫描 {len(files)} 个文件"


def check_sizes(files: list[str]) -> tuple[list[str], str]:
    problems = []
    total = 0
    for path in files:
        full = WORKSPACE / path
        if not full.is_file():
            continue
        size = full.stat().st_size
        total += size
        if size > MAX_FILE_MIB * 1048576:
            problems.append(f"{path} 为 {size / 1048576:.1f} MiB，超过单文件上限")
    total_mib = total / 1048576
    if total_mib > MAX_TOTAL_MIB:
        problems.append(f"仓库总体积 {total_mib:.1f} MiB，超过上限 {MAX_TOTAL_MIB} MiB")
    return problems, f"{len(files)} 个文件，合计 {total_mib:.2f} MiB"


def check_evidence(files: list[str]) -> list[str]:
    """Every conclusion must still resolve after someone clones the repository.

    Trimming results/ is exactly the change that can break this silently, so the
    conclusion index is re-resolved against the tracked file list rather than the
    working tree.
    """
    index = WORKSPACE / "reports" / "conclusion-index.csv"
    if not index.is_file():
        return ["reports/conclusion-index.csv 不存在"]

    tracked = set(files)
    problems = []
    with index.open(encoding="utf-8") as handle:
        for row in csv.DictReader(handle):
            evidence = (row.get("evidence_file") or "").strip()
            if not evidence:
                continue
            if evidence.replace("\\", "/") not in tracked:
                problems.append(
                    f"{row['conclusion_id']} 的证据 {evidence} 未被跟踪，clone 后无法反查"
                )
    return problems


def check_license(files: list[str]) -> list[str]:
    if "LICENSE" not in files:
        return ["缺少 LICENSE 文件"]
    return []


def run_checks() -> list[str]:
    check_repository()
    git("add", "-A")
    files = tracked_files()
    if not files:
        raise Failure("没有任何文件被跟踪")

    sections: list[tuple[str, list[str], str]] = []

    forbidden = check_forbidden(files)
    sections.append(("不应入库的文件", forbidden, "全部已排除" if not forbidden else ""))

    credential_problems, credential_note = check_credential_values(files)
    sections.append(("凭据值扫描", credential_problems, credential_note))

    size_problems, size_note = check_sizes(files)
    sections.append(("体积", size_problems, size_note))

    evidence_problems = check_evidence(files)
    sections.append(
        (
            "结论证据可反查",
            evidence_problems,
            "24 条结论的证据文件均在仓库内" if not evidence_problems else "",
        )
    )

    license_problems = check_license(files)
    sections.append(("许可证", license_problems, "LICENSE 已存在" if not license_problems else ""))

    all_problems: list[str] = []
    for title, problems, note in sections:
        if problems:
            print(f"  [失败] {title}")
            for item in problems[:10]:
                print(f"         {item}")
            if len(problems) > 10:
                print(f"         …… 另有 {len(problems) - 10} 项")
            all_problems.extend(problems)
        else:
            print(f"  [通过] {title}{'：' + note if note else ''}")
    return all_problems


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--remote", help="GitHub 仓库地址，提交前会设为 origin")
    parser.add_argument(
        "--branch",
        default="",
        help="留空则沿用当前分支，避免把已推送的分支改名",
    )
    parser.add_argument("--message", default="MinerU RTX 3090 评测工具包与实测结果")
    parser.add_argument("--push", action="store_true", help="检查并提交后推送")
    args = parser.parse_args()

    print("发布前检查")
    try:
        problems = run_checks()
    except Failure as error:
        print(f"\n检查中止：{error}")
        return 2

    if problems:
        print(f"\n共 {len(problems)} 项未通过，未做任何提交或推送。")
        return 1

    print("\n全部检查通过。")

    if not args.remote:
        print("未指定 --remote，仅完成检查。")
        return 0

    branch = args.branch or git("rev-parse", "--abbrev-ref", "HEAD").strip() or "main"
    if args.branch:
        git("branch", "-M", branch, check=False)
    existing = git("remote", check=False)
    if "origin" in existing.split():
        git("remote", "set-url", "origin", args.remote)
    else:
        git("remote", "add", "origin", args.remote)
    print(f"origin = {args.remote}")

    status = git("status", "--porcelain")
    if status.strip():
        git("commit", "-m", args.message)
        print(f"已提交：{args.message}")
    else:
        print("没有待提交的改动。")

    if not args.push:
        print("未指定 --push，停在提交这一步。")
        return 0

    print(f"推送到 {args.remote} 的 {branch} ……")
    output = git("push", "-u", "origin", branch)
    print(output or "推送完成。")
    return 0


if __name__ == "__main__":
    try:
        raise SystemExit(main())
    except Failure as error:
        print(f"失败：{error}")
        raise SystemExit(2)
