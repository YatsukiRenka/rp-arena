# -*- coding: utf-8 -*-
# SPDX-License-Identifier: AGPL-3.0-only
# Copyright (C) 2026 Yatsuki Renka
"""RP Arena 独立更新器。

由运行中的 rp_arena.py 在 Release ZIP 下载并校验后启动。更新器等待旧服务退出，
仅替换 update_manifest.json 声明的受管程序文件，完成健康检查后保留备份；失败时
恢复原文件并重新启动旧版本。
"""

from __future__ import annotations

import argparse
import ctypes
import datetime as dt
import json
import os
from pathlib import Path, PurePosixPath
import shutil
import stat
import subprocess
import sys
import time
from typing import Optional
import urllib.request
import zipfile


MANIFEST_NAME = 'update_manifest.json'
MANIFEST_SCHEMA = 1
MAX_ARCHIVE_BYTES = 100 * 1024 * 1024
BACKUPS_TO_KEEP = 2
PROTECTED_FILES = {'config.json', 'server.log'}
PROTECTED_TOP_LEVEL = {
    '.git', '.updates', '.venv', '__pycache__', 'assets', 'configs',
    'data', 'exports', 'logs', 'state', 'usage',
}
WINDOWS_RESERVED_NAMES = {
    'con', 'prn', 'aux', 'nul',
    *(f'com{number}' for number in range(1, 10)),
    *(f'lpt{number}' for number in range(1, 10)),
}
_LOG_PATH: Optional[Path] = None


class UpdateError(RuntimeError):
    pass


def configure_log(root: Path) -> None:
    global _LOG_PATH
    log_dir = root / '.updates'
    log_dir.mkdir(parents=True, exist_ok=True)
    _LOG_PATH = log_dir / 'updater.log'


def log(message: str) -> None:
    line = f'[{dt.datetime.now().isoformat(timespec="seconds")}] {message}'
    print(line, flush=True)
    if _LOG_PATH is not None:
        try:
            with _LOG_PATH.open('a', encoding='utf-8') as handle:
                handle.write(line + '\n')
        except OSError:
            pass


def safe_relative_path(raw: object) -> str:
    if not isinstance(raw, str) or not raw or '\x00' in raw or '\\' in raw:
        raise UpdateError(f'非法受管路径: {raw!r}')
    path = PurePosixPath(raw)
    if path.is_absolute() or any(part in ('', '.', '..') for part in path.parts):
        raise UpdateError(f'非法受管路径: {raw!r}')
    for part in path.parts:
        if (any(ord(char) < 32 or char in '<>:"|?*' for char in part)
                or part.endswith(('.', ' '))
                or part.split('.', 1)[0].casefold() in WINDOWS_RESERVED_NAMES):
            raise UpdateError(f'非法受管路径: {raw!r}')
    normalized = path.as_posix()
    lower = normalized.lower()
    if lower in PROTECTED_FILES or path.parts[0].lower() in PROTECTED_TOP_LEVEL:
        raise UpdateError(f'更新清单试图操作受保护路径: {normalized}')
    return normalized


def local_path(root: Path, relative: str) -> Path:
    parts = PurePosixPath(relative).parts
    target = root.joinpath(*parts)
    resolved_root = root.resolve()
    resolved_parent = target.parent.resolve()
    if os.path.commonpath((str(resolved_root), str(resolved_parent))) != str(resolved_root):
        raise UpdateError(f'路径越出程序目录: {relative}')
    return target


def parse_manifest(data: object, expected_version: Optional[str] = None) -> dict:
    if not isinstance(data, dict) or data.get('schema') != MANIFEST_SCHEMA:
        raise UpdateError(f'仅支持 schema={MANIFEST_SCHEMA} 的更新清单')
    version = data.get('version')
    if not isinstance(version, str) or not version:
        raise UpdateError('更新清单缺少版本号')
    if expected_version is not None and version != expected_version:
        raise UpdateError(f'更新清单版本 {version} 与目标版本 {expected_version} 不一致')
    raw_files = data.get('managed_files')
    if not isinstance(raw_files, list) or not raw_files:
        raise UpdateError('更新清单没有受管文件')
    files = [safe_relative_path(item) for item in raw_files]
    if len(files) != len({item.casefold() for item in files}):
        raise UpdateError('更新清单包含重复路径')
    if MANIFEST_NAME not in files:
        raise UpdateError(f'更新清单必须管理自身文件 {MANIFEST_NAME}')
    return {'schema': MANIFEST_SCHEMA, 'version': version, 'managed_files': files}


