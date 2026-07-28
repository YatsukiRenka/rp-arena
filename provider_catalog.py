# -*- coding: utf-8 -*-
# SPDX-License-Identifier: AGPL-3.0-only
"""Provider/model catalog and request-option resolution for RP Arena.

The bundled catalog is a generated, attributed snapshot of
smallmain/vscode-unify-chat-provider's MIT-licensed well-known provider/model
data.  This module is RP Arena's deep catalog Module: callers ask for a public
catalog, a resolved provider/model description, or safe request extensions;
they do not need to understand aliases, preset overrides, or merge order.
"""

from __future__ import annotations

from copy import deepcopy
import json
from pathlib import Path
import re
from typing import Any, Iterable, Mapping


CATALOG_RELATIVE_PATH = Path('catalog') / 'unify_chat_catalog.json'

PROVIDER_TYPE_DEFINITIONS = (
    {
        'id': 'openai-responses',
        'label': 'OpenAI Responses',
        'protocol': 'responses',
        'credential': 'api-key',
    },
    {
        'id': 'openai-chat-completion',
        'label': 'OpenAI Chat Completions',
        'protocol': 'chat-completions',
        'credential': 'api-key',
    },
    {
        'id': 'anthropic',
        'label': 'Anthropic Messages',
        'protocol': 'anthropic-messages',
        'credential': 'api-key',
    },
    {
        'id': 'claude-code',
        'label': 'Claude Code',
        'protocol': 'anthropic-messages',
        'credential': 'token',
        'manual_auth': True,
    },
    {
        'id': 'google-ai-studio',
        'label': 'Google AI Studio',
        'protocol': 'gemini-generate-content',
        'credential': 'api-key',
    },
    {
        'id': 'google-vertex-ai',
        'label': 'Google Vertex AI',
        'protocol': 'gemini-generate-content',
        'credential': 'access-token',
        'manual_auth': True,
        'connection_fields': ['project', 'location'],
    },
    {
        'id': 'google-antigravity',
        'label': 'Google Antigravity',
        'protocol': 'google-code-assist',
        'credential': 'access-token',
        'manual_auth': True,
        'connection_fields': ['project'],
    },
    {
        'id': 'google-gemini-cli',
        'label': 'Google Gemini CLI',
        'protocol': 'google-code-assist',
        'credential': 'access-token',
        'manual_auth': True,
        'connection_fields': ['project'],
    },
    {
        'id': 'github-copilot',
        'label': 'GitHub Copilot',
        'protocol': 'copilot',
        'credential': 'copilot-token',
        'manual_auth': True,
        'connection_fields': ['api_format'],
    },
    {
        'id': 'openai-codex',
        'label': 'OpenAI Codex',
        'protocol': 'responses',
        'credential': 'codex-token',
        'manual_auth': True,
        'connection_fields': ['account_id'],
    },
    {
        'id': 'xai-grok-build',
        'label': 'xAI Grok Build',
        'protocol': 'responses',
        'credential': 'oauth-token',
        'manual_auth': True,
    },
    {
        'id': 'ollama',
        'label': 'Ollama',
        'protocol': 'ollama-chat',
        'credential': 'optional',
    },
    {
        'id': 'zed',
        'label': 'Zed',
        'protocol': 'zed-completions',
        'credential': 'zed-token',
        'manual_auth': True,
    },
)

# Existing v2.1.0 configurations continue to round-trip unchanged.  New
# configurations use the upstream provider type names above.
LEGACY_TYPE_ALIASES = {
    'openai': 'openai-responses',
    'gemini': 'google-ai-studio',
    'deepseek': 'openai-chat-completion',
    'glm': 'openai-chat-completion',
    'openai-compatible': 'openai-chat-completion',
}
LEGACY_PROVIDER_KEYS = {
    'openai': 'open-ai',
    'anthropic': 'anthropic',
    'gemini': 'google-ai-studio',
    'deepseek': 'deepseek',
    'glm': 'z-ai',
}

