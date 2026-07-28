# -*- coding: utf-8 -*-
# SPDX-License-Identifier: AGPL-3.0-only
# Copyright (C) 2026 Yatsuki Renka
"""RP Arena —— 多模型角色扮演并行测试台

  pip install flask requests
  python rp_arena.py [config.json] [--port N] [--host H]   # 缺省 data/config.json:7860
  隔离测试实例:python rp_arena.py --config data/config.test.json --port 7861
  浏览器打开 http://127.0.0.1:7860 ,右上角「设置」可视化配置渠道/提示词。

渠道协议:
  openai-responses / openai-chat-completion / anthropic / claude-code
  google-ai-studio / google-vertex-ai / google-antigravity / google-gemini-cli
  github-copilot / openai-codex / xai-grok-build / ollama / zed
  以及 openai / gemini / deepseek / glm / openai-compatible 旧配置别名。

流式:默认开启,卡片 ⚙ 可切换;/api/send 统一以 SSE 返回(非流式也走同一事件格式)。
推理设置按渠道独立保存：OpenAI reasoning、Anthropic adaptive/manual thinking、
Gemini thinking level/budget、DeepSeek 与 Z.AI thinking/reasoning_effort。
"""
import argparse, csv, datetime as dt, hashlib, io, ipaddress, json, os, re, shutil, subprocess, sys, time, threading, uuid
import zipfile
import logging
from logging.handlers import RotatingFileHandler
from urllib.parse import quote, urlsplit, urlunsplit
from flask import Flask, request, jsonify, Response, send_file, render_template, g
import requests
from provider_catalog import (
    CatalogError,
    SUPPORTED_CHANNEL_TYPES,
    load_catalog,
    merge_body,
    merge_headers,
    provider_for_channel,
    provider_semantics,
    provider_type,
    public_catalog,
    resolve_request_options,
    validate_channel,
    validate_extra_body,
    validate_extra_headers,
)
from storage_location import (
    StorageLocationError,
    ensure_storage_root,
    finalize_pending_cleanup,
    prepare_storage_move,
    resolve_runtime_storage,
)

sys.dont_write_bytecode = True
APP_VERSION = '2.2.0-alpha.1'


def _runtime_storage(*, frozen=None, executable=None, module_file=None,
                     resource_bundle=None, environ=None, portable=None):
    """解析程序资源、默认数据根和用户选定的数据根；import 阶段不写文件。"""
    frozen = bool(getattr(sys, 'frozen', False) if frozen is None else frozen)
    return resolve_runtime_storage(
        frozen=frozen,
        executable=executable or sys.executable,
        module_file=module_file or __file__,
        resource_bundle=resource_bundle or getattr(sys, '_MEIPASS', None),
        environ=os.environ if environ is None else environ,
        portable=portable,
    )


def _runtime_roots(**kwargs):
    """兼容既有测试的轻量 Interface：返回 (资源目录, 当前可写目录, 发行方式)。"""
    storage = _runtime_storage(**kwargs)
    return storage.resource_root, storage.writable_root, storage.distribution


IS_FROZEN = bool(getattr(sys, 'frozen', False))
RUNTIME_STORAGE = _runtime_storage()
RESOURCE_ROOT = RUNTIME_STORAGE.resource_root
HERE = RUNTIME_STORAGE.writable_root
RUNTIME_DISTRIBUTION = RUNTIME_STORAGE.distribution
PROGRAM_ROOT = RUNTIME_STORAGE.program_root
DATA_DIR = os.path.join(HERE, 'data')   # 全部运行期数据集中在这里,顶层只留程序与文档

def migrate_data_layout(root=None, data_dir=None):
    """把旧版摊在顶层的运行数据整体搬进 data/;新旧同时存在时不合并、保留旧目录。"""
    root = root or HERE
    data_dir = data_dir or os.path.join(root, 'data')
    os.makedirs(data_dir, exist_ok=True)
    for name in ('config.json', 'configs', 'state', 'usage', 'logs'):
        old = os.path.join(root, name)
        new = os.path.join(data_dir, name)
        if os.path.exists(old) and not os.path.exists(new):
            shutil.move(old, new)

# 仅在 initialize_runtime() 解析命令行后覆盖配置路径；不能在 import 时把
# `--port 7860` 的数值误认为位置配置文件。
CFG_PATH = os.path.join(DATA_DIR, 'config.json')
RUNTIME_HOST = None   # __main__ 下由 CLI 覆盖;供 spawn_updater 更新重启时原样回放
RUNTIME_PORT = None
STATE_DIR = os.path.join(DATA_DIR, 'state')
LOG_DIR = os.path.join(DATA_DIR, 'logs')
PROF_DIR = os.path.join(DATA_DIR, 'configs')   # 命名的整套配置方案(游戏卡)快照
USAGE_DIR = os.path.join(DATA_DIR, 'usage')
USAGE_PATH = os.path.join(USAGE_DIR, 'events.jsonl')
USAGE_MIGRATION_PATH = os.path.join(USAGE_DIR, '.state-migration-v1.json')
USAGE_RESET_PATH = os.path.join(USAGE_DIR, '.reset.json')
UPDATE_DIR = os.path.join(HERE, '.updates')
UPDATE_REPO = 'YatsukiRenka/rp-arena'
UPDATE_API = f'https://api.github.com/repos/{UPDATE_REPO}/releases/latest'
UPDATE_RELEASES_API = f'https://api.github.com/repos/{UPDATE_REPO}/releases?per_page=100'
UPDATE_MAX_BYTES = 100 * 1024 * 1024

# import 本身不落盘:目录创建、数据迁移与日志文件都在 __main__ 启动时显式初始化,
# 让测试与库式复用可以干净地 import 而不产生副作用。
LOG = logging.getLogger('rp_arena')
LOG.setLevel(logging.INFO)
LOG.addHandler(logging.NullHandler())
_h = None

def _ensure_runtime_dirs():
    for path in (STATE_DIR, LOG_DIR, PROF_DIR, USAGE_DIR):
        os.makedirs(path, exist_ok=True)

def _setup_file_logging():
    global _h
    os.makedirs(LOG_DIR, exist_ok=True)
    _h = RotatingFileHandler(os.path.join(LOG_DIR, 'rp_arena.log'),
                             maxBytes=5 * 1024 * 1024, backupCount=3, encoding='utf-8')
    _h.setFormatter(logging.Formatter('%(asctime)s %(levelname)s %(message)s'))
    LOG.addHandler(_h)

LOG_LEVELS = {
    'DEBUG': logging.DEBUG,
    'INFO': logging.INFO,
    'WARNING': logging.WARNING,
    'ERROR': logging.ERROR,
}

def normalize_log_level(value):
    name = str(value or 'INFO').upper()
    return name if name in LOG_LEVELS else 'INFO'

def apply_log_level(value):
    """立即更新应用文件日志与 Werkzeug 请求日志等级。"""
    name = normalize_log_level(value)
    level = LOG_LEVELS[name]
    LOG.setLevel(level)
    if _h is not None:
        _h.setLevel(level)
    logging.getLogger('werkzeug').setLevel(level)
    return name

THINK_RE = re.compile(r'<think(?:ing)?>.*?</think(?:ing)?>', re.S)
THINK_OPEN_RE = re.compile(r'<think(?:ing)?>')

def strip_think(text):
    """去掉部分模型泄漏到正文里的思考块(<think>/<thinking>);未闭合的开标签起全部视为思考。"""
    text = THINK_RE.sub('', text)
    m = THINK_OPEN_RE.search(text)
    if m:
        text = text[:m.start()]
    return text.strip()

def visible_stream_text(text):
    """流式期间可安全外显的前缀:同 strip_think,并扣住结尾可能是开标签前缀的片段,
    等下一个增量确认后再放行,保证已发送的文本不会被后续增量推翻。"""
    text = THINK_RE.sub('', text)
    m = THINK_OPEN_RE.search(text)
    if m:
        return text[:m.start()]
    for i in range(min(len(text), 9), 0, -1):
        if '<thinking>'.startswith(text[-i:]):
            return text[:-i]
    return text

CFG_LOCK = threading.Lock()
PROFILE_LOCK = threading.RLock()
USAGE_LOCK = threading.RLock()
UPDATE_LOCK = threading.Lock()
STORAGE_LOCK = threading.Lock()
STORAGE_PICKER_LOCK = threading.Lock()
UPDATE_BUSY = False
STORAGE_MIGRATION_PENDING = False
STORAGE_ACTIVE_WRITES = 0
ACTIVE_SEND_PROFILES = {}
CC_SYSTEM = "You are Claude Code, Anthropic's official CLI for Claude."
# 2.1.0-beta.3 以前所有协议共用这一组档位。保留它仅用于读取已经
# 保存的旧会话；新会话参数由各厂商自己的字段表达，不能再互相映射。
LEGACY_THINK_BUDGETS = {'low': 2048, 'medium': 8192, 'high': 16384}

def _atomic_write(path, write):
    """原子落盘:先写临时文件并 fsync,再 os.replace,避免崩溃/并发留下半截文件。"""
    os.makedirs(os.path.dirname(path) or '.', exist_ok=True)
    temporary = f'{path}.tmp-{os.getpid()}'
    try:
        with open(temporary, 'w', encoding='utf-8', newline='\n') as handle:
            write(handle)
            handle.flush()
            os.fsync(handle.fileno())
        os.replace(temporary, path)
    finally:
        if os.path.exists(temporary):
            os.remove(temporary)

def _atomic_write_json(path, data, indent=1):
    _atomic_write(path, lambda handle: json.dump(data, handle, ensure_ascii=False, indent=indent))

def load_cfg():
    with open(CFG_PATH, encoding='utf-8') as handle:
        return json.load(handle)

def _config_rev(cfg):
    try:
        return int(cfg.get('rev') or 0)
    except (TypeError, ValueError):
        return 0

def _save_cfg_locked(cfg):
    """活动配置唯一落盘出口:基于磁盘当前值单调递增乐观并发 rev。

    方案切换/另存/新建/重命名等所有写路径都必须经过这里,否则持旧 rev 的
    标签页能在方案操作后静默覆盖活动配置。调用方需已持有 CFG_LOCK。
    """
    try:
        current_rev = _config_rev(load_cfg())
    except (OSError, json.JSONDecodeError):
        current_rev = 0
    cfg['rev'] = current_rev + 1
    _atomic_write_json(CFG_PATH, cfg)

def save_cfg(cfg):
    with CFG_LOCK:
        _save_cfg_locked(cfg)

def by_id(items, iid):
    for x in items:
        if x['id'] == iid:
            return x
    raise KeyError(iid)

app = Flask(
    __name__,
    template_folder=os.path.join(RESOURCE_ROOT, 'templates'),
    static_folder=os.path.join(RESOURCE_ROOT, 'static'),
)
LOCKS = {}
_LOOPBACK_HOST_NAMES = {'localhost', ''}

def _host_only(raw):
    """从 Host 头取出主机名,兼容 IPv6 字面量的方括号写法。"""
    raw = raw or ''
    if raw.startswith('['):
        end = raw.find(']')
        return raw[1:end] if end != -1 else raw[1:]
    return raw.rsplit(':', 1)[0] if ':' in raw else raw


_STORAGE_WRITEFUL_GET_ENDPOINTS = frozenset({
    'api_usage',
    'api_profiles_export',
    'api_sessions',
    'api_export',
})


def _request_writes_storage():
    if request.method == 'OPTIONS':
        return False
    return (request.method not in ('GET', 'HEAD')
            or request.endpoint in _STORAGE_WRITEFUL_GET_ENDPOINTS)


def _begin_storage_write():
    """在迁移闸门内登记一次写活动；迁移冻结后拒绝新活动。"""
    global STORAGE_ACTIVE_WRITES
    with STORAGE_LOCK:
        if STORAGE_MIGRATION_PENDING:
            return False
        STORAGE_ACTIVE_WRITES += 1
        return True


def _finish_storage_write():
    global STORAGE_ACTIVE_WRITES
    with STORAGE_LOCK:
        if STORAGE_ACTIVE_WRITES:
            STORAGE_ACTIVE_WRITES -= 1


def _release_request_storage_write():
    if getattr(g, 'storage_write_active', False):
        g.storage_write_active = False
        _finish_storage_write()


def _transfer_storage_write():
    """把请求期写活动转交给流式响应，直到迭代结束或连接关闭。"""
    active = bool(getattr(g, 'storage_write_active', False))
    if active:
        g.storage_write_active = False
    released = False
    release_lock = threading.Lock()

    def release():
        nonlocal released
        with release_lock:
            if released or not active:
                return
            released = True
        _finish_storage_write()

    return release


def _begin_profile_send(profile):
    """登记方案上的生成活动，并返回可重复调用的释放函数。"""
    with PROFILE_LOCK:
        ACTIVE_SEND_PROFILES[profile] = ACTIVE_SEND_PROFILES.get(profile, 0) + 1
    released = False
    release_lock = threading.Lock()

    def release():
        nonlocal released
        with release_lock:
            if released:
                return
            released = True
        with PROFILE_LOCK:
            remaining = ACTIVE_SEND_PROFILES.get(profile, 0) - 1
            if remaining > 0:
                ACTIVE_SEND_PROFILES[profile] = remaining
            else:
                ACTIVE_SEND_PROFILES.pop(profile, None)

    return release


@app.before_request
def _guard_host_header():
    """反 DNS 重绑定:只接受回环名或 IP 字面量的 Host,拒绝任意外部域名指向本机。"""
    host = _host_only(request.host)
    if host not in _LOOPBACK_HOST_NAMES:
        try:
            ipaddress.ip_address(host)
        except ValueError:
            return jsonify({'ok': False, 'error': 'Host 头不被允许'}), 403
    if request.endpoint != 'api_storage_move' and _request_writes_storage():
        if _begin_storage_write():
            g.storage_write_active = True
            return None
        return jsonify({
            'ok': False,
            'error': '本地数据已迁移，请关闭并重新打开 RP Arena 后继续操作',
        }), 409
    return None


@app.after_request
def _close_request_storage_write(response):
    _release_request_storage_write()
    return response


@app.teardown_request
def _close_failed_request_storage_write(_error):
    _release_request_storage_write()


# ---------- 提示词组装 ----------

def _scoped_child(root, rel):
    """把相对路径限制在指定目录内;越界或非法返回 None。"""
    if not isinstance(rel, str) or not rel:
        return None
    root = os.path.realpath(root)
    target = os.path.realpath(os.path.join(root, rel))
    if target != root and not target.startswith(root + os.sep):
        return None
    return target


def _scoped_path(rel):
    """读取用户素材或打包资源，始终拒绝越出各自根目录的路径。

    已安装 EXE 的用户素材放在可写目录；若那里没有同名文件，才回退到只读的
    bundle 资源（例如 samples/）。源码版两者相同，保持原有行为。
    """
    target = _scoped_child(HERE, rel)
    if not target:
        return None
    if os.path.exists(target) or os.path.realpath(HERE) == os.path.realpath(RESOURCE_ROOT):
        return target
    bundled = _scoped_child(RESOURCE_ROOT, rel)
    return bundled if bundled and os.path.exists(bundled) else target

def entry_keys(entry):
    """返回 (匹配模式, 关键词列表):`_or_` 任一命中,`_and_` 全部命中,无前缀视为单关键词。"""
    k = entry['key']
    for prefix, mode in (('_or_', 'or'), ('_and_', 'and')):
        if k.startswith(prefix):
            return mode, k[len(prefix):].split('@wb@')
    return 'or', [k]

def read_asset(path):
    if not path:
        return ''
    target = _scoped_path(path)
    if not target:
        raise ValueError(f'提示词文件路径越出程序目录: {path}')
    with open(target, encoding='utf-8') as handle:
        return handle.read()

def build_system(prompt_cfg, messages):
    parts = []
    base = read_asset(prompt_cfg.get('base_prompt_file'))
    if base:
        parts.append(base)
    wb_file = prompt_cfg.get('worldbook_file')
    if wb_file:
        wb_path = _scoped_path(wb_file)
        if not wb_path:
            raise ValueError(f'世界书路径越出程序目录: {wb_file}')
        with open(wb_path, encoding='utf-8') as handle:
            wb = json.load(handle)['world_book']
        depth = int(prompt_cfg.get('scan_depth', 10))
        recent = ' '.join(m['content'] for m in messages[-depth:])
        inject = []
        for e in wb:
            if not e.get('enable', True):
                continue
            if e.get('match_type') == 3 and e['key'] == '.+':
                inject.append(e['value'])
            else:
                mode, keys = entry_keys(e)
                matcher = all if mode == 'and' else any
                if matcher(kw in recent for kw in keys):
                    inject.append(e['value'])
        if inject:
            parts.append('[世界书注入条目]\n' + '\n\n'.join(inject))
    persona = prompt_cfg.get('persona') or read_asset(prompt_cfg.get('persona_file'))
    if persona:
        parts.append('[用户自定义提示词]\n' + persona)
    if prompt_cfg.get('extra_system'):  # 旧字段,兼容保留(界面已并入自定义提示词)
        parts.append(prompt_cfg['extra_system'])
    system = '\n\n'.join(parts)
    for pair in prompt_cfg.get('replacements', []):
        if isinstance(pair, (list, tuple)) and len(pair) == 2 and pair[0]:
            system = system.replace(pair[0], pair[1])
    return system

# ---------- 旧会话参数兼容 ----------

def legacy_thinking_of(params):
    """读取旧版统一思维字段；新调用器只在没有专属字段时才使用它。"""
    mode = params.get('thinking_mode') or None
    if mode in (None, '', 'none'):
        return None, 0
    if mode == 'custom':
        return 'custom', int(params.get('thinking_budget') or 4096)
    if mode in LEGACY_THINK_BUDGETS:
        return mode, LEGACY_THINK_BUDGETS[mode]
    return 'off', 0


