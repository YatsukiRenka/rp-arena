# -*- coding: utf-8 -*-
# SPDX-License-Identifier: AGPL-3.0-only

import json
from pathlib import Path
import tempfile
import unittest

from storage_location import (
    POINTER_NAME,
    StorageLocationError,
    ensure_storage_root,
    finalize_pending_cleanup,
    prepare_storage_move,
    resolve_runtime_storage,
)


class StorageLocationTests(unittest.TestCase):
    def storage_for(self, root: Path):
        return resolve_runtime_storage(
            frozen=False,
            executable=str(root / 'python.exe'),
            module_file=str(root / 'rp_arena.py'),
            resource_bundle=None,
            environ={},
        )

    def test_source_mode_uses_project_root_without_pointer(self):
        with tempfile.TemporaryDirectory() as temporary:
            root = Path(temporary) / 'project'
            storage = self.storage_for(root)

            self.assertEqual(storage.writable_root, str(root.resolve()))
            self.assertEqual(storage.default_root, str(root.resolve()))
            self.assertFalse(storage.is_custom)
            self.assertEqual(storage.pointer_path, str(root / POINTER_NAME))

    def test_custom_pointer_overrides_default_root(self):
        with tempfile.TemporaryDirectory() as temporary:
            root = Path(temporary) / 'project'
            external = Path(temporary) / 'D-drive' / 'RP Arena Data'
            root.mkdir()
            (root / POINTER_NAME).write_text(json.dumps({
                'schema': 1,
                'writable_root': str(external),
            }), encoding='utf-8')

            storage = self.storage_for(root)

            self.assertEqual(storage.writable_root, str(external.resolve()))
            self.assertTrue(storage.is_custom)

    def test_move_copies_then_next_start_cleans_old_root(self):
        with tempfile.TemporaryDirectory() as temporary:
            root = Path(temporary) / 'project'
            target = Path(temporary) / 'D-drive' / 'RP Arena Data'
            (root / 'data').mkdir(parents=True)
            (root / 'data' / 'config.json').write_text('{"profile":"main"}', encoding='utf-8')
            (root / 'assets').mkdir()
            (root / 'assets' / 'prompt.md').write_text('prompt', encoding='utf-8')
            (root / '.updates').mkdir()
            (root / '.updates' / 'backup.zip').write_text('update', encoding='utf-8')
            (root / 'exports').mkdir()
            (root / 'exports' / 'legacy.txt').write_text('export', encoding='utf-8')
            storage = self.storage_for(root)

            result = prepare_storage_move(storage, str(target))

            self.assertTrue(result.restart_required)
            self.assertEqual(set(result.copied), {'data', 'assets', '.updates', 'exports'})
            self.assertTrue((target / 'data' / 'config.json').is_file())
            self.assertTrue((target / 'assets' / 'prompt.md').is_file())
            self.assertTrue((root / 'data' / 'config.json').is_file())

            restarted = self.storage_for(root)
            self.assertEqual(restarted.writable_root, str(target.resolve()))
            self.assertEqual(set(restarted.pending_cleanup), set(result.copied))
            ensure_storage_root(restarted)
            cleaned = finalize_pending_cleanup(restarted)

            self.assertEqual(set(cleaned), set(result.copied))
            self.assertFalse((root / 'data').exists())
            self.assertFalse((root / 'assets').exists())
            settled = self.storage_for(root)
            self.assertFalse(settled.pending_cleanup)
            self.assertEqual(settled.writable_root, str(target.resolve()))

    def test_move_rejects_target_with_existing_storage(self):
        with tempfile.TemporaryDirectory() as temporary:
            root = Path(temporary) / 'project'
            target = Path(temporary) / 'target'
            (root / 'data').mkdir(parents=True)
            (target / 'data').mkdir(parents=True)
            storage = self.storage_for(root)

            with self.assertRaisesRegex(StorageLocationError, '已有 data'):
                prepare_storage_move(storage, str(target))

    def test_move_rejects_nested_target_and_drive_root(self):
        with tempfile.TemporaryDirectory() as temporary:
            root = Path(temporary) / 'project'
            root.mkdir()
            storage = self.storage_for(root)

            with self.assertRaisesRegex(StorageLocationError, '父目录或子目录'):
                prepare_storage_move(storage, str(root / 'nested'))
            with self.assertRaisesRegex(StorageLocationError, '磁盘根目录'):
                prepare_storage_move(storage, str(Path(root.anchor)))


    def test_cleanup_requires_matching_receipts_before_deleting_old_data(self):
        with tempfile.TemporaryDirectory() as temporary:
            root = Path(temporary) / 'project'
            target = Path(temporary) / 'selected-storage'
            unrelated = Path(temporary) / 'unrelated'
            (target / 'data').mkdir(parents=True)
            (unrelated / 'data').mkdir(parents=True)
            sentinel = unrelated / 'data' / 'keep.txt'
            sentinel.write_text('do not delete', encoding='utf-8')
            root.mkdir()
            (root / POINTER_NAME).write_text(json.dumps({
                'schema': 1,
                'writable_root': str(target),
                'pending_cleanup': ['data'],
                'previous_root': str(unrelated),
                'migration_token': 'a' * 32,
            }), encoding='utf-8')

            storage = self.storage_for(root)

            with self.assertRaisesRegex(StorageLocationError, '迁移凭据不匹配'):
                finalize_pending_cleanup(storage)
            self.assertTrue(sentinel.is_file())


    def test_cleanup_preflights_every_item_before_deleting_any_old_copy(self):
        with tempfile.TemporaryDirectory() as temporary:
            root = Path(temporary) / 'project'
            target = Path(temporary) / 'selected-storage'
            (root / 'data').mkdir(parents=True)
            (root / 'data' / 'config.json').write_text('{}', encoding='utf-8')
            (root / 'assets').mkdir()
            (root / 'assets' / 'prompt.md').write_text('prompt', encoding='utf-8')
            prepare_storage_move(self.storage_for(root), str(target))
            restarted = self.storage_for(root)
            (target / 'assets').rename(target / 'assets-missing')

            with self.assertRaisesRegex(StorageLocationError, '缺少 assets'):
                finalize_pending_cleanup(restarted)
            self.assertTrue((root / 'data').is_dir())
            self.assertTrue((root / 'assets').is_dir())


    def test_cleanup_unlinks_a_top_level_directory_symlink_without_following_it(self):
        with tempfile.TemporaryDirectory() as temporary:
            root = Path(temporary) / 'project'
            target = Path(temporary) / 'selected-storage'
            linked_directory = Path(temporary) / 'linked-data'
            linked_directory.mkdir(parents=True)
            (linked_directory / 'keep.txt').write_text('keep', encoding='utf-8')
            root.mkdir()
            source_link = root / 'data'
            try:
                source_link.symlink_to(linked_directory, target_is_directory=True)
            except OSError as exc:
                self.skipTest(f'当前环境不允许创建符号链接: {exc}')

            prepare_storage_move(self.storage_for(root), str(target))
            cleaned = finalize_pending_cleanup(self.storage_for(root))

            self.assertEqual(cleaned, ('data',))
            self.assertFalse(source_link.exists())
            self.assertTrue((linked_directory / 'keep.txt').is_file())


if __name__ == '__main__':
    unittest.main()
