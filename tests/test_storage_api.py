# -*- coding: utf-8 -*-
# SPDX-License-Identifier: AGPL-3.0-only

import json
from pathlib import Path
import tempfile
import unittest
from unittest import mock

import rp_arena
from storage_location import StorageMoveResult, resolve_runtime_storage
from werkzeug.test import EnvironBuilder


class StorageApiTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.root = Path(self.temp.name) / 'project'
        self.config_path = self.root / 'data' / 'config.json'
        self.config_path.parent.mkdir(parents=True)
        self.config = {
            'profile': 'main',
            'port': 7860,
            'log_level': 'INFO',
            'channels': [],
            'prompts': [],
            'sessions': [],
        }
        self.config_path.write_text(json.dumps(self.config), encoding='utf-8')
        self.old = {
            'CFG_PATH': rp_arena.CFG_PATH,
            'DATA_DIR': rp_arena.DATA_DIR,
            'HERE': rp_arena.HERE,
            'RUNTIME_STORAGE': rp_arena.RUNTIME_STORAGE,
            'UPDATE_BUSY': rp_arena.UPDATE_BUSY,
            'STORAGE_MIGRATION_PENDING': rp_arena.STORAGE_MIGRATION_PENDING,
            'STORAGE_ACTIVE_WRITES': rp_arena.STORAGE_ACTIVE_WRITES,
            'LOCKS': rp_arena.LOCKS,
        }
        rp_arena.CFG_PATH = str(self.config_path)
        rp_arena.DATA_DIR = str(self.config_path.parent)
        rp_arena.HERE = str(self.root)
        rp_arena.UPDATE_BUSY = False
        rp_arena.STORAGE_MIGRATION_PENDING = False
        rp_arena.STORAGE_ACTIVE_WRITES = 0
        rp_arena.LOCKS = {}
        self.client = rp_arena.app.test_client()

    def tearDown(self):
        for name, value in self.old.items():
            setattr(rp_arena, name, value)
        self.temp.cleanup()

    def headers(self):
        return {'X-RP-Arena-Storage': '1'}

    def test_move_requires_confirm_header(self):
        response = self.client.post('/api/storage/move', json={'path': 'D:/RP Arena Data'})
        self.assertEqual(response.status_code, 403)

    def test_move_endpoint_runs_a_real_copy_and_switch(self):
        initial = resolve_runtime_storage(
            frozen=False,
            executable=str(self.root / 'python.exe'),
            module_file=str(self.root / 'rp_arena.py'),
            resource_bundle=None,
            environ={},
        )
        target = Path(self.temp.name) / 'selected-storage'
        rp_arena.RUNTIME_STORAGE = initial

        def storage_from_test_root(*_args, **_kwargs):
            return resolve_runtime_storage(
                frozen=False,
                executable=str(self.root / 'python.exe'),
                module_file=str(self.root / 'rp_arena.py'),
                resource_bundle=None,
                environ={},
            )

        with mock.patch.object(rp_arena, '_runtime_storage', side_effect=storage_from_test_root):
            response = self.client.post(
                '/api/storage/move',
                json={'path': str(target)},
                headers=self.headers(),
            )

        self.assertEqual(response.status_code, 200)
        data = response.get_json()
        self.assertTrue(data['restart_required'])
        self.assertEqual(data['selected_root'], str(target.resolve()))
        self.assertTrue((target / 'data' / 'config.json').is_file())
        self.assertTrue((self.root / 'data' / 'config.json').is_file())
        self.assertTrue(rp_arena.STORAGE_MIGRATION_PENDING)

    @mock.patch.object(rp_arena, 'prepare_storage_move')
    def test_move_saves_config_then_requires_restart(self, prepare):
        prepare.return_value = StorageMoveResult(
            writable_root='D:/RP Arena Data',
            copied=('data', 'assets'),
            restart_required=True,
        )

        response = self.client.post(
            '/api/storage/move',
            json={'path': 'D:/RP Arena Data'},
            headers=self.headers(),
        )

        self.assertEqual(response.status_code, 200)
        data = response.get_json()
        self.assertTrue(data['restart_required'])
        self.assertEqual(data['copied'], ['data', 'assets'])
        self.assertTrue(rp_arena.STORAGE_MIGRATION_PENDING)
        prepare.assert_called_once_with(rp_arena.RUNTIME_STORAGE, 'D:/RP Arena Data')
        saved = json.loads(self.config_path.read_text(encoding='utf-8'))
        self.assertGreater(saved['rev'], 0)

        blocked = self.client.post('/api/config', json=self.config)
        self.assertEqual(blocked.status_code, 409)

    @mock.patch.object(rp_arena, 'prepare_storage_move')
    def test_move_rejects_send_before_stream_body_starts(self, prepare):
        prepare.return_value = StorageMoveResult(
            writable_root='D:/RP Arena Data',
            copied=('data',),
            restart_required=True,
        )
        self.config.update({
            'channels': [{
                'id': 'channel',
                'type': 'openai-compatible',
                'base_url': 'https://example.invalid',
                'api_key': 'secret',
                'models': ['model'],
            }],
            'prompts': [{'id': 'prompt'}],
            'sessions': [{
                'id': '1',
                'channel': 'channel',
                'model': 'model',
                'prompt': 'prompt',
                'params': {'stream': True},
            }],
        })
        self.config_path.write_text(json.dumps(self.config), encoding='utf-8')
        builder = EnvironBuilder(
            path='/api/send',
            method='POST',
            json={'id': '1', 'text': 'hello'},
        )
        send_response = rp_arena.app.wsgi_app(
            builder.get_environ(),
            lambda _status, _headers, _exc_info=None: None,
        )
        try:
            response = self.client.post(
                '/api/storage/move',
                json={'path': 'D:/RP Arena Data'},
                headers=self.headers(),
            )
        finally:
            send_response.close()

        self.assertEqual(response.status_code, 409)
        self.assertIn('写入', response.get_json()['error'])
        self.assertEqual(rp_arena.STORAGE_ACTIVE_WRITES, 0)
        prepare.assert_not_called()

    @mock.patch.object(rp_arena, 'prepare_storage_move')
    def test_move_rejects_custom_config_path(self, prepare):
        rp_arena.CFG_PATH = str(Path(self.temp.name) / 'custom.json')
        Path(rp_arena.CFG_PATH).write_text(json.dumps(self.config), encoding='utf-8')

        response = self.client.post(
            '/api/storage/move',
            json={'path': 'D:/RP Arena Data'},
            headers=self.headers(),
        )

        self.assertEqual(response.status_code, 409)
        prepare.assert_not_called()

    @mock.patch.object(rp_arena, 'prepare_storage_move',
                       side_effect=rp_arena.StorageLocationError('复制失败'))
    def test_move_failure_unfreezes_writes(self, _prepare):
        response = self.client.post(
            '/api/storage/move', json={'path': 'D:/RP Arena Data'},
            headers=self.headers(),
        )

        self.assertEqual(response.status_code, 400)
        self.assertFalse(rp_arena.STORAGE_MIGRATION_PENDING)

    @mock.patch.object(rp_arena, '_choose_storage_directory', return_value='D:/RP Arena Data')
    def test_choose_directory_returns_native_selection(self, chooser):
        response = self.client.post(
            '/api/storage/choose-directory', json={}, headers=self.headers(),
        )

        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.get_json()['path'], 'D:/RP Arena Data')
        chooser.assert_called_once_with(rp_arena.HERE)


if __name__ == '__main__':
    unittest.main()