# Historical name kept for integrations importing the helper directly.
think_of = legacy_thinking_of

# ---------- 统一渠道调用(统一产出文本增量迭代器;末尾可产出 {'usage':...} 统计) ----------

def _token_count(value):
    try:
        return max(0, int(value or 0))
    except (TypeError, ValueError):
        return 0

def _usage_field(data, *keys):
    """读取第一个实际出现的 token 字段；None 表示上游没有提供该指标。"""
    if not isinstance(data, dict):
        return None
    for key in keys:
        if key in data and data[key] is not None:
            return _token_count(data[key])
    return None

def _usage(i, o, think=None, cache_creation=None, cache_read=None):
    d = {'in': _token_count(i), 'out': _token_count(o)}
    if think is not None:
        d['think'] = _token_count(think)
    if cache_creation is not None or cache_read is not None:
        d['cache_creation'] = _token_count(cache_creation)
        d['cache_read'] = _token_count(cache_read)
    return d

def _debug_usage(provider, channel, model, raw, normalized):
    """Debug 日志只记录上游 usage 元数据，不记录提示词、正文或密钥。"""
    if not LOG.isEnabledFor(logging.DEBUG):
        return
    try:
        raw_text = json.dumps(
            raw, ensure_ascii=False, sort_keys=True, separators=(',', ':'),
        )
    except (TypeError, ValueError):
        raw_text = repr(raw)
    LOG.debug(
        'upstream usage provider=%s channel=%s model=%s raw=%s normalized=%s',
        provider, channel, model, raw_text, normalized,
    )

def _openai_usage(data):
    """兼容 OpenAI 标准字段及常见中转的 cache hit/miss 扩展字段。"""
    data = data or {}
    prompt_details = data.get('prompt_tokens_details') or data.get('input_tokens_details') or {}
    cache_read = _usage_field(prompt_details, 'cached_tokens', 'cache_read_tokens')
    if cache_read is None:
        cache_read = _usage_field(
            data, 'cache_read_input_tokens', 'prompt_cache_hit_tokens',
            'cache_hit_tokens', 'cached_tokens',
        )
    cache_creation = _usage_field(
        prompt_details, 'cache_creation_tokens', 'cache_write_tokens',
    )
    if cache_creation is None:
        cache_creation = _usage_field(
            data, 'cache_creation_input_tokens', 'cache_creation_tokens',
            'cache_write_tokens',
        )
    completion_details = (
        data.get('completion_tokens_details') or data.get('output_tokens_details') or {}
    )
    prompt_tokens = _token_count(data.get('prompt_tokens', data.get('input_tokens')))
    # anthropic 语义的 cache_creation 不含在 prompt_tokens 内，并入总输入；
    # 标准 OpenAI 的 cached_tokens 已含在 prompt_tokens 内，不再累加。
    if cache_creation:
        prompt_tokens += _token_count(cache_creation)
    return _usage(
        prompt_tokens,
        data.get('completion_tokens', data.get('output_tokens')),
        _usage_field(completion_details, 'reasoning_tokens'),
        cache_creation,
        cache_read,
    )

def _anthropic_usage(data):
    """Anthropic 的 input_tokens 不含 cache creation/read，先归一为总输入。"""
    data = data or {}
    cache_creation = _usage_field(data, 'cache_creation_input_tokens')
    cache_read = _usage_field(data, 'cache_read_input_tokens')
    input_tokens = _token_count(data.get('input_tokens'))
    input_tokens += _token_count(cache_creation) + _token_count(cache_read)
    return _usage(
        input_tokens,
        data.get('output_tokens'),
        cache_creation=cache_creation,
        cache_read=cache_read,
    )

def _gemini_usage(data):
    """promptTokenCount 已含 cachedContent;中转扩展的 cache creation 不含在内，并入总输入。"""
    data = data or {}
    cache_creation = _usage_field(
        data, 'cacheCreationTokenCount', 'cacheWriteTokenCount',
        'cache_creation_token_count', 'cache_write_token_count',
        'cache_creation_tokens', 'cache_write_tokens',
    )
    prompt_tokens = _usage_field(
        data, 'promptTokenCount', 'prompt_token_count',
        'total_input_tokens', 'input_tokens',
    )
    prompt_tokens = _token_count(prompt_tokens)
    if cache_creation:
        prompt_tokens += _token_count(cache_creation)
    return _usage(
        prompt_tokens,
        _usage_field(
            data, 'candidatesTokenCount', 'candidates_token_count',
            'total_output_tokens', 'output_tokens',
        ),
        _usage_field(
            data, 'thoughtsTokenCount', 'thoughts_token_count',
            'total_thought_tokens', 'thought_tokens',
        ),
        cache_creation,
        _usage_field(
            data, 'cachedContentTokenCount', 'cacheReadTokenCount',
            'cached_content_token_count', 'cache_read_token_count',
            'totalCachedTokens', 'total_cached_tokens',
        ),
    )

def sse_lines(resp):
    for raw in resp.iter_lines(decode_unicode=False):
        if not raw:
            continue
        line = raw.decode('utf-8', errors='replace')
        if line.startswith('data:'):
            data = line[5:].strip()
            if data and data != '[DONE]':
                try:
                    yield json.loads(data)
                except json.JSONDecodeError:
                    pass

OPENAI_REASONING_EFFORTS = {
    'none', 'minimal', 'low', 'medium', 'high', 'xhigh', 'max',
}


def _legacy_openai_effort(params):
    """Map the retired shared setting when an existing session has no OpenAI field."""
    mode, _ = legacy_thinking_of(params)
    if mode == 'off':
        return 'none'
    if mode in OPENAI_REASONING_EFFORTS:
        return mode
    if mode == 'custom':
        return 'high'
    return None


def _response_output_text(response):
    text = response.get('output_text')
    if isinstance(text, str):
        return text
    parts = []
    for item in response.get('output') or []:
        if not isinstance(item, dict):
            continue
        for content in item.get('content') or []:
            if not isinstance(content, dict):
                continue
            if content.get('type') in ('output_text', 'text'):
                value = content.get('text')
                if isinstance(value, str):
                    parts.append(value)
    return ''.join(parts)


class UpstreamHTTPError(RuntimeError):
    """上游返回非 200;携带状态码,便于对永久性错误(4xx)跳过重试。"""
    def __init__(self, status, text=''):
        super().__init__(f'HTTP {status}: {str(text)[:300]}')
        self.status = int(status)


class UpstreamTerminalError(RuntimeError):
    """上游明确结束为失败/未完成；重试会重复消耗 token，必须原样终止。"""


def _openai_terminal_error(response, status):
    details = response.get('error') or response.get('incomplete_details') or {}
    if isinstance(details, dict):
        message = details.get('message') or details.get('reason') or details.get('type')
    else:
        message = str(details)
    return UpstreamTerminalError(message or f'OpenAI response status: {status}')


def _raise_http(response):
    raise UpstreamHTTPError(response.status_code, response.text)


def _channel_base_url(ch):
    configured = str(ch.get('base_url') or '').strip()
    if configured:
        return configured.rstrip('/')
    preset = provider_for_channel(ch, RESOURCE_ROOT)
    base = str((preset or {}).get('baseUrl') or '').strip()
    if not base:
        raise ValueError('渠道缺少 base_url')
    return base.rstrip('/')


def _api_endpoint(ch, suffix, version=None):
    """Accept both legacy URLs containing /v1 and catalog service-root URLs."""
    base = _channel_base_url(ch)
    suffix = '/' + str(suffix or '').lstrip('/')
    if base.lower().endswith(suffix.lower()):
        return base
    preset = provider_for_channel(ch, RESOURCE_ROOT)
    if version and not bool((preset or {}).get('useRawBaseUrl')):
        parsed = urlsplit(base)
        path = parsed.path.rstrip('/')
        if not re.search(r'/v\d+(?:(?:alpha|beta)\d*)?$', path, re.I):
            path += '/' + version.strip('/')
            base = urlunsplit((parsed.scheme, parsed.netloc, path, parsed.query, parsed.fragment))
    return base.rstrip('/') + suffix


def _resolved_extra_headers(params):
    value = params.get('_rp_extra_headers')
    return value if isinstance(value, dict) else {}


def _resolved_extra_body(params):
    value = params.get('_rp_extra_body')
    return value if isinstance(value, dict) else {}


def _with_catalog_headers(base, params):
    merged = dict(base)
    adapter = params.get('_rp_adapter_headers')
    if isinstance(adapter, dict):
        for name, value in adapter.items():
            for existing in list(merged):
                if existing.lower() == str(name).lower():
                    merged.pop(existing, None)
            if value is not None:
                merged[str(name)] = str(value)
    return merge_headers(merged, _resolved_extra_headers(params))


def _with_catalog_body(base, params):
    merged = dict(base)
    adapter = params.get('_rp_adapter_body')
    if isinstance(adapter, dict):
        merged.update(adapter)
    merged = merge_body(merged, _resolved_extra_body(params))
    remove = params.get('_rp_remove_body_keys')
    if isinstance(remove, (list, tuple, set)):
        for key in remove:
            merged.pop(str(key), None)
    return merged


def _request_params(ch, model, params):
    resolved = resolve_request_options(ch, model, params, RESOURCE_ROOT)
    out = dict(resolved['params'])
    for key in list(out):
        if str(key).startswith('_rp_'):
            out.pop(key, None)
    out['_rp_extra_headers'] = resolved['extra_headers']
    out['_rp_extra_body'] = resolved['extra_body']
    out['_rp_model_config'] = resolved['model']
    out['_rp_provider'] = resolved['provider']
    out['_rp_provider_type'] = resolved['type']
    out['_rp_semantics'] = resolved['semantics']
    return out


def call_channel(ch, model, params, system, messages, stream):
    resolved_params = _request_params(ch, model, params)
    return caller_for(ch)(ch, model, resolved_params, system, messages, stream)


def call_openai(ch, model, params, system, messages, stream):
    """Official OpenAI Responses API, including GPT-5 reasoning controls."""
    url = _api_endpoint(ch, 'responses', version='v1')
    payload = {
        'model': model,
        'input': messages,
        'store': False,
    }
    if system:
        payload['instructions'] = system
    if 'max_tokens' in params:
        payload['max_output_tokens'] = params['max_tokens']
    for source, target in (
        ('temperature', 'temperature'), ('top_p', 'top_p'),
        ('parallel_tool_calls', 'parallel_tool_calls'),
        ('service_tier', 'service_tier'),
    ):
        if source in params:
            payload[target] = params[source]

    effort = params.get('openai_reasoning_effort', params.get('reasoning_effort'))
    if effort not in OPENAI_REASONING_EFFORTS:
        effort = _legacy_openai_effort(params)
    mode = params.get('openai_reasoning_mode', params.get('reasoning_mode'))
    summary = params.get('reasoning_summary')
    reasoning = {}
    if effort in OPENAI_REASONING_EFFORTS:
        reasoning['effort'] = effort
    if mode in ('standard', 'pro'):
        reasoning['mode'] = mode
    if summary in ('auto', 'concise', 'detailed'):
        reasoning['summary'] = summary
    if reasoning:
        payload['reasoning'] = reasoning
    verbosity = params.get('verbosity')
    if verbosity in ('low', 'medium', 'high'):
        payload['text'] = {'verbosity': verbosity}
    multi_agent = params.get('multi_agent')
    if isinstance(multi_agent, dict) and multi_agent.get('enabled') is True:
        payload['multi_agent'] = {'enabled': True}
        concurrent = multi_agent.get('maxConcurrentSubagents')
        if isinstance(concurrent, int) and concurrent > 0:
            payload['multi_agent']['max_concurrent_subagents'] = concurrent
        if isinstance(payload.get('reasoning'), dict):
            payload['reasoning'].pop('summary', None)
    web_search = params.get('web_search')
    if isinstance(web_search, dict) and web_search.get('enabled') is True:
        tool = {'type': 'web_search'}
        if isinstance(web_search.get('maxUses'), int):
            tool['max_uses'] = web_search['maxUses']
        payload['tools'] = [tool]
    payload = _with_catalog_body(payload, params)

    headers = _with_catalog_headers({
        'Authorization': f"Bearer {ch['api_key']}",
        'Content-Type': 'application/json',
    }, params)
    if stream:
        payload['stream'] = True
        r = requests.post(url, json=payload, headers=headers, timeout=600, stream=True)
        if r.status_code != 200:
            _raise_http(r)

        def gen():
            usage = None
            for d in sse_lines(r):
                event_type = d.get('type')
                if event_type == 'response.output_text.delta':
                    delta = d.get('delta')
                    if isinstance(delta, dict):
                        delta = delta.get('text')
                    if isinstance(delta, str) and delta:
                        yield delta
                if event_type in ('response.completed', 'response.incomplete', 'response.failed'):
                    response = d.get('response') or {}
                    raw_usage = response.get('usage')
                    if raw_usage:
                        usage = _openai_usage(raw_usage)
                        _debug_usage('openai', ch.get('id', ''), model, raw_usage, usage)
                    if event_type in ('response.incomplete', 'response.failed'):
                        if not response.get('error') and d.get('error'):
                            response = {**response, 'error': d.get('error')}
                        status = 'incomplete' if event_type == 'response.incomplete' else 'failed'
                        raise _openai_terminal_error(response, status)
            if usage:
                yield {'usage': usage}

        return gen()

    r = requests.post(url, json=payload, headers=headers, timeout=600)
    if r.status_code != 200:
        _raise_http(r)
    response = r.json()
    status = response.get('status')
    if status in ('failed', 'incomplete'):
        raise _openai_terminal_error(response, status)
    content = _response_output_text(response)
    out = [content]
    raw_usage = response.get('usage')
    if raw_usage:
        usage = _openai_usage(raw_usage)
        _debug_usage('openai', ch.get('id', ''), model, raw_usage, usage)
        out.append({'usage': usage})
    return iter(out)


def call_openai_compatible(ch, model, params, system, messages, stream):
    url = _api_endpoint(ch, 'chat/completions', version='v1')
    payload = {'model': model, 'messages': [{'role': 'system', 'content': system}] + messages}
    for source, target in (
        ('temperature', 'temperature'), ('max_tokens', 'max_tokens'),
        ('top_k', 'top_k'), ('top_p', 'top_p'),
        ('frequency_penalty', 'frequency_penalty'),
        ('presence_penalty', 'presence_penalty'),
        ('parallel_tool_calls', 'parallel_tool_calls'),
        ('service_tier', 'service_tier'),
    ):
        if source in params:
            payload[target] = params[source]
    effort = params.get('reasoning_effort')
    if effort in OPENAI_REASONING_EFFORTS:
        payload['reasoning_effort'] = effort
    payload = _with_catalog_body(payload, params)
    headers = _with_catalog_headers({
        'Authorization': f"Bearer {ch['api_key']}",
        'Content-Type': 'application/json',
    }, params)
    if stream:
        payload['stream'] = True
        payload['stream_options'] = {'include_usage': True}
        r = requests.post(url, json=payload, headers=headers, timeout=600, stream=True)
        if (r.status_code in (400, 422)
                and any(key in r.text.lower() for key in ('stream_options', 'include_usage'))):
            # 少数旧中转不认识 stream_options；保持调用兼容，但该次流可能没有 usage。
            close = getattr(r, 'close', None)
            if close:
                close()
            payload.pop('stream_options', None)
            LOG.info('openai channel=%s does not support stream_options.include_usage, retrying',
                     ch.get('id', ''))
            r = requests.post(url, json=payload, headers=headers, timeout=600, stream=True)
        if r.status_code != 200:
            _raise_http(r)
        def gen():
            usage = None
            for d in sse_lines(r):
                u = d.get('usage')
                if u:
                    usage = _openai_usage(u)
                    _debug_usage('openai', ch.get('id', ''), model, u, usage)
                try:
                    delta = d['choices'][0]['delta'].get('content')
                except (KeyError, IndexError):
                    delta = None
                if delta:
                    yield delta
            if usage:
                yield {'usage': usage}
        return gen()
    r = requests.post(url, json=payload, headers=headers, timeout=600)
    if r.status_code != 200:
        _raise_http(r)
    j = r.json()
    msg = j['choices'][0].get('message', {})
    content = msg.get('content') or ''
    if not content and msg.get('reasoning_content'):
        raise RuntimeError('上游只返回了思维内容没有正文(content 为空),请调大 max_tokens 或降低推理强度')
    out = [content]
    u = j.get('usage')
    if u:
        usage = _openai_usage(u)
        _debug_usage('openai', ch.get('id', ''), model, u, usage)
        out.append({'usage': usage})
    return iter(out)

