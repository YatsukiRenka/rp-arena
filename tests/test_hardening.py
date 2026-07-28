# -*- coding: utf-8 -*-
# SPDX-License-Identifier: AGPL-3.0-only
"""CLI 带参启动、文件/提示词路径边界、写入守卫、思考块过滤与 Host 反重绑定的回归测试。"""

import json
import os
from pathlib import Path
import tempfile
import threading
import unittest
from unittest import mock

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

    def test_desktop_flags(self):
        ns = rp_arena._parse_cli_args(['--no-browser', '--headless'])
        self.assertTrue(ns.no_browser)
        self.assertTrue(ns.headless)


class RuntimeRootsTests(unittest.TestCase):
    def test_source_mode_keeps_existing_project_layout(self):
        with tempfile.TemporaryDirectory() as temporary:
            module_file = Path(temporary) / 'rp_arena.py'
            resource, writable, distribution = rp_arena._runtime_roots(
                frozen=False, module_file=str(module_file))
        self.assertEqual(resource, writable)
        self.assertEqual(distribution, 'python')

    def test_installed_exe_keeps_resources_and_user_data_separate(self):
        with tempfile.TemporaryDirectory() as temporary:
            root = Path(temporary)
            executable = root / 'Programs' / 'RP Arena' / 'RP Arena.exe'
            bundle = root / 'bundle'
            resource, writable, distribution = rp_arena._runtime_roots(
                frozen=True,
                executable=str(executable),
                module_file=str(root / 'rp_arena.py'),
                resource_bundle=str(bundle),
                environ={'LOCALAPPDATA': str(root / 'LocalAppData')},
                portable=False,
            )
            self.assertEqual(resource, str(bundle.resolve()))
            self.assertEqual(writable, str((root / 'LocalAppData' / 'RP Arena').resolve()))
            self.assertEqual(distribution, 'windows-installed')

    def test_portable_exe_keeps_data_beside_executable(self):
        with tempfile.TemporaryDirectory() as temporary:
            root = Path(temporary)
            executable = root / 'RP Arena' / 'RP Arena.exe'
            resource, writable, distribution = rp_arena._runtime_roots(
                frozen=True,
                executable=str(executable),
                module_file=str(root / 'rp_arena.py'),
                resource_bundle=str(root / 'bundle'),
                environ={'LOCALAPPDATA': str(root / 'LocalAppData')},
                portable=True,
            )
            self.assertEqual(resource, str((root / 'bundle').resolve()))
            self.assertEqual(writable, str((root / 'RP Arena').resolve()))
            self.assertEqual(distribution, 'windows-portable')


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

    def test_installed_user_path_falls_back_to_bundle_samples(self):
        with tempfile.TemporaryDirectory() as temporary:
            root = Path(temporary)
            user_root = root / 'user'
            bundle_root = root / 'bundle'
            sample = bundle_root / 'samples' / 'sample.md'
            sample.parent.mkdir(parents=True)
            sample.write_text('bundled', encoding='utf-8')
            with mock.patch.object(rp_arena, 'HERE', str(user_root)), \
                    mock.patch.object(rp_arena, 'RESOURCE_ROOT', str(bundle_root)):
                self.assertEqual(rp_arena._scoped_path('samples/sample.md'), str(sample.resolve()))
                self.assertEqual(
                    rp_arena._writable_path('assets/custom.md')[0],
                    str((user_root / 'assets' / 'custom.md').resolve()),
                )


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
        paths = {
            'CFG_PATH': root / 'config.json',
            'PROF_DIR': root / 'configs',
            'STATE_DIR': root / 'state',
            'USAGE_DIR': root / 'usage',
            'USAGE_PATH': root / 'usage' / 'events.jsonl',
            'USAGE_MIGRATION_PATH': root / 'usage' / '.state-migration-v1.json',
            'USAGE_RESET_PATH': root / 'usage' / '.reset.json',
        }
        self.old = {name: getattr(rp_arena, name) for name in paths}
        self.old_active_send_profiles = rp_arena.ACTIVE_SEND_PROFILES
        for name, path in paths.items():
            setattr(rp_arena, name, str(path))
        rp_arena.ACTIVE_SEND_PROFILES = {}
        (root / 'configs').mkdir()
        (root / 'state').mkdir()
        (root / 'usage').mkdir()
        (root / 'config.json').write_text(json.dumps(config), encoding='utf-8')
        self.client = rp_arena.app.test_client()

    def tearDown(self):
        rp_arena.ACTIVE_SEND_PROFILES = self.old_active_send_profiles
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

    def test_import_validates_structure_and_does_not_persist(self):
        response = self.client.post(
            '/api/profiles', json={'action': 'import', 'name': 'bad',
                                   'data': {'channels': ['bad'],
                                            'prompts': [], 'sessions': []}})
        data = response.get_json()
        self.assertFalse(data['ok'])
        self.assertIn('方案文件无效', data['error'])
        self.assertFalse(os.path.exists(rp_arena.prof_path('bad')))

    def test_profile_actions_invalidate_stale_rev(self):
        stale = self.client.get('/api/config').get_json()  # rev=0 的完整旧快照
        actions = [
            ('save', {'action': 'save', 'name': 'copy'}),
            ('new', {'action': 'new', 'name': 'fresh'}),
            ('load', {'action': 'load', 'name': 'copy'}),
            ('rename-current', {'action': 'rename', 'name': 'copy2', 'old': 'copy'}),
        ]
        for label, payload in actions:
            response = self.client.post('/api/profiles', json=payload)
            self.assertTrue(response.get_json().get('ok'), msg=f'{label}: {response.get_json()}')
            conflict = self.client.post('/api/config', json=stale)
            self.assertEqual(conflict.status_code, 409, msg=label)

    def test_profile_action_serializes_with_config_save(self):
        stale = self.client.get('/api/config').get_json()
        stale['log_level'] = 'ERROR'
        profile_loaded = threading.Event()
        release_profile = threading.Event()
        blocked_once = threading.Event()
        real_load_cfg = rp_arena.load_cfg
        results = {}

        def delayed_load_cfg():
            cfg = real_load_cfg()
            if (threading.current_thread().name == 'profile-save'
                    and not blocked_once.is_set()):
                blocked_once.set()
                profile_loaded.set()
                if not release_profile.wait(5):
                    raise RuntimeError('profile test timed out')
            return cfg

        def save_profile():
            with rp_arena.app.test_client() as client:
                results['profile'] = client.post(
                    '/api/profiles', json={'action': 'save', 'name': 'beta'})

        def save_config():
            with rp_arena.app.test_client() as client:
                results['config'] = client.post('/api/config', json=stale)

        with mock.patch.object(rp_arena, 'load_cfg', side_effect=delayed_load_cfg):
            profile_thread = threading.Thread(target=save_profile, name='profile-save')
            config_thread = threading.Thread(target=save_config, name='config-save')
            profile_thread.start()
            self.assertTrue(profile_loaded.wait(2), '方案请求没有读到配置')
            config_thread.start()
            # 未修复时设置保存可越过已读旧快照的方案请求；修复后它会等待同一事务锁。
            config_thread.join(0.5)
            release_profile.set()
            profile_thread.join(5)
            config_thread.join(5)

        self.assertFalse(profile_thread.is_alive())
        self.assertFalse(config_thread.is_alive())
        self.assertEqual(results['profile'].status_code, 200)
        self.assertEqual(results['config'].status_code, 409)
        current = real_load_cfg()
        self.assertEqual(current['profile'], 'beta')
        self.assertEqual(current['log_level'], 'INFO')

    def test_rename_rejects_retained_target_history(self):
        old_state = Path(rp_arena.STATE_DIR) / 'alpha'
        target_state = Path(rp_arena.STATE_DIR) / 'beta'
        old_state.mkdir()
        target_state.mkdir()
        (old_state / 'old.json').write_text('{"messages":[]}', encoding='utf-8')
        (target_state / 'retained.json').write_text('{"messages":[]}', encoding='utf-8')

        response = self.client.post(
            '/api/profiles',
            json={'action': 'rename', 'old': 'alpha', 'name': 'beta'},
        )

        self.assertEqual(response.status_code, 409)
        self.assertIn('历史', response.get_json()['error'])
        self.assertEqual(rp_arena.cur_profile(), 'alpha')
        self.assertTrue((old_state / 'old.json').exists())
        self.assertTrue((target_state / 'retained.json').exists())
        self.assertFalse(Path(rp_arena.prof_path('beta')).exists())

    def test_rename_rolls_back_when_state_move_fails(self):
        old_state = Path(rp_arena.STATE_DIR) / 'alpha'
        target_state = Path(rp_arena.STATE_DIR) / 'beta'
        old_state.mkdir()
        (old_state / 'old.json').write_text('{"messages":[]}', encoding='utf-8')
        real_replace = rp_arena.os.replace

        def fail_state_move(source, target):
            if Path(source) == old_state and Path(target) == target_state:
                raise OSError('state move failed')
            return real_replace(source, target)

        with mock.patch.object(rp_arena.os, 'replace', side_effect=fail_state_move):
            response = self.client.post(
                '/api/profiles',
                json={'action': 'rename', 'old': 'alpha', 'name': 'beta'},
            )

        self.assertEqual(response.status_code, 500)
        self.assertIn('重命名失败', response.get_json()['error'])
        self.assertEqual(rp_arena.cur_profile(), 'alpha')
        self.assertTrue((old_state / 'old.json').exists())
        self.assertFalse(target_state.exists())
        self.assertFalse(Path(rp_arena.prof_path('beta')).exists())

    def test_rename_rolls_back_every_surface_when_commit_fails(self):
        old_state = Path(rp_arena.STATE_DIR) / 'alpha'
        target_state = Path(rp_arena.STATE_DIR) / 'beta'
        old_state.mkdir()
        (old_state / 'old.json').write_text('{"messages":[]}', encoding='utf-8')
        alpha_profile = Path(rp_arena.prof_path('alpha'))
        beta_profile = Path(rp_arena.prof_path('beta'))
        rp_arena.snapshot(rp_arena.load_cfg())
        Path(rp_arena.USAGE_PATH).write_text(
            '{"id":"usage-1","profile":"alpha"}\n', encoding='utf-8')
        real_remove = rp_arena.os.remove
        failed_once = False

        def fail_old_snapshot_remove(path):
            nonlocal failed_once
            if Path(path) == alpha_profile and not failed_once:
                failed_once = True
                raise OSError('profile commit failed')
            return real_remove(path)

        with mock.patch.object(rp_arena.os, 'remove', side_effect=fail_old_snapshot_remove):
            response = self.client.post(
                '/api/profiles',
                json={'action': 'rename', 'old': 'alpha', 'name': 'beta'},
            )

        self.assertEqual(response.status_code, 500)
        self.assertEqual(rp_arena.cur_profile(), 'alpha')
        self.assertTrue(alpha_profile.exists())
        self.assertFalse(beta_profile.exists())
        self.assertTrue((old_state / 'old.json').exists())
        self.assertFalse(target_state.exists())
        usage = json.loads(Path(rp_arena.USAGE_PATH).read_text(encoding='utf-8'))
        self.assertEqual(usage['profile'], 'alpha')