def read_manifest_file(path: Path, expected_version: Optional[str] = None) -> dict:
    try:
        with path.open(encoding='utf-8') as handle:
            data = json.load(handle)
    except (OSError, json.JSONDecodeError) as exc:
        raise UpdateError(f'无法读取更新清单 {path}: {exc}') from exc
    return parse_manifest(data, expected_version)


def archive_layout(archive: zipfile.ZipFile, expected_version: str) -> tuple[dict, dict[str, zipfile.ZipInfo]]:
    entries: dict[str, zipfile.ZipInfo] = {}
    total_size = 0
    for info in archive.infolist():
        if info.is_dir():
            continue
        name = safe_relative_path(info.filename)
        if name in entries:
            raise UpdateError(f'ZIP 包含重复路径: {name}')
        mode = (info.external_attr >> 16) & 0o170000
        if mode == stat.S_IFLNK:
            raise UpdateError(f'ZIP 不允许符号链接: {name}')
        total_size += info.file_size
        if total_size > MAX_ARCHIVE_BYTES:
            raise UpdateError('ZIP 解压后体积超过安全上限')
        entries[name] = info
    if MANIFEST_NAME not in entries:
        raise UpdateError(f'ZIP 缺少 {MANIFEST_NAME}')
    try:
        raw_manifest = archive.read(entries[MANIFEST_NAME])
        if len(raw_manifest) > 1024 * 1024:
            raise UpdateError('更新清单体积异常')
        manifest = parse_manifest(json.loads(raw_manifest.decode('utf-8')), expected_version)
    except (UnicodeDecodeError, json.JSONDecodeError) as exc:
        raise UpdateError(f'更新清单不是有效 UTF-8 JSON: {exc}') from exc
    expected = set(manifest['managed_files'])
    actual = set(entries)
    if expected != actual:
        missing = sorted(expected - actual)
        extra = sorted(actual - expected)
        detail = []
        if missing:
            detail.append('缺少: ' + ', '.join(missing))
        if extra:
            detail.append('未登记: ' + ', '.join(extra))
        raise UpdateError('ZIP 与更新清单不一致；' + '；'.join(detail))
    return manifest, entries


def inspect_archive(path: Path, expected_version: str) -> dict:
    if not path.is_file():
        raise UpdateError(f'更新包不存在: {path}')
    if path.stat().st_size > MAX_ARCHIVE_BYTES:
        raise UpdateError('ZIP 体积超过安全上限')
    try:
        with zipfile.ZipFile(path) as archive:
            manifest, _ = archive_layout(archive, expected_version)
            bad = archive.testzip()
            if bad:
                raise UpdateError(f'ZIP CRC 校验失败: {bad}')
            return manifest
    except zipfile.BadZipFile as exc:
        raise UpdateError(f'更新包不是有效 ZIP: {exc}') from exc


def create_backup(root: Path, old_manifest: dict, new_manifest: dict) -> tuple[Path, dict]:
    stamp = dt.datetime.now().strftime('%Y%m%d-%H%M%S-%f')
    backup = root / '.updates' / 'backups' / (
        f'v{old_manifest["version"]}-to-v{new_manifest["version"]}-{stamp}'
    )
    backup.mkdir(parents=True, exist_ok=False)
    candidates = sorted(set(old_manifest['managed_files']) | set(new_manifest['managed_files']))
    existing: list[str] = []
    for relative in candidates:
        source = local_path(root, relative)
        if source.is_symlink():
            raise UpdateError(f'受管文件不能是符号链接: {relative}')
        if source.is_file():
            target = local_path(backup, relative)
            target.parent.mkdir(parents=True, exist_ok=True)
            shutil.copy2(source, target)
            existing.append(relative)
    metadata = {
        'schema': 1,
        'created_at': dt.datetime.now().isoformat(timespec='seconds'),
        'old_version': old_manifest['version'],
        'new_version': new_manifest['version'],
        'old_managed_files': old_manifest['managed_files'],
        'new_managed_files': new_manifest['managed_files'],
        'existing_files': existing,
    }
    with (backup / 'backup.json').open('w', encoding='utf-8') as handle:
        json.dump(metadata, handle, ensure_ascii=False, indent=2)
    return backup, metadata


