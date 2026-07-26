#!/usr/bin/env python3
"""Execute commands and transfer files using credentials in 服务器信息.md.

The password is read at runtime and is never printed or passed on the command
line. The first host key is stored locally (trust on first use); later
connections reject a changed key.
"""

from __future__ import annotations

import argparse
import base64
import hashlib
import re
import sys
import time
from pathlib import Path, PurePosixPath

import paramiko


WORKSPACE = Path(__file__).resolve().parent.parent
DEFAULT_INFO = WORKSPACE / "服务器信息.md"
DEFAULT_KNOWN_HOSTS = WORKSPACE / ".server_known_hosts"


def parse_args() -> argparse.Namespace:
    parser = argparse.ArgumentParser()
    parser.add_argument("--info", type=Path, default=DEFAULT_INFO)
    parser.add_argument("--known-hosts", type=Path, default=DEFAULT_KNOWN_HOSTS)
    parser.add_argument("--connect-timeout", type=float, default=20)
    subparsers = parser.add_subparsers(dest="action", required=True)

    exec_parser = subparsers.add_parser("exec")
    exec_parser.add_argument("--command", required=True)
    exec_parser.add_argument("--timeout", type=float, default=120)

    put_parser = subparsers.add_parser("put")
    put_parser.add_argument("local", type=Path)
    put_parser.add_argument("remote")

    get_parser = subparsers.add_parser("get")
    get_parser.add_argument("remote")
    get_parser.add_argument("local", type=Path)
    return parser.parse_args()


def markdown_field(text: str, name: str) -> str:
    pattern = rf"^\|\s*{re.escape(name)}\s*\|\s*`([^`]+)`\s*\|"
    match = re.search(pattern, text, flags=re.MULTILINE)
    if not match:
        raise ValueError(f"missing field in server info: {name}")
    return match.group(1).strip()


def load_credentials(path: Path) -> tuple[str, int, str, str]:
    text = path.read_text(encoding="utf-8")
    host = markdown_field(text, "SSH 主机")
    port = int(markdown_field(text, "SSH 端口"))
    username = markdown_field(text, "登录用户")
    password = markdown_field(text, "登录密码")
    return host, port, username, password


def fingerprint(key: paramiko.PKey) -> str:
    digest = hashlib.sha256(key.asbytes()).digest()
    encoded = base64.b64encode(digest).decode("ascii").rstrip("=")
    return f"SHA256:{encoded}"


class SaveFirstHostKey(paramiko.MissingHostKeyPolicy):
    def __init__(self, known_hosts: Path):
        self.known_hosts = known_hosts

    def missing_host_key(
        self,
        client: paramiko.SSHClient,
        hostname: str,
        key: paramiko.PKey,
    ) -> None:
        client.get_host_keys().add(hostname, key.get_name(), key)
        self.known_hosts.parent.mkdir(parents=True, exist_ok=True)
        client.save_host_keys(str(self.known_hosts))
        print(
            f"trusted_new_host_key host={hostname} "
            f"type={key.get_name()} fingerprint={fingerprint(key)}",
            flush=True,
        )


def connect(args: argparse.Namespace) -> paramiko.SSHClient:
    host, port, username, password = load_credentials(args.info.resolve())
    client = paramiko.SSHClient()
    if args.known_hosts.exists():
        client.load_host_keys(str(args.known_hosts.resolve()))
    client.set_missing_host_key_policy(SaveFirstHostKey(args.known_hosts.resolve()))
    client.connect(
        hostname=host,
        port=port,
        username=username,
        password=password,
        timeout=args.connect_timeout,
        banner_timeout=args.connect_timeout,
        auth_timeout=args.connect_timeout,
        look_for_keys=False,
        allow_agent=False,
    )
    transport = client.get_transport()
    if transport is None:
        raise RuntimeError("SSH transport was not established")
    key = transport.get_remote_server_key()
    print(
        f"connected host={host} port={port} user={username} "
        f"host_key={fingerprint(key)}",
        flush=True,
    )
    return client


def execute(
    client: paramiko.SSHClient,
    command: str,
    timeout: float,
) -> int:
    _, stdout, stderr = client.exec_command(command, timeout=timeout)
    channel = stdout.channel
    channel.settimeout(1.0)
    started = time.monotonic()
    while True:
        while channel.recv_ready():
            sys.stdout.buffer.write(channel.recv(65536))
            sys.stdout.buffer.flush()
        while channel.recv_stderr_ready():
            sys.stderr.buffer.write(channel.recv_stderr(65536))
            sys.stderr.buffer.flush()
        if channel.exit_status_ready():
            while channel.recv_ready():
                sys.stdout.buffer.write(channel.recv(65536))
            while channel.recv_stderr_ready():
                sys.stderr.buffer.write(channel.recv_stderr(65536))
            sys.stdout.buffer.flush()
            sys.stderr.buffer.flush()
            return channel.recv_exit_status()
        if time.monotonic() - started > timeout:
            channel.close()
            raise TimeoutError(f"remote command timed out after {timeout}s")
        time.sleep(0.1)


def ensure_remote_parent(sftp: paramiko.SFTPClient, remote: str) -> None:
    parent = PurePosixPath(remote).parent
    current = PurePosixPath("/")
    for part in parent.parts[1:]:
        current /= part
        try:
            sftp.stat(str(current))
        except FileNotFoundError:
            sftp.mkdir(str(current))


def put_file(
    client: paramiko.SSHClient,
    local: Path,
    remote: str,
) -> None:
    local = local.resolve()
    total = local.stat().st_size
    last_reported = -1

    def callback(transferred: int, _: int) -> None:
        nonlocal last_reported
        percent = int(transferred * 100 / total) if total else 100
        bucket = percent // 5
        if bucket != last_reported:
            last_reported = bucket
            print(
                f"upload progress={min(percent, 100)}% "
                f"bytes={transferred}/{total}",
                flush=True,
            )

    with client.open_sftp() as sftp:
        ensure_remote_parent(sftp, remote)
        sftp.put(str(local), remote, callback=callback, confirm=True)
        remote_size = sftp.stat(remote).st_size
    if remote_size != total:
        raise ValueError(f"uploaded size mismatch: local={total}, remote={remote_size}")
    print(f"uploaded local={local} remote={remote} bytes={total}", flush=True)


def get_file(
    client: paramiko.SSHClient,
    remote: str,
    local: Path,
) -> None:
    local = local.resolve()
    local.parent.mkdir(parents=True, exist_ok=True)
    with client.open_sftp() as sftp:
        remote_size = sftp.stat(remote).st_size
        sftp.get(remote, str(local))
    local_size = local.stat().st_size
    if local_size != remote_size:
        raise ValueError(
            f"downloaded size mismatch: remote={remote_size}, local={local_size}"
        )
    print(f"downloaded remote={remote} local={local} bytes={local_size}", flush=True)


def main() -> int:
    args = parse_args()
    client = connect(args)
    try:
        if args.action == "exec":
            return execute(client, args.command, args.timeout)
        if args.action == "put":
            put_file(client, args.local, args.remote)
            return 0
        if args.action == "get":
            get_file(client, args.remote, args.local)
            return 0
        raise ValueError(f"unknown action: {args.action}")
    finally:
        client.close()


if __name__ == "__main__":
    raise SystemExit(main())
