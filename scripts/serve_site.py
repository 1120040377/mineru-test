#!/usr/bin/env python3
"""Serve the built Vue results viewer with data rebuilt on every page load.

`web/dist/data.js` is not treated as the live source: this server regenerates it from
`results/`, `reports/`, `manifests/` and `docs/` whenever those directories have
changed, so a case that finished after the server started shows up on the next
browser refresh. No new case has to be registered anywhere.

    python scripts/serve_site.py                 # http://127.0.0.1:8787
    python scripts/serve_site.py --port 9000
    python scripts/serve_site.py --no-browser
    python scripts/serve_site.py --host 0.0.0.0  # 让同网段的机器也能看

Build or refresh the static export first:

    cd web && npm run build
"""

from __future__ import annotations

import argparse
import functools
import http.server
import socketserver
import sys
import threading
import webbrowser
from pathlib import Path

WORKSPACE = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(WORKSPACE / "scripts"))

import build_site  # noqa: E402

SITE = WORKSPACE / "web" / "dist"


class DataCache:
    """Holds the rendered data.js and rebuilds it when the inputs change."""

    def __init__(self) -> None:
        self._lock = threading.Lock()
        self._fingerprint: tuple[int, float] | None = None
        self._body: bytes = b""
        self._counts = ""

    def body(self) -> bytes:
        with self._lock:
            fingerprint = build_site.source_fingerprint()
            if fingerprint != self._fingerprint:
                payload = build_site.build_payload()
                self._body = build_site.serialize(payload).encode("utf-8")
                self._fingerprint = fingerprint
                self._counts = (
                    f"{len(payload['runs'])} 个用例 / "
                    f"{len(payload['comparisons'])} 组对比 / "
                    f"{len(payload['conclusions'])} 条结论 / "
                    f"{len(payload['docs'])} 份文档"
                )
                print(f"[data] 重新扫描完成：{self._counts}（{len(self._body) / 1024:.0f} KiB）")
            return self._body

    def warm(self) -> str:
        self.body()
        return self._counts


class Handler(http.server.SimpleHTTPRequestHandler):
    cache: DataCache

    def __init__(self, *args, **kwargs) -> None:
        super().__init__(*args, directory=str(SITE), **kwargs)

    def do_GET(self) -> None:  # noqa: N802 - stdlib naming
        if self.path.split("?")[0] in {"/data.js", "/site/data.js"}:
            body = self.cache.body()
            self.send_response(200)
            self.send_header("Content-Type", "application/javascript; charset=utf-8")
            self.send_header("Content-Length", str(len(body)))
            self.send_header("Cache-Control", "no-store")
            self.end_headers()
            self.wfile.write(body)
            return
        super().do_GET()

    def end_headers(self) -> None:
        self.send_header("Cache-Control", "no-store")
        super().end_headers()

    def log_message(self, fmt: str, *args) -> None:
        if "/data.js" in str(args[0] if args else ""):
            return
        sys.stderr.write("[http] %s\n" % (fmt % args))


class Server(socketserver.ThreadingTCPServer):
    daemon_threads = True
    allow_reuse_address = True


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--host", default="127.0.0.1")
    parser.add_argument("--port", type=int, default=8787)
    parser.add_argument("--no-browser", action="store_true", help="不要自动打开浏览器")
    args = parser.parse_args()

    if not (SITE / "index.html").is_file():
        print(f"缺少 {SITE / 'index.html'}；请先在 web 目录运行 npm run build", file=sys.stderr)
        return 1

    cache = DataCache()
    print("首次扫描 results/ …")
    counts = cache.warm()

    handler = functools.partial(Handler)
    Handler.cache = cache

    with Server((args.host, args.port), handler) as httpd:
        url = f"http://{'127.0.0.1' if args.host == '0.0.0.0' else args.host}:{args.port}/"
        print(f"\n  结果浏览器：{url}")
        print(f"  当前数据：{counts}")
        print("  每次刷新页面都会重新扫描 results/，新用例无需注册。")
        print("  Ctrl+C 停止。\n")
        if not args.no_browser:
            threading.Timer(0.4, lambda: webbrowser.open(url)).start()
        try:
            httpd.serve_forever()
        except KeyboardInterrupt:
            print("\n已停止。")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
