# -*- coding: utf-8 -*-
# SPDX-License-Identifier: AGPL-3.0-only
"""从 CHANGELOG.md 提取指定版本段落,生成 GitHub Release 说明。

用法: python .github/release_notes.py X.Y.Z > release_notes.md
"""
import re
import sys

REPO_URL = 'https://github.com/YatsukiRenka/rp-arena'

def main():
    if len(sys.argv) != 2:
        sys.exit('用法: release_notes.py X.Y.Z')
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
    print('> **推荐从本版本开始使用页面内置的自动更新**:打开「设置 → 关于 → '
          '检查更新」即可校验并一键安装后续新版本,无需手动替换文件;'
          '手动更新步骤仅作为备用方案保留在 README。')
    print()
    print(f'完整历史见 [CHANGELOG.md]({REPO_URL}/blob/main/CHANGELOG.md)。')

if __name__ == '__main__':
    main()