SUPPORTED_CHANNEL_TYPES = frozenset(
    {item['id'] for item in PROVIDER_TYPE_DEFINITIONS}
    | set(LEGACY_TYPE_ALIASES)
)

RESERVED_BODY_KEYS = frozenset({
    'model',
    'messages',
    'input',
    'instructions',
    'system',
    'system_instruction',
    'systemInstruction',
    'contents',
    'tools',
    'tool_choice',
    'request',
    'requestType',
    'provider_request',
    'thread_id',
    'prompt_id',
    'project',
    'stream',
    'store',
})
RESERVED_HEADER_KEYS = frozenset({
    'authorization',
    'proxy-authorization',
    'x-api-key',
    'x-goog-api-key',
    'cookie',
    'host',
    'content-length',
    'content-type',
    'connection',
    'keep-alive',
    'proxy-authenticate',
    'te',
    'trailer',
    'transfer-encoding',
    'upgrade',
})
MAX_EXTRA_HEADERS = 32
MAX_EXTRA_HEADER_BYTES = 16 * 1024
MAX_EXTRA_BODY_BYTES = 64 * 1024
MAX_EXTRA_BODY_DEPTH = 8


class CatalogError(ValueError):
    """Invalid catalog reference or unsafe request extension."""


_catalog_cache: dict[str, Any] | None = None
_catalog_root: Path | None = None
_provider_index: dict[str, dict[str, Any]] = {}
_model_index: dict[str, dict[str, Any]] = {}
_model_alias_index: dict[str, dict[str, Any]] = {}


def _normal_id(value: Any) -> str:
    return str(value or '').strip().lower()


def load_catalog(resource_root: str | Path | None = None) -> dict[str, Any]:
    """Load and index the immutable generated catalog once per resource root."""
    global _catalog_cache, _catalog_root, _provider_index, _model_index
    global _model_alias_index

    root = Path(resource_root) if resource_root is not None else Path(__file__).resolve().parent
    root = root.resolve()
    if _catalog_cache is not None and _catalog_root == root:
        return _catalog_cache

    path = root / CATALOG_RELATIVE_PATH
    try:
        with path.open(encoding='utf-8') as handle:
            catalog = json.load(handle)
    except (OSError, json.JSONDecodeError) as exc:
        raise CatalogError(f'无法读取渠道目录: {path}: {exc}') from exc

    counts = catalog.get('counts') or {}
    providers = catalog.get('providers')
    models = catalog.get('models')
    if not isinstance(providers, list) or not isinstance(models, list):
        raise CatalogError('渠道目录缺少 providers/models 列表')
    if counts.get('providers') != len(providers) or counts.get('models') != len(models):
        raise CatalogError('渠道目录数量校验失败')

    _provider_index = {
        _normal_id(provider.get('key')): provider
        for provider in providers
        if isinstance(provider, dict) and provider.get('key')
    }
    _model_index = {}
    _model_alias_index = {}
    for model in models:
        if not isinstance(model, dict) or not model.get('id'):
            continue
        _model_index[_normal_id(model['id'])] = model
        for alias in model.get('aliases') or []:
            if isinstance(alias, str) and alias.strip():
                _model_alias_index[_normal_id(alias)] = model

    _catalog_cache = catalog
    _catalog_root = root
    return catalog


def public_catalog(resource_root: str | Path | None = None) -> dict[str, Any]:
    """Return the browser-facing catalog without heavyweight model configs."""
    catalog = load_catalog(resource_root)
    providers = []
    for provider in catalog['providers']:
        providers.append({
            'key': provider['key'],
            'name': provider['name'],
            'category': provider.get('category', 'General'),
            'type': provider['type'],
            'base_url': provider.get('baseUrl', ''),
            'auth_types': list(provider.get('auth_types') or ['api-key']),
            'model_ids': list(provider.get('model_ids') or []),
            'auto_fetch_official_models': bool(provider.get('autoFetchOfficialModels')),
            'use_raw_base_url': bool(provider.get('useRawBaseUrl')),
        })
    return {
        'schema': catalog.get('schema'),
        'source': deepcopy(catalog.get('source') or {}),
        'counts': deepcopy(catalog.get('counts') or {}),
        'provider_types': deepcopy(PROVIDER_TYPE_DEFINITIONS),
        'legacy_type_aliases': dict(LEGACY_TYPE_ALIASES),
        'providers': providers,
    }