def install_files(root: Path, archive_path: Path, expected_version: str, old_manifest: dict) -> dict:
    with zipfile.ZipFile(archive_path) as archive:
        new_manifest, entries = archive_layout(archive, expected_version)
        for relative in new_manifest['managed_files']:
            destination = local_path(root, relative)
            if destination.is_symlink():
                raise UpdateError(f'受管文件不能是符号链接: {relative}')
            destination.parent.mkdir(parents=True, exist_ok=True)
            temporary = destination.with_name(f'.{destination.name}.update-{os.getpid()}')
            try:
                with archive.open(entries[relative]) as source, temporary.open('wb') as target:
                    shutil.copyfileobj(source, target)
                    target.flush()
                    os.fsync(target.fileno())
                mode = (entries[relative].external_attr >> 16) & 0o777
                if mode:
                    temporary.chmod(mode)
                os.replace(temporary, destination)
            finally:
                if temporary.exists():
                    temporary.unlink()
        for relative in sorted(set(old_manifest['managed_files']) - set(new_manifest['managed_files'])):
            obsolete = local_path(root, relative)
            if obsolete.is_file() or obsolete.is_symlink():
                obsolete.unlink()
    return new_manifest


def rollback(root: Path, backup: Path, metadata: dict) -> None:
    log(f'正在从 {backup.name} 回滚程序文件')
    for relative in metadata['new_managed_files']:
        destination = local_path(root, safe_relative_path(relative))
        if destination.is_file() or destination.is_symlink():
            destination.unlink()
    for relative in metadata['existing_files']:
        relative = safe_relative_path(relative)
        source = local_path(backup, relative)
        destination = local_path(root, relative)
        destination.parent.mkdir(parents=True, exist_ok=True)
        shutil.copy2(source, destination)
    log('程序文件回滚完成')


def requirements_changed(root: Path, archive_path: Path, version: str) -> bool:
    current = root / 'requirements.txt'
    old_data = current.read_bytes() if current.is_file() else b''
    with zipfile.ZipFile(archive_path) as archive:
        manifest, entries = archive_layout(archive, version)
        if 'requirements.txt' not in manifest['managed_files']:
            return False
        return old_data != archive.read(entries['requirements.txt'])


def install_dependencies(root: Path) -> None:
    requirements = root / 'requirements.txt'
    if not requirements.is_file():
        return
    log('依赖清单有变化，正在更新 Python 依赖')
    result = subprocess.run(
        [sys.executable, '-m', 'pip', 'install', '-r', str(requirements)],
        cwd=root,
    )
    if result.returncode:
        raise UpdateError(f'依赖更新失败，pip 退出码 {result.returncode}')


def pid_is_running(pid: int) -> bool:
    if pid <= 0:
        return False
    if os.name == 'nt':
        synchronize = 0x00100000
        wait_timeout = 258
        handle = ctypes.windll.kernel32.OpenProcess(synchronize, False, pid)
        if not handle:
            return False
        try:
            return ctypes.windll.kernel32.WaitForSingleObject(handle, 0) == wait_timeout
        finally:
            ctypes.windll.kernel32.CloseHandle(handle)
    try:
        os.kill(pid, 0)
        return True
    except ProcessLookupError:
        return False
    except PermissionError:
        return True


def wait_for_parent(pid: int, timeout: float = 30.0) -> None:
    deadline = time.monotonic() + timeout
    while pid_is_running(pid) and time.monotonic() < deadline:
        time.sleep(0.2)
    if pid_is_running(pid):
        raise UpdateError(f'旧服务进程 {pid} 未在 {int(timeout)} 秒内退出')


