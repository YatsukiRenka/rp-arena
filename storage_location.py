# -*- coding: utf-8 -*-
# SPDX-License-Identifier: AGPL-3.0-only
"""RP Arena 的可迁移用户存储根目录。

程序资源、用户存储和“存储位置指针”是三件不同的事：

* resource_root 只读，来自源码目录或 PyInstaller bundle；
* writable_root 保存 data/、assets/、.updates/ 等用户内容；
* pointer_path 稳定地放在程序目录（不可写时退回 AppData），记录用户选定的根。

调用方只需解析一次 RuntimeStorage，并通过 prepare_storage_move() 做 copy/switch。
迁移先复制、在新旧根写入相互校验的凭据、再写入指针；下次成功启动后才
删除旧副本，避免跨盘搬运失败或损坏指针导致的数据丢失与误删。
"""

from __future__ import annotations

from dataclasses import dataclass
import json
import os
import shutil
import uuid
from typing import Dict, List, Optional, Sequence, Tuple


POINTER_NAME = '.rp-arena-storage.json'
POINTER_SCHEMA = 1
MIGRATABLE_NAMES = ('data', 'assets', '.updates', 'exports')
MIGRATION_MARKER_PREFIX = '.rp-arena-storage-migration-'
MIGRATION_MARKER_SUFFIX = '.json'
MIGRATION_SCHEMA = 1


class StorageLocationError(RuntimeError):
    """用户选择的存储位置不可用或迁移不能安全执行。"""


@dataclass(frozen=True)
class RuntimeStorage:
    resource_root: str
    program_root: str
    writable_root: str
    default_root: str
    distribution: str
    pointer_paths: Tuple[str, ...]
    pointer_path: str
    pointer_error: Optional[str] = None
    pending_cleanup: Tuple[str, ...] = ()
    previous_root: Optional[str] = None
    migration_token: Optional[str] = None

    @property
    def is_custom(self) -> bool:
        return _same_path(self.writable_root, self.default_root) is False


@dataclass(frozen=True)
class StorageMoveResult:
    writable_root: str
    copied: Tuple[str, ...]
    restart_required: bool


def _absolute(path: str) -> str:
    return os.path.realpath(os.path.abspath(os.path.expanduser(path)))


def _path_exists(path: str) -> bool:
    """Like exists(), but also recognizes a broken symbolic link."""
    return os.path.lexists(path)


def _is_migration_token(value: object) -> bool:
    return (
        isinstance(value, str)
        and len(value) == 32
        and all(character in '0123456789abcdef' for character in value.lower())
    )


def _migration_marker_path(root: str, token: str) -> str:
    if not _is_migration_token(token):
        raise StorageLocationError('迁移记录包含无效凭据，未删除任何旧数据')
    return os.path.join(
        _absolute(root),
        f'{MIGRATION_MARKER_PREFIX}{token}{MIGRATION_MARKER_SUFFIX}',
    )


def _is_link_or_junction(path: str) -> bool:
    isjunction = getattr(os.path, 'isjunction', None)
    return os.path.islink(path) or bool(isjunction and isjunction(path))


def _assert_direct_target_directory(target: str) -> None:
    """Reject a target replaced by a link/reparse point during migration."""
    lexical = os.path.abspath(os.path.expanduser(target))
    resolved = os.path.realpath(lexical)
    if os.path.normcase(lexical) != os.path.normcase(resolved):
        raise StorageLocationError('目标目录在迁移期间变成了链接或重解析点，已取消迁移')
    if not os.path.isdir(lexical):
        raise StorageLocationError(f'目标不是文件夹: {target}')


def _same_path(left: str, right: str) -> bool:
    return os.path.normcase(_absolute(left)) == os.path.normcase(_absolute(right))


def _within(path: str, root: str) -> bool:
    path = _absolute(path)
    root = _absolute(root)
    try:
        return os.path.commonpath((path, root)) == root
    except ValueError:
        return False


def _is_filesystem_root(path: str) -> bool:
    normalized = _absolute(path)
    return os.path.dirname(normalized) == normalized