def provider_for_channel(
    channel: Mapping[str, Any],
    resource_root: str | Path | None = None,
) -> dict[str, Any] | None:
    """Resolve a configured channel to one bundled provider preset."""
    load_catalog(resource_root)
    provider_key = channel.get('provider') or channel.get('provider_id')
    if not provider_key:
        provider_key = LEGACY_PROVIDER_KEYS.get(str(channel.get('type') or 'openai'))
    return _provider_index.get(_normal_id(provider_key))


def provider_type(channel: Mapping[str, Any]) -> str:
    value = str(channel.get('type') or 'openai')
    return LEGACY_TYPE_ALIASES.get(value, value)


def provider_semantics(channel: Mapping[str, Any]) -> str:
    """Return the parameter profile used by the request adapter and UI."""
    raw_type = str(channel.get('type') or 'openai')
    key = _normal_id(channel.get('provider') or channel.get('provider_id'))
    if raw_type == 'deepseek' or key == 'deepseek':
        return 'deepseek'
    if raw_type == 'glm' or key in {
        'z-ai', 'z-ai-coding-plan', 'zhipu-ai', 'zhipu-ai-coding-plan',
    }:
        return 'zai'
    resolved = LEGACY_TYPE_ALIASES.get(raw_type, raw_type)
    if resolved in {'anthropic', 'claude-code'}:
        return 'anthropic'
    if resolved.startswith('google-'):
        return 'gemini'
    if resolved in {'openai-responses', 'openai-codex', 'xai-grok-build'}:
        return 'openai-responses'
    if resolved in {'openai-chat-completion', 'github-copilot'}:
        return 'openai-chat'
    return resolved


def _deep_merge(base: Mapping[str, Any], override: Mapping[str, Any]) -> dict[str, Any]:
    merged = deepcopy(dict(base))
    for key, value in override.items():
        if isinstance(value, Mapping) and isinstance(merged.get(key), Mapping):
            merged[key] = _deep_merge(merged[key], value)
        else:
            merged[key] = deepcopy(value)
    return merged


def _base_model_id(model_id: str) -> str:
    return model_id.split('#', 1)[0].strip()


def _best_global_model(model_id: str) -> dict[str, Any] | None:
    normalized = _normal_id(_base_model_id(model_id))
    exact = _model_index.get(normalized) or _model_alias_index.get(normalized)
    if exact:
        return exact

    candidates: list[tuple[int, dict[str, Any]]] = []
    for match_id, model in {**_model_index, **_model_alias_index}.items():
        if match_id in normalized or normalized in match_id:
            candidates.append((len(match_id), model))
    return max(candidates, key=lambda pair: pair[0])[1] if candidates else None


def resolve_model(
    channel: Mapping[str, Any],
    model_id: str,
    resource_root: str | Path | None = None,
) -> dict[str, Any]:
    """Resolve provider-specific defaults, aliases, then local model overrides."""
    provider = provider_for_channel(channel, resource_root)
    normalized = _normal_id(_base_model_id(model_id))
    resolved = None
    if provider:
        for model in provider.get('models') or []:
            if _normal_id(model.get('id')) == normalized:
                resolved = model
                break
    if resolved is None:
        resolved = _best_global_model(model_id)

    config: dict[str, Any] = deepcopy(resolved) if resolved else {'id': model_id}
    config['id'] = model_id
    overrides = channel.get('model_options') or channel.get('model_overrides') or {}
    if isinstance(overrides, Mapping):
        override = overrides.get(model_id) or overrides.get(_base_model_id(model_id))
        if isinstance(override, Mapping):
            config = _deep_merge(config, override)
            config['id'] = model_id
    return config