def _call_vendor_chat_completions(ch, model, params, system, messages, stream,
                                  provider, thinking=None, reasoning_effort=None,
                                  omit_temperature_when_thinking=False):
    url = _api_endpoint(ch, 'chat/completions', version='v1')
    payload = {
        'model': model,
        'messages': [{'role': 'system', 'content': system}] + messages,
    }
    if ('temperature' in params
            and not (omit_temperature_when_thinking and thinking == 'enabled')):
        payload['temperature'] = params['temperature']
    if 'max_tokens' in params:
        payload['max_tokens'] = params['max_tokens']
    if thinking in ('enabled', 'disabled'):
        payload['thinking'] = {'type': thinking}
    if reasoning_effort:
        payload['reasoning_effort'] = reasoning_effort
    for source, target in (
        ('top_k', 'top_k'), ('top_p', 'top_p'),
        ('frequency_penalty', 'frequency_penalty'),
        ('presence_penalty', 'presence_penalty'),
    ):
        if source in params:
            payload[target] = params[source]
    payload = _with_catalog_body(payload, params)

    headers = _with_catalog_headers({
        'Authorization': f"Bearer {ch['api_key']}",
        'Content-Type': 'application/json',
    }, params)
    if stream:
        payload['stream'] = True
        payload['stream_options'] = {'include_usage': True}
        r = requests.post(url, json=payload, headers=headers, timeout=600, stream=True)
        if (r.status_code in (400, 422)
                and any(key in r.text.lower() for key in ('stream_options', 'include_usage'))):
            close = getattr(r, 'close', None)
            if close:
                close()
            payload.pop('stream_options', None)
            LOG.info('%s channel=%s does not support stream_options.include_usage, retrying',
                     provider, ch.get('id', ''))
            r = requests.post(url, json=payload, headers=headers, timeout=600, stream=True)
        if r.status_code != 200:
            _raise_http(r)

        def gen():
            usage = None
            for d in sse_lines(r):
                raw_usage = d.get('usage')
                if raw_usage:
                    usage = _openai_usage(raw_usage)
                    _debug_usage(provider, ch.get('id', ''), model, raw_usage, usage)
                try:
                    delta = d['choices'][0]['delta'].get('content')
                except (KeyError, IndexError):
                    delta = None
                if delta:
                    yield delta
            if usage:
                yield {'usage': usage}

        return gen()

    r = requests.post(url, json=payload, headers=headers, timeout=600)
    if r.status_code != 200:
        _raise_http(r)
    response = r.json()
    message = (response.get('choices') or [{}])[0].get('message') or {}
    content = message.get('content') or ''
    if not content and message.get('reasoning_content'):
        raise RuntimeError('上游只返回了思考内容，没有正文；请调大 max_tokens 或降低推理强度')
    out = [content]
    raw_usage = response.get('usage')
    if raw_usage:
        usage = _openai_usage(raw_usage)
        _debug_usage(provider, ch.get('id', ''), model, raw_usage, usage)
        out.append({'usage': usage})
    return iter(out)


def _legacy_vendor_thinking(params):
    mode, _ = legacy_thinking_of(params)
    if mode == 'off':
        return 'disabled'
    if mode:
        return 'enabled'
    return None


def call_deepseek(ch, model, params, system, messages, stream):
    thinking = params.get('deepseek_thinking')
    if thinking not in ('enabled', 'disabled'):
        thinking = _legacy_vendor_thinking(params) or 'enabled'
    effort = params.get('deepseek_reasoning_effort')
    if effort not in ('high', 'max') or thinking == 'disabled':
        effort = None
    return _call_vendor_chat_completions(
        ch, model, params, system, messages, stream,
        'deepseek', thinking, effort, omit_temperature_when_thinking=True,
    )


def call_glm(ch, model, params, system, messages, stream):
    thinking = params.get('glm_thinking')
    if thinking not in ('enabled', 'disabled'):
        thinking = _legacy_vendor_thinking(params)
    effort = params.get('glm_reasoning_effort')
    if effort not in OPENAI_REASONING_EFFORTS or thinking == 'disabled':
        effort = None
    return _call_vendor_chat_completions(
        ch, model, params, system, messages, stream,
        'glm', thinking, effort,
    )


ANTHROPIC_EFFORTS = {'low', 'medium', 'high', 'xhigh', 'max'}


def _anthropic_thinking(params):
    selected = params.get('anthropic_thinking')
    if selected is None:
        selected = params.get('thinking_type')
        if selected == 'auto':
            selected = 'adaptive'
        elif selected == 'enabled':
            selected = 'manual'
    if selected == 'adaptive':
        thinking = {'type': 'adaptive'}
        display = params.get('anthropic_thinking_display')
        if display in ('summarized', 'omitted'):
            thinking['display'] = display
        return thinking, 0
    if selected == 'disabled':
        return {'type': 'disabled'}, 0
    if selected == 'manual':
        budget = _token_count(
            params.get('anthropic_thinking_budget', params.get('thinking_budget'))
        ) or 4096
        return {'type': 'enabled', 'budget_tokens': budget}, budget

    # Existing cards used a shared, provider-agnostic thinking setting. Keep them
    # working until the card is saved with one of the dedicated controls.
    legacy_mode, legacy_budget = legacy_thinking_of(params)
    if legacy_mode == 'off':
        return {'type': 'disabled'}, 0
    if legacy_mode:
        budget = legacy_budget or 4096
        return {'type': 'enabled', 'budget_tokens': budget}, budget
    return None, 0


def call_anthropic(ch, model, params, system, messages, stream):
    url = _api_endpoint(ch, 'messages', version='v1')
    thinking, budget = _anthropic_thinking(params)
    max_tokens = int(params.get('max_tokens', 2000))
    payload = {'model': model, 'messages': messages, 'max_tokens': max_tokens}
    if 'cc_disguise' in ch:
        disguise = bool(ch.get('cc_disguise'))
    elif ch.get('provider') or ch.get('provider_id'):
        disguise = provider_type(ch) == 'claude-code'
    else:
        disguise = True
    payload['system'] = ([{'type': 'text', 'text': CC_SYSTEM}, {'type': 'text', 'text': system}]
                         if disguise else system)
    if thinking:
        payload['thinking'] = thinking
        if thinking.get('type') == 'enabled':
            payload['max_tokens'] = max(max_tokens, budget + 2000)
    effort = params.get('anthropic_effort', params.get('reasoning_effort'))
    if effort in ANTHROPIC_EFFORTS:
        payload['output_config'] = {'effort': effort}
    if (not thinking or thinking.get('type') == 'disabled') and 'temperature' in params:
        payload['temperature'] = params['temperature']
    for source, target in (('top_k', 'top_k'), ('top_p', 'top_p')):
        if source in params:
            payload[target] = params[source]
    web_search = params.get('web_search')
    if isinstance(web_search, dict) and web_search.get('enabled') is True:
        tool = {'type': 'web_search_20250305', 'name': 'web_search'}
        if isinstance(web_search.get('maxUses'), int):
            tool['max_uses'] = web_search['maxUses']
        allowed, blocked = web_search.get('allowedDomains'), web_search.get('blockedDomains')
        if isinstance(allowed, list) and allowed:
            tool['allowed_domains'] = allowed
        elif isinstance(blocked, list) and blocked:
            tool['blocked_domains'] = blocked
        if isinstance(web_search.get('userLocation'), dict):
            tool['user_location'] = web_search['userLocation']
        payload['tools'] = [tool]
    payload = _with_catalog_body(payload, params)
    key = ch['api_key']
    headers = {'anthropic-version': '2023-06-01', 'Content-Type': 'application/json'}
    betas = []
    claude_code_auth = (
        provider_type(ch) == 'claude-code'
        or ch.get('auth_type') == 'claude-code'
        or key.startswith('sk-ant-oat')
    )
    if claude_code_auth:
        headers['Authorization'] = f'Bearer {key}'
        betas += ['oauth-2025-04-20', 'claude-code-20250219']
    else:
        headers['x-api-key'] = key
        if disguise:
            betas.append('claude-code-20250219')
    if '[1m]' in model or ch.get('ctx1m', {}).get(model):
        betas.append('context-1m-2025-08-07')  # 1M 上下文;模型名带 [1m] 或渠道勾选时附带
    if betas:
        headers['anthropic-beta'] = ','.join(betas)
    if disguise:
        headers['user-agent'] = 'claude-cli/2.1.161 (external, cli)'
        headers['x-app'] = 'cli'
        headers['anthropic-dangerous-direct-browser-access'] = 'true'
    if provider_type(ch) == 'claude-code':
        headers.update({
            'Accept': 'text/event-stream' if stream else 'application/json',
            'Accept-Encoding': 'identity' if stream else 'gzip, deflate, br, zstd',
            'X-Stainless-Lang': 'js',
            'X-Stainless-Package-Version': '0.94.0',
            'X-Stainless-OS': 'Linux',
            'X-Stainless-Arch': 'arm64',
            'X-Stainless-Runtime': 'node',
            'X-Stainless-Runtime-Version': 'v24.3.0',
            'X-Stainless-Retry-Count': '0',
            'X-Stainless-Timeout': '600',
            'x-client-request-id': str(uuid.uuid4()),
        })
        if stream:
            headers['x-stainless-helper-method'] = 'stream'
    headers = _with_catalog_headers(headers, params)
    if stream:
        payload['stream'] = True
        r = requests.post(url, json=payload, headers=headers, timeout=600, stream=True)
        if r.status_code != 200:
            _raise_http(r)
        def gen():
            usage_parts = {}
            for d in sse_lines(r):
                if d.get('type') == 'message_start':
                    update = d.get('message', {}).get('usage') or {}
                    usage_parts.update({key: value for key, value in update.items()
                                        if value is not None})
                elif d.get('type') == 'message_delta':
                    update = d.get('usage') or {}
                    usage_parts.update({key: value for key, value in update.items()
                                        if value is not None})
                elif d.get('type') == 'content_block_delta' and d['delta'].get('type') == 'text_delta':
                    yield d['delta']['text']
            if usage_parts:
                usage = _anthropic_usage(usage_parts)
                _debug_usage('anthropic', ch.get('id', ''), model, usage_parts, usage)
                yield {'usage': usage}
        return gen()
    r = requests.post(url, json=payload, headers=headers, timeout=600)
    if r.status_code != 200:
        _raise_http(r)
    j = r.json()
    blocks = j.get('content', [])
    # 与流式路径保持一致:多个 text block 直接拼接,不额外插入换行
    out = [''.join(b.get('text', '') for b in blocks if b.get('type') == 'text')]
    u = j.get('usage')
    if u:
        usage = _anthropic_usage(u)
        _debug_usage('anthropic', ch.get('id', ''), model, u, usage)
        out.append({'usage': usage})
    return iter(out)

def _gemini_generate_payload(model, params, system, messages):
    contents = [{'role': 'user' if m['role'] == 'user' else 'model',
                 'parts': [{'text': m['content']}]} for m in messages]
    gen_cfg = {}
    if 'temperature' in params:
        gen_cfg['temperature'] = params['temperature']
    if 'max_tokens' in params:
        gen_cfg['maxOutputTokens'] = params['max_tokens']
    if 'top_k' in params:
        gen_cfg['topK'] = params['top_k']
    if 'top_p' in params:
        gen_cfg['topP'] = params['top_p']
    budget = params.get('gemini_thinking_budget')
    if budget is None:
        thinking_type = params.get('thinking_type')
        if thinking_type == 'disabled':
            budget = 0
        elif params.get('thinking_budget') is not None:
            budget = params.get('thinking_budget')
        else:
            legacy_mode, legacy_budget = legacy_thinking_of(params)
            if legacy_mode == 'off':
                budget = 0
            elif legacy_mode:
                budget = legacy_budget
    if budget is not None:
        gen_cfg['thinkingConfig'] = {'thinkingBudget': _token_count(budget)}
    effort = params.get('reasoning_effort')
    if effort in ('minimal', 'low', 'medium', 'high'):
        thinking = gen_cfg.setdefault('thinkingConfig', {})
        thinking['thinkingLevel'] = effort.upper()
        if params.get('thinking_type') != 'disabled':
            thinking['includeThoughts'] = True
    payload = {'contents': contents}
    if system:
        payload['systemInstruction'] = {'parts': [{'text': system}]}
    if gen_cfg:
        payload['generationConfig'] = gen_cfg
    return payload


def _gemini_stream_result(response, ch, model, provider='gemini', unwrap=False):
    usage_parts = {}
    for event in sse_lines(response):
        data = event.get('response') if unwrap and isinstance(event.get('response'), dict) else event
        um = data.get('usageMetadata') if isinstance(data, dict) else None
        if um:
            usage_parts.update({key: value for key, value in um.items() if value is not None})
        try:
            for part in data['candidates'][0]['content']['parts']:
                if part.get('text') and not part.get('thought'):
                    yield part['text']
        except (KeyError, IndexError, TypeError):
            pass
    if usage_parts:
        usage = _gemini_usage(usage_parts)
        _debug_usage(provider, ch.get('id', ''), model, usage_parts, usage)
        yield {'usage': usage}


def _stream_or_collect(iterator, stream):
    if stream:
        return iterator
    chunks, meta = [], None
    for chunk in iterator:
        if isinstance(chunk, dict):
            meta = chunk
        else:
            chunks.append(chunk)
    out = [''.join(chunks)]
    if meta:
        out.append(meta)
    return iter(out)


def call_gemini_generate_content(ch, model, params, system, messages, stream):
    model_id = str(model).removeprefix('models/')
    suffix = f'models/{quote(model_id, safe="-._~")}:streamGenerateContent?alt=sse'
    if ch.get('type', 'gemini') == 'gemini':
        url = _channel_base_url(ch) + '/v1beta/' + suffix
    else:
        url = _api_endpoint(ch, suffix, version='v1beta')
    payload = _with_catalog_body(
        _gemini_generate_payload(model_id, params, system, messages), params,
    )
    headers = _with_catalog_headers({
        'x-goog-api-key': ch['api_key'], 'Content-Type': 'application/json',
    }, params)
    r = requests.post(url, json=payload, headers=headers, timeout=600, stream=True)
    if r.status_code != 200:
        _raise_http(r)
    return _stream_or_collect(_gemini_stream_result(r, ch, model), stream)

def _gemini_interaction_usage(event):
    candidates = [
        event.get('usage'),
        (event.get('metadata') or {}).get('total_usage'),
        (event.get('interaction') or {}).get('usage'),
        ((event.get('interaction') or {}).get('metadata') or {}).get('total_usage'),
    ]
    for usage in candidates:
        if isinstance(usage, dict):
            return usage
    return None


def _gemini_interaction_step_text(step):
    parts = []
    for content in step.get('content') or []:
        if not isinstance(content, dict) or content.get('type') != 'text':
            continue
        text = content.get('text')
        if isinstance(text, str):
            parts.append(text)
    return ''.join(parts)


def call_gemini_interactions(ch, model, params, system, messages, stream):
    """Official Gemini Interactions API, the current recommended Gemini surface."""
    if ch.get('type', 'gemini') == 'gemini':
        url = _channel_base_url(ch) + '/v1beta/interactions'
    else:
        url = _api_endpoint(ch, 'interactions', version='v1beta')
    inputs = []
    for message in messages:
        role = 'model_output' if message.get('role') == 'assistant' else 'user_input'
        inputs.append({
            'type': role,
            'content': [{'type': 'text', 'text': message.get('content', '')}],
        })

    generation_config = {}
    if 'temperature' in params:
        generation_config['temperature'] = params['temperature']
    if 'max_tokens' in params:
        generation_config['max_output_tokens'] = params['max_tokens']
    if 'top_k' in params:
        generation_config['top_k'] = params['top_k']
    if 'top_p' in params:
        generation_config['top_p'] = params['top_p']
    thinking_level = params.get('gemini_thinking_level', params.get('reasoning_effort'))
    if thinking_level not in ('minimal', 'low', 'medium', 'high'):
        legacy_mode, _ = legacy_thinking_of(params)
        if legacy_mode in ('low', 'medium', 'high'):
            thinking_level = legacy_mode
        elif legacy_mode == 'off':
            thinking_level = 'minimal'
    if thinking_level in ('minimal', 'low', 'medium', 'high'):
        generation_config['thinking_level'] = thinking_level
    thinking_summaries = params.get('gemini_thinking_summaries')
    if thinking_summaries in ('auto', 'none'):
        generation_config['thinking_summaries'] = thinking_summaries

    payload = {
        'model': model,
        'input': inputs,
        'store': False,
    }
    if system:
        payload['system_instruction'] = system
    if generation_config:
        payload['generation_config'] = generation_config
    payload = _with_catalog_body(payload, params)
    headers = _with_catalog_headers({
        'x-goog-api-key': ch['api_key'],
        'Content-Type': 'application/json',
    }, params)

    if stream:
        payload['stream'] = True
        r = requests.post(url, json=payload, headers=headers, timeout=600, stream=True)
        if r.status_code != 200:
            _raise_http(r)

        def gen():
            usage = None
            for event in sse_lines(r):
                raw_usage = _gemini_interaction_usage(event)
                if raw_usage:
                    usage = _gemini_usage(raw_usage)
                    _debug_usage('gemini', ch.get('id', ''), model, raw_usage, usage)
                if event.get('event_type') != 'step.delta':
                    continue
                delta = event.get('delta') or {}
                if delta.get('type') == 'text' and isinstance(delta.get('text'), str):
                    yield delta['text']
            if usage:
                yield {'usage': usage}

        return gen()

    r = requests.post(url, json=payload, headers=headers, timeout=600)
    if r.status_code != 200:
        _raise_http(r)
    response = r.json()
    steps = response.get('steps') or (response.get('interaction') or {}).get('steps') or []
    content = ''.join(
        _gemini_interaction_step_text(step)
        for step in steps
        if isinstance(step, dict) and step.get('type') == 'model_output'
    )
    out = [content]
    raw_usage = _gemini_interaction_usage(response)
    if raw_usage:
        usage = _gemini_usage(raw_usage)
        _debug_usage('gemini', ch.get('id', ''), model, raw_usage, usage)
        out.append({'usage': usage})
    return iter(out)


def call_gemini(ch, model, params, system, messages, stream):
    if params.get('gemini_api_mode') == 'generate-content':
        return call_gemini_generate_content(ch, model, params, system, messages, stream)
    return call_gemini_interactions(ch, model, params, system, messages, stream)


def call_google_ai_studio(ch, model, params, system, messages, stream):
    return call_gemini_generate_content(ch, model, params, system, messages, stream)


def _vertex_channel(ch, location):
    out = dict(ch)
    parsed = urlsplit(_channel_base_url(ch))
    if parsed.hostname == 'aiplatform.googleapis.com' and location != 'global':
        netloc = f'{location}-aiplatform.googleapis.com'
        if parsed.port:
            netloc += f':{parsed.port}'
        out['base_url'] = urlunsplit(
            (parsed.scheme, netloc, parsed.path, parsed.query, parsed.fragment)
        )
    return out