def _atomic_write_json(path: str, data: Dict[str, object]) -> None:
    parent = os.path.dirname(path)
    os.makedirs(parent, exist_ok=True)
    temporary = f'{path}.tmp-{os.getpid()}-{uuid.uuid4().hex}'
    try:
        with open(temporary, 'w', encoding='utf-8', newline='\n') as handle:
            json.dump(data, handle, ensure_ascii=False, indent=2)
            handle.flush()
            os.fsync(handle.fileno())
        os.replace(temporary, path)
    finally:
        if os.path.exists(temporary):
            os.remove(temporary)


def _read_pointer(path: str) -> Tuple[Optional[Dict[str, object]], Optional[str]]:
    if not os.path.isfile(path):
        return None, None
    try:
        with open(path, encoding='utf-8') as handle:
            data = json.load(handle)
    except (OSError, json.JSONDecodeError) as exc:
        return None, f'无法读取存储位置记录 {path}: {exc}'
    if not isinstance(data, dict) or data.get('schema') != POINTER_SCHEMA:
        return None, f'存储位置记录格式无效: {path}'
    root = data.get('writable_root')
    if not isinstance(root, str) or not root.strip() or not os.path.isabs(root):
        return None, f'存储位置记录没有有效的绝对目录: {path}'
    data['writable_root'] = _absolute(root)
    return data, None


def _pointer_candidates(program_root: str, default_root: str,
                        distribution: str) -> Tuple[str, ...]:
    primary = os.path.join(program_root, POINTER_NAME)
    # 已安装版本未来若改为 Program Files，仍可用原有 AppData 放一个极小指针；
    # 当前 per-user 安装优先把指针放在程序目录，用户把程序装到 D 盘时也不会额外写 C 盘。
    if distribution == 'windows-installed':
        fallback = os.path.join(default_root, POINTER_NAME)
        if not _same_path(primary, fallback):
            return primary, fallback
    return (primary,)


def resolve_runtime_storage(*, frozen: bool, executable: str, module_file: str,
                            resource_bundle: Optional[str], environ: Dict[str, str],
                            portable: Optional[bool] = None) -> RuntimeStorage:
    """只解析运行根，不创建目录也不搬迁文件，因而可安全在 import 阶段调用。"""
    source_root = os.path.dirname(_absolute(module_file))
    if not frozen:
        resource_root = source_root
        program_root = source_root
        default_root = source_root
        distribution = 'python'
    else:
        program_root = os.path.dirname(_absolute(executable))
        resource_root = _absolute(resource_bundle or program_root)
        if portable is None:
            portable = os.path.isfile(os.path.join(program_root, 'portable.flag'))
        if portable:
            default_root = program_root
            distribution = 'windows-portable'
        else:
            appdata = environ.get('LOCALAPPDATA') or environ.get('APPDATA')
            if not appdata:
                appdata = os.path.expanduser('~')
            default_root = os.path.join(_absolute(appdata), 'RP Arena')
            distribution = 'windows-installed'

    pointer_paths = _pointer_candidates(program_root, default_root, distribution)
    selected = default_root
    selected_pointer = pointer_paths[0]
    pointer_error = None
    pending_cleanup: Tuple[str, ...] = ()
    previous_root: Optional[str] = None
    migration_token: Optional[str] = None
    for candidate in pointer_paths:
        pointer, error = _read_pointer(candidate)
        if error:
            pointer_error = error
            selected_pointer = candidate
            break
        if pointer is None:
            continue
        selected = str(pointer['writable_root'])
        selected_pointer = candidate
        raw_cleanup = pointer.get('pending_cleanup')
        raw_previous = pointer.get('previous_root')
        raw_token = pointer.get('migration_token')
        if isinstance(raw_cleanup, list):
            pending_cleanup = tuple(dict.fromkeys(
                name for name in raw_cleanup if name in MIGRATABLE_NAMES
            ))
        if isinstance(raw_previous, str) and os.path.isabs(raw_previous):
            previous_root = _absolute(raw_previous)
        if _is_migration_token(raw_token):
            migration_token = raw_token
        break

    return RuntimeStorage(
        resource_root=_absolute(resource_root),
        program_root=_absolute(program_root),
        writable_root=_absolute(selected),
        default_root=_absolute(default_root),
        distribution=distribution,
        pointer_paths=pointer_paths,
        pointer_path=selected_pointer,
        pointer_error=pointer_error,
        pending_cleanup=pending_cleanup,
        previous_root=previous_root,
        migration_token=migration_token,
    )


