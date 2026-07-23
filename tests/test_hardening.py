# -*- coding: utf-8 -*-
# SPDX-License-Identifier: AGPL-3.0-only
"""CLI 带参启动、文件/提示词路径边界、写入守卫、思考块过滤与 Host 反重绑定的回归测试。"""

import json
import os
from pathlib import Path
import tempfile
import unittest

import rp_arena


class ParseCliArgsTests(unittest.TestCase):
    def test_positional_config(self):
        ns = rp_arena._parse_cli_args(['cfg.json'])
        self.assertEqual(ns.config, 'cfg.json')
        self.assertIsNone(ns.port)
        self.assertIsNone(ns.host)

    def test_flags_override(self):
        ns = rp_arena._parse_cli_args(
            ['--config', 'a.json', '--port', '7861', '--host', '0.0.0.0'])
        self.assertEqual(ns.config, 'a.json')
        self.assertEqual(ns.port, 7861)
        self.assertEqual(ns.host, '0.0.0.0')

    def test_positional_wins_over_option(self):
        ns = rp_arena._parse_cli_args(['pos.json', '--config', 'opt.json'])
        self.assertEqual(ns.config, 'pos.json')

    def test_empty_defaults(self):
        ns = rp_arena._parse_cli_args([])
        self.assertIsNone(ns.config)
        self.assertIsNone(ns.port)


class ScopedPathTests(unittest.TestCase):
    def test_inside_scope_ok(self):
        self.assertIsNotNone(rp_arena._scoped_path('samples/sample_worldbook.json'))

    def test_parent_escape_rejected(self):
        self.assertIsNone(rp_arena._scoped_path('../outside.txt'))

    def test_sibling_prefix_rejected(self):
        # rp-arena 与同前缀兄弟目录 rp-arena-evil 不能因裸 startswith 混淆
        sibling = os.path.basename(rp_arena.HERE) + '-evil'
        self.assertIsNone(rp_arena._scoped_path(f'../{sibling}/secret.txt'))

    def test_empty_or_none_rejected(self):
        self.assertIsNone(rp_arena._scoped_path(''))
        self.assertIsNone(rp_arena._scoped_path(None))


class HttpGuardTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        config = {
            'profile': 'test', 'port': 7860, 'log_level': 'INFO',
            'channels': [], 'prompts': [], 'sessions': [],
        }
        self.config_path = Path(self.temp.name) / 'config.json'
        self.config_path.write_text(json.dumps(config), encoding='utf-8')
        self.old_cfg_path = rp_arena.CFG_PATH
        rp_arena.CFG_PATH = str(self.config_path)
        self.client = rp_arena.app.test_client()

    def tearDown(self):
        rp_arena.CFG_PATH = self.old_cfg_path
        self.temp.cleanup()

    def test_loopback_and_ip_hosts_allowed(self):
        for host in ('localhost', '127.0.0.1:7860', '192.168.1.5:7860', '[::1]:7860'):
            with self.subTest(host=host):
                response = self.client.get('/api/about', headers={'Host': host})
                self.assertEqual(response.status_code, 200)

    def test_external_domain_host_rejected(self):
        response = self.client.get('/api/about', headers={'Host': 'evil.example.com'})
        self.assertEqual(response.status_code, 403)

    def test_file_get_out_of_scope_rejected(self):
        response = self.client.get('/api/file?path=../../secret.txt')
        self.assertEqual(response.status_code, 400)
        self.assertFalse(response.get_json()['ok'])

    def test_file_put_out_of_scope_rejected(self):
        response = self.client.post(
            '/api/file', json={'path': '../evil.txt', 'content': 'x'})
        self.assertEqual(response.status_code, 400)
        self.assertFalse(response.get_json()['ok'])


