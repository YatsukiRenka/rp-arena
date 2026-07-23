# -*- coding: utf-8 -*-
# SPDX-License-Identifier: AGPL-3.0-only
"""从 CHANGELOG.md 提取指定版本段落,生成 GitHub Release 说明。

用法: python .github/release_notes.py X.Y.Z[-beta.N] > release_notes.md
"""
import re
import sys

REPO_URL = 'https://github.com/YatsukiRenka/rp-arena'

def main():
    if len(sys.argv) != 2:
        sys.exit('用法: release_notes.py X.Y.Z[-beta.N]')
    version = sys.argv[1]
    with open('CHANGELOG.md', encoding='utf-8') as handle:
        text = handle.read()
    match = re.search(
        rf'^## \[{re.escape(version)}\][^\n]*\n(.*?)(?=^## \[|\Z)',
        text, re.M | re.S,
    )
    if not match:
        sys.exit(f'CHANGELOG.md 中找不到版本 {version} 的段落,请先补齐再打标签')
    body = match.group(1).strip()
    print(body)
    print()
    print('---')
    print()
    if '-' in version:
        print('> **Beta 预发布说明**:Python 启动版的内置更新默认只检查 GitHub 最新正式 '
              'Release。若希望接收 Beta，请在「设置 → 关于 → 软件更新」勾选「允许 Beta '
              '更新」后重新检查并安装；该偏好只保存在当前浏览器。')
    else:
        print('> **Python 启动版可使用页面内置更新**:打开「设置 → 关于 →检查更新」即可 '
              '校验并一键安装后续新版本。Windows EXE 安装版和 portable 版请从本 Release '
              '下载对应的新安装包升级。')
    print()
    print('> **下载选择**:Windows 普通用户请选择 `windows-installer.exe`;不想安装请选择 '
          '`windows-portable.zip`;已有 Python 环境请选择 `python.zip`。')
    print()
    print(f'完整历史见 [CHANGELOG.md]({REPO_URL}/blob/v{version}/CHANGELOG.md)。')

if __name__ == '__main__':
    main()