def call_google_vertex_ai(ch, model, params, system, messages, stream):
    project = str(ch.get('project') or ch.get('project_id') or '').strip()
    location = str(ch.get('location') or 'global').strip().lower()
    if not project:
        raise ValueError('Google Vertex AI 手动令牌模式需要 project')
    model_id = str(model).removeprefix('models/')
    target = _vertex_channel(ch, location)
    suffix = (
        f'projects/{quote(project, safe="-._~")}/locations/'
        f'{quote(location, safe="-._~")}/publishers/google/models/'
        f'{quote(model_id, safe="-._~")}:streamGenerateContent?alt=sse'
    )
    url = _api_endpoint(target, suffix, version=str(ch.get('api_version') or 'v1'))
    payload = _with_catalog_body(
        _gemini_generate_payload(model_id, params, system, messages), params,
    )
    headers = _with_catalog_headers({
        'Authorization': f"Bearer {ch['api_key']}", 'Content-Type': 'application/json',
    }, params)
    response = requests.post(url, json=payload, headers=headers, timeout=600, stream=True)
    if response.status_code != 200:
        _raise_http(response)
    return _stream_or_collect(
        _gemini_stream_result(response, ch, model, provider='vertex-ai'), stream,
    )


def _code_assist_model(channel_type, model, params):
    model_id = str(model).strip()
    lower = model_id.lower()
    effort = params.get('reasoning_effort')
    if effort not in ('minimal', 'low', 'medium', 'high'):
        effort = None
    if channel_type == 'google-gemini-cli':
        if 'claude' in lower:
            raise ValueError('Google Gemini CLI 不支持 Claude 模型，请使用 Google Antigravity')
        if 'gemini-3' in lower:
            match = re.search(r'-(minimal|low|medium|high)$', model_id, re.I)
            if match:
                effort = effort or match.group(1).lower()
                model_id = model_id[:match.start()]
            if not re.search(r'-preview(?:-customtools)?$', model_id, re.I):
                model_id += '-preview'
            effort = effort or 'low'
        return model_id, effort
    if 'claude' in lower:
        base = re.sub(r'-thinking$', '', model_id, flags=re.I)
        return (base + '-thinking' if 'opus' in base.lower() else base), effort
    if re.match(r'^gemini-3(?:\.\d+)?-pro', lower):
        base = re.sub(r'-(minimal|low|medium|high)$', '', model_id, flags=re.I)
        effort = effort or 'high'
        if re.match(r'^gemini-3\.1-pro(?:$|-)', base, re.I):
            return ('gemini-3.1-pro-low' if effort == 'low' else 'gemini-pro-agent'), effort
        return f'{base}-{effort}', effort
    if 'gemini-3' in lower:
        return model_id, effort or 'high'
    return model_id, effort


def call_google_code_assist(ch, model, params, system, messages, stream):
    channel_type = provider_type(ch)
    project = str(ch.get('project') or ch.get('project_id') or '').strip()
    if not project:
        raise ValueError(f'{channel_type} 手动令牌模式需要 project')
    request_model, thinking_level = _code_assist_model(channel_type, model, params)
    inner = _gemini_generate_payload(request_model, params, system, messages)
    if thinking_level:
        thinking = inner.setdefault('generationConfig', {}).setdefault('thinkingConfig', {})
        thinking['thinkingLevel'] = thinking_level.upper()
        thinking['includeThoughts'] = True
    body = {
        'project': project, 'model': request_model, 'request': inner,
        'requestType': 'agent',
    }
    if channel_type == 'google-antigravity':
        body.update({'userAgent': 'antigravity', 'requestId': 'agent-' + str(uuid.uuid4())})
        user_agent = 'antigravity/1.13.2 windows/amd64'
    else:
        user_agent = 'GeminiCLI/0.1.5 (Windows; AMD64)'
    body = _with_catalog_body(body, params)
    headers = _with_catalog_headers({
        'Authorization': f"Bearer {ch['api_key']}",
        'Content-Type': 'application/json', 'User-Agent': user_agent,
    }, params)
    response = requests.post(
        _api_endpoint(ch, 'v1internal:streamGenerateContent?alt=sse'),
        json=body, headers=headers, timeout=600, stream=True,
    )
    if response.status_code != 200:
        _raise_http(response)
    return _stream_or_collect(
        _gemini_stream_result(response, ch, model, provider=channel_type, unwrap=True),
        stream,
    )


def _adapter_params(params, *, headers=None, body=None, remove=()):
    out = dict(params)
    if headers:
        out['_rp_adapter_headers'] = dict(headers)
    if body:
        out['_rp_adapter_body'] = dict(body)
    if remove:
        out['_rp_remove_body_keys'] = tuple(remove)
    return out


def call_github_copilot(ch, model, params, system, messages, stream):
    api_format = str(ch.get('api_format') or params.get('api_format') or '').strip().lower()
    if api_format not in ('chat', 'responses', 'messages'):
        api_format = 'messages' if 'claude' in str(model).lower() else 'chat'
    headers = {
        'Authorization': f"Bearer {ch['api_key']}", 'x-api-key': None,
        'User-Agent': 'opencode/1.1.28 ai-sdk/provider-utils/3.0.20 runtime/bun/1.3.5',
        'Openai-Intent': 'conversation-edits', 'X-GitHub-Api-Version': '2026-06-01',
        'x-initiator': 'agent' if messages and messages[-1].get('role') == 'assistant' else 'user',
    }
    adapted = _adapter_params(params, headers=headers)
    if api_format == 'responses':
        return call_openai(ch, model, adapted, system, messages, stream)
    if api_format == 'messages':
        headers['anthropic-beta'] = 'interleaved-thinking-2025-05-14'
        target = dict(ch)
        target['cc_disguise'] = False
        return call_anthropic(
            target, model, _adapter_params(params, headers=headers),
            system, messages, stream,
        )
    return call_openai_compatible(ch, model, adapted, system, messages, stream)


def call_openai_codex(ch, model, params, system, messages, stream):
    session_id = str(uuid.uuid4())
    headers = {
        'Authorization': f"Bearer {ch['api_key']}",
        'User-Agent': (
            'codex-tui/0.135.0 (Mac OS 26.5.0; arm64) '
            'iTerm.app/3.6.10 (codex-tui; 0.135.0)'
        ),
        'Connection': 'Keep-Alive', 'Session_id': session_id,
        'Conversation_id': session_id, 'Originator': 'codex-tui',
    }
    account_id = str(ch.get('account_id') or '').strip()
    if account_id:
        headers['Chatgpt-Account-Id'] = account_id
    adapted = dict(params)
    for key in ('max_tokens', 'temperature', 'top_p', 'frequency_penalty', 'presence_penalty'):
        adapted.pop(key, None)
    adapted = _adapter_params(
        adapted, headers=headers, body={'include': ['reasoning.encrypted_content']},
        remove=(
            'user', 'metadata', 'prompt_cache_retention', 'safety_identifier',
            'stream_options', 'max_output_tokens', 'max_completion_tokens',
            'temperature', 'top_p', 'frequency_penalty', 'presence_penalty',
        ),
    )
    return _stream_or_collect(
        call_openai(ch, model, adapted, system, messages, True), stream,
    )


def call_xai_grok_build(ch, model, params, system, messages, stream):
    target = dict(ch)
    base = _channel_base_url(ch)
    if base.rstrip('/') in ('https://api.x.ai', 'https://api.x.ai/v1') and not ch.get('use_raw_base_url'):
        target['base_url'] = 'https://cli-chat-proxy.grok.com/v1'
    adapted = _adapter_params(params, headers={
        'Authorization': f"Bearer {ch['api_key']}",
        'X-XAI-Token-Auth': 'xai-grok-cli', 'x-grok-client-version': '0.2.93',
        'User-Agent': 'xai-grok-workspace/0.2.93',
        'x-grok-conv-id': str(uuid.uuid4()),
        'x-grok-source': 'vscode-unify-chat-provider',
    })
    return call_openai(target, model, adapted, system, messages, stream)


def json_lines(response):
    for raw in response.iter_lines(decode_unicode=False):
        if not raw:
            continue
        try:
            value = json.loads(raw.decode('utf-8', errors='replace'))
        except (TypeError, json.JSONDecodeError):
            continue
        if isinstance(value, dict):
            yield value


def call_ollama(ch, model, params, system, messages, stream):
    payload_messages = ([{'role': 'system', 'content': system}] if system else []) + messages
    options = {}
    for source, target in (
        ('temperature', 'temperature'), ('max_tokens', 'num_predict'),
        ('top_k', 'top_k'), ('top_p', 'top_p'),
    ):
        if source in params:
            options[target] = params[source]
    payload = {'model': model, 'messages': payload_messages, 'stream': bool(stream)}
    if options:
        payload['options'] = options
    if ch.get('keep_alive') is not None:
        payload['keep_alive'] = ch['keep_alive']
    payload = _with_catalog_body(payload, params)
    headers = {'Content-Type': 'application/json'}
    if ch.get('api_key'):
        headers['Authorization'] = f"Bearer {ch['api_key']}"
    response = requests.post(
        _api_endpoint(ch, 'chat'), json=payload,
        headers=_with_catalog_headers(headers, params),
        timeout=600, stream=bool(stream),
    )
    if response.status_code != 200:
        _raise_http(response)
    if stream:
        def generate():
            usage = None
            last_event = {}
            for event in json_lines(response):
                last_event = event
                if event.get('error'):
                    raise UpstreamTerminalError(str(event['error']))
                content = (event.get('message') or {}).get('content')
                if isinstance(content, str) and content:
                    yield content
                if event.get('done'):
                    usage = _usage(event.get('prompt_eval_count'), event.get('eval_count'))
            if usage:
                _debug_usage('ollama', ch.get('id', ''), model, last_event, usage)
                yield {'usage': usage}
        return generate()
    data = response.json()
    if data.get('error'):
        raise UpstreamTerminalError(str(data['error']))
    out = [str((data.get('message') or {}).get('content') or '')]
    if data.get('prompt_eval_count') is not None or data.get('eval_count') is not None:
        usage = _usage(data.get('prompt_eval_count'), data.get('eval_count'))
        _debug_usage('ollama', ch.get('id', ''), model, data, usage)
        out.append({'usage': usage})
    return iter(out)


def _zed_cloud_base(ch):
    base = _channel_base_url(ch)
    return 'https://cloud.zed.dev' if base.rstrip('/') == 'https://zed.dev' else base


def _zed_upstream_provider(ch, model):
    configured = str(ch.get('zed_upstream_provider') or '').strip().lower()
    if configured in ('anthropic', 'open_ai', 'google', 'x_ai'):
        return configured
    lowered = str(model).lower()
    if 'claude' in lowered:
        return 'anthropic'
    if 'gemini' in lowered:
        return 'google'
    if 'grok' in lowered:
        return 'x_ai'
    return 'open_ai'


def _zed_provider_request(upstream, model, params, system, messages, thread_id):
    if upstream == 'anthropic':
        payload = {
            'model': model, 'max_tokens': int(params.get('max_tokens', 4096)),
            'messages': messages, 'temperature': params.get('temperature', 1),
        }
        if system:
            payload['system'] = system
        return payload
    if upstream == 'google':
        payload = _gemini_generate_payload(model, params, system, messages)
        payload['model'] = f"models/{str(model).removeprefix('models/')}"
        return payload
    if upstream == 'x_ai':
        return {
            'model': model,
            'messages': ([{'role': 'system', 'content': system}] if system else []) + messages,
            'stream': True, 'stream_options': {'include_usage': True},
            'temperature': params.get('temperature', 1),
        }
    reasoning = {}
    effort = params.get('reasoning_effort')
    if effort in OPENAI_REASONING_EFFORTS and effort != 'none':
        reasoning = {'effort': effort, 'summary': 'auto'}
    payload = {
        'model': model,
        'input': ([{'role': 'system', 'content': system}] if system else []) + messages,
        'store': False, 'stream': True, 'prompt_cache_key': thread_id,
    }
    if reasoning:
        payload['reasoning'] = reasoning
        payload['include'] = ['reasoning.encrypted_content']
    return payload


def _zed_event_text(upstream, event):
    if upstream == 'anthropic':
        if event.get('type') == 'content_block_start':
            block = event.get('content_block') or {}
            return block.get('text') if block.get('type') == 'text' else None
        if event.get('type') == 'content_block_delta':
            delta = event.get('delta') or {}
            return delta.get('text') if delta.get('type') == 'text_delta' else None
    elif upstream == 'open_ai' and event.get('type') == 'response.output_text.delta':
        return event.get('delta')
    elif upstream == 'x_ai':
        try:
            return event['choices'][0]['delta'].get('content')
        except (KeyError, IndexError, TypeError):
            return None
    elif upstream == 'google':
        try:
            return ''.join(
                str(part.get('text') or '')
                for part in event['candidates'][0]['content']['parts']
                if not part.get('thought')
            )
        except (KeyError, IndexError, TypeError):
            return None
    return None


def _zed_event_usage(upstream, event):
    if upstream == 'anthropic':
        raw = (
            (event.get('message') or {}).get('usage')
            if event.get('type') == 'message_start' else event.get('usage')
        )
        return _anthropic_usage(raw) if raw else None
    if upstream == 'open_ai':
        raw = (event.get('response') or {}).get('usage')
        return _openai_usage(raw) if raw else None
    if upstream == 'x_ai':
        raw = event.get('usage')
        return _openai_usage(raw) if raw else None
    raw = event.get('usageMetadata')
    return _gemini_usage(raw) if raw else None


def call_zed(ch, model, params, system, messages, stream):
    upstream = _zed_upstream_provider(ch, model)
    thread_id = str(uuid.uuid4())
    body = _with_catalog_body({
        'thread_id': thread_id, 'prompt_id': str(uuid.uuid4()),
        'provider': upstream, 'model': model,
        'provider_request': _zed_provider_request(
            upstream, model, params, system, messages, thread_id,
        ),
    }, params)
    headers = _with_catalog_headers({
        'Authorization': f"Bearer {ch['api_key']}", 'Content-Type': 'application/json',
        'x-zed-version': '1.13.0',
        'x-zed-client-supports-status-messages': 'true',
        'x-zed-client-supports-stream-ended-request-completion-status': 'true',
    }, params)
    response = requests.post(
        _zed_cloud_base(ch).rstrip('/') + '/completions',
        json=body, headers=headers, timeout=600, stream=True,
    )
    if response.status_code != 200:
        _raise_http(response)

    def generate():
        usage, stream_ended = None, False
        for envelope in json_lines(response):
            if 'status' in envelope:
                status = envelope['status']
                if status == 'stream_ended' or (
                    isinstance(status, dict) and 'stream_ended' in status
                ):
                    stream_ended = True
                failed = status.get('failed') if isinstance(status, dict) else None
                if isinstance(failed, dict):
                    raise UpstreamTerminalError(
                        f"Zed {failed.get('code', 'failed')}: "
                        f"{failed.get('message', 'completion failed')}"
                    )
                continue
            event = envelope.get('event', envelope)
            if not isinstance(event, dict):
                continue
            text = _zed_event_text(upstream, event)
            if isinstance(text, str) and text:
                yield text
            event_usage = _zed_event_usage(upstream, event)
            if event_usage:
                usage = event_usage
        if not stream_ended:
            raise UpstreamTerminalError('Zed completion stream ended without stream_ended status')
        if usage:
            yield {'usage': usage}

    return _stream_or_collect(generate(), stream)


CALLERS = {
    'openai': call_openai,
    'anthropic': call_anthropic,
    'gemini': call_gemini,
    'deepseek': call_deepseek,
    'glm': call_glm,
    'openai-compatible': call_openai_compatible,
    'openai-responses': call_openai,
    'openai-chat-completion': call_openai_compatible,
    'claude-code': call_anthropic,
    'google-ai-studio': call_google_ai_studio,
    'google-vertex-ai': call_google_vertex_ai,
    'google-antigravity': call_google_code_assist,
    'google-gemini-cli': call_google_code_assist,
    'github-copilot': call_github_copilot,
    'openai-codex': call_openai_codex,
    'xai-grok-build': call_xai_grok_build,
    'ollama': call_ollama,
    'zed': call_zed,
}


def caller_for(channel):
    channel_type = channel.get('type') or 'openai'
    if channel_type == 'openai-chat-completion':
        semantics = provider_semantics(channel)
        if semantics == 'deepseek':
            return call_deepseek
        if semantics == 'zai':
            return call_glm
    caller = CALLERS.get(channel_type)
    if not caller:
        raise ValueError(f'Unsupported channel type: {channel_type}')
    return caller

def _fetch_models(url, headers, shape):
    r = requests.get(url, timeout=30, headers=headers)
    if r.status_code != 200:
        raise RuntimeError(f'HTTP {r.status_code}: {r.text[:150]}')
    try:
        data = r.json()
    except ValueError:
        raise RuntimeError(f'非 JSON 响应: {r.text[:150]}')
    if shape == 'gemini':
        return [m['name'].split('/')[-1] for m in data.get('models', [])]
    if shape == 'ollama':
        return [
            str(m.get('model') or m.get('name'))
            for m in data.get('models', [])
            if isinstance(m, dict) and (m.get('model') or m.get('name'))
        ]
    if shape == 'zed':
        return [
            str(m.get('id')) for m in data.get('models', [])
            if isinstance(m, dict) and m.get('id')
        ]
    return [m['id'] for m in data.get('data', [])]


def _catalog_model_ids(ch):
    if not (ch.get('provider') or ch.get('provider_id')):
        return []
    provider = provider_for_channel(ch, RESOURCE_ROOT)
    return list((provider or {}).get('model_ids') or [])