def model_defaults(model: Mapping[str, Any]) -> dict[str, Any]:
    """Translate upstream ModelConfig defaults to RP Arena's normalized params."""
    result: dict[str, Any] = {}
    direct = {
        'maxOutputTokens': 'max_tokens',
        'stream': 'stream',
        'temperature': 'temperature',
        'topK': 'top_k',
        'topP': 'top_p',
        'frequencyPenalty': 'frequency_penalty',
        'presencePenalty': 'presence_penalty',
        'parallelToolCalling': 'parallel_tool_calls',
        'serviceTier': 'service_tier',
        'verbosity': 'verbosity',
        'webSearch': 'web_search',
        'memoryTool': 'memory_tool',
        'multi-agent': 'multi_agent',
    }
    for source, target in direct.items():
        if source in model:
            result[target] = deepcopy(model[source])
    thinking = model.get('thinking')
    if isinstance(thinking, Mapping):
        thinking_keys = {
            'type': 'thinking_type',
            'budgetTokens': 'thinking_budget',
            'effort': 'reasoning_effort',
            'summary': 'reasoning_summary',
            'mode': 'reasoning_mode',
            'context': 'reasoning_context',
        }
        for source, target in thinking_keys.items():
            if source in thinking:
                result[target] = deepcopy(thinking[source])
    return result


def _validate_json_value(value: Any, path: str, depth: int = 0) -> None:
    if depth > MAX_EXTRA_BODY_DEPTH:
        raise CatalogError(f'{path} 嵌套超过 {MAX_EXTRA_BODY_DEPTH} 层')
    if value is None or isinstance(value, (str, bool, int, float)):
        return
    if isinstance(value, list):
        for index, item in enumerate(value):
            _validate_json_value(item, f'{path}[{index}]', depth + 1)
        return
    if isinstance(value, Mapping):
        for key, item in value.items():
            if not isinstance(key, str):
                raise CatalogError(f'{path} 的键必须是字符串')
            _validate_json_value(item, f'{path}.{key}', depth + 1)
        return
    raise CatalogError(f'{path} 含不可序列化值')


def validate_extra_headers(value: Any, path: str = 'extra_headers') -> dict[str, str]:
    if value in (None, {}):
        return {}
    if not isinstance(value, Mapping):
        raise CatalogError(f'{path} 必须是对象')
    if len(value) > MAX_EXTRA_HEADERS:
        raise CatalogError(f'{path} 最多 {MAX_EXTRA_HEADERS} 项')
    result: dict[str, str] = {}
    for raw_key, raw_value in value.items():
        key = str(raw_key).strip()
        if not key or not re.fullmatch(r'[!#$%&\'*+\-.^_`|~0-9A-Za-z]+', key):
            raise CatalogError(f'{path} 含非法 header 名称')
        if key.lower() in RESERVED_HEADER_KEYS:
            raise CatalogError(f'{path} 不允许覆盖 {key}')
        if not isinstance(raw_value, str):
            raise CatalogError(f'{path}.{key} 必须是字符串')
        if '\r' in raw_value or '\n' in raw_value:
            raise CatalogError(f'{path}.{key} 不允许换行')
        result[key] = raw_value
    encoded_size = len(json.dumps(result, ensure_ascii=False).encode('utf-8'))
    if encoded_size > MAX_EXTRA_HEADER_BYTES:
        raise CatalogError(f'{path} 超过 {MAX_EXTRA_HEADER_BYTES} bytes')
    return result


def validate_extra_body(value: Any, path: str = 'extra_body') -> dict[str, Any]:
    if value in (None, {}):
        return {}
    if not isinstance(value, Mapping):
        raise CatalogError(f'{path} 必须是对象')
    for key in value:
        if str(key) in RESERVED_BODY_KEYS:
            raise CatalogError(f'{path} 不允许覆盖 {key}')
    _validate_json_value(value, path)
    encoded = json.dumps(value, ensure_ascii=False, separators=(',', ':')).encode('utf-8')
    if len(encoded) > MAX_EXTRA_BODY_BYTES:
        raise CatalogError(f'{path} 超过 {MAX_EXTRA_BODY_BYTES} bytes')
    return deepcopy(dict(value))