class WorldbookTriggerTests(unittest.TestCase):
    """世界书触发语义:常驻、_or_ 任一命中、_and_ 全部命中、scan_depth 窗口。"""

    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        worldbook = {'world_book': [
            {'key': '.+', 'match_type': 3, 'value': 'ALWAYS'},
            {'key': '_or_alpha@wb@beta', 'value': 'OR'},
            {'key': '_and_alpha@wb@beta', 'value': 'AND'},
            {'key': 'gamma', 'value': 'PLAIN'},
        ]}
        Path(self.temp.name, 'wb.json').write_text(
            json.dumps(worldbook, ensure_ascii=False), encoding='utf-8')
        patcher = mock.patch.object(rp_arena, 'HERE', os.path.realpath(self.temp.name))
        patcher.start()
        self.addCleanup(patcher.stop)
        self.addCleanup(self.temp.cleanup)
        self.prompt = {'worldbook_file': 'wb.json', 'scan_depth': 2}

    def build(self, *contents):
        messages = [{'role': 'user', 'content': text} for text in contents]
        return rp_arena.build_system(self.prompt, messages)

    def test_or_triggers_on_any_keyword(self):
        system = self.build('说到 alpha 了')
        self.assertIn('ALWAYS', system)
        self.assertIn('OR', system)
        self.assertNotIn('AND', system)
        self.assertNotIn('PLAIN', system)

    def test_and_requires_all_keywords(self):
        system = self.build('alpha 与 beta 同场')
        self.assertIn('OR', system)
        self.assertIn('AND', system)

    def test_scan_depth_limits_window(self):
        system = self.build('gamma 在这', '无关', '也无关')  # depth=2,gamma 已滑出窗口
        self.assertIn('ALWAYS', system)
        self.assertNotIn('PLAIN', system)