def start_server(root: Path, server_args: list[str]) -> subprocess.Popen:
    command = [sys.executable, str(root / 'rp_arena.py'), *server_args]
    log('正在启动 RP Arena')
    return subprocess.Popen(command, cwd=root)


def stop_process(process: subprocess.Popen) -> None:
    if process.poll() is not None:
        return
    process.terminate()
    try:
        process.wait(timeout=5)
    except subprocess.TimeoutExpired:
        process.kill()
        process.wait(timeout=5)


def health_check(process: subprocess.Popen, port: int, expected_version: Optional[str],
                 timeout: float = 30.0) -> tuple[bool, str]:
    opener = urllib.request.build_opener(urllib.request.ProxyHandler({}))
    url = f'http://127.0.0.1:{port}/api/about'
    deadline = time.monotonic() + timeout
    last_error = '服务尚未响应'
    while time.monotonic() < deadline:
        code = process.poll()
        if code is not None:
            return False, f'服务提前退出，退出码 {code}'
        try:
            with opener.open(url, timeout=1.5) as response:
                data = json.loads(response.read().decode('utf-8'))
            actual = str(data.get('version') or '')
            if actual and (expected_version is None or actual == expected_version):
                return True, actual
            last_error = f'端口返回版本 {actual or "未知"}，等待 {expected_version or "任意有效版本"}'
        except Exception as exc:
            last_error = str(exc)
        time.sleep(0.5)
    return False, last_error


def prune_backups(root: Path) -> None:
    backup_root = root / '.updates' / 'backups'
    if not backup_root.is_dir():
        return
    backups = sorted(
        (path for path in backup_root.iterdir() if path.is_dir()),
        key=lambda path: path.stat().st_mtime,
        reverse=True,
    )
    for old in backups[BACKUPS_TO_KEEP:]:
        shutil.rmtree(old)


def wait_with_server(process: subprocess.Popen) -> int:
    try:
        return process.wait()
    except KeyboardInterrupt:
        stop_process(process)
        return 130


def apply_update(args: argparse.Namespace) -> int:
    root = Path(args.root).resolve()
    archive_path = Path(args.archive).resolve()
    configure_log(root)
    try:
        server_args = json.loads(args.server_args_json)
        if not isinstance(server_args, list) or not all(isinstance(item, str) for item in server_args):
            raise ValueError
    except (json.JSONDecodeError, ValueError) as exc:
        raise UpdateError('服务启动参数无效') from exc

    log(f'准备更新到 v{args.version}，等待旧服务退出')
    wait_for_parent(args.parent_pid)
    old_manifest: Optional[dict] = None
    backup: Optional[Path] = None
    metadata: Optional[dict] = None
    modified = False

    try:
        old_manifest = read_manifest_file(root / MANIFEST_NAME)
        new_manifest = inspect_archive(archive_path, args.version)
        changed_requirements = requirements_changed(root, archive_path, args.version)
        backup, metadata = create_backup(root, old_manifest, new_manifest)
        log(f'当前程序文件已备份到 {backup}')
        modified = True
        install_files(root, archive_path, args.version, old_manifest)
        if changed_requirements:
            install_dependencies(root)
        new_server = start_server(root, server_args)
        healthy, detail = health_check(
            new_server, args.port, args.version, timeout=args.health_timeout,
        )
        if not healthy:
            stop_process(new_server)
            raise UpdateError(f'新版本健康检查失败: {detail}')
        log(f'更新成功，RP Arena v{args.version} 已启动')
        try:
            archive_path.unlink()
        except OSError:
            pass
        prune_backups(root)
        if args.exit_after_health_check:
            stop_process(new_server)
            return 0
        return wait_with_server(new_server)
    except Exception as exc:
        log(f'更新失败: {exc}')
        if modified and backup is not None and metadata is not None:
            try:
                rollback(root, backup, metadata)
            except Exception as rollback_exc:
                log(f'自动回滚失败: {rollback_exc}')
                log(f'请从备份目录手动恢复: {backup}')
                return 2
        try:
            old_server = start_server(root, server_args)
        except Exception as restart_exc:
            log(f'旧版本重新启动失败: {restart_exc}')
            return 2
        expected_old = old_manifest['version'] if old_manifest is not None else None
        healthy, detail = health_check(
            old_server, args.port, expected_old, timeout=args.health_timeout,
        )
        if healthy:
            log(f'旧版本 v{detail} 已恢复运行')
        else:
            log(f'旧版本恢复后的健康检查失败: {detail}')
        if args.exit_after_health_check:
            stop_process(old_server)
            return 2
        return wait_with_server(old_server)


