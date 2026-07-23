# -*- coding: utf-8 -*-
# SPDX-License-Identifier: AGPL-3.0-only

import json
import os
from pathlib import Path
import socket
import subprocess
import sys
import tempfile
import unittest
import zipfile

import updater


def write_json(path: Path, data: dict) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(data, ensure_ascii=False), encoding='utf-8')


def write_release(path: Path, manifest: dict, files: dict[str, str]) -> None:
    payload = dict(files)
    payload[updater.MANIFEST_NAME] = json.dumps(manifest, ensure_ascii=False)
    with zipfile.ZipFile(path, 'w', compression=zipfile.ZIP_DEFLATED) as archive:
        for name, content in payload.items():
            archive.writestr(name, content)


def server_source(version: str) -> str:
    return f"""\
import json
from http.server import BaseHTTPRequestHandler, HTTPServer
import sys

VERSION = {version!r}

class Handler(BaseHTTPRequestHandler):
    def do_GET(self):
        if self.path.startswith('/api/about'):
            body = json.dumps({{'version': VERSION}}).encode('utf-8')
            self.send_response(200)
            self.send_header('Content-Type', 'application/json')
            self.send_header('Content-Length', str(len(body)))
            self.end_headers()
            self.wfile.write(body)
        else:
            self.send_response(404)
            self.end_headers()

    def log_message(self, format, *args):
        pass

HTTPServer(('127.0.0.1', int(sys.argv[1])), Handler).serve_forever()
"""


def free_port() -> int:
    with socket.socket() as sock:
        sock.bind(('127.0.0.1', 0))
        return sock.getsockname()[1]


def run_update(root: Path, archive: Path, version: str, port: int) -> subprocess.CompletedProcess:
    # 更新器输出 UTF-8 中文;强制子进程用 UTF-8 并以 UTF-8 解码,
    # 否则在中文 Windows 上父进程按 GBK 解码会让 reader 线程崩溃、stdout 变 None。
    env = {**os.environ, 'PYTHONUTF8': '1', 'PYTHONIOENCODING': 'utf-8'}
    return subprocess.run(
        [
            sys.executable,
            str(Path(updater.__file__).resolve()),
            '--root', str(root),
            '--archive', str(archive),
            '--version', version,
            '--parent-pid', '2147483647',
            '--port', str(port),
            '--server-args-json', json.dumps([str(port)]),
            '--health-timeout', '5',
            '--exit-after-health-check',
        ],
        capture_output=True,
        text=True,
        encoding='utf-8',
        errors='replace',
        env=env,
        timeout=20,
    )