def _catalog_models_matching(pattern):
    return [
        str(model['id']) for model in load_catalog(RESOURCE_ROOT).get('models') or []
        if isinstance(model, dict) and model.get('id')
        and re.search(pattern, str(model['id']), re.I)
    ]


def list_models(ch):
    t = ch.get('type', 'openai')
    resolved_type = provider_type(ch)
    key = ch.get('api_key', '')
    bearer = {'Authorization': f'Bearer {key}'}
    declared = _catalog_model_ids(ch)
    preset = provider_for_channel(ch, RESOURCE_ROOT)
    if declared and not bool((preset or {}).get('autoFetchOfficialModels')):
        return declared
    if resolved_type in ('openai-responses', 'openai-chat-completion'):
        tries = [(_api_endpoint(ch, 'models', version='v1'), bearer, 'openai')]
    elif resolved_type in ('anthropic', 'claude-code'):
        url = _api_endpoint(ch, 'models', version='v1')
        tries = [
            (url, {'x-api-key': key, 'anthropic-version': '2023-06-01'}, 'openai'),
            (url, bearer, 'openai'),
        ]
    elif resolved_type == 'google-ai-studio':
        gemini_url = (
            _channel_base_url(ch) + '/v1beta/models'
            if t == 'gemini' else _api_endpoint(ch, 'models', version='v1beta')
        )
        tries = [
            (gemini_url, {'x-goog-api-key': key}, 'gemini'),
            (_api_endpoint(ch, 'models', version='v1'), bearer, 'openai'),
        ]
    elif resolved_type == 'github-copilot':
        tries = [(_api_endpoint(ch, 'models'), {
            **bearer, 'Accept': 'application/json',
            'User-Agent': 'opencode/1.1.28 ai-sdk/provider-utils/3.0.20 runtime/bun/1.3.5',
            'X-GitHub-Api-Version': '2026-06-01',
        }, 'openai')]
    elif resolved_type == 'ollama':
        tries = [(_api_endpoint(ch, 'tags'), bearer if key else {}, 'ollama')]
    elif resolved_type == 'zed':
        tries = [(_zed_cloud_base(ch).rstrip('/') + '/models', {
            **bearer, 'x-zed-version': '1.13.0',
            'x-zed-client-supports-x-ai': 'true',
        }, 'zed')]
    elif resolved_type == 'openai-codex':
        return [
            'gpt-5.6-sol', 'gpt-5.6-terra', 'gpt-5.6-luna', 'gpt-5.5',
            'gpt-5.4', 'gpt-5.2', 'gpt-5.4-mini',
            'gpt-5.3-codex', 'gpt-5.3-codex-spark',
        ]
    elif resolved_type == 'google-antigravity':
        return ['gemini-3.1-pro', 'gemini-3-flash', 'claude-sonnet-4-6', 'claude-opus-4-6']
    elif resolved_type == 'google-gemini-cli':
        return _catalog_models_matching(r'^gemini-')
    elif resolved_type == 'xai-grok-build':
        return _catalog_models_matching(r'grok')
    elif resolved_type == 'google-vertex-ai':
        return declared or _catalog_models_matching(r'^gemini-')
    else:
        return {'error': f'Unsupported channel type: {t}'}
    errs = []
    for url, headers, shape in tries:
        try:
            out = _fetch_models(url, headers, shape)
            combined = list(dict.fromkeys([*declared, *out]))
            LOG.info('list_models ch=%s via=%s n=%d', ch.get('id', ''), urlsplit(url).path, len(combined))
            return combined
        except Exception as e:
            errs.append(f'{urlsplit(url).path}: {str(e)[:120]}')
    if declared:
        return declared
    LOG.warning(f"list_models ch={ch['id']} err={' | '.join(errs)}")
    return {'error': ' | '.join(errs)[:300]}

# ---------- 配置方案(游戏卡)----------

def safe_name(n):
    return re.sub(r'[\\/:*?"<>|\s]+', '_', (n or '').strip())[:40] or 'default'

def cur_profile(cfg=None):
    try:
        return safe_name((cfg or load_cfg()).get('profile', 'default'))
    except Exception:
        return 'default'

def prof_path(name):
    return os.path.join(PROF_DIR, safe_name(name) + '.json')

def snapshot(cfg):
    """把当前配置落盘为其所属方案的快照。"""
    _atomic_write_json(prof_path(cur_profile(cfg)), cfg)

def migrate_flat_state():
    """旧版平铺在 state/ 下的会话文件,迁入当前方案子目录。"""
    d = os.path.join(STATE_DIR, cur_profile())
    for f in os.listdir(STATE_DIR):
        fp = os.path.join(STATE_DIR, f)
        if f.endswith('.json') and os.path.isfile(fp):
            os.makedirs(d, exist_ok=True)
            os.replace(fp, os.path.join(d, f))

# ---------- 会话状态(按方案分目录,方案间互不串台) ----------

def s_path(sid, profile=None):
    """会话文件路径。跨越时间的操作(如流式发送)必须显式传入入口时的
    profile,避免用户中途切换方案导致读写落到另一个方案的目录。"""
    d = os.path.join(STATE_DIR, profile or cur_profile())
    os.makedirs(d, exist_ok=True)
    return os.path.join(d, f'{sid}.json')

def load_state(sid, profile=None):
    path = s_path(sid, profile)
    if os.path.exists(path):
        with open(path, encoding='utf-8') as handle:
            return json.load(handle)
    return {'messages': []}

def save_state(sid, st, profile=None):
    _atomic_write_json(s_path(sid, profile), st)

def _usage_number(value):
    return _token_count(value)

USAGE_KEYS = (
    'requests', 'usage_requests', 'estimated_requests',
    'input_tokens', 'output_tokens', 'thinking_tokens',
    'cache_creation_tokens', 'cache_read_tokens', 'cache_unknown_requests',
    'cache_known_input_tokens',
    'estimated_output_tokens', 'elapsed_ms', 'timed_requests',
    'approx_date_requests',
)

def _usage_totals():
    return {key: 0 for key in USAGE_KEYS}

def _event_time(ts=None):
    try:
        value = float(ts)
    except (TypeError, ValueError):
        value = time.time()
    local = dt.datetime.fromtimestamp(value).astimezone()
    return value, local.isoformat(timespec='seconds'), local.date().isoformat()

def _usage_event(event_id, profile, session, message, session_cfg=None, ts=None,
                 approx_date=False):
    """把回复元数据转换为不含消息正文的账本事件。"""
    meta = message.get('meta') if isinstance(message.get('meta'), dict) else {}
    usage = meta.get('usage')
    exact = isinstance(usage, dict) and bool(usage)
    ledger_usage = None
    if exact:
        ledger_usage = {
            'in': _usage_number(usage.get('in')),
            'out': _usage_number(usage.get('out')),
            'think': _usage_number(usage.get('think')),
        }
        cache_creation = _usage_field(
            usage, 'cache_creation', 'cache_create', 'cache_write',
        )
        cache_read = _usage_field(
            usage, 'cache_read', 'cache_hit', 'cached',
        )
        if cache_creation is not None or cache_read is not None:
            ledger_usage['cache_creation'] = _usage_number(cache_creation)
            ledger_usage['cache_read'] = _usage_number(cache_read)
    value, timestamp, local_date = _event_time(ts)
    session_cfg = session_cfg or {}
    return {
        'schema': 2,
        'id': str(event_id),
        'ts': value,
        'timestamp': timestamp,
        'date': local_date,
        'profile': safe_name(profile),
        'session': str(session),
        'channel': str(session_cfg.get('channel', '')),
        'model': str(session_cfg.get('model', '')),
        'prompt': str(session_cfg.get('prompt', '')),
        'elapsed_ms': _usage_number(meta.get('ms')) if meta.get('ms') is not None else None,
        'usage': ledger_usage,
        'estimated_output_tokens': 0 if exact else (len(str(message.get('content') or '')) + 1) // 2,
        'approx_date': bool(approx_date),
    }

def _read_usage_events_locked():
    events = []
    if not os.path.exists(USAGE_PATH):
        return events
    with open(USAGE_PATH, encoding='utf-8') as handle:
        for line_no, line in enumerate(handle, 1):
            if not line.strip():
                continue
            try:
                event = json.loads(line)
                if isinstance(event, dict) and event.get('id'):
                    events.append(event)
            except (TypeError, json.JSONDecodeError) as exc:
                LOG.warning('usage ledger line=%d ignored: %s', line_no, exc)
    return events

def _append_usage_events_locked(events):
    if not events:
        return
    os.makedirs(USAGE_DIR, exist_ok=True)
    with open(USAGE_PATH, 'a', encoding='utf-8', newline='\n') as handle:
        for event in events:
            handle.write(json.dumps(event, ensure_ascii=False, separators=(',', ':')) + '\n')
        handle.flush()
        os.fsync(handle.fileno())

def _write_usage_events_locked(events):
    os.makedirs(USAGE_DIR, exist_ok=True)
    temporary = USAGE_PATH + f'.tmp-{os.getpid()}'
    try:
        with open(temporary, 'w', encoding='utf-8', newline='\n') as handle:
            for event in events:
                handle.write(json.dumps(event, ensure_ascii=False, separators=(',', ':')) + '\n')
            handle.flush()
            os.fsync(handle.fileno())
        os.replace(temporary, USAGE_PATH)
    finally:
        if os.path.exists(temporary):
            os.remove(temporary)

def _write_usage_migration_marker_locked(record_count, approx_count):
    marker = {
        'schema': 1,
        'migrated_at': dt.datetime.now().astimezone().isoformat(timespec='seconds'),
        'records': record_count,
        'approx_date_records': approx_count,
    }
    os.makedirs(USAGE_DIR, exist_ok=True)
    temporary = USAGE_MIGRATION_PATH + f'.tmp-{os.getpid()}'
    try:
        with open(temporary, 'w', encoding='utf-8') as handle:
            json.dump(marker, handle, ensure_ascii=False, indent=2)
            handle.flush()
            os.fsync(handle.fileno())
        os.replace(temporary, USAGE_MIGRATION_PATH)
    finally:
        if os.path.exists(temporary):
            os.remove(temporary)

def _usage_reset_ts_locked():
    if not os.path.exists(USAGE_RESET_PATH):
        return 0.0
    try:
        with open(USAGE_RESET_PATH, encoding='utf-8') as handle:
            return float(json.load(handle).get('ts') or 0.0)
    except (OSError, TypeError, ValueError, json.JSONDecodeError) as exc:
        LOG.warning('usage reset marker ignored: %s', exc)
        return 0.0

def _write_usage_reset_marker_locked(ts, cleared):
    marker = {
        'schema': 1,
        'ts': ts,
        'reset_at': dt.datetime.fromtimestamp(ts).astimezone().isoformat(timespec='seconds'),
        'cleared_records': cleared,
    }
    os.makedirs(USAGE_DIR, exist_ok=True)
    temporary = USAGE_RESET_PATH + f'.tmp-{os.getpid()}'
    try:
        with open(temporary, 'w', encoding='utf-8') as handle:
            json.dump(marker, handle, ensure_ascii=False, indent=2)
            handle.flush()
            os.fsync(handle.fileno())
        os.replace(temporary, USAGE_RESET_PATH)
    finally:
        if os.path.exists(temporary):
            os.remove(temporary)

def _profile_configs():
    configs = {}
    if os.path.isdir(PROF_DIR):
        for filename in os.listdir(PROF_DIR):
            if not filename.endswith('.json'):
                continue
            try:
                with open(os.path.join(PROF_DIR, filename), encoding='utf-8') as handle:
                    data = json.load(handle)
                if isinstance(data, dict):
                    name = safe_name(data.get('profile') or filename[:-5])
                    configs[name] = data
            except (OSError, json.JSONDecodeError) as exc:
                LOG.warning('usage migration profile=%s ignored: %s', filename, exc)
    try:
        current = load_cfg()
        configs[cur_profile(current)] = current
    except (OSError, json.JSONDecodeError) as exc:
        LOG.warning('usage migration current config ignored: %s', exc)
    return configs

def _state_usage_events(include_legacy):
    """读取会话元数据用于一次性迁移，或补写带 usage_event_id 的异常中断记录。"""
    profile_configs = _profile_configs()
    events = []
    if not os.path.isdir(STATE_DIR):
        return events
    for profile_entry in os.scandir(STATE_DIR):
        if not profile_entry.is_dir():
            continue
        profile = safe_name(profile_entry.name)
        sessions = {
            str(item.get('id', '')): item
            for item in profile_configs.get(profile, {}).get('sessions', [])
        }
        for state_entry in os.scandir(profile_entry.path):
            if not state_entry.is_file() or not state_entry.name.endswith('.json'):
                continue
            session = state_entry.name[:-5]
            try:
                with open(state_entry.path, encoding='utf-8') as handle:
                    state = json.load(handle)
                fallback_ts = state_entry.stat().st_mtime
            except (OSError, json.JSONDecodeError) as exc:
                LOG.warning('usage migration state=%s ignored: %s', state_entry.path, exc)
                continue
            for index, message in enumerate(state.get('messages', [])):
                if not isinstance(message, dict) or message.get('role') != 'assistant':
                    continue
                meta = message.get('meta') if isinstance(message.get('meta'), dict) else {}
                event_id = meta.get('usage_event_id')
                if not event_id and not include_legacy:
                    continue
                if event_id:
                    ts = meta.get('usage_ts') or fallback_ts
                    approx_date = not bool(meta.get('usage_ts'))
                else:
                    digest = hashlib.sha256(
                        f'{profile}\0{session}\0{index}'.encode('utf-8')
                    ).hexdigest()
                    event_id = f'legacy-{digest}'
                    ts = fallback_ts
                    approx_date = True
                events.append(_usage_event(
                    event_id, profile, session, message, sessions.get(session), ts, approx_date,
                ))
    return events

def ensure_usage_ledger(reconcile=False):
    """首次把旧会话统计迁入独立账本；破坏会话前可补写异常中断记录。"""
    with USAGE_LOCK:
        marker_exists = os.path.exists(USAGE_MIGRATION_PATH)
        if marker_exists and not reconcile:
            return
        existing = _read_usage_events_locked()
        known_ids = {str(event.get('id')) for event in existing}
        reset_ts = _usage_reset_ts_locked()
        candidates = _state_usage_events(include_legacy=not marker_exists)
        # 手动清空后,state 里早于清空时刻的记录不再补回账本
        missing = [event for event in candidates
                   if event['id'] not in known_ids and event['ts'] > reset_ts]
        _append_usage_events_locked(missing)
        if not marker_exists:
            approx_count = sum(1 for event in missing if event.get('approx_date'))
            _write_usage_migration_marker_locked(len(missing), approx_count)
            LOG.info('usage ledger migrated records=%d approx_dates=%d',
                     len(missing), approx_count)
        elif missing:
            LOG.warning('usage ledger reconciled missing_records=%d', len(missing))

def record_usage(cfg, session_cfg, meta, content):
    """在会话文件之外持久记录一次已经发生的模型调用。"""
    event_id = uuid.uuid4().hex
    ts = time.time()
    message = {'role': 'assistant', 'content': content, 'meta': meta}
    event = _usage_event(
        event_id, cur_profile(cfg), session_cfg.get('id', ''), message, session_cfg, ts,
    )
    meta['usage_event_id'] = event_id
    meta['usage_ts'] = ts
    meta['created_at'] = event['timestamp']
    with USAGE_LOCK:
        ensure_usage_ledger()
        _append_usage_events_locked([event])
    return {'id': event_id, 'ts': ts, 'timestamp': event['timestamp']}

def rename_usage_profile(old, new):
    """方案重命名时原子更新历史账本归属。"""
    with USAGE_LOCK:
        ensure_usage_ledger(reconcile=True)
        events = _read_usage_events_locked()
        changed = 0
        for event in events:
            if safe_name(event.get('profile')) == safe_name(old):
                event['profile'] = safe_name(new)
                changed += 1
        if changed:
            _write_usage_events_locked(events)
            LOG.info('usage profile rename %s -> %s records=%d', old, new, changed)

def reset_usage_ledger():
    """清空全部用量账本并写入重置标记,防止对账把旧记录补回来。"""
    with USAGE_LOCK:
        ensure_usage_ledger(reconcile=True)
        cleared = len(_read_usage_events_locked())
        _write_usage_events_locked([])
        _write_usage_reset_marker_locked(time.time(), cleared)
    return cleared

def _usage_date(value, name):
    if not value:
        return None
    try:
        return dt.date.fromisoformat(str(value)).isoformat()
    except ValueError as exc:
        raise ValueError(f'{name} 必须是 YYYY-MM-DD 日期') from exc