def validate_manifest_tree(root: Path, expected_version: Optional[str]) -> None:
    manifest = read_manifest_file(root / MANIFEST_NAME, expected_version)
    result = subprocess.run(
        ['git', '-c', 'core.quotepath=false', '-C', str(root), 'ls-files', '-z',
         '--cached', '--others', '--exclude-standard'],
        check=True,
        capture_output=True,
        text=True,
        encoding='utf-8',
    )
    tracked = {path.replace('\\', '/') for path in result.stdout.split('\0') if path}
    if tracked:
        # export-ignore 的文件(.gitattributes 声明)不进 git archive,也不进受管清单。
        # 必须用 -z:换行分隔在 Windows 上会被 text 模式翻译成 \r\n,路径带 \r 导致匹配失败
        attr = subprocess.run(
            ['git', '-C', str(root), 'check-attr', '-z', 'export-ignore', '--stdin'],
            input='\0'.join(sorted(tracked)),
            check=True,
            capture_output=True,
            text=True,
            encoding='utf-8',
        )
        fields = attr.stdout.split('\0')
        for i in range(0, len(fields) - 2, 3):  # -z 输出为 path\0attr\0value 三元组
            if fields[i + 2] == 'set':
                tracked.discard(fields[i])
    managed = set(manifest['managed_files'])
    if tracked != managed:
        missing = sorted(tracked - managed)
        extra = sorted(managed - tracked)
        detail = []
        if missing:
            detail.append('清单未登记: ' + ', '.join(missing))
        if extra:
            detail.append('清单中不存在: ' + ', '.join(extra))
        raise UpdateError('受管清单与待发布文件不一致；' + '；'.join(detail))


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(description='RP Arena 独立更新器')
    parser.add_argument('--root', default=str(Path(__file__).resolve().parent), help='程序根目录')
    parser.add_argument('--version', help='目标版本号，不含 v')
    parser.add_argument('--archive', help='已校验的 Release ZIP')
    parser.add_argument('--parent-pid', type=int, help='需要等待退出的旧服务 PID')
    parser.add_argument('--port', type=int, default=7860, help='健康检查端口')
    parser.add_argument('--server-args-json', default='[]', help='重启 rp_arena.py 时保留的参数')
    parser.add_argument('--health-timeout', type=float, default=30.0, help='启动健康检查超时秒数')
    parser.add_argument('--exit-after-health-check', action='store_true', help=argparse.SUPPRESS)
    parser.add_argument('--validate-manifest', action='store_true', help='核对清单与 Git 待发布文件')
    parser.add_argument('--check-archive', metavar='ZIP', help='只检查指定 Release ZIP')
    return parser


def main() -> int:
    parser = build_parser()
    args = parser.parse_args()
    try:
        root = Path(args.root).resolve()
        if args.validate_manifest:
            validate_manifest_tree(root, args.version)
            print('更新清单与待发布文件一致')
            return 0
        if args.check_archive:
            if not args.version:
                parser.error('--check-archive 需要同时指定 --version')
            inspect_archive(Path(args.check_archive).resolve(), args.version)
            print(f'Release ZIP 校验通过: v{args.version}')
            return 0
        if not args.version or not args.archive or args.parent_pid is None:
            parser.error('执行更新需要 --version、--archive 与 --parent-pid')
        return apply_update(args)
    except (UpdateError, OSError, subprocess.SubprocessError) as exc:
        log(f'更新器错误: {exc}')
        return 2


if __name__ == '__main__':
    raise SystemExit(main())