def _probe_writable(directory: str, label: str) -> None:
    """在目录内创建并删除一个探测文件,确认可写;失败抛 StorageLocationError。"""
    probe = os.path.join(directory, f'.rp-arena-write-check-{uuid.uuid4().hex}')
    try:
        with open(probe, 'x', encoding='utf-8') as handle:
            handle.write('ok')
    except OSError as exc:
        raise StorageLocationError(f'{label}不可写: {directory}: {exc}') from exc
    finally:
        try:
            os.remove(probe)
        except OSError:
            pass


def ensure_storage_root(storage: RuntimeStorage) -> None:
    """确认已解析根可用。绝不静默回退到默认目录，以免用户误以为数据丢失。"""
    if storage.pointer_error:
        raise StorageLocationError(storage.pointer_error)
    try:
        os.makedirs(storage.writable_root, exist_ok=True)
    except OSError as exc:
        raise StorageLocationError(
            f'无法创建本地数据目录 {storage.writable_root}: {exc}'
        ) from exc
    if not os.path.isdir(storage.writable_root):
        raise StorageLocationError(
            f'本地数据目录不是文件夹: {storage.writable_root}'
        )
    _probe_writable(storage.writable_root, '本地数据目录')


def _validate_target(storage: RuntimeStorage, requested: str) -> str:
    if not isinstance(requested, str) or not requested.strip():
        raise StorageLocationError('请选择本地数据目录')
    if not os.path.isabs(os.path.expanduser(requested)):
        raise StorageLocationError('本地数据目录必须是绝对路径')
    lexical_target = os.path.abspath(os.path.expanduser(requested))
    target = _absolute(lexical_target)
    if os.path.normcase(lexical_target) != os.path.normcase(target):
        raise StorageLocationError(
            '请选择实际存在的专用文件夹，不要选择符号链接、联接或其内部目录'
        )
    if _is_filesystem_root(target):
        raise StorageLocationError('请选择一个专用文件夹，不要直接选择磁盘根目录')
    if _same_path(target, storage.writable_root):
        return target
    if _within(target, storage.writable_root) or _within(storage.writable_root, target):
        raise StorageLocationError('新目录不能是当前数据目录的父目录或子目录')
    if _same_path(target, storage.resource_root) or _within(target, storage.resource_root):
        raise StorageLocationError('新目录不能位于程序资源目录内')
    return target


def _verify_target_writable(target: str) -> None:
    try:
        os.makedirs(target, exist_ok=True)
    except OSError as exc:
        raise StorageLocationError(f'无法创建目标目录 {target}: {exc}') from exc
    _assert_direct_target_directory(target)
    _probe_writable(target, '目标目录')
    _assert_direct_target_directory(target)


def _copy_item(source: str, destination: str) -> None:
    if os.path.isdir(source) and not _is_link_or_junction(source):
        shutil.copytree(source, destination, symlinks=True)
    else:
        shutil.copy2(source, destination, follow_symlinks=False)


def _migration_marker_data(token: str, previous_root: str, writable_root: str,
                           names: Sequence[str]) -> Dict[str, object]:
    return {
        'schema': MIGRATION_SCHEMA,
        'token': token,
        'previous_root': _absolute(previous_root),
        'writable_root': _absolute(writable_root),
        'pending_cleanup': list(names),
    }


def _read_migration_marker(path: str) -> Optional[Dict[str, object]]:
    if not os.path.isfile(path) or _is_link_or_junction(path):
        return None
    try:
        with open(path, encoding='utf-8') as handle:
            data = json.load(handle)
    except (OSError, json.JSONDecodeError):
        return None
    return data if isinstance(data, dict) else None