def collect_usage(cfg, profile=None, start_date=None, end_date=None, limit=500):
    """从独立账本按方案和本机日期区段汇总，并返回逐条请求日志(新→旧)，不含消息正文。"""
    selected = profile or cur_profile(cfg)
    selected = '*' if selected in ('*', 'all') else safe_name(selected)
    start_date = _usage_date(start_date, '开始日期')
    end_date = _usage_date(end_date, '结束日期')
    if start_date and end_date and start_date > end_date:
        raise ValueError('开始日期不能晚于结束日期')
    ensure_usage_ledger(reconcile=True)
    with USAGE_LOCK:
        events = _read_usage_events_locked()
    profile_names = {
        safe_name(event.get('profile'))
        for event in events if event.get('profile')
    }
    profile_names.update(_profile_configs())
    filtered = []
    for event in events:
        event_profile = safe_name(event.get('profile'))
        event_date = str(event.get('date') or '')
        if selected != '*' and event_profile != selected:
            continue
        if start_date and event_date < start_date:
            continue
        if end_date and event_date > end_date:
            continue
        filtered.append(event)

    total = _usage_totals()
    logs = []
    for event in filtered:
        usage = event.get('usage') if isinstance(event.get('usage'), dict) else None
        entry = {
            'id': str(event.get('id') or ''),
            'ts': event.get('ts'),
            'timestamp': str(event.get('timestamp') or ''),
            'date': str(event.get('date') or ''),
            'profile': safe_name(event.get('profile')),
            'session': str(event.get('session') or ''),
            'channel': str(event.get('channel') or ''),
            'model': str(event.get('model') or ''),
            'prompt': str(event.get('prompt') or ''),
            'elapsed_ms': event.get('elapsed_ms'),
            'approx_date': bool(event.get('approx_date')),
            'estimated': usage is None,
        }
        total['requests'] += 1
        if event.get('elapsed_ms') is not None:
            total['elapsed_ms'] += _usage_number(event.get('elapsed_ms'))
            total['timed_requests'] += 1
        if usage:
            cache_creation = _usage_field(
                usage, 'cache_creation', 'cache_create', 'cache_write',
            )
            cache_read = _usage_field(
                usage, 'cache_read', 'cache_hit', 'cached',
            )
            entry.update({
                'input_tokens': _usage_number(usage.get('in')),
                'output_tokens': _usage_number(usage.get('out')),
                'thinking_tokens': _usage_number(usage.get('think')),
                'cache_creation_tokens': cache_creation,
                'cache_read_tokens': cache_read,
            })
            total['usage_requests'] += 1
            total['input_tokens'] += entry['input_tokens']
            total['output_tokens'] += entry['output_tokens']
            total['thinking_tokens'] += entry['thinking_tokens']
            if cache_creation is None and cache_read is None:
                total['cache_unknown_requests'] += 1
            else:
                total['cache_creation_tokens'] += _usage_number(cache_creation)
                total['cache_read_tokens'] += _usage_number(cache_read)
                total['cache_known_input_tokens'] += entry['input_tokens']
        else:
            entry['estimated_output_tokens'] = _usage_number(
                event.get('estimated_output_tokens')
            )
            total['estimated_requests'] += 1
            total['cache_unknown_requests'] += 1
            total['estimated_output_tokens'] += entry['estimated_output_tokens']
        if event.get('approx_date'):
            total['approx_date_requests'] += 1
        logs.append(entry)

    def _ts_value(item):
        try:
            return float(item.get('ts') or 0)
        except (TypeError, ValueError):
            return 0.0
    logs.sort(key=_ts_value, reverse=True)
    truncated = max(0, len(logs) - limit)
    if truncated:
        logs = logs[:limit]
    total['known_tokens'] = (total['input_tokens'] + total['output_tokens']
                             + total['thinking_tokens'])
    # 命中率只按返回了缓存字段的请求计算,避免被无缓存信息的请求稀释
    total['cache_hit_rate'] = (
        round(total['cache_read_tokens'] * 100 / total['cache_known_input_tokens'], 1)
        if total['cache_known_input_tokens'] else 0
    )
    total['avg_ms'] = (round(total['elapsed_ms'] / total['timed_requests'])
                       if total['timed_requests'] else None)
    total['replies'] = total['requests']
    total['usage_replies'] = total['usage_requests']
    total['estimated_replies'] = total['estimated_requests']
    total['timed_replies'] = total['timed_requests']
    total['approx_date_replies'] = total['approx_date_requests']
    total['usage_coverage'] = (
        round(total['usage_requests'] * 100 / total['requests'], 1)
        if total['requests'] else 0
    )
    return {
        'profile': selected,
        'profiles': sorted(profile_names, key=str.casefold),
        'start_date': start_date,
        'end_date': end_date,
        'summary': total,
        'events': logs,
        'events_truncated': truncated,
    }

# ---------- 软件更新 ----------

def _in_app_update_supported():
    """源码版可由 Python 更新器原地替换；冻结 EXE 交给安装器/portable 包升级。"""
    return not IS_FROZEN


def _update_unavailable_reason():
    return '当前是 Windows EXE 版，请在 GitHub Release 下载新版安装器或 portable 包升级。'


def _release_asset_name(version):
    """按运行方式选择面向用户展示的资产；只有 Python 版能应用 canonical 源码 ZIP。"""
    prefix = f'rp-arena-v{version}'
    if _in_app_update_supported():
        return f'{prefix}.zip'
    if RUNTIME_DISTRIBUTION == 'windows-portable':
        return f'{prefix}-windows-portable.zip'
    return f'{prefix}-windows-installer.exe'

def _version_tuple(value):
    match = re.fullmatch(
        r'v?(\d+)\.(\d+)\.(\d+)(?:-([0-9A-Za-z-]+(?:\.[0-9A-Za-z-]+)*))?(?:\+[0-9A-Za-z-]+(?:\.[0-9A-Za-z-]+)*)?',
        str(value or '').strip(),
    )
    if not match:
        raise ValueError(f'无法识别版本号 {value!r}')
    major, minor, patch, prerelease = match.groups()
    if prerelease and any(part.isdigit() and len(part) > 1 and part.startswith('0') for part in prerelease.split('.')):
        raise ValueError(f'无法识别版本号 {value!r}')
    prerelease_key = tuple(
        (0, int(part)) if part.isdigit() else (1, part)
        for part in (prerelease.split('.') if prerelease else [])
    )
    # SemVer: 同一主版本的预发布版本低于正式版；build metadata 不影响优先级。
    return int(major), int(minor), int(patch), 0 if prerelease else 1, prerelease_key

def latest_release(include_beta=False):
    """读取公开的 GitHub Release；默认只跟踪正式版，Beta 需由用户显式允许。"""
    try:
        response = requests.get(
            UPDATE_RELEASES_API if include_beta else UPDATE_API,
            headers={
                'Accept': 'application/vnd.github+json',
                'User-Agent': f'RP-Arena/{APP_VERSION}',
            },
            timeout=(5, 20),
        )
        response.raise_for_status()
        data = response.json()
        if include_beta:
            if not isinstance(data, list):
                raise ValueError('GitHub Release 列表格式异常')
            candidates = []
            for release in data:
                if not isinstance(release, dict) or release.get('draft'):
                    continue
                tag = str(release.get('tag_name') or '')
                version = tag[1:] if tag.startswith('v') else tag
                try:
                    candidates.append((_version_tuple(version), release))
                except ValueError:
                    continue
            if not candidates:
                raise ValueError('GitHub 没有可用的正式或 Beta Release')
            data = max(candidates, key=lambda item: item[0])[1]
        elif not isinstance(data, dict):
            raise ValueError('GitHub 最新 Release 格式异常')
    except (requests.RequestException, ValueError) as exc:
        raise RuntimeError(f'无法读取 GitHub Release: {exc}') from exc
    tag = str(data.get('tag_name') or '')
    latest = tag[1:] if tag.startswith('v') else tag
    latest_key = _version_tuple(latest)
    current_key = _version_tuple(APP_VERSION)
    expected_asset = _release_asset_name(latest)
    asset = next(
        (item for item in data.get('assets', []) if item.get('name') == expected_asset),
        None,
    )
    digest = str((asset or {}).get('digest') or '').lower()
    public = {
        'current_version': APP_VERSION,
        'latest_version': latest,
        'channel': 'beta' if include_beta else 'stable',
        'prerelease': bool(data.get('prerelease')) or '-' in latest,
        'available': latest_key > current_key,
        'ahead': current_key > latest_key,
        'release_url': data.get('html_url') or f'https://github.com/{UPDATE_REPO}/releases/tag/{tag}',
        'published_at': data.get('published_at'),
        'notes': str(data.get('body') or '')[:6000],
        'asset_name': (asset or {}).get('name'),
        'asset_size': int((asset or {}).get('size') or 0),
        'can_apply': bool(asset and re.fullmatch(r'sha256:[0-9a-f]{64}', digest)
                          and _in_app_update_supported()),
    }
    if not _in_app_update_supported():
        public['apply_unavailable_reason'] = _update_unavailable_reason()
    public['_asset_url'] = (asset or {}).get('browser_download_url')
    public['_asset_digest'] = digest
    return public

def _public_release(info):
    return {key: value for key, value in info.items() if not key.startswith('_')}

def _file_sha256(path):
    digest = hashlib.sha256()
    with open(path, 'rb') as handle:
        for chunk in iter(lambda: handle.read(1024 * 1024), b''):
            digest.update(chunk)
    return digest.hexdigest()

def download_update(info):
    if not info['available']:
        raise RuntimeError('当前已经是最新版本')
    if not info['can_apply']:
        raise RuntimeError('Release 缺少安装 ZIP 或 SHA256 摘要,不能安全更新')
    if info['asset_size'] <= 0 or info['asset_size'] > UPDATE_MAX_BYTES:
        raise RuntimeError('Release ZIP 体积异常')
    os.makedirs(UPDATE_DIR, exist_ok=True)
    final_path = os.path.join(UPDATE_DIR, info['asset_name'])
    expected = info['_asset_digest'].split(':', 1)[1]
    if os.path.isfile(final_path) and _file_sha256(final_path) == expected:
        return final_path
    part_path = final_path + f'.{os.getpid()}.part'
    try:
        digest = hashlib.sha256()
        size = 0
        with requests.get(
            info['_asset_url'],
            headers={'User-Agent': f'RP-Arena/{APP_VERSION}'},
            stream=True,
            timeout=(10, 60),
        ) as response:
            response.raise_for_status()
            declared = int(response.headers.get('Content-Length') or 0)
            if declared and declared > UPDATE_MAX_BYTES:
                raise RuntimeError('Release ZIP 体积超过安全上限')
            with open(part_path, 'wb') as handle:
                for chunk in response.iter_content(1024 * 1024):
                    if not chunk:
                        continue
                    size += len(chunk)
                    if size > UPDATE_MAX_BYTES:
                        raise RuntimeError('Release ZIP 体积超过安全上限')
                    handle.write(chunk)
                    digest.update(chunk)
        if size != info['asset_size']:
            raise RuntimeError(f'Release ZIP 大小不一致: 应为 {info["asset_size"]},实际 {size}')
        actual = digest.hexdigest()
        if actual != expected:
            raise RuntimeError(f'Release ZIP SHA256 校验失败: 应为 {expected},实际 {actual}')
        os.replace(part_path, final_path)
        return final_path
    finally:
        if os.path.exists(part_path):
            os.remove(part_path)

def spawn_updater(archive_path, info):
    cfg = load_cfg()
    port = RUNTIME_PORT if RUNTIME_PORT is not None else int(cfg.get('port', 7860))
    # 按解析后的绝对路径与运行期覆盖重建启动参数,保证更新重启后回到同一隔离实例
    server_args = ['--config', os.path.abspath(CFG_PATH)]
    if RUNTIME_PORT is not None:
        server_args += ['--port', str(RUNTIME_PORT)]
    if RUNTIME_HOST:
        server_args += ['--host', RUNTIME_HOST]
    command = [
        sys.executable,
        os.path.join(HERE, 'updater.py'),
        '--root', HERE,
        '--archive', archive_path,
        '--version', info['latest_version'],
        '--parent-pid', str(os.getpid()),
        '--port', str(port),
        '--server-args-json', json.dumps(server_args, ensure_ascii=False),
    ]
    env = dict(os.environ)
    env['PYTHONUNBUFFERED'] = '1'
    kwargs = {'cwd': HERE, 'env': env, 'close_fds': True}
    if os.name == 'nt':
        kwargs['creationflags'] = (
            getattr(subprocess, 'CREATE_NEW_CONSOLE', 0)
            | getattr(subprocess, 'CREATE_NEW_PROCESS_GROUP', 0)
        )
    else:
        os.makedirs(UPDATE_DIR, exist_ok=True)
        update_log = open(os.path.join(UPDATE_DIR, 'updater-console.log'), 'a', encoding='utf-8')
        kwargs.update({
            'start_new_session': True,
            'stdout': update_log,
            'stderr': subprocess.STDOUT,
        })
    try:
        process = subprocess.Popen(command, **kwargs)
    finally:
        if os.name != 'nt':
            update_log.close()
    return process

def _exit_for_update():
    time.sleep(1.2)
    for handler in LOG.handlers:
        try:
            handler.flush()
        except Exception:
            pass
    os._exit(0)

# ---------- API ----------

def _json_body():
    data = request.get_json(silent=True)
    return data if isinstance(data, dict) else {}

def _validate_config(cfg):
    """最小结构校验:挡住会推迟到发送时才炸的坏配置。

    刻意不校验引用完整性——删渠道后带悬空引用的卡片必须仍能保存,
    发送侧对悬空引用已有清晰报错并允许在卡片上重新选择。
    """
    for key in ('channels', 'prompts', 'sessions'):
        if key not in cfg:
            return f'缺少 {key}'
        items = cfg[key]
        if not isinstance(items, list):
            return f'{key} 必须是列表'
        seen = set()
        for item in items:
            if not isinstance(item, dict):
                return f'{key} 的成员必须是对象'
            iid = item.get('id')
            if not isinstance(iid, (str, int)) or str(iid).strip() == '':
                return f'{key} 的成员缺少 id'
            if str(iid) in seen:
                return f'{key} 存在重复 id: {iid}'
            seen.add(str(iid))
    for channel in cfg['channels']:
        try:
            validate_channel(channel, RESOURCE_ROOT)
        except CatalogError as exc:
            return str(exc)
    for session in cfg['sessions']:
        params = session.get('params')
        if params is not None and not isinstance(params, dict):
            return f"会话 {session['id']} 的 params 必须是对象"
        try:
            validate_extra_headers(
                (params or {}).get('extra_headers'),
                f"session.{session['id']}.params.extra_headers",
            )
            validate_extra_body(
                (params or {}).get('extra_body'),
                f"session.{session['id']}.params.extra_body",
            )
        except CatalogError as exc:
            return str(exc)
    return None

@app.get('/api/config')
def api_config_get():
    cfg = load_cfg()
    cfg['log_level'] = normalize_log_level(cfg.get('log_level'))
    cfg['rev'] = _config_rev(cfg)
    return jsonify(cfg)

@app.post('/api/config')
def api_config_set():
    cfg = request.get_json(silent=True)
    if not isinstance(cfg, dict):
        return jsonify({'ok': False, 'error': '配置必须是 JSON 对象'}), 400
    error = _validate_config(cfg)
    if error:
        return jsonify({'ok': False, 'error': error}), 400
    cfg['log_level'] = normalize_log_level(cfg.get('log_level'))
    with CFG_LOCK:
        # 乐观并发:客户端带上它读到的 rev,过期则拒绝,防止多标签页互相覆盖。
        # 不带 rev 的旧客户端按原语义直接覆盖。
        try:
            current_rev = _config_rev(load_cfg())
        except (OSError, json.JSONDecodeError):
            current_rev = 0
        try:
            incoming_rev = int(cfg.get('rev'))
        except (TypeError, ValueError):
            incoming_rev = None   # 旧客户端或异常值:退回直接覆盖语义
        if incoming_rev is not None and incoming_rev != current_rev:
            return jsonify({'ok': False,
                            'error': '配置已被其他页面修改,已重新加载,请重试'}), 409
        _save_cfg_locked(cfg)
    level = apply_log_level(cfg['log_level'])
    LOG.debug('config saved profile=%s channels=%d prompts=%d sessions=%d log_level=%s rev=%d',
              cur_profile(cfg), len(cfg['channels']), len(cfg['prompts']),
              len(cfg['sessions']), level, cfg['rev'])
    return jsonify({'ok': True, 'log_level': level, 'rev': cfg['rev']})

def _storage_info():
    selected = _runtime_storage()
    return {
        'current_root': HERE,
        'selected_root': selected.writable_root,
        'default_root': selected.default_root,
        'distribution': RUNTIME_DISTRIBUTION,
        'is_custom': selected.is_custom,
        'can_choose_directory': os.name == 'nt',
        'migration_pending': STORAGE_MIGRATION_PENDING,
    }


def _uses_default_config_path():
    return os.path.normcase(os.path.realpath(CFG_PATH)) == os.path.normcase(
        os.path.realpath(os.path.join(DATA_DIR, 'config.json'))
    )


def _choose_storage_directory(initial):
    """桌面版的原生目录选择器；无 Tk 时前端仍可手动输入绝对路径。"""
    if os.name != 'nt':
        raise StorageLocationError('当前系统请手动输入本地数据目录的绝对路径')
    try:
        import tkinter as tk
        from tkinter import filedialog
        with STORAGE_PICKER_LOCK:
            root = tk.Tk()
            root.withdraw()
            root.attributes('-topmost', True)
            try:
                root.update()
                return filedialog.askdirectory(
                    parent=root,
                    initialdir=initial if os.path.isdir(initial) else None,
                    title='选择 RP Arena 本地数据目录',
                    mustexist=False,
                )
            finally:
                root.destroy()
    except StorageLocationError:
        raise
    except Exception as exc:
        raise StorageLocationError(f'无法打开文件夹选择器，请手动输入路径: {exc}') from exc


@app.get('/api/storage')
def api_storage_get():
    return jsonify({'ok': True, **_storage_info()})


@app.post('/api/storage/choose-directory')
def api_storage_choose_directory():
    if request.headers.get('X-RP-Arena-Storage') != '1':
        return jsonify({'ok': False, 'error': '缺少本地数据目录确认标头'}), 403
    try:
        path = _choose_storage_directory(HERE)
        return jsonify({'ok': True, 'path': path})
    except StorageLocationError as exc:
        return jsonify({'ok': False, 'error': str(exc)}), 400


