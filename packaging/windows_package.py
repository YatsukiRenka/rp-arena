# -*- coding: utf-8 -*-
# SPDX-License-Identifier: AGPL-3.0-only
"""把 PyInstaller onedir 输出封装为不携带用户数据的 Windows portable ZIP。"""

from __future__ import annotations

import argparse
from pathlib import Path
import shutil
import tempfile
import zipfile


def _write_zip(root: Path, output: Path) -> None:
    output.parent.mkdir(parents=True, exist_ok=True)
    with zipfile.ZipFile(output, 'w', zipfile.ZIP_DEFLATED) as archive:
        for path in sorted(root.rglob('*')):
            if path.is_file():
                archive.write(path, path.relative_to(root.parent).as_posix())


def portable(source: Path, output: Path) -> None:
    source = source.resolve()
    executable = source / 'RP Arena.exe'
    if not executable.is_file():
        raise SystemExit(f'找不到 Windows 启动文件: {executable}')
    for forbidden in ('data', '.updates'):
        if (source / forbidden).exists():
            raise SystemExit(f'拒绝打包用户运行数据: {source / forbidden}')

    with tempfile.TemporaryDirectory(prefix='rp-arena-portable-') as temporary:
        staging = Path(temporary) / 'RP Arena'
        shutil.copytree(source, staging)
        (staging / 'portable.flag').write_text(
            '此文件标记该目录为 RP Arena 便携版；删除后将改用本机用户数据目录。\n',
            encoding='utf-8',
        )
        _write_zip(staging, output)


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    subparsers = parser.add_subparsers(dest='command', required=True)
    portable_parser = subparsers.add_parser('portable', help='创建 portable ZIP')
    portable_parser.add_argument('--source', type=Path, required=True, help='PyInstaller 的 RP Arena 目录')
    portable_parser.add_argument('--output', type=Path, required=True)
    args = parser.parse_args(argv)
    if args.command == 'portable':
        portable(args.source, args.output)
    return 0


if __name__ == '__main__':
    raise SystemExit(main())
