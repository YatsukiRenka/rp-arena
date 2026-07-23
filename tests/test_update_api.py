# -*- coding: utf-8 -*-
# SPDX-License-Identifier: AGPL-3.0-only

import json
from pathlib import Path
import tempfile
import unittest
from unittest import mock

import rp_arena


def release_info(available=True):
    return {
        'current_version': '1.1.2',
        'latest_version': '1.1.3' if available else '1.1.2',
        'channel': 'stable',
        'prerelease': False,
        'available': available,
        'ahead': False,
        'release_url': 'https://github.com/YatsukiRenka/rp-arena/releases/tag/v1.1.3',
        'published_at': '2026-07-19T00:00:00Z',
        'notes': '测试更新',
        'asset_name': 'rp-arena-v1.1.3.zip',
        'asset_size': 1234,
        'can_apply': True,
        '_asset_url': 'https://example.invalid/rp-arena-v1.1.3.zip',
        '_asset_digest': 'sha256:' + 'a' * 64,
    }


class UpdateApiTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        root = Path(self.temp.name)
        config = {
            'profile': 'test',
            'port': 7860,
            'log_level': 'INFO',
            'channels': [],
            'prompts': [],
            'sessions': [],
        }
        self.config_path = root / 'config.json'
        self.config_path.write_text(json.dumps(config), encoding='utf-8')
        self.old_cfg_path = rp_arena.CFG_PATH
        rp_arena.CFG_PATH = str(self.config_path)
        rp_arena.UPDATE_BUSY = False
        self.client = rp_arena.app.test_client()

    def tearDown(self):
        rp_arena.CFG_PATH = self.old_cfg_path
        rp_arena.UPDATE_BUSY = False
        self.temp.cleanup()

    @mock.patch.object(rp_arena, 'latest_release')
    def test_check_hides_internal_download_fields(self, latest):
        latest.return_value = release_info()
        response = self.client.get('/api/update/check')
        self.assertEqual(response.status_code, 200)
        data = response.get_json()
        self.assertTrue(data['ok'])
        self.assertTrue(data['available'])
        self.assertNotIn('_asset_url', data)
        self.assertNotIn('_asset_digest', data)
        latest.assert_called_once_with(False)

    @mock.patch.object(rp_arena, 'latest_release')
    def test_check_uses_beta_channel_when_requested(self, latest):
        beta = release_info()
        beta.update({'latest_version': '2.1.0-beta.2', 'channel': 'beta', 'prerelease': True})
        latest.return_value = beta
        response = self.client.get('/api/update/check?beta=1')
        self.assertEqual(response.status_code, 200)
        data = response.get_json()
        self.assertEqual(data['channel'], 'beta')
        self.assertTrue(data['prerelease'])
        latest.assert_called_once_with(True)

    def test_apply_requires_confirmation_header(self):
        response = self.client.post('/api/update/apply', json={})
        self.assertEqual(response.status_code, 403)
        self.assertFalse(response.get_json()['ok'])

    @mock.patch.object(rp_arena, '_in_app_update_supported', return_value=False)
    def test_frozen_distribution_rejects_in_app_apply(self, _supported):
        response = self.client.post(
            '/api/update/apply', json={}, headers={'X-RP-Arena-Update': '1'})
        self.assertEqual(response.status_code, 409)
        self.assertIn('Windows EXE', response.get_json()['error'])

    def test_version_tuple_supports_semver_prereleases(self):
        self.assertLess(rp_arena._version_tuple('2.1.0-beta.1'), rp_arena._version_tuple('2.1.0-beta.2'))
        self.assertLess(rp_arena._version_tuple('2.1.0-beta.2'), rp_arena._version_tuple('2.1.0'))
        self.assertEqual(rp_arena._version_tuple('2.1.0+build.3'), rp_arena._version_tuple('2.1.0'))
        with self.assertRaises(ValueError):
            rp_arena._version_tuple('2.1.0-beta.01')

    @mock.patch.object(rp_arena.requests, 'get')
    def test_latest_release_accepts_prerelease_current_version(self, get):
        response = mock.Mock()
        response.json.return_value = {'tag_name': 'v2.0.0', 'assets': []}
        get.return_value = response
        with mock.patch.object(rp_arena, 'APP_VERSION', '2.1.0-beta.1'):
            info = rp_arena.latest_release()
        self.assertTrue(info['ahead'])
        self.assertFalse(info['available'])
        self.assertEqual(info['channel'], 'stable')

    @mock.patch.object(rp_arena.requests, 'get')
    @mock.patch.object(rp_arena, '_in_app_update_supported', return_value=False)
    def test_frozen_distribution_can_check_but_not_apply_source_zip(self, _supported, get):
        response = mock.Mock()
        response.json.return_value = {
            'tag_name': 'v1.1.3',
            'assets': [{
                'name': 'rp-arena-v1.1.3.zip',
                'size': 1234,
                'digest': 'sha256:' + 'a' * 64,
                'browser_download_url': 'https://example.invalid/rp-arena-v1.1.3.zip',
            }, {
                'name': 'rp-arena-v1.1.3-windows-portable.zip',
                'size': 5678,
                'digest': 'sha256:' + 'b' * 64,
                'browser_download_url': 'https://example.invalid/rp-arena-v1.1.3-windows-portable.zip',
            }],
        }
        get.return_value = response
        with mock.patch.object(rp_arena, 'APP_VERSION', '1.1.2'), \
                mock.patch.object(rp_arena, 'RUNTIME_DISTRIBUTION', 'windows-portable'):
            info = rp_arena.latest_release()
        self.assertTrue(info['available'])
        self.assertFalse(info['can_apply'])
        self.assertEqual(info['asset_name'], 'rp-arena-v1.1.3-windows-portable.zip')
        self.assertIn('Windows EXE', info['apply_unavailable_reason'])

    @mock.patch.object(rp_arena.requests, 'get')
    def test_latest_release_selects_highest_beta_when_enabled(self, get):
        response = mock.Mock()
        response.json.return_value = [
            {'tag_name': 'not-a-version', 'draft': False, 'assets': []},
            {'tag_name': 'v2.0.0', 'draft': False, 'prerelease': False, 'assets': []},
            {'tag_name': 'v2.1.0-beta.2', 'draft': False, 'prerelease': True, 'assets': []},
            {'tag_name': 'v9.0.0', 'draft': True, 'prerelease': True, 'assets': []},
        ]
        get.return_value = response
        with mock.patch.object(rp_arena, 'APP_VERSION', '2.0.0'):
            info = rp_arena.latest_release(True)
        self.assertEqual(info['latest_version'], '2.1.0-beta.2')
        self.assertEqual(info['channel'], 'beta')
        self.assertTrue(info['prerelease'])
        self.assertTrue(info['available'])
        self.assertEqual(get.call_args.args[0], rp_arena.UPDATE_RELEASES_API)

    @mock.patch.object(rp_arena.threading, 'Thread')
    @mock.patch.object(rp_arena, 'spawn_updater')
    @mock.patch.object(rp_arena, 'download_update')
    @mock.patch.object(rp_arena, 'latest_release')
    def test_apply_prepares_verified_update(self, latest, download, spawn, thread):
        latest.return_value = release_info()
        download.return_value = 'C:/temp/rp-arena-v1.1.3.zip'
        spawn.return_value.pid = 12345
        response = self.client.post(
            '/api/update/apply',
            json={},
            headers={'X-RP-Arena-Update': '1'},
        )
        self.assertEqual(response.status_code, 200)
        self.assertTrue(response.get_json()['ok'])
        download.assert_called_once()
        spawn.assert_called_once()
        thread.assert_called_once()
        thread.return_value.start.assert_called_once()
        latest.assert_called_once_with(False)

    @mock.patch.object(rp_arena.threading, 'Thread')
    @mock.patch.object(rp_arena, 'spawn_updater')
    @mock.patch.object(rp_arena, 'download_update')
    @mock.patch.object(rp_arena, 'latest_release')
    def test_apply_uses_beta_channel_when_requested(self, latest, download, spawn, thread):
        beta = release_info()
        beta.update({'latest_version': '2.1.0-beta.2', 'channel': 'beta', 'prerelease': True})
        latest.return_value = beta
        download.return_value = 'C:/temp/rp-arena-v2.1.0-beta.2.zip'
        spawn.return_value.pid = 12345
        response = self.client.post(
            '/api/update/apply?beta=1',
            json={},
            headers={'X-RP-Arena-Update': '1'},
        )
        self.assertEqual(response.status_code, 200)
        self.assertTrue(response.get_json()['ok'])
        latest.assert_called_once_with(True)

    def test_send_done_event_contains_saved_message_and_meta(self):
        config = {
            'profile': 'test',
            'channels': [{'id': 'channel', 'type': 'openai'}],
            'prompts': [{'id': 'prompt'}],
            'sessions': [{
                'id': '1',
                'channel': 'channel',
                'prompt': 'prompt',
                'model': 'test-model',
                'params': {'stream': True},
            }],
        }
        saved = []

        def caller(channel, model, params, system, messages, stream):
            yield '**完成**'
            yield {'usage': {'in': 3, 'out': 2, 'think': 1}}

        with mock.patch.object(rp_arena, 'load_cfg', return_value=config), \
                mock.patch.object(rp_arena, 'load_state', return_value={'messages': []}), \
                mock.patch.object(rp_arena, 'build_system', return_value='system'), \
                mock.patch.object(rp_arena, 'save_state',
                                  side_effect=lambda sid, state, profile=None: saved.append((sid, state))), \
                mock.patch.object(rp_arena, 'record_usage') as record_usage, \
                mock.patch.dict(rp_arena.CALLERS, {'openai': caller}):
            response = self.client.post('/api/send', json={'id': '1', 'text': '你好'})
            payloads = [
                json.loads(line[6:])
                for line in response.get_data(as_text=True).splitlines()
                if line.startswith('data: ')
            ]

        done = next(item for item in payloads if item['t'] == 'done')
        self.assertEqual(done['message']['role'], 'assistant')
        self.assertEqual(done['message']['content'], '**完成**')
        self.assertEqual(done['message']['meta']['usage'], {'in': 3, 'out': 2, 'think': 1})
        self.assertIsNotNone(done['message']['meta']['first_ms'])
        self.assertEqual(saved[0][0], '1')
        self.assertEqual(saved[0][1]['messages'][-1], done['message'])
        record_usage.assert_called_once()


if __name__ == '__main__':
    unittest.main()