@app.post('/api/storage/move')
def api_storage_move():
    global STORAGE_MIGRATION_PENDING
    if request.headers.get('X-RP-Arena-Storage') != '1':
        return jsonify({'ok': False, 'error': '缺少本地数据迁移确认标头'}), 403
    data = request.get_json(silent=True)
    target = data.get('path') if isinstance(data, dict) else None
    with STORAGE_LOCK:
        if STORAGE_MIGRATION_PENDING:
            return jsonify({'ok': False, 'error': '本地数据已迁移，请先重启 RP Arena'}), 409
        if STORAGE_ACTIVE_WRITES:
            return jsonify({'ok': False, 'error': '请等待所有写入请求完成后再迁移本地数据'}), 409
        if UPDATE_BUSY:
            return jsonify({'ok': False, 'error': '软件更新正在进行，暂时不能迁移本地数据'}), 409
        if any(lock.locked() for lock in LOCKS.values()):
            return jsonify({'ok': False, 'error': '请等待所有模型回复完成后再迁移本地数据'}), 409
        if not _uses_default_config_path():
            return jsonify({
                'ok': False,
                'error': '当前通过 --config 使用了自定义配置文件，不能从设置页迁移数据目录',
            }), 409
        # 复制前就冻结新的写请求,把“已复制的文件又被并发写入旧根”的窗口
        # 收窄到守卫与处理函数之间;任何失败路径都要解冻,避免误锁死服务。
        STORAGE_MIGRATION_PENDING = True
        try:
            # 先把 UI 中尚未点总保存按钮的配置落盘，再复制整套用户存储。
            with CFG_LOCK:
                _save_cfg_locked(load_cfg())
            result = prepare_storage_move(RUNTIME_STORAGE, target)
        except (StorageLocationError, OSError, json.JSONDecodeError) as exc:
            STORAGE_MIGRATION_PENDING = False
            LOG.warning('storage move failed target=%r error=%s', target, exc)
            return jsonify({'ok': False, 'error': str(exc)}), 400
        STORAGE_MIGRATION_PENDING = result.restart_required
    LOG.info('storage move prepared current=%s target=%s copied=%s restart=%s',
             HERE, result.writable_root, ','.join(result.copied), result.restart_required)
    return jsonify({
        'ok': True,
        **_storage_info(),
        'copied': list(result.copied),
        'restart_required': result.restart_required,
    })


@app.get('/api/usage')
def api_usage():
    try:
        result = collect_usage(
            load_cfg(),
            request.args.get('profile'),
            request.args.get('start'),
            request.args.get('end'),
        )
    except ValueError as exc:
        return jsonify({'ok': False, 'error': str(exc)}), 400
    LOG.debug('usage profile=%s replies=%d coverage=%s%%',
              result['profile'], result['summary']['replies'],
              result['summary']['usage_coverage'])
    return jsonify(result)

@app.post('/api/usage/reset')
def api_usage_reset():
    # 跨站表单和 no-cors fetch 带不了 application/json,以此挡掉对破坏性端点的 CSRF
    if not request.is_json:
        return jsonify({'ok': False, 'error': '需要 JSON 请求体'}), 403
    cleared = reset_usage_ledger()
    LOG.info('usage ledger reset cleared=%d', cleared)
    return jsonify({'ok': True, 'cleared': cleared})

@app.get('/api/about')
def api_about():
    cfg = load_cfg()
    return jsonify({
        'name': 'RP Arena',
        'version': APP_VERSION,
        'python': sys.version.split()[0],
        'distribution': RUNTIME_DISTRIBUTION,
        'profile': cur_profile(cfg),
        'log_level': logging.getLevelName(LOG.level),
        'local_only': True,
        'telemetry': False,
        'license': 'AGPL-3.0-only',
        'license_url': 'https://github.com/YatsukiRenka/rp-arena/blob/main/LICENSE',
        'copyright': 'Copyright (C) 2026 Yatsuki Renka',
        'repository': 'https://github.com/YatsukiRenka/rp-arena',
    })


@app.get('/api/catalog')
def api_catalog():
    try:
        return jsonify(public_catalog(RESOURCE_ROOT))
    except CatalogError as exc:
        return jsonify({'ok': False, 'error': str(exc)}), 500


@app.get('/api/catalog/model')
def api_catalog_model():
    channel_id, model = request.args.get('channel'), request.args.get('model')
    if not channel_id or not model:
        return jsonify({'ok': False, 'error': '缺少 channel 或 model'}), 400
    try:
        channel = by_id(load_cfg()['channels'], channel_id)
        resolved = resolve_request_options(channel, model, {}, RESOURCE_ROOT)
    except KeyError:
        return jsonify({'ok': False, 'error': f'渠道 {channel_id} 不存在'}), 404
    except CatalogError as exc:
        return jsonify({'ok': False, 'error': str(exc)}), 400
    return jsonify({
        'ok': True, 'type': resolved['type'], 'semantics': resolved['semantics'],
        'model': resolved['model'], 'defaults': resolved['params'],
    })


@app.get('/api/update/check')
def api_update_check():
    with UPDATE_LOCK:
        if UPDATE_BUSY:
            return jsonify({'ok': False, 'error': '更新已经在进行中'}), 409
    try:
        include_beta = request.args.get('beta') == '1'
        info = latest_release(include_beta)
        LOG.info('update check current=%s latest=%s channel=%s available=%s',
                 APP_VERSION, info['latest_version'], info['channel'], info['available'])
        return jsonify({'ok': True, **_public_release(info)})
    except Exception as exc:
        LOG.warning('update check failed: %s', exc)
        return jsonify({'ok': False, 'error': str(exc)}), 502

@app.post('/api/update/apply')
def api_update_apply():
    global UPDATE_BUSY
    if request.headers.get('X-RP-Arena-Update') != '1':
        return jsonify({'ok': False, 'error': '缺少本机更新确认标头'}), 403
    if not _in_app_update_supported():
        return jsonify({'ok': False, 'error': _update_unavailable_reason()}), 409
    with UPDATE_LOCK:
        if UPDATE_BUSY:
            return jsonify({'ok': False, 'error': '更新已经在进行中'}), 409
        UPDATE_BUSY = True
    try:
        include_beta = request.args.get('beta') == '1'
        info = latest_release(include_beta)
        archive_path = download_update(info)
        process = spawn_updater(archive_path, info)
        LOG.info('update prepared target=%s channel=%s updater_pid=%s asset=%s',
                 info['latest_version'], info['channel'], process.pid, info['asset_name'])
        threading.Thread(target=_exit_for_update, daemon=True).start()
        return jsonify({
            'ok': True,
            'latest_version': info['latest_version'],
            'message': '更新包已校验,服务即将重启',
        })
    except Exception as exc:
        with UPDATE_LOCK:
            UPDATE_BUSY = False
        LOG.exception('update apply failed')
        return jsonify({'ok': False, 'error': str(exc)}), 502

@app.get('/api/profiles')
def api_profiles():
    cur = cur_profile()
    files = os.listdir(PROF_DIR) if os.path.isdir(PROF_DIR) else []
    names = sorted(f[:-5] for f in files if f.endswith('.json'))
    if cur not in names:
        names.insert(0, cur)
    return jsonify({'current': cur, 'list': names})

@app.get('/api/profiles/export')
def api_profiles_export():
    """导出指定方案的快照 JSON;当前方案先落盘,保证导出的是最新配置。"""
    name = safe_name(request.args.get('name'))
    cfg = load_cfg()
    if name == cur_profile(cfg):
        snapshot(cfg)
    p = prof_path(name)
    if not os.path.exists(p):
        return jsonify({'ok': False, 'error': f'方案 {name} 不存在'}), 404
    with open(p, encoding='utf-8') as handle:
        return jsonify({'ok': True, 'name': name, 'content': handle.read()})

@app.post('/api/profiles')
def api_profiles_act():
    with PROFILE_LOCK:
        with CFG_LOCK:
            return _api_profiles_act_locked(_json_body())


def _api_profiles_act_locked(d):
    act, name = d.get('action'), safe_name(d.get('name'))
    cfg = load_cfg()
    cur = cur_profile(cfg)
    if act == 'save':      # 当前配置另存为 name 并切换过去
        cfg['profile'] = name
        _save_cfg_locked(cfg)
        snapshot(cfg)
        LOG.info(f'profile save-as {name}')
        return jsonify({'ok': True})
    if act == 'new':       # 新建:沿用渠道,清空提示词与卡片
        snapshot(cfg)
        new = {'profile': name, 'port': cfg.get('port', 7860), 'ui': cfg.get('ui', {}),
               'log_level': normalize_log_level(cfg.get('log_level')),
               'channels': cfg.get('channels', []), 'prompts': [], 'sessions': []}
        _save_cfg_locked(new)
        apply_log_level(new['log_level'])
        snapshot(new)
        LOG.info(f'profile new {name}')
        return jsonify({'ok': True})
    if act == 'load':
        if name == cur:
            return jsonify({'ok': True})
        p = prof_path(name)
        if not os.path.exists(p):
            return jsonify({'ok': False, 'error': f'方案 {name} 不存在'})
        snapshot(cfg)  # 切走前自动保存当前方案
        with open(p, encoding='utf-8') as handle:
            new = json.load(handle)
        new['profile'] = name
        new['log_level'] = normalize_log_level(new.get('log_level'))
        _save_cfg_locked(new)
        apply_log_level(new['log_level'])
        LOG.info(f'profile load {name}')
        return jsonify({'ok': True})
    if act == 'import':   # 导入完整方案 JSON 为新快照;不覆盖当前使用中的方案
        data = d.get('data')
        if (not isinstance(data, dict)
                or not any(key in data for key in ('channels', 'prompts', 'sessions'))):
            return jsonify({'ok': False, 'error': '不是 RP Arena 配置方案文件'})
        if name == cur:
            return jsonify({'ok': False, 'error': '不能覆盖当前使用中的方案,请换个名字'})
        data['profile'] = name
        for key in ('channels', 'prompts', 'sessions'):
            data.setdefault(key, [])
        error = _validate_config(data)  # 与 /api/config 同一校验,坏方案在导入时报错而不是加载后炸
        if error:
            return jsonify({'ok': False, 'error': f'方案文件无效: {error}'})
        _atomic_write_json(prof_path(name), data)
        LOG.info(f'profile import {name}')
        return jsonify({'ok': True})
    if act == 'del':
        if name == cur:
            return jsonify({'ok': False, 'error': '不能删除当前使用中的方案,先切换到其他方案'})
        p = prof_path(name)
        if os.path.exists(p):
            os.remove(p)
        LOG.info(f'profile del {name}(state/{name}/ 会话历史保留,如需请手动清理)')
        return jsonify({'ok': True})
    if act == 'rename':    # old -> name,配置快照与会话历史目录一并迁移
        old = safe_name(d.get('old'))
        if old != cur and not os.path.exists(prof_path(old)):
            return jsonify({'ok': False, 'error': f'方案 {old} 不存在'})
        if name == old:
            return jsonify({'ok': True})
        if ACTIVE_SEND_PROFILES.get(old):
            return jsonify({'ok': False, 'error': f'方案 {old} 正在生成回复，暂时不能重命名'}), 409
        if name == cur or os.path.exists(prof_path(name)):
            return jsonify({'ok': False, 'error': f'方案 {name} 已存在'})
        sd_old, sd_new = os.path.join(STATE_DIR, old), os.path.join(STATE_DIR, name)
        if os.path.exists(sd_new):
            return jsonify({
                'ok': False,
                'error': f'方案 {name} 仍有保留的会话历史，不能用作重命名目标',
            }), 409
        if os.path.exists(prof_path(old)):
            with open(prof_path(old), encoding='utf-8') as handle:
                pc = json.load(handle)
        else:
            pc = dict(cfg)
        pc['profile'] = name
        old_profile_path = prof_path(old)
        new_profile_path = prof_path(name)
        old_snapshot_exists = os.path.exists(old_profile_path)
        original_cfg = dict(cfg)
        new_snapshot_written = False
        state_moved = False
        config_changed = False
        usage_needs_change = False
        usage_written = False
        with USAGE_LOCK:
            ensure_usage_ledger(reconcile=True)
            original_usage = _read_usage_events_locked()
            renamed_usage = [dict(event) for event in original_usage]
            for event in renamed_usage:
                if safe_name(event.get('profile')) == old:
                    event['profile'] = name
                    usage_needs_change = True
            try:
                # 旧快照最后才删除；此前任一步失败都能从仍存在的旧方案回滚。
                _atomic_write_json(new_profile_path, pc)
                new_snapshot_written = True
                if os.path.isdir(sd_old):
                    os.replace(sd_old, sd_new)
                    state_moved = True
                if old == cur:
                    renamed_cfg = dict(cfg)
                    renamed_cfg['profile'] = name
                    _save_cfg_locked(renamed_cfg)
                    config_changed = True
                if usage_needs_change:
                    _write_usage_events_locked(renamed_usage)
                    usage_written = True
                if old_snapshot_exists:
                    os.remove(old_profile_path)
            except Exception as rename_error:
                rollback_errors = []

                def rollback(label, action):
                    try:
                        action()
                    except Exception as rollback_error:
                        rollback_errors.append(f'{label}: {rollback_error}')

                if usage_written:
                    rollback('usage', lambda: _write_usage_events_locked(original_usage))
                if config_changed:
                    rollback('config', lambda: _save_cfg_locked(dict(original_cfg)))
                if state_moved:
                    rollback('state', lambda: os.replace(sd_new, sd_old))
                if new_snapshot_written:
                    rollback(
                        'profile',
                        lambda: os.remove(new_profile_path)
                        if os.path.exists(new_profile_path) else None,
                    )
                if rollback_errors:
                    LOG.critical(
                        'profile rename rollback incomplete old=%s new=%s errors=%s',
                        old, name, ' | '.join(rollback_errors),
                    )
                LOG.exception('profile rename failed old=%s new=%s', old, name)
                message = f'方案重命名失败，已回滚: {str(rename_error)[:200]}'
                if rollback_errors:
                    message = f'方案重命名失败且回滚不完整，请先备份数据并重启: {str(rename_error)[:160]}'
                return jsonify({'ok': False, 'error': message}), 500
        LOG.info(f'profile rename {old} -> {name}')
        return jsonify({'ok': True})
    return jsonify({'ok': False, 'error': 'unknown action'})

@app.get('/api/models')
def api_models():
    channel = request.args.get('channel')
    if not channel:
        return jsonify({'error': '缺少 channel 参数'}), 400
    cfg = load_cfg()
    try:
        ch = by_id(cfg['channels'], channel)
    except KeyError:
        return jsonify({'error': f'渠道 {channel} 不存在'}), 404
    return jsonify(list_models(ch))

@app.post('/api/test_model')
def api_test_model():
    d = _json_body()
    channel, model = d.get('channel'), d.get('model')
    if not channel or not model:
        return jsonify({'ok': False, 'error': '缺少 channel 或 model'}), 400
    cfg = load_cfg()
    try:
        ch = by_id(cfg['channels'], channel)
    except KeyError:
        return jsonify({'ok': False, 'error': f'渠道 {channel} 不存在'}), 404
    t0 = time.time()
    try:
        it = call_channel(
            ch, model, {'max_tokens': 256}, 'You are a test.',
            [{'role': 'user', 'content': 'ping,回复pong即可'}], False,
        )
        text = strip_think(''.join(c for c in it if isinstance(c, str)))
        latency = round(time.time() - t0, 1)
        LOG.info(f"test_model ch={channel} model={model} ok={bool(text)} {latency}s reply={text[:60]!r}")
        if not text:
            return jsonify({'ok': False, 'error': f'空回复({latency}s,token 可能全被思考消耗)'})
        return jsonify({'ok': True, 'latency': latency, 'reply': text[:60]})
    except Exception as e:
        LOG.warning(f"test_model ch={channel} model={model} err={str(e)[:300]}")
        return jsonify({'ok': False, 'error': str(e)[:300]})

@app.post('/api/preview')
def api_preview():
    """预览提示词档案拼装结果。接收未保存的档案对象;sample 模拟最近消息用于世界书触发。"""
    d = _json_body()
    pr = d.get('prompt', {})
    sample = d.get('sample', '')
    msgs = [{'role': 'user', 'content': sample}] if sample else []
    try:
        system = build_system(pr, msgs)
        return jsonify({'ok': True, 'system': system, 'chars': len(system)})
    except Exception as e:
        return jsonify({'ok': False, 'error': str(e)[:300]})

_WRITE_DENIED_TOP = {'data', '.git', '.updates', 'node_modules'}

def _managed_manifest_names():
    """update_manifest.json 声明的受管文件原始清单;解析失败或格式非法返回空列表。"""
    try:
        with open(os.path.join(RESOURCE_ROOT, 'update_manifest.json'), encoding='utf-8') as handle:
            managed = json.load(handle).get('managed_files')
    except (OSError, ValueError, AttributeError):
        managed = None
    if not isinstance(managed, list):
        return []
    return [item for item in managed if isinstance(item, str)]


def _managed_program_files():
    """受管文件的绝对真实路径集合;文件端点不得覆盖它们。"""
    return {os.path.realpath(os.path.join(RESOURCE_ROOT, item))
            for item in _managed_manifest_names()}


def _managed_program_relative_files():
    """受管文件的规范化相对路径;EXE 的用户目录同样拒绝这些保留名称。"""
    return {os.path.normcase(os.path.normpath(item))
            for item in _managed_manifest_names()}

def _writable_path(rel):
    """文件写入端点的路径校验:只写可写目录,且不碰运行数据与程序自带文件。"""
    target = _scoped_child(HERE, rel)
    root = os.path.realpath(HERE)
    if not target or target == root:
        return None, 'path out of scope'
    relative = os.path.normcase(os.path.normpath(os.path.relpath(target, root)))
    top = relative.split(os.sep)[0].lower()
    if top in _WRITE_DENIED_TOP:
        return None, f'不允许写入 {top}/ 目录'
    if target in _managed_program_files() or relative in _managed_program_relative_files():
        return None, '不允许覆盖程序自带文件,请复制到 assets/ 等目录后再引用'
    return target, None