def validate_channel(
    channel: Mapping[str, Any],
    resource_root: str | Path | None = None,
) -> None:
    channel_type = str(channel.get('type') or 'openai')
    if channel_type not in SUPPORTED_CHANNEL_TYPES:
        raise CatalogError(f'未知渠道类型: {channel_type}')
    provider_key = channel.get('provider') or channel.get('provider_id')
    if provider_key:
        load_catalog(resource_root)
        provider = _provider_index.get(_normal_id(provider_key))
        if provider is None:
            raise CatalogError(f'未知渠道预设: {provider_key}')
        if provider_type(channel) != str(provider.get('type') or ''):
            raise CatalogError(
                f"渠道预设 {provider_key} 需要类型 {provider.get('type')}"
            )
    validate_extra_headers(channel.get('extra_headers'), 'channel.extra_headers')
    validate_extra_body(channel.get('extra_body'), 'channel.extra_body')
    model_options = channel.get('model_options') or channel.get('model_overrides')
    if model_options is not None and not isinstance(model_options, Mapping):
        raise CatalogError('channel.model_options 必须是对象')
    if isinstance(model_options, Mapping):
        for model_id, model in model_options.items():
            if not isinstance(model_id, str) or not isinstance(model, Mapping):
                raise CatalogError('channel.model_options 的成员必须是模型名到对象的映射')
            validate_extra_headers(
                model.get('extra_headers') or model.get('extraHeaders'),
                f'channel.model_options.{model_id}.extra_headers',
            )
            validate_extra_body(
                model.get('extra_body') or model.get('extraBody'),
                f'channel.model_options.{model_id}.extra_body',
            )


def resolve_request_options(
    channel: Mapping[str, Any],
    model_id: str,
    session_params: Mapping[str, Any] | None,
    resource_root: str | Path | None = None,
) -> dict[str, Any]:
    """Resolve model defaults and safe provider/model/card request extensions."""
    provider = provider_for_channel(channel, resource_root)
    model = resolve_model(channel, model_id, resource_root)
    # Existing v2.1.0 channels did not have model defaults.  Keep their request
    # bytes stable; provider presets opt into the upstream model defaults.
    params = (
        model_defaults(model)
        if channel.get('provider') or channel.get('provider_id')
        else {}
    )
    params.update(deepcopy(dict(session_params or {})))

    header_sources: list[Any] = []
    body_sources: list[Any] = []
    if provider:
        header_sources.append(provider.get('extraHeaders'))
        body_sources.append(provider.get('extraBody'))
    header_sources.extend([
        model.get('extraHeaders'),
        model.get('extra_headers'),
        channel.get('extra_headers'),
        params.get('extra_headers'),
    ])
    body_sources.extend([
        model.get('extraBody'),
        model.get('extra_body'),
        channel.get('extra_body'),
        params.get('extra_body'),
    ])

    headers: dict[str, str] = {}
    for index, source in enumerate(header_sources):
        headers.update(validate_extra_headers(source, f'extra_headers[{index}]'))
    body: dict[str, Any] = {}
    for index, source in enumerate(body_sources):
        body.update(validate_extra_body(source, f'extra_body[{index}]'))
    params.pop('extra_headers', None)
    params.pop('extra_body', None)
    return {
        'provider': deepcopy(provider) if provider else None,
        'model': model,
        'params': params,
        'extra_headers': headers,
        'extra_body': body,
        'type': provider_type(channel),
        'semantics': provider_semantics(channel),
    }


def merge_headers(base: Mapping[str, str], extras: Mapping[str, str]) -> dict[str, str]:
    merged = dict(base)
    merged.update(validate_extra_headers(extras))
    return merged


def merge_body(
    base: Mapping[str, Any],
    extras: Mapping[str, Any],
    additional_reserved: Iterable[str] = (),
) -> dict[str, Any]:
    validated = validate_extra_body(extras)
    for key in additional_reserved:
        if key in validated:
            raise CatalogError(f'extra_body 不允许覆盖 {key}')
    merged = deepcopy(dict(base))
    merged.update(validated)
    return merged
