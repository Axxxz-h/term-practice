"""Single-process entry point for the portable local build.

Serves the API, static frontend and in-process background worker from one process on one port.
"""

from __future__ import annotations

import json
import logging
import socket
import sys
import threading
import urllib.request
import webbrowser

import uvicorn

from app.core.settings import Settings


def _browser_url(host: str, port: int) -> str:
    display_host = "localhost" if host in {"127.0.0.1", "0.0.0.0", "::1", "::"} else host
    return f"http://{display_host}:{port}"


def _existing_server_healthy(host: str, port: int) -> bool:
    probe_host = "127.0.0.1" if host in {"0.0.0.0", "::", "::1"} else host
    try:
        with urllib.request.urlopen(f"http://{probe_host}:{port}/health", timeout=1.0) as response:
            payload = json.loads(response.read().decode("utf-8"))
            return response.status == 200 and payload.get("status") == "ok"
    except (OSError, ValueError):
        return False


def _port_is_available(host: str, port: int) -> bool:
    family = socket.AF_INET6 if ":" in host else socket.AF_INET
    with socket.socket(family, socket.SOCK_STREAM) as probe:
        probe.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)
        try:
            probe.bind((host, port))
        except OSError:
            return False
    return True


def main() -> int:
    logging.basicConfig(
        level=logging.INFO,
        format="%(asctime)s %(levelname)s %(name)s: %(message)s",
    )
    settings = Settings()
    settings.validate_for_startup()
    settings.data_path.mkdir(parents=True, exist_ok=True)
    url = _browser_url(settings.host, settings.port)

    if _existing_server_healthy(settings.host, settings.port):
        print(f"期末练场已经在运行：{url}")
        if settings.open_browser:
            webbrowser.open(url)
        return 0

    if not _port_is_available(settings.host, settings.port):
        print(
            f"端口 {settings.port} 已被其他程序占用。\n"
            "请关闭占用该端口的程序，或在 .env 中设置 PORT=3001 后重新启动。",
            file=sys.stderr,
        )
        return 1

    print(f"期末练场正在启动：{url}")
    print(f"本地数据目录：{settings.data_path}")
    print("关闭此窗口或按 Ctrl+C 即可停止服务。")

    if settings.open_browser:
        timer = threading.Timer(1.2, lambda: webbrowser.open(url))
        timer.daemon = True
        timer.start()

    from app.main import app

    try:
        uvicorn.run(app, host=settings.host, port=settings.port, log_level="warning")
    except KeyboardInterrupt:
        pass
    return 0


if __name__ == "__main__":
    raise SystemExit(main())