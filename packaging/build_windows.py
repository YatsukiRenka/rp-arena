# -*- coding: utf-8 -*-
# SPDX-License-Identifier: AGPL-3.0-only
"""构建无需 Python 环境的 Windows onedir 发行目录。"""

from __future__ import annotations

import argparse
import os
from pathlib import Path
import subprocess
import sys


ROOT = Path(__file__).resolve().parents[1]
RUNTIME_RESOURCES = (
    ('templates', 'templates'),
    ('static', 'static'),
    ('samples', 'samples'),
    ('catalog', 'catalog'),
    ('config.example.json', '.'),
    ('update_manifest.json', '.'),
    ('README.md', '.'),
    ('LICENSE', '.'),
    ('THIRD_PARTY_NOTICES.md', '.'),
)


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--distpath', type=Path, default=ROOT / 'build' / 'windows' / 'dist')
    parser.add_argument('--workpath', type=Path, default=ROOT / 'build' / 'windows' / 'work')
    parser.add_argument('--specpath', type=Path, default=ROOT / 'build' / 'windows' / 'spec')
    args = parser.parse_args(argv)

    for source, _destination in RUNTIME_RESOURCES:
        if not (ROOT / source).exists():
            parser.error(f'缺少运行时资源: {source}')

    command = [
        sys.executable, '-m', 'PyInstaller',
        '--noconfirm', '--clean', '--onedir', '--windowed',
        '--name', 'RP Arena',
        '--distpath', str(args.distpath),
        '--workpath', str(args.workpath),
        '--specpath', str(args.specpath),
    ]
    for source, destination in RUNTIME_RESOURCES:
        command.extend(['--add-data', f'{ROOT / source}{os.pathsep}{destination}'])
    command.append(str(ROOT / 'desktop_launcher.py'))
    return subprocess.run(command, cwd=ROOT, check=False).returncode


if __name__ == '__main__':
    raise SystemExit(main())