class UpdaterTests(unittest.TestCase):
    def test_rejects_protected_paths(self):
        for path in (
            'config.json', 'state/session.json', 'usage/events.jsonl',
            'data/config.json', 'data/state/session.json',
            'assets/custom.md', '../outside.txt',
            'nested/file:stream', 'CON.txt', 'readme.',
        ):
            with self.subTest(path=path), self.assertRaises(updater.UpdateError):
                updater.safe_relative_path(path)

    def test_validate_manifest_skips_export_ignored_files(self):
        with tempfile.TemporaryDirectory() as temp:
            root = Path(temp)
            git = ['git', '-C', str(root)]
            subprocess.run(git + ['init', '-q'], check=True)
            (root / 'app.txt').write_text('app', encoding='utf-8')
            (root / '启动.bat').write_text('@echo off\n', encoding='utf-8')
            (root / '.gitattributes').write_text(
                '.github export-ignore\n.github/** export-ignore\n'
                '.gitattributes export-ignore\n',
                encoding='utf-8',
            )
            (root / '.github').mkdir()
            (root / '.github' / 'release.yml').write_text('ci', encoding='utf-8')
            write_json(root / updater.MANIFEST_NAME, {
                'schema': 1,
                'version': '2.0.0',
                'managed_files': [updater.MANIFEST_NAME, 'app.txt', '启动.bat'],
            })

            updater.validate_manifest_tree(root, '2.0.0')

            # 未被 export-ignore 的多余文件仍然要求登记
            (root / 'extra.txt').write_text('extra', encoding='utf-8')
            with self.assertRaisesRegex(updater.UpdateError, 'extra.txt'):
                updater.validate_manifest_tree(root, '2.0.0')

    def test_rejects_case_insensitive_duplicate_paths(self):
        manifest = {
            'schema': 1,
            'version': '2.0.0',
            'managed_files': [updater.MANIFEST_NAME, 'README.md', 'readme.md'],
        }
        with self.assertRaisesRegex(updater.UpdateError, '重复路径'):
            updater.parse_manifest(manifest)

    def test_rejects_archive_file_missing_from_manifest(self):
        with tempfile.TemporaryDirectory() as temp:
            archive_path = Path(temp) / 'release.zip'
            manifest = {
                'schema': 1,
                'version': '2.0.0',
                'managed_files': [updater.MANIFEST_NAME, 'app.txt'],
            }
            write_release(archive_path, manifest, {'app.txt': 'new', 'unlisted.txt': 'unexpected'})
            with self.assertRaisesRegex(updater.UpdateError, '未登记'):
                updater.inspect_archive(archive_path, '2.0.0')

    def test_install_and_rollback_preserve_runtime_data(self):
        with tempfile.TemporaryDirectory() as temp:
            root = Path(temp)
            old_manifest = {
                'schema': 1,
                'version': '1.0.0',
                'managed_files': [updater.MANIFEST_NAME, 'app.txt', 'obsolete.txt'],
            }
            write_json(root / updater.MANIFEST_NAME, old_manifest)
            (root / 'app.txt').write_text('old app', encoding='utf-8')
            (root / 'obsolete.txt').write_text('old obsolete', encoding='utf-8')
            (root / 'config.json').write_text('secret config', encoding='utf-8')
            (root / 'state').mkdir()
            (root / 'state' / 'session.json').write_text('private history', encoding='utf-8')
            (root / 'usage').mkdir()
            (root / 'usage' / 'events.jsonl').write_text('private usage', encoding='utf-8')

            new_manifest = {
                'schema': 1,
                'version': '2.0.0',
                'managed_files': [updater.MANIFEST_NAME, 'app.txt', 'new.txt'],
            }
            archive_path = root / 'release.zip'
            write_release(archive_path, new_manifest, {'app.txt': 'new app', 'new.txt': 'new file'})
            checked = updater.inspect_archive(archive_path, '2.0.0')
            backup, metadata = updater.create_backup(root, old_manifest, checked)
            updater.install_files(root, archive_path, '2.0.0', old_manifest)

            self.assertEqual((root / 'app.txt').read_text(encoding='utf-8'), 'new app')
            self.assertEqual((root / 'new.txt').read_text(encoding='utf-8'), 'new file')
            self.assertFalse((root / 'obsolete.txt').exists())
            self.assertEqual((root / 'config.json').read_text(encoding='utf-8'), 'secret config')
            self.assertEqual(
                (root / 'state' / 'session.json').read_text(encoding='utf-8'),
                'private history',
            )
            self.assertEqual(
                (root / 'usage' / 'events.jsonl').read_text(encoding='utf-8'),
                'private usage',
            )

            updater.rollback(root, backup, metadata)
            self.assertEqual((root / 'app.txt').read_text(encoding='utf-8'), 'old app')
            self.assertEqual((root / 'obsolete.txt').read_text(encoding='utf-8'), 'old obsolete')
            self.assertFalse((root / 'new.txt').exists())
            self.assertEqual((root / 'config.json').read_text(encoding='utf-8'), 'secret config')
            self.assertEqual(
                (root / 'state' / 'session.json').read_text(encoding='utf-8'),
                'private history',
            )
            self.assertEqual(
                (root / 'usage' / 'events.jsonl').read_text(encoding='utf-8'),
                'private usage',
            )

    def test_full_update_process_passes_health_check(self):
        with tempfile.TemporaryDirectory() as temp:
            root = Path(temp)
            old_manifest = {
                'schema': 1,
                'version': '1.0.0',
                'managed_files': [updater.MANIFEST_NAME, 'rp_arena.py'],
            }
            write_json(root / updater.MANIFEST_NAME, old_manifest)
            (root / 'rp_arena.py').write_text(server_source('1.0.0'), encoding='utf-8')
            (root / 'config.json').write_text('private data', encoding='utf-8')

            new_manifest = {
                'schema': 1,
                'version': '2.0.0',
                'managed_files': [updater.MANIFEST_NAME, 'rp_arena.py'],
            }
            archive_path = root / 'release.zip'
            write_release(archive_path, new_manifest, {'rp_arena.py': server_source('2.0.0')})
            result = run_update(root, archive_path, '2.0.0', free_port())

            self.assertEqual(result.returncode, 0, result.stdout + result.stderr)
            self.assertIn("VERSION = '2.0.0'", (root / 'rp_arena.py').read_text(encoding='utf-8'))
            self.assertEqual((root / 'config.json').read_text(encoding='utf-8'), 'private data')
            self.assertTrue(any((root / '.updates' / 'backups').iterdir()))

    def test_full_update_process_rolls_back_failed_server(self):
        with tempfile.TemporaryDirectory() as temp:
            root = Path(temp)
            old_source = server_source('1.0.0')
            old_manifest = {
                'schema': 1,
                'version': '1.0.0',
                'managed_files': [updater.MANIFEST_NAME, 'rp_arena.py'],
            }
            write_json(root / updater.MANIFEST_NAME, old_manifest)
            (root / 'rp_arena.py').write_text(old_source, encoding='utf-8')
            (root / 'config.json').write_text('private data', encoding='utf-8')

            new_manifest = {
                'schema': 1,
                'version': '2.0.0',
                'managed_files': [updater.MANIFEST_NAME, 'rp_arena.py'],
            }
            archive_path = root / 'broken-release.zip'
            write_release(archive_path, new_manifest, {'rp_arena.py': 'raise SystemExit(3)\n'})
            result = run_update(root, archive_path, '2.0.0', free_port())

            self.assertEqual(result.returncode, 2, result.stdout + result.stderr)
            self.assertEqual((root / 'rp_arena.py').read_text(encoding='utf-8'), old_source)
            self.assertEqual(
                json.loads((root / updater.MANIFEST_NAME).read_text(encoding='utf-8'))['version'],
                '1.0.0',
            )
            self.assertEqual((root / 'config.json').read_text(encoding='utf-8'), 'private data')


if __name__ == '__main__':
    unittest.main()