def _marker_matches(marker: Optional[Dict[str, object]], *, token: str,
                    previous_root: str, writable_root: str,
                    names: Sequence[str]) -> bool:
    if marker is None:
        return False
    raw_previous = marker.get('previous_root')
    raw_writable = marker.get('writable_root')
    raw_names = marker.get('pending_cleanup')
    return (
        marker.get('schema') == MIGRATION_SCHEMA
        and marker.get('token') == token
        and isinstance(raw_previous, str)
        and os.path.isabs(raw_previous)
        and _same_path(raw_previous, previous_root)
        and isinstance(raw_writable, str)
        and os.path.isabs(raw_writable)
        and _same_path(raw_writable, writable_root)
        and isinstance(raw_names, list)
        and tuple(raw_names) == tuple(names)
    )


def _remove_path(path: str) -> None:
    """Remove one item without following directory links or Windows junctions."""
    try:
        if os.path.islink(path):
            os.unlink(path)
        elif getattr(os.path, 'isjunction', lambda _: False)(path):
            os.rmdir(path)
        elif os.path.isdir(path):
            shutil.rmtree(path)
        else:
            os.remove(path)
    except OSError as exc:
        raise StorageLocationError(f'无法清理 {path}: {exc}') from exc


def _remove_path_quietly(path: str) -> None:
    if not _path_exists(path):
        return
    try:
        _remove_path(path)
    except StorageLocationError:
        pass


def _write_pointer(storage: RuntimeStorage, writable_root: str,
                   pending_cleanup: Sequence[str] = (),
                   previous_root: Optional[str] = None,
                   migration_token: Optional[str] = None) -> str:
    data: Dict[str, object] = {
        'schema': POINTER_SCHEMA,
        'writable_root': _absolute(writable_root),
    }
    if pending_cleanup:
        if not _is_migration_token(migration_token):
            raise StorageLocationError('迁移记录缺少有效凭据，未切换本地数据目录')
        data['pending_cleanup'] = list(pending_cleanup)
        data['previous_root'] = _absolute(previous_root or storage.writable_root)
        data['migration_token'] = migration_token
    errors: List[str] = []
    for candidate in storage.pointer_paths:
        try:
            _atomic_write_json(candidate, data)
            return candidate
        except OSError as exc:
            errors.append(f'{candidate}: {exc}')
    raise StorageLocationError(
        '无法保存本地数据位置记录；' + '；'.join(errors)
    )


def prepare_storage_move(storage: RuntimeStorage, requested: str) -> StorageMoveResult:
    """复制用户内容、写入新位置指针；调用方必须要求用户立即重启。

    旧副本不会在本次进程删除。下一次完成初始化并能读取新配置后，
    finalize_pending_cleanup() 才清理它；这使跨盘复制失败或用户未重启时仍可恢复。
    """
    if storage.pending_cleanup:
        raise StorageLocationError('上一次本地数据迁移正在等待重启确认，请先重新启动 RP Arena')
    target = _validate_target(storage, requested)
    if _same_path(target, storage.writable_root):
        return StorageMoveResult(target, (), False)
    _verify_target_writable(target)

    names = tuple(
        name for name in MIGRATABLE_NAMES
        if _path_exists(os.path.join(storage.writable_root, name))
    )
    for name in names:
        destination = os.path.join(target, name)
        if _path_exists(destination):
            raise StorageLocationError(
                f'目标目录已有 {name}，请选择一个新的空目录，避免合并或覆盖数据'
            )

    if not names:
        _write_pointer(storage, target)
        return StorageMoveResult(target, (), True)

    token = uuid.uuid4().hex
    marker_data = _migration_marker_data(
        token, storage.writable_root, target, names
    )
    source_marker = _migration_marker_path(storage.writable_root, token)
    target_marker = _migration_marker_path(target, token)
    stage = os.path.join(target, f'.rp-arena-storage-stage-{uuid.uuid4().hex}')
    stage_marker = _migration_marker_path(stage, token)
    copied: List[str] = []
    installed: List[str] = []
    source_marker_written = False
    target_marker_installed = False
    pointer_written = False
    try:
        if _path_exists(source_marker) or _path_exists(target_marker):
            raise StorageLocationError('检测到同一次迁移的残留记录，请重新选择目标目录后再试')
        _atomic_write_json(source_marker, marker_data)
        source_marker_written = True
        os.makedirs(stage)
        _assert_direct_target_directory(target)
        for name in names:
            _copy_item(
                os.path.join(storage.writable_root, name),
                os.path.join(stage, name),
            )
            copied.append(name)
        _atomic_write_json(stage_marker, marker_data)
        _assert_direct_target_directory(target)
        for name in copied:
            destination = os.path.join(target, name)
            if _path_exists(destination):
                raise StorageLocationError(
                    f'目标目录已有 {name}，请选择一个新的空目录，避免合并或覆盖数据'
                )
            _assert_direct_target_directory(target)
            os.replace(os.path.join(stage, name), destination)
            installed.append(name)
        _assert_direct_target_directory(target)
        if _path_exists(target_marker):
            raise StorageLocationError('目标目录出现了迁移记录，已取消以避免覆盖')
        os.replace(stage_marker, target_marker)
        target_marker_installed = True
        _write_pointer(
            storage, target, pending_cleanup=installed,
            previous_root=storage.writable_root,
            migration_token=token,
        )
        pointer_written = True
    except Exception as exc:
        if not pointer_written:
            for name in reversed(installed):
                _remove_path_quietly(os.path.join(target, name))
            if target_marker_installed:
                _remove_path_quietly(target_marker)
            if source_marker_written:
                _remove_path_quietly(source_marker)
        if isinstance(exc, StorageLocationError):
            raise
        raise StorageLocationError(f'复制本地数据失败: {exc}') from exc
    finally:
        _remove_path_quietly(stage)
    return StorageMoveResult(target, tuple(installed), True)