class SendProfilePinningTests(unittest.TestCase):
    """发送期间切换方案,回复必须仍写入发起时方案的历史(README 方案隔离承诺)。"""

    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        root = Path(self.temp.name)
        config = {
            'profile': 'alpha', 'port': 7860, 'log_level': 'INFO',
            'channels': [{'id': 'c', 'type': 'openai-compatible', 'base_url': 'u',
                          'api_key': 'k', 'models': ['m']}],
            'prompts': [{'id': 'p'}],
            'sessions': [{'id': '1', 'channel': 'c', 'model': 'm',
                          'prompt': 'p', 'params': {'stream': False}}],
        }
        paths = {
            'CFG_PATH': root / 'config.json',
            'PROF_DIR': root / 'configs',
            'STATE_DIR': root / 'state',
            'USAGE_DIR': root / 'usage',
            'USAGE_PATH': root / 'usage' / 'events.jsonl',
            'USAGE_MIGRATION_PATH': root / 'usage' / '.state-migration-v1.json',
            'USAGE_RESET_PATH': root / 'usage' / '.reset.json',
        }
        self.old = {name: getattr(rp_arena, name) for name in paths}
        self.old_active_send_profiles = rp_arena.ACTIVE_SEND_PROFILES
        for name, path in paths.items():
            setattr(rp_arena, name, str(path))
        rp_arena.ACTIVE_SEND_PROFILES = {}
        for sub in ('configs', 'state', 'usage'):
            (root / sub).mkdir()
        (root / 'config.json').write_text(json.dumps(config), encoding='utf-8')
        self.root = root
        self.client = rp_arena.app.test_client()

    def tearDown(self):
        rp_arena.ACTIVE_SEND_PROFILES = self.old_active_send_profiles
        for name, value in self.old.items():
            setattr(rp_arena, name, value)
        self.temp.cleanup()

    def test_reply_lands_in_originating_profile(self):
        def fake_caller(ch, model, params, system, messages, stream):
            # 模拟流式期间用户切换方案:上游返回前活动方案变为 beta
            cfg = rp_arena.load_cfg()
            cfg['profile'] = 'beta'
            rp_arena.save_cfg(cfg)
            return iter(['pong'])

        with mock.patch.dict(rp_arena.CALLERS, {'openai-compatible': fake_caller}):
            response = self.client.post('/api/send', json={'id': '1', 'text': 'ping'})
            body = response.get_data(as_text=True)
        self.assertIn('"t": "done"', body)
        alpha = self.root / 'state' / 'alpha' / '1.json'
        beta = self.root / 'state' / 'beta' / '1.json'
        self.assertTrue(alpha.exists(), '回复应写入发起时的 alpha 方案')
        self.assertFalse(beta.exists(), '回复不得写入切换后的 beta 方案')
        messages = json.loads(alpha.read_text(encoding='utf-8'))['messages']
        self.assertEqual([m['role'] for m in messages], ['user', 'assistant'])
        self.assertEqual(messages[1]['content'], 'pong')

    def test_rename_rejects_profile_with_active_reply(self):
        started = threading.Event()
        release = threading.Event()
        send_body = []

        def fake_caller(ch, model, params, system, messages, stream):
            started.set()
            if not release.wait(5):
                raise RuntimeError('test caller timed out')
            return iter(['pong'])

        def send():
            with rp_arena.app.test_client() as client:
                response = client.post('/api/send', json={'id': '1', 'text': 'ping'})
                send_body.append(response.get_data(as_text=True))

        with mock.patch.dict(rp_arena.CALLERS, {'openai-compatible': fake_caller}):
            thread = threading.Thread(target=send)
            thread.start()
            try:
                self.assertTrue(started.wait(2), '发送请求没有进入上游调用')
                renamed = self.client.post(
                    '/api/profiles',
                    json={'action': 'rename', 'old': 'alpha', 'name': 'beta'},
                )
            finally:
                release.set()
                thread.join(5)

        self.assertFalse(thread.is_alive())
        self.assertEqual(renamed.status_code, 409)
        self.assertIn('回复', renamed.get_json()['error'])
        self.assertEqual(rp_arena.cur_profile(), 'alpha')
        self.assertIn('"t": "done"', send_body[0])

    def test_terminal_upstream_status_is_not_retried(self):
        attempts = []

        def terminal_caller(ch, model, params, system, messages, stream):
            attempts.append(model)
            raise rp_arena.UpstreamTerminalError('max_output_tokens')

        with (mock.patch.dict(rp_arena.CALLERS, {'openai-compatible': terminal_caller}),
              mock.patch.object(rp_arena.time, 'sleep')):
            response = self.client.post('/api/send', json={'id': '1', 'text': 'ping'})
            body = response.get_data(as_text=True)

        self.assertEqual(attempts, ['m'])
        self.assertNotIn('"t": "retry"', body)
        self.assertIn('max_output_tokens', body)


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
