# -*- coding: utf-8 -*-
# SPDX-License-Identifier: AGPL-3.0-only
"""在 Windows CI 中启动冻结 EXE，并通过 /api/about 验证最小可用性。"""

from __future__ import annotations

import argparse
import json
import os
from pathlib import Path
import shutil
import subprocess
import tempfile
import time
import urllib.request


def _about(url: str):
    try:
        with urllib.request.urlopen(f'{url}/api/about', timeout=0.5) as response:
            if response.status != 200:
                return None
            data = json.loads(response.read().decode('utf-8'))
            return data if isinstance(data, dict) else None
    except (OSError, ValueError, json.JSONDecodeError):
        return None


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--exe', type=Path, required=True)
    parser.add_argument('--port', type=int, default=18760)
    parser.add_argument('--timeout', type=float, default=20)
    parser.add_argument('--mode', choices=('portable', 'installed'), default='portable')
    args = parser.parse_args(argv)

    executable = args.exe.resolve()
    marker = executable.parent / 'portable.flag'
    portable_data_dir = executable.parent / 'data'
    installed_temp = tempfile.TemporaryDirectory(prefix='rp-arena-installed-smoke-')
    environment = dict(os.environ)
    marker_created = False
    if args.mode == 'portable':
        if not marker.exists():
            marker.write_text('CI portable smoke marker\n', encoding='utf-8')
            marker_created = True
        expected_data_dir = portable_data_dir
    else:
        environment['LOCALAPPDATA'] = installed_temp.name
        expected_data_dir = Path(installed_temp.name) / 'RP Arena' / 'data'
    process = subprocess.Popen(
        [str(executable), '--headless', '--no-browser', '--port', str(args.port)],
        cwd=executable.parent,
        env=environment,
    )
    url = f'http://127.0.0.1:{args.port}'
    deadline = time.monotonic() + args.timeout
    try:
        while time.monotonic() < deadline:
            about = _about(url)
            if about and about.get('name') == 'RP Arena':
                expected_distribution = (
                    'windows-portable' if args.mode == 'portable' else 'windows-installed'
                )
                if about.get('distribution') != expected_distribution:
                    raise SystemExit(
                        '冻结 EXE 发行方式识别错误: '
                        f'应为 {expected_distribution}，实际 {about.get("distribution")!r}'
                    )
                unexpected_config = executable.parent / str(args.port)
                if unexpected_config.exists():
                    raise SystemExit(
                        '端口参数被误解析为位置配置文件: '
                        f'{unexpected_config}'
                    )
                if not (expected_data_dir / 'config.json').is_file():
                    raise SystemExit(f'运行期配置未写入预期目录: {expected_data_dir}')
                if args.mode == 'installed' and portable_data_dir.exists():
                    raise SystemExit(f'安装版错误地写入程序目录: {portable_data_dir}')
                return 0
            if process.poll() is not None:
                raise SystemExit(f'冻结 EXE 提前退出，退出码 {process.returncode}')
            time.sleep(0.2)
        raise SystemExit(f'冻结 EXE 未在 {args.timeout:g} 秒内响应 {url}/api/about')
    finally:
        if process.poll() is None:
            process.terminate()
            try:
                process.wait(timeout=10)
            except subprocess.TimeoutExpired:
                process.kill()
        if marker_created:
            marker.unlink(missing_ok=True)
        (executable.parent / str(args.port)).unlink(missing_ok=True)
        shutil.rmtree(portable_data_dir, ignore_errors=True)
        installed_temp.cleanup()


if __name__ == '__main__':
    raise SystemExit(main())