def finalize_pending_cleanup(storage: RuntimeStorage) -> Tuple[str, ...]:
    """在新根成功初始化后才删除旧副本，并把指针收敛为稳定状态。"""
    if not storage.pending_cleanup:
        return ()
    if not storage.previous_root:
        raise StorageLocationError('本地数据迁移记录缺少旧目录，未删除任何旧数据')
    if _same_path(storage.previous_root, storage.writable_root):
        _write_pointer(storage, storage.writable_root)
        return ()

    source_paths = tuple(
        (name, os.path.join(storage.previous_root, name))
        for name in storage.pending_cleanup
    )
    source_has_content = any(_path_exists(path) for _, path in source_paths)
    if not _is_migration_token(storage.migration_token):
        if not source_has_content:
            _write_pointer(storage, storage.writable_root)
            return ()
        raise StorageLocationError('本地数据迁移记录缺少有效凭据，未删除任何旧数据')

    source_marker = _migration_marker_path(
        storage.previous_root, storage.migration_token
    )
    target_marker = _migration_marker_path(
        storage.writable_root, storage.migration_token
    )
    source_proof = _read_migration_marker(source_marker)
    target_proof = _read_migration_marker(target_marker)
    if not (
        _marker_matches(
            source_proof,
            token=storage.migration_token,
            previous_root=storage.previous_root,
            writable_root=storage.writable_root,
            names=storage.pending_cleanup,
        )
        and _marker_matches(
            target_proof,
            token=storage.migration_token,
            previous_root=storage.previous_root,
            writable_root=storage.writable_root,
            names=storage.pending_cleanup,
        )
    ):
        if not source_has_content:
            _write_pointer(storage, storage.writable_root)
            return ()
        raise StorageLocationError('迁移凭据不匹配，已保留全部旧数据')

    removable: List[Tuple[str, str]] = []
    for name, source in source_paths:
        if not _path_exists(source):
            continue
        destination = os.path.join(storage.writable_root, name)
        if not os.path.exists(destination):
            raise StorageLocationError(
                f'新数据目录缺少 {name}，已保留旧副本: {storage.previous_root}'
            )
        removable.append((name, source))

    cleaned: List[str] = []
    for name, source in removable:
        _remove_path(source)
        cleaned.append(name)
    _write_pointer(storage, storage.writable_root)
    _remove_path_quietly(source_marker)
    _remove_path_quietly(target_marker)
    return tuple(cleaned)
