# -*- coding: utf-8 -*-
# SPDX-License-Identifier: AGPL-3.0-only
"""CLI 带参启动、文件端点路径边界、Host 反重绑定守卫的回归测试。"""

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


if __name__ == '__main__':
    unittest.main()