@app.get('/api/file')
def api_file_get():
    p = _scoped_path(request.args.get('path'))
    if not p:
        return jsonify({'ok': False, 'error': 'path out of scope'}), 400
    if not os.path.exists(p):
        return jsonify({'ok': True, 'content': ''})
    with open(p, encoding='utf-8') as handle:
        return jsonify({'ok': True, 'content': handle.read()})

@app.post('/api/file')
def api_file_put():
    d = _json_body()
    p, deny = _writable_path(d.get('path'))
    if not p:
        return jsonify({'ok': False, 'error': deny}), 400
    content = d.get('content')
    if not isinstance(content, str):
        return jsonify({'ok': False, 'error': 'content 必须是字符串'}), 400
    _atomic_write(p, lambda handle: handle.write(content))
    return jsonify({'ok': True})

@app.get('/api/sessions')
def api_sessions():
    cfg = load_cfg()
    profile = cur_profile(cfg)
    out = []
    for s in cfg['sessions']:
        st = load_state(s['id'], profile)
        out.append({**s, 'messages': st['messages']})
    return jsonify(out)

@app.get('/api/sessions/<path:sid>')
def api_session(sid):
    """只恢复指定卡片，避免单卡操作重新读取并传输全部会话历史。"""
    with PROFILE_LOCK:
        cfg = load_cfg()
        try:
            session = by_id(cfg['sessions'], sid)
        except KeyError:
            return jsonify({'ok': False, 'error': '会话不存在'}), 404
        profile = cur_profile(cfg)
        state = load_state(session['id'], profile)
    return jsonify({**session, 'messages': state['messages']})

@app.post('/api/send')
def api_send():
    d = _json_body()
    sid = d.get('id')
    text = str(d.get('text') or '').strip()
    if not sid:
        return jsonify({'ok': False, 'error': '缺少会话 id'}), 400

    def ev(obj):
        return 'data: ' + json.dumps(obj, ensure_ascii=False) + '\n\n'

    with PROFILE_LOCK:
        try:
            cfg = load_cfg()
            s = by_id(cfg['sessions'], sid)
            ch = by_id(cfg['channels'], s['channel'])
            pr = by_id(cfg['prompts'], s['prompt'])
        except KeyError as e:  # 渠道/提示词被改名或删除后,卡片引用悬空
            LOG.error(f'send sid={sid} 配置引用失效: {e}')
            return Response(ev({'t': 'e', 'error': f'配置引用失效:找不到 {e},请在卡片上重新选择渠道/提示词'}),
                            mimetype='text/event-stream')
        params = s.get('params', {})
        stream = params.get('stream', True)
        try:
            resolved_params = _request_params(ch, s['model'], params)
            caller = caller_for(ch)
        except (CatalogError, ValueError) as exc:
            LOG.error('send sid=%s 渠道/模型配置无效: %s', sid, exc)
            return Response(
                ev({'t': 'e', 'error': f'渠道/模型配置无效: {str(exc)[:200]}'}),
                mimetype='text/event-stream',
            )
        profile = cur_profile(cfg)   # 固定到发起时的方案:流式期间切换方案不得改写别的方案历史
        release_profile_send = _begin_profile_send(profile)

    def generate():
        if not text:
            yield ev({'t': 'e', 'error': 'empty input'})
            return
        lock = LOCKS.setdefault(sid, threading.Lock())
        with lock:
            t0 = time.time()
            LOG.info(f"send sid={sid} ch={s['channel']} model={s['model']} prompt={s['prompt']} "
                     f"stream={stream} in={len(text)}ch profile={profile}")
            st = load_state(sid, profile)
            msgs = st['messages'] + [{'role': 'user', 'content': text}]
            try:
                system = build_system(pr, msgs)
            except Exception as e:  # 档案指向的文件缺失/越界/JSON 损坏,以错误事件返回而不是中断流
                LOG.error(f'send sid={sid} 提示词组装失败: {str(e)[:200]}')
                yield ev({'t': 'e', 'error': f'提示词组装失败: {str(e)[:200]}'})
                return
            api_msgs = [{'role': m['role'], 'content': m['content']} for m in msgs]  # 去掉 meta 等私有字段再外发
            acc, err, usage, first_ms = '', None, None, None
            for attempt in range(3):
                try:
                    acc, emitted = '', 0
                    for chunk in caller(
                        ch, s['model'], resolved_params, system, api_msgs, stream,
                    ):
                        if isinstance(chunk, dict):  # 调用器末尾透传的 usage 统计
                            usage = chunk.get('usage') or usage
                            continue
                        if first_ms is None:
                            first_ms = round((time.time() - t0) * 1000)
                        acc += chunk
                        # 只外显过滤思考块后的增量,泄漏的 <think> 内容不再闪现在流式界面上
                        visible = visible_stream_text(acc)
                        if len(visible) > emitted:
                            yield ev({'t': 'd', 'text': visible[emitted:]})
                            emitted = len(visible)
                    err = None
                    break
                except Exception as e:
                    err = str(e)[:300]
                    LOG.warning(f'send sid={sid} attempt={attempt + 1} err={err}')
                    # 认证/请求类永久错误(4xx,除限流/超时)重试无意义,直接失败
                    permanent = (
                        isinstance(e, UpstreamTerminalError)
                        or (isinstance(e, UpstreamHTTPError)
                            and 400 <= e.status < 500 and e.status not in (408, 425, 429))
                    )
                    if permanent or attempt == 2:
                        break
                    yield ev({'t': 'retry', 'n': attempt + 1, 'error': err})
                    time.sleep(3 * (attempt + 1))
            acc = strip_think(acc)
            if err or not acc:
                LOG.error(f'send sid={sid} FAILED err={err or "空回复"}')
                yield ev({'t': 'e', 'error': err or '空回复'})
                return
            meta = {'ms': round((time.time() - t0) * 1000), 'first_ms': first_ms}
            if usage:
                meta['usage'] = usage
            try:
                record_usage(cfg, s, meta, acc)
            except Exception:
                # 模型调用已经发生，回复仍需保存；meta 中保留事件 id，后续统计或清除前会补写。
                LOG.exception('usage ledger append failed sid=%s', sid)
            final_message = {'role': 'assistant', 'content': acc, 'meta': meta}
            st['messages'] = msgs + [final_message]
            save_state(sid, st, profile)
            LOG.info(f'send sid={sid} done {round(time.time() - t0, 1)}s out={len(acc)}ch usage={usage}')
            yield ev({'t': 'done', 'message': final_message})

    release_storage_write = _transfer_storage_write()

    def leased_generate():
        try:
            yield from generate()
        finally:
            release_profile_send()
            release_storage_write()

    response = Response(
        leased_generate(),
        mimetype='text/event-stream',
        headers={'Cache-Control': 'no-cache', 'X-Accel-Buffering': 'no'},
    )
    response.call_on_close(release_profile_send)
    response.call_on_close(release_storage_write)
    return response

@app.post('/api/undo')
def api_undo():
    sid = _json_body().get('id')
    if not sid:
        return jsonify({'ok': False, 'error': '缺少会话 id'}), 400
    ensure_usage_ledger(reconcile=True)
    profile = cur_profile()
    with LOCKS.setdefault(sid, threading.Lock()):
        st = load_state(sid, profile)
        while st['messages'] and st['messages'][-1]['role'] == 'assistant':
            st['messages'].pop()
        if st['messages']:
            st['messages'].pop()
        save_state(sid, st, profile)
    return jsonify({'ok': True})

@app.post('/api/reset')
def api_reset():
    sid = _json_body().get('id')
    if not sid:
        return jsonify({'ok': False, 'error': '缺少会话 id'}), 400
    ensure_usage_ledger(reconcile=True)
    profile = cur_profile()
    with LOCKS.setdefault(sid, threading.Lock()):
        save_state(sid, {'messages': []}, profile)
    return jsonify({'ok': True})

def build_review_export(cfg):
    """生成合并评审的 review.md 与 scores.csv 文本,不落盘。"""
    def candidate_label(index):
        """0 -> A, 25 -> Z, 26 -> AA。"""
        label = ''
        n = index + 1
        while n:
            n, rem = divmod(n - 1, 26)
            label = chr(65 + rem) + label
        return label

    def md_cell(value):
        """把配置值安全放进 Markdown 表格单元格。"""
        return str(value or '').replace('|', r'\|').replace('\r', '').replace('\n', '<br>')

    # 同一渠道、同一模型视为一个提示词对照组;每个候选保留完整多轮上下文。
    profile = cur_profile(cfg)
    groups = {}
    for s in cfg['sessions']:
        st = load_state(s['id'], profile)
        messages = st.get('messages', [])
        item = {
            'session': s,
            'messages': messages,
            'rounds': sum(1 for m in messages if m.get('role') == 'user'),
        }
        groups.setdefault((s.get('channel', ''), s.get('model', '')), []).append(item)

    group_list = list(groups.values())
    mapping = []
    with io.StringIO() as f:
        f.write('# RP Arena 合并评审\n\n')
        f.write(f'> 导出时间:{time.strftime("%Y-%m-%d %H:%M:%S")} · '
                f'{len(cfg["sessions"])} 个会话 · {len(group_list)} 个对照组\n\n')
        f.write('## 使用说明\n\n')
        f.write('- 每个 `REVIEW_BLOCK` 是独立评审单元,候选均保留完整多轮对话。\n')
        f.write('- 建议 AI 每次只读取一个评审块;有多个候选时交换候选顺序复评一次。\n')
        f.write('- 候选身份统一放在文末,完成盲评后再展开查看。\n')
        f.write('- 评分建议采用 1–10 分,并在“证据/备注”中引用具体轮次。\n\n')
        f.write('## 对照组索引\n\n')
        f.write('| 对照组 | 候选数 | 最大轮数 | 跳转 |\n')
        f.write('|---|---:|---:|---|\n')
        for gi, items in enumerate(group_list, 1):
            max_rounds = max((item['rounds'] for item in items), default=0)
            f.write(f'| G{gi:02d} | {len(items)} | {max_rounds} | [打开](#group-{gi:02d}) |\n')
        if not group_list:
            f.write('| — | 0 | 0 | — |\n')
        f.write('\n')

        for gi, items in enumerate(group_list, 1):
            gid = f'G{gi:02d}'
            f.write(f'<a id="group-{gi:02d}"></a>\n')
            f.write(f'<!-- REVIEW_BLOCK_START group={gid} -->\n')
            f.write(f'## 对照组 {gid}\n\n')
            for ci, item in enumerate(items):
                label = candidate_label(ci)
                s = item['session']
                mapping.append((gid, label, s, item['rounds']))
                f.write(f'### 候选 {label}\n\n')
                if not item['messages']:
                    f.write('（暂无对话）\n\n')
                    continue
                rnd = 0
                for m in item['messages']:
                    if m.get('role') == 'user':
                        rnd += 1
                        f.write(f'#### R{rnd} 玩家\n\n{m.get("content", "")}\n\n')
                    else:
                        lines = len([line for line in m.get('content', '').splitlines()
                                     if line.strip().startswith('**')])
                        f.write(f'#### R{rnd} AI({lines}行)\n\n{m.get("content", "")}\n\n')
            f.write('### 本组评分\n\n')
            f.write('| 候选 | 人设一致性 | 文风 | 互动感 | 剧情推进 | 长程稳定性 | 总分 | 证据/备注 |\n')
            f.write('|---|---:|---:|---:|---:|---:|---:|---|\n')
            for ci in range(len(items)):
                f.write(f'| {candidate_label(ci)} |  |  |  |  |  |  |  |\n')
            f.write('\n**本组结论:**\n\n')
            f.write('<!-- REVIEW_BLOCK_END -->\n\n')

        f.write('## 总体结论\n\n')
        f.write('| 对照组 | 优胜候选 | 置信度 | 结论/证据 |\n')
        f.write('|---|---|---|---|\n')
        for gi in range(1, len(group_list) + 1):
            f.write(f'| G{gi:02d} |  |  |  |\n')
        if not group_list:
            f.write('| — |  |  |  |\n')
        f.write('\n')

        f.write('<details>\n<summary>身份映射（完成盲评后查看）</summary>\n\n')
        f.write('| 对照组 | 候选 | 会话 | 渠道 | 模型 | 提示词 | 轮数 |\n')
        f.write('|---|---|---|---|---|---|---:|\n')
        for gid, label, s, rounds in mapping:
            f.write(f'| {gid} | {label} | {md_cell(s.get("id"))} | '
                    f'{md_cell(s.get("channel"))} | {md_cell(s.get("model"))} | '
                    f'{md_cell(s.get("prompt"))} | {rounds} |\n')
        f.write('\n</details>\n')
        review_md = f.getvalue()

    # CSV 保留原有列顺序,末尾追加对照组/候选标签,便于表格汇总。
    with io.StringIO(newline='') as f:
        writer = csv.writer(f)
        writer.writerow(['session', 'channel', 'model', 'prompt', 'rounds',
                         'score', 'notes', 'group', 'candidate'])
        for gid, label, s, rounds in mapping:
            writer.writerow([s.get('id', ''), s.get('channel', ''), s.get('model', ''),
                             s.get('prompt', ''), rounds, '', '', gid, label])
        scores_csv = f.getvalue()
    return review_md, scores_csv, len(cfg['sessions']), len(group_list)

@app.get('/api/export')
def api_export():
    """合并评审打包为 zip 直接下载,由浏览器决定保存位置,不再写 exports/ 目录。"""
    cfg = load_cfg()
    review_md, scores_csv, session_count, group_count = build_review_export(cfg)
    buffer = io.BytesIO()
    with zipfile.ZipFile(buffer, 'w', zipfile.ZIP_DEFLATED) as bundle:
        bundle.writestr('review.md', review_md)
        bundle.writestr('scores.csv', scores_csv)
    buffer.seek(0)
    # 时间戳由前端随点击生成:下载器(如 IDM)接管后会重新请求同一 URL,
    # 服务端若每次现生成时间戳,两次响应的文件名就会不一致并触发改名提示
    ts = request.args.get('ts', '')
    if not re.fullmatch(r'\d{8}-\d{6}', ts):
        ts = time.strftime('%Y%m%d-%H%M%S')
    name = f'rp-arena-review-{ts}.zip'
    LOG.info('export sessions=%d groups=%d file=%s', session_count, group_count, name)
    return send_file(buffer, mimetype='application/zip',
                     as_attachment=True, download_name=name)

@app.get('/')
def index():
    return render_template('index.html', app_version=APP_VERSION)

def _parse_cli_args(argv):
    p = argparse.ArgumentParser(prog='rp_arena.py',
                                description='RP Arena —— 多模型角色扮演并行测试台')
    p.add_argument('config', nargs='?', default=None,
                   help='配置文件路径(缺省 data/config.json)')
    p.add_argument('--config', dest='config_opt', default=None,
                   help='配置文件路径,等价于位置参数')
    p.add_argument('--port', type=int, default=None,
                   help='监听端口,覆盖配置中的 port(默认 7860)')
    p.add_argument('--host', default=None,
                   help='监听地址(默认 127.0.0.1)')
    p.add_argument('--no-browser', action='store_true',
                   help='Windows 桌面版不自动打开浏览器(供排错和自动化使用)')
    p.add_argument('--headless', action='store_true',
                   help='Windows 桌面版不显示运行状态窗口(供自动化使用)')
    ns = p.parse_args(argv)
    ns.config = ns.config or ns.config_opt
    return ns

def initialize_runtime(args):
    """初始化 Core 的可写状态并返回监听地址，供 CLI 和 Windows 启动器共用。"""
    global CFG_PATH, RUNTIME_HOST, RUNTIME_PORT, RUNTIME_STORAGE
    if args.config:
        CFG_PATH = args.config if os.path.isabs(args.config) else os.path.abspath(args.config)
    RUNTIME_HOST = args.host
    RUNTIME_PORT = args.port
    ensure_storage_root(RUNTIME_STORAGE)
    migrate_data_layout()   # 先迁移旧布局再建目录,否则新目录存在会跳过迁移
    _ensure_runtime_dirs()
    _setup_file_logging()
    if not os.path.exists(CFG_PATH):
        example = os.path.join(RESOURCE_ROOT, 'config.example.json')
        if os.path.exists(example):
            save_cfg(json.load(open(example, encoding='utf-8')))
            print(f'未找到 {CFG_PATH},已从 config.example.json 复制,请在设置页填入 key')
    cfg = load_cfg()
    cfg['log_level'] = apply_log_level(cfg.get('log_level'))
    migrate_flat_state()
    ensure_usage_ledger(reconcile=True)
    if RUNTIME_STORAGE.pending_cleanup:
        try:
            cleaned = finalize_pending_cleanup(RUNTIME_STORAGE)
            LOG.info('storage migration finalized root=%s cleaned=%s',
                     HERE, ','.join(cleaned))
            RUNTIME_STORAGE = _runtime_storage()
        except StorageLocationError as exc:
            # 新根的配置已经可读，保留旧副本并让下次启动继续尝试清理，而不是阻断用户使用。
            LOG.warning('storage migration cleanup deferred: %s', exc)
    host = RUNTIME_HOST or '127.0.0.1'
    port = RUNTIME_PORT if RUNTIME_PORT is not None else int(cfg.get('port', 7860))
    try:
        _loopback = ipaddress.ip_address(host).is_loopback
    except ValueError:
        _loopback = host == 'localhost'
    if not _loopback:
        print('警告:正在监听非回环地址。本服务没有鉴权,同网段任何客户端都能读取配置'
              '(含 API 密钥)并使用你的渠道;请确认网络可信,或改回默认 127.0.0.1。')
    return host, port


def main(argv=None):
    args = _parse_cli_args(sys.argv[1:] if argv is None else argv)
    host, port = initialize_runtime(args)
    print(f'RP Arena v{APP_VERSION}  http://{host}:{port}  config={CFG_PATH}')
    app.run(host=host, port=port, threaded=True)


if __name__ == '__main__':
    main()
