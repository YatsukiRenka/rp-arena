# -*- coding: utf-8 -*-
# SPDX-License-Identifier: AGPL-3.0-only
"""Windows 桌面启动器：承载 Core 生命周期，浏览器继续显示既有 Vue 界面。

该文件既可由源码直接运行，也会作为 PyInstaller 的 Windows EXE 入口。它不复制
任何业务界面；只负责单实例检测、服务启动、打开浏览器与给普通用户一个明确的退出入口。
"""

from __future__ import annotations

import json
import sys
import threading
import time
import urllib.request
import webbrowser
from typing import List, Optional

from werkzeug.serving import make_server

import rp_arena


def _base_url(host: str, port: int) -> str:
    host = host or '127.0.0.1'
    if ':' in host and not host.startswith('['):
        host = f'[{host}]'
    return f'http://{host}:{port}'


def _about(url: str, timeout: float = 0.5) -> Optional[dict]:
    try:
        with urllib.request.urlopen(f'{url}/api/about', timeout=timeout) as response:
            if response.status != 200:
                return None
            data = json.loads(response.read().decode('utf-8'))
            return data if isinstance(data, dict) else None
    except (OSError, ValueError, json.JSONDecodeError):
        return None


def _wait_until_ready(url: str, timeout: float = 10.0) -> bool:
    deadline = time.monotonic() + timeout
    while time.monotonic() < deadline:
        about = _about(url)
        if about and about.get('name') == 'RP Arena':
            return True
        time.sleep(0.1)
    return False


def _open_browser(url: str) -> None:
    try:
        webbrowser.open(url, new=1)
    except Exception:
        # 状态窗口仍会显示 URL，用户可自行复制；不能因浏览器关联异常退出服务。
        pass


def _show_error(message: str) -> None:
    try:
        import tkinter.messagebox as messagebox
        messagebox.showerror('RP Arena 无法启动', message)
    except Exception:
        print(message, file=sys.stderr)


def _show_status_window(server, url: str) -> int:
    """提供一个轻量、可关闭的运行状态窗口；关闭即干净停止本地 Flask 服务。"""
    try:
        import tkinter as tk
    except Exception as exc:
        _show_error(f'无法创建桌面状态窗口：{exc}\n\n请使用 --headless 排错。')
        server.shutdown()
        server.server_close()
        return 2

    root = tk.Tk()
    root.title('RP Arena 正在运行')
    root.resizable(False, False)
    root.configure(padx=24, pady=18)
    tk.Label(root, text='RP Arena 已在浏览器中打开', font=('Microsoft YaHei UI', 11, 'bold')).pack()
    tk.Label(root, text='关闭此窗口会停止本地服务。', pady=6).pack()
    url_label = tk.Label(root, text=url, fg='#2563eb', cursor='hand2')
    url_label.pack(pady=(0, 12))
    url_label.bind('<Button-1>', lambda _event: _open_browser(url))

    buttons = tk.Frame(root)
    buttons.pack()
    tk.Button(buttons, text='打开 RP Arena', command=lambda: _open_browser(url), width=16).pack(side='left', padx=4)

    closed = False

    def close() -> None:
        nonlocal closed
        if closed:
            return
        closed = True
        root.destroy()
        server.shutdown()
        server.server_close()

    tk.Button(buttons, text='退出', command=close, width=10).pack(side='left', padx=4)
    root.protocol('WM_DELETE_WINDOW', close)
    root.mainloop()
    return 0


def main(argv: Optional[List[str]] = None) -> int:
    args = rp_arena._parse_cli_args(sys.argv[1:] if argv is None else argv)
    try:
        host, port = rp_arena.initialize_runtime(args)
    except Exception as exc:
        _show_error(f'无法初始化本地数据目录：{exc}')
        return 2
    url = _base_url(host, port)

    # 再次双击时直接复用已在运行的实例，避免固定端口给普通用户带来报错窗口。
    existing = _about(url)
    if existing and existing.get('name') == 'RP Arena':
        if not args.no_browser:
            _open_browser(url)
        return 0

    try:
        server = make_server(host, port, rp_arena.app, threaded=True)
    except (OSError, SystemExit) as exc:
        _show_error(f'无法监听 {url}：{exc}\n\n请先退出已占用该端口的程序后重试。')
        return 2

    thread = threading.Thread(target=server.serve_forever, name='rp-arena-server', daemon=True)
    thread.start()
    if not _wait_until_ready(url):
        server.shutdown()
        server.server_close()
        _show_error(f'服务未能在限定时间内启动：{url}')
        return 2
    if not args.no_browser:
        _open_browser(url)

    if args.headless:
        try:
            thread.join()
        except KeyboardInterrupt:
            pass
        finally:
            server.shutdown()
            server.server_close()
        return 0
    return _show_status_window(server, url)


if __name__ == '__main__':
    raise SystemExit(main())
