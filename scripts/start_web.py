"""可靠启动 Web 服务：选择空闲端口，就绪后打开无缓存的页面。"""
from __future__ import annotations

import socket
import sys
import threading
import time
import urllib.request
import webbrowser
from pathlib import Path

import uvicorn


ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

HOST = "127.0.0.1"
PORT_START = 8010
PORT_END = 8019


def find_available_port() -> int:
    """避开仍占用 8010 的旧服务，保证本次打开的是当前目录的程序。"""
    for port in range(PORT_START, PORT_END + 1):
        with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as sock:
            try:
                sock.bind((HOST, port))
            except OSError:
                continue
            return port
    raise RuntimeError(f"端口 {PORT_START}-{PORT_END} 均被占用")


def open_browser_when_ready(port: int) -> None:
    """等待健康检查成功，再用带时间标记的 URL 打开最新页面。"""
    health_url = f"http://{HOST}:{port}/api/health"
    page_url = f"http://{HOST}:{port}/?v={int(time.time())}"
    deadline = time.time() + 90
    while time.time() < deadline:
        try:
            with urllib.request.urlopen(health_url, timeout=1) as response:
                if response.status == 200:
                    webbrowser.open_new_tab(page_url)
                    return
        except OSError:
            time.sleep(0.5)
    print(f"[WARN] 服务尚未响应，请稍后手动打开：{page_url}", flush=True)


def main() -> None:
    port = find_available_port()
    print("=" * 62, flush=True)
    print("带钢表面质检智能体", flush=True)
    print(f"程序脚本：{__file__}", flush=True)
    print(f"访问地址：http://{HOST}:{port}/", flush=True)
    print("请在浏览器中保持本窗口运行；关闭本窗口即可停止服务。", flush=True)
    print("=" * 62, flush=True)

    threading.Thread(target=open_browser_when_ready, args=(port,), daemon=True).start()
    uvicorn.run("server.app:app", host=HOST, port=port, log_level="warning")


if __name__ == "__main__":
    try:
        main()
    except Exception as exc:
        print(f"[ERROR] {exc}", flush=True)
        raise