class ThinkFilterTests(unittest.TestCase):
    def test_closed_blocks_removed(self):
        self.assertEqual(rp_arena.strip_think('a<think>x</think>b'), 'ab')
        self.assertEqual(rp_arena.strip_think('<thinking>x</thinking> hi'), 'hi')

    def test_unclosed_block_dropped_anywhere(self):
        self.assertEqual(rp_arena.strip_think('<think>only reasoning'), '')
        self.assertEqual(rp_arena.strip_think('Hi <think>leak'), 'Hi')

    def test_visible_stream_holds_back_potential_open_tag(self):
        self.assertEqual(rp_arena.visible_stream_text('Hello <thi'), 'Hello ')
        self.assertEqual(rp_arena.visible_stream_text('Hello <think>secret'), 'Hello ')
        self.assertEqual(rp_arena.visible_stream_text('a<b'), 'a<b')

    def test_visible_stream_is_monotonic_across_chunks(self):
        chunks = ['Hi ', '<thi', 'nk>reason', '</think>', 'there']
        acc, emitted = '', ''
        for chunk in chunks:
            acc += chunk
            visible = rp_arena.visible_stream_text(acc)
            self.assertTrue(visible.startswith(emitted))
            emitted = visible
        self.assertEqual(emitted, 'Hi there')


class PromptScopeTests(unittest.TestCase):
    def test_read_asset_rejects_relative_escape(self):
        with self.assertRaises(ValueError):
            rp_arena.read_asset('../outside.md')

    def test_read_asset_rejects_absolute_path(self):
        outside = os.path.join(tempfile.gettempdir(), 'rp-arena-outside.md')
        with self.assertRaises(ValueError):
            rp_arena.read_asset(outside)

    def test_build_system_rejects_worldbook_escape(self):
        with self.assertRaises(ValueError):
            rp_arena.build_system({'worldbook_file': '../wb.json'}, [])

    def test_preview_reports_out_of_scope_error(self):
        client = rp_arena.app.test_client()
        response = client.post('/api/preview', json={
            'prompt': {'base_prompt_file': '../secret.md'}, 'sample': ''})
        data = response.get_json()
        self.assertFalse(data['ok'])
        self.assertIn('越出', data['error'])


class FileWriteGuardTests(unittest.TestCase):
    def test_managed_program_files_rejected(self):
        for rel in ('rp_arena.py', 'updater.py', 'update_manifest.json',
                    'static/dist/app.js'):
            with self.subTest(rel=rel):
                target, deny = rp_arena._writable_path(rel)
                self.assertIsNone(target)
                self.assertTrue(deny)

    def test_runtime_dirs_rejected(self):
        for rel in ('data/config.json', '.git/config', '.updates/x.zip',
                    'node_modules/evil.js'):
            with self.subTest(rel=rel):
                target, deny = rp_arena._writable_path(rel)
                self.assertIsNone(target)
                self.assertTrue(deny)

    def test_asset_paths_allowed(self):
        target, deny = rp_arena._writable_path('assets/my_prompt.md')
        self.assertIsNotNone(target)
        self.assertIsNone(deny)

    def test_api_rejects_managed_and_data_writes(self):
        client = rp_arena.app.test_client()
        for path in ('rp_arena.py', 'data/config.json'):
            with self.subTest(path=path):
                response = client.post(
                    '/api/file', json={'path': path, 'content': 'x'})
                self.assertEqual(response.status_code, 400)
                self.assertFalse(response.get_json()['ok'])


class ProfilePortabilityTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        root = Path(self.temp.name)
        config = {
            'profile': 'alpha', 'port': 7860, 'log_level': 'INFO',
            'channels': [{'id': 'c', 'type': 'openai', 'base_url': 'u',
                          'api_key': 'k', 'models': []}],
            'prompts': [], 'sessions': [],
        }
        (root / 'configs').mkdir()
        self.old = {'CFG_PATH': rp_arena.CFG_PATH, 'PROF_DIR': rp_arena.PROF_DIR}
        rp_arena.CFG_PATH = str(root / 'config.json')
        rp_arena.PROF_DIR = str(root / 'configs')
        (root / 'config.json').write_text(json.dumps(config), encoding='utf-8')
        self.client = rp_arena.app.test_client()

    def tearDown(self):
        for name, value in self.old.items():
            setattr(rp_arena, name, value)
        self.temp.cleanup()

    def test_export_current_profile_returns_latest_snapshot(self):
        response = self.client.get('/api/profiles/export?name=alpha')
        self.assertEqual(response.status_code, 200)
        data = response.get_json()
        self.assertTrue(data['ok'])
        content = json.loads(data['content'])
        self.assertEqual(content['profile'], 'alpha')
        self.assertEqual(content['channels'][0]['id'], 'c')

    def test_export_missing_profile_is_404(self):
        response = self.client.get('/api/profiles/export?name=nope')
        self.assertEqual(response.status_code, 404)

    def test_import_creates_snapshot_and_rejects_current(self):
        payload = {'action': 'import', 'name': 'beta',
                   'data': {'channels': [], 'prompts': [], 'sessions': []}}
        response = self.client.post('/api/profiles', json=payload)
        self.assertTrue(response.get_json()['ok'])
        snapshot = json.loads(
            Path(rp_arena.prof_path('beta')).read_text(encoding='utf-8'))
        self.assertEqual(snapshot['profile'], 'beta')
        listing = self.client.get('/api/profiles').get_json()
        self.assertIn('beta', listing['list'])
        blocked = self.client.post(
            '/api/profiles', json={**payload, 'name': 'alpha'})
        self.assertFalse(blocked.get_json()['ok'])

    def test_import_rejects_non_config_payload(self):
        response = self.client.post(
            '/api/profiles', json={'action': 'import', 'name': 'x',
                                   'data': {'foo': 1}})
        self.assertFalse(response.get_json()['ok'])


class ConfigApiTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.base = {
            'profile': 'test', 'port': 7860, 'log_level': 'INFO',
            'channels': [{'id': 'c1', 'type': 'openai', 'base_url': 'u',
                          'api_key': 'k', 'models': []}],
            'prompts': [], 'sessions': [],
        }
        self.config_path = Path(self.temp.name) / 'config.json'
        self.config_path.write_text(json.dumps(self.base), encoding='utf-8')
        self.old_cfg_path = rp_arena.CFG_PATH
        rp_arena.CFG_PATH = str(self.config_path)
        self.client = rp_arena.app.test_client()

    def tearDown(self):
        rp_arena.CFG_PATH = self.old_cfg_path
        self.temp.cleanup()

    def test_rejects_non_list_section(self):
        response = self.client.post('/api/config', json={**self.base, 'sessions': {}})
        self.assertEqual(response.status_code, 400)
        self.assertIn('必须是列表', response.get_json()['error'])

    def test_rejects_missing_section(self):
        broken = {key: value for key, value in self.base.items() if key != 'channels'}
        response = self.client.post('/api/config', json=broken)
        self.assertEqual(response.status_code, 400)
        self.assertIn('缺少 channels', response.get_json()['error'])

    def test_rejects_duplicate_and_missing_ids(self):
        duplicated = {**self.base,
                      'prompts': [{'id': 'p1'}, {'id': 'p1'}]}
        response = self.client.post('/api/config', json=duplicated)
        self.assertEqual(response.status_code, 400)
        self.assertIn('重复 id', response.get_json()['error'])
        anonymous = {**self.base, 'sessions': [{'channel': 'c1'}]}
        response = self.client.post('/api/config', json=anonymous)
        self.assertEqual(response.status_code, 400)
        self.assertIn('缺少 id', response.get_json()['error'])

    def test_rejects_unknown_channel_type(self):
        bad = {**self.base,
               'channels': [{'id': 'c1', 'type': 'foo', 'base_url': 'u',
                             'api_key': 'k', 'models': []}]}
        response = self.client.post('/api/config', json=bad)
        self.assertEqual(response.status_code, 400)
        self.assertIn('未知渠道类型', response.get_json()['error'])

    def test_save_bumps_rev_and_get_returns_it(self):
        first = self.client.post('/api/config', json=self.base)
        self.assertEqual(first.status_code, 200)
        self.assertEqual(first.get_json()['rev'], 1)
        fetched = self.client.get('/api/config').get_json()
        self.assertEqual(fetched['rev'], 1)
        second = self.client.post('/api/config', json=fetched)
        self.assertEqual(second.get_json()['rev'], 2)

    def test_stale_rev_is_rejected_with_409(self):
        fetched = self.client.get('/api/config').get_json()
        self.assertEqual(
            self.client.post('/api/config', json=fetched).status_code, 200)
        stale = self.client.post('/api/config', json=fetched)  # rev 已过期
        self.assertEqual(stale.status_code, 409)
        self.assertIn('其他页面', stale.get_json()['error'])

    def test_legacy_client_without_rev_still_saves(self):
        self.client.post('/api/config', json=self.base)
        legacy = {key: value for key, value in self.base.items()}
        response = self.client.post('/api/config', json=legacy)
        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.get_json()['rev'], 2)


if __name__ == '__main__':
    unittest.main()
