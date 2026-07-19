# -*- coding: utf-8 -*-
# SPDX-License-Identifier: AGPL-3.0-only

import io
import json
import os
from pathlib import Path
import tempfile
import unittest
import zipfile

import rp_arena


def write_json(path: Path, data: dict) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(data, ensure_ascii=False), encoding='utf-8')


class ExportDownloadTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.root = Path(self.temp.name)
        self.config = {
            'profile': 'alpha',
            'port': 7860,
            'channels': [],
            'prompts': [],
            'sessions': [
                {'id': '1', 'channel': 'ch', 'model': 'm1', 'prompt': 'p'},
                {'id': '2', 'channel': 'ch', 'model': 'm1', 'prompt': 'p2'},
            ],
        }
        self.paths = {
            'CFG_PATH': self.root / 'config.json',
            'STATE_DIR': self.root / 'state',
            'PROF_DIR': self.root / 'configs',
            'USAGE_DIR': self.root / 'usage',
            'USAGE_PATH': self.root / 'usage' / 'events.jsonl',
            'USAGE_MIGRATION_PATH': self.root / 'usage' / '.state-migration-v1.json',
            'USAGE_RESET_PATH': self.root / 'usage' / '.reset.json',
        }
        self.old_paths = {name: getattr(rp_arena, name) for name in self.paths}
        for name, path in self.paths.items():
            setattr(rp_arena, name, str(path))
        self.paths['STATE_DIR'].mkdir()
        self.paths['PROF_DIR'].mkdir()
        self.paths['USAGE_DIR'].mkdir()
        write_json(self.paths['CFG_PATH'], self.config)
        write_json(self.paths['USAGE_MIGRATION_PATH'], {'schema': 1})
        self.client = rp_arena.app.test_client()

    def tearDown(self):
        for name, value in self.old_paths.items():
            setattr(rp_arena, name, value)
        self.temp.cleanup()

    def test_export_downloads_zip_with_review_and_scores(self):
        write_json(self.paths['STATE_DIR'] / 'alpha' / '1.json', {
            'messages': [
                {'role': 'user', 'content': '开场'},
                {'role': 'assistant', 'content': '**Jill:** 欢迎光临。'},
            ],
        })
        write_json(self.paths['STATE_DIR'] / 'alpha' / '2.json', {'messages': []})

        response = self.client.get('/api/export')
        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.mimetype, 'application/zip')
        disposition = response.headers.get('Content-Disposition', '')
        self.assertIn('attachment', disposition)
        self.assertIn('rp-arena-review-', disposition)
        self.assertIn('.zip', disposition)

        with zipfile.ZipFile(io.BytesIO(response.data)) as bundle:
            self.assertEqual(sorted(bundle.namelist()), ['review.md', 'scores.csv'])
            review = bundle.read('review.md').decode('utf-8')
            scores = bundle.read('scores.csv').decode('utf-8')
        self.assertIn('REVIEW_BLOCK_START group=G01', review)
        self.assertIn('**Jill:** 欢迎光临。', review)
        self.assertIn('（暂无对话）', review)
        lines = [line for line in scores.splitlines() if line]
        self.assertEqual(
            lines[0],
            'session,channel,model,prompt,rounds,score,notes,group,candidate',
        )
        self.assertEqual(len(lines), 3)
        self.assertIn('1,ch,m1,p,1,,,G01,A', lines)

    def test_export_filename_follows_client_timestamp(self):
        response = self.client.get('/api/export?ts=20260101-010203')
        self.assertIn('rp-arena-review-20260101-010203.zip',
                      response.headers.get('Content-Disposition', ''))

    def test_export_rejects_malformed_timestamp(self):
        response = self.client.get('/api/export?ts=../../evil')
        disposition = response.headers.get('Content-Disposition', '')
        self.assertNotIn('evil', disposition)
        self.assertRegex(disposition, r'rp-arena-review-\d{8}-\d{6}\.zip')

    def test_export_without_sessions_returns_valid_zip(self):
        self.config['sessions'] = []
        write_json(self.paths['CFG_PATH'], self.config)

        response = self.client.get('/api/export')
        self.assertEqual(response.status_code, 200)
        with zipfile.ZipFile(io.BytesIO(response.data)) as bundle:
            review = bundle.read('review.md').decode('utf-8')
        self.assertIn('0 个会话 · 0 个对照组', review)


class DataLayoutMigrationTests(unittest.TestCase):
    def test_moves_legacy_runtime_dirs_into_data(self):
        with tempfile.TemporaryDirectory() as temp:
            root = Path(temp)
            (root / 'config.json').write_text('{}', encoding='utf-8')
            (root / 'state' / 'alpha').mkdir(parents=True)
            (root / 'state' / 'alpha' / '1.json').write_text('{}', encoding='utf-8')
            (root / 'usage').mkdir()
            (root / 'usage' / 'events.jsonl').write_text('', encoding='utf-8')
            (root / 'exports').mkdir()

            rp_arena.migrate_data_layout(str(root))

            self.assertFalse((root / 'config.json').exists())
            self.assertFalse((root / 'state').exists())
            self.assertTrue((root / 'data' / 'config.json').is_file())
            self.assertTrue(
                (root / 'data' / 'state' / 'alpha' / '1.json').is_file())
            self.assertTrue((root / 'data' / 'usage' / 'events.jsonl').is_file())
            # exports/ 是历史导出,保留在原位不迁移
            self.assertTrue((root / 'exports').is_dir())

    def test_keeps_both_copies_when_target_already_exists(self):
        with tempfile.TemporaryDirectory() as temp:
            root = Path(temp)
            (root / 'config.json').write_text('old', encoding='utf-8')
            (root / 'data').mkdir()
            (root / 'data' / 'config.json').write_text('new', encoding='utf-8')

            rp_arena.migrate_data_layout(str(root))

            self.assertEqual((root / 'config.json').read_text(encoding='utf-8'), 'old')
            self.assertEqual(
                (root / 'data' / 'config.json').read_text(encoding='utf-8'), 'new')

    def test_fresh_install_only_creates_data_dir(self):
        with tempfile.TemporaryDirectory() as temp:
            root = Path(temp)
            rp_arena.migrate_data_layout(str(root))
            self.assertTrue((root / 'data').is_dir())
            self.assertEqual(os.listdir(root), ['data'])


if __name__ == '__main__':
    unittest.main()
