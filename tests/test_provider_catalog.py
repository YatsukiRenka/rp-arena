# -*- coding: utf-8 -*-
# SPDX-License-Identifier: AGPL-3.0-only

import json
from pathlib import Path
import unittest
from unittest import mock

import provider_catalog
import rp_arena


ROOT = Path(__file__).resolve().parents[1]


class FakeResponse:
    def __init__(self, *, payload=None, events=None, status=200, text=''):
        self._payload = payload if payload is not None else {}
        self.events = events or []
        self.status_code = status
        self.text = text

    def json(self):
        return self._payload

    def iter_lines(self, decode_unicode=False):
        for event in self.events:
            if isinstance(event, tuple) and event[0] == 'json':
                yield json.dumps(event[1]).encode('utf-8')
            else:
                yield ('data: ' + json.dumps(event)).encode('utf-8')

    def close(self):
        pass


class ProviderCatalogTests(unittest.TestCase):
    def test_generated_catalog_counts_and_attribution(self):
        catalog = provider_catalog.load_catalog(rp_arena.RESOURCE_ROOT)
        self.assertEqual(catalog['counts']['providers'], 71)
        self.assertEqual(catalog['counts']['models'], 353)
        self.assertEqual(len(catalog['provider_types']), 13)
        self.assertEqual(
            catalog['source']['commit'],
            '834a9df34d9e172d7bf9e37182073da5793beef5',
        )
        self.assertEqual(catalog['source']['license'], 'MIT')

    def test_public_catalog_is_lightweight_and_has_all_protocols(self):
        catalog = provider_catalog.public_catalog(rp_arena.RESOURCE_ROOT)
        self.assertEqual(len(catalog['providers']), 71)
        self.assertEqual(len(catalog['provider_types']), 13)
        self.assertNotIn('models', catalog['providers'][0])
        self.assertEqual(
            {item['id'] for item in catalog['provider_types']},
            set(provider_catalog.SUPPORTED_CHANNEL_TYPES)
            - set(provider_catalog.LEGACY_TYPE_ALIASES),
        )

    def test_legacy_glm_is_resolved_as_zai_without_changing_config_key(self):
        channel = {
            'id': 'legacy',
            'type': 'glm',
            'base_url': 'https://api.z.ai/api/paas/v4',
            'api_key': 'secret',
        }
        self.assertEqual(provider_catalog.provider_type(channel), 'openai-chat-completion')
        self.assertEqual(provider_catalog.provider_semantics(channel), 'zai')
        self.assertEqual(
            provider_catalog.provider_for_channel(channel, rp_arena.RESOURCE_ROOT)['name'],
            'Z.AI',
        )

    def test_catalog_defaults_only_apply_to_explicit_presets(self):
        preset = {
            'type': 'openai-responses',
            'provider': 'open-ai',
            'base_url': 'https://api.openai.com',
            'api_key': 'secret',
        }
        legacy = {
            'type': 'openai',
            'base_url': 'https://api.openai.com/v1',
            'api_key': 'secret',
        }
        preset_params = provider_catalog.resolve_request_options(
            preset, 'gpt-5.4', {}, rp_arena.RESOURCE_ROOT,
        )['params']
        legacy_params = provider_catalog.resolve_request_options(
            legacy, 'gpt-5.4', {}, rp_arena.RESOURCE_ROOT,
        )['params']
        self.assertEqual(preset_params['reasoning_effort'], 'xhigh')
        self.assertEqual(preset_params['max_tokens'], 128000)
        self.assertEqual(legacy_params, {})

    def test_unsafe_extension_fields_are_rejected(self):
        with self.assertRaisesRegex(provider_catalog.CatalogError, 'Authorization'):
            provider_catalog.validate_extra_headers({'Authorization': 'Bearer stolen'})
        with self.assertRaisesRegex(provider_catalog.CatalogError, 'messages'):
            provider_catalog.validate_extra_body({'messages': []})
        with self.assertRaisesRegex(provider_catalog.CatalogError, '需要类型'):
            provider_catalog.validate_channel(
                {'type': 'zed', 'provider': 'open-ai'},
                rp_arena.RESOURCE_ROOT,
            )

    def test_every_supported_type_has_a_caller(self):
        self.assertEqual(
            set(rp_arena.CALLERS),
            set(provider_catalog.SUPPORTED_CHANNEL_TYPES),
        )

    def test_every_provider_preset_validates_and_dispatches(self):
        catalog = provider_catalog.load_catalog(rp_arena.RESOURCE_ROOT)
        for preset in catalog['providers']:
            channel = {
                'id': preset['key'],
                'type': preset['type'],
                'provider': preset['key'],
                'base_url': preset.get('baseUrl') or 'https://example.invalid',
                'api_key': 'manual-token',
                'models': list(preset.get('model_ids') or []),
            }
            with self.subTest(provider=preset['key']):
                provider_catalog.validate_channel(channel, rp_arena.RESOURCE_ROOT)
                self.assertTrue(callable(rp_arena.caller_for(channel)))

    def test_catalog_endpoints_expose_presets_and_resolved_model(self):
        client = rp_arena.app.test_client()
        response = client.get('/api/catalog')
        self.assertEqual(response.status_code, 200)
        public = response.get_json()
        self.assertEqual(public['counts']['providers'], 71)
        self.assertEqual(public['counts']['models'], 353)
        self.assertNotIn('models', public['providers'][0])

        channel = {
            'id': 'openai',
            'type': 'openai-responses',
            'provider': 'open-ai',
            'base_url': 'https://api.openai.com',
            'api_key': 'secret',
            'models': ['gpt-5.4'],
        }
        with mock.patch.object(rp_arena, 'load_cfg', return_value={'channels': [channel]}):
            response = client.get('/api/catalog/model?channel=openai&model=gpt-5.4')
        self.assertEqual(response.status_code, 200)
        resolved = response.get_json()
        self.assertEqual(resolved['type'], 'openai-responses')
        self.assertEqual(resolved['model']['id'], 'gpt-5.4')
        self.assertEqual(resolved['defaults']['reasoning_effort'], 'xhigh')

    def test_windows_package_and_example_include_catalog_resources(self):
        build_script = (ROOT / 'packaging' / 'build_windows.py').read_text(encoding='utf-8')
        example = json.loads((ROOT / 'config.example.json').read_text(encoding='utf-8'))
        self.assertIn("('catalog', 'catalog')", build_script)
        self.assertIn("('THIRD_PARTY_NOTICES.md', '.')", build_script)
        zai = next(channel for channel in example['channels'] if channel['id'] == 'zai')
        self.assertEqual(zai['provider'], 'z-ai')
        self.assertEqual(zai['base_url'], 'https://api.z.ai/api/paas/v4')

    def test_zai_and_deepseek_presets_keep_vendor_semantics(self):
        self.assertIs(
            rp_arena.caller_for({
                'type': 'openai-chat-completion', 'provider': 'z-ai',
            }),
            rp_arena.call_glm,
        )
        self.assertIs(
            rp_arena.caller_for({
                'type': 'openai-chat-completion', 'provider': 'deepseek',
            }),
            rp_arena.call_deepseek,
        )

    @mock.patch.object(rp_arena.requests, 'post')
    def test_responses_preset_applies_catalog_fields_and_endpoint(self, post):
        post.return_value = FakeResponse(payload={
            'status': 'completed',
            'output_text': 'pong',
            'usage': {'input_tokens': 2, 'output_tokens': 1},
        })
        channel = {
            'id': 'oa',
            'type': 'openai-responses',
            'provider': 'open-ai',
            'base_url': 'https://api.openai.com',
            'api_key': 'secret',
            'extra_headers': {'X-Test': 'yes'},
        }
        chunks = list(rp_arena.call_channel(
            channel, 'gpt-5.4', {'max_tokens': 20, 'service_tier': 'flex'},
            'system', [{'role': 'user', 'content': 'ping'}], False,
        ))
        self.assertEqual(chunks[0], 'pong')
        self.assertEqual(post.call_args.args[0], 'https://api.openai.com/v1/responses')
        self.assertEqual(post.call_args.kwargs['headers']['X-Test'], 'yes')
        payload = post.call_args.kwargs['json']
        self.assertEqual(payload['reasoning']['effort'], 'xhigh')
        self.assertEqual(payload['max_output_tokens'], 20)
        self.assertEqual(payload['service_tier'], 'flex')

    @mock.patch.object(rp_arena.requests, 'post')
    def test_zai_preset_sends_vendor_thinking_fields(self, post):
        post.return_value = FakeResponse(payload={
            'choices': [{'message': {'content': 'pong'}}],
        })
        channel = {
            'id': 'zai',
            'type': 'openai-chat-completion',
            'provider': 'z-ai',
            'base_url': 'https://api.z.ai/api/paas/v4',
            'api_key': 'secret',
        }
        list(rp_arena.call_channel(
            channel, 'glm-5.2',
            {'max_tokens': 20, 'glm_thinking': 'enabled', 'glm_reasoning_effort': 'max'},
            'system', [{'role': 'user', 'content': 'ping'}], False,
        ))
        self.assertEqual(
            post.call_args.args[0],
            'https://api.z.ai/api/paas/v4/chat/completions',
        )
        payload = post.call_args.kwargs['json']
        self.assertEqual(payload['thinking'], {'type': 'enabled'})
        self.assertEqual(payload['reasoning_effort'], 'max')

    @mock.patch.object(rp_arena.requests, 'post')
    def test_vertex_manual_token_transport(self, post):
        post.return_value = FakeResponse(events=[{
            'candidates': [{'content': {'parts': [{'text': 'pong'}]}}],
        }])
        channel = {
            'id': 'vertex',
            'type': 'google-vertex-ai',
            'provider': 'google-vertex-ai',
            'base_url': 'https://aiplatform.googleapis.com',
            'api_key': 'access-token',
            'project': 'project-1',
            'location': 'us-central1',
        }
        chunks = list(rp_arena.call_channel(
            channel, 'gemini-2.5-flash', {'max_tokens': 20},
            'system', [{'role': 'user', 'content': 'ping'}], True,
        ))
        self.assertEqual(chunks, ['pong'])
        self.assertIn(
            'https://us-central1-aiplatform.googleapis.com/v1/projects/project-1/'
            'locations/us-central1/publishers/google/models/'
            'gemini-2.5-flash:streamGenerateContent?alt=sse',
            post.call_args.args,
        )
        self.assertEqual(
            post.call_args.kwargs['headers']['Authorization'],
            'Bearer access-token',
        )

    @mock.patch.object(rp_arena.requests, 'post')
    def test_code_assist_wraps_request_and_unwraps_response(self, post):
        post.return_value = FakeResponse(events=[{
            'response': {
                'candidates': [{'content': {'parts': [{'text': 'pong'}]}}],
            },
        }])
        channel = {
            'id': 'gemini-cli',
            'type': 'google-gemini-cli',
            'provider': 'google-gemini-cli',
            'base_url': 'https://cloudcode-pa.googleapis.com',
            'api_key': 'access-token',
            'project': 'project-1',
        }
        chunks = list(rp_arena.call_channel(
            channel, 'gemini-3-flash', {}, 'system',
            [{'role': 'user', 'content': 'ping'}], True,
        ))
        self.assertEqual(chunks, ['pong'])
        payload = post.call_args.kwargs['json']
        self.assertEqual(payload['project'], 'project-1')
        self.assertEqual(payload['model'], 'gemini-3-flash-preview')
        self.assertEqual(payload['requestType'], 'agent')

    @mock.patch.object(rp_arena.requests, 'post')
    def test_copilot_manual_token_headers(self, post):
        post.return_value = FakeResponse(payload={
            'choices': [{'message': {'content': 'pong'}}],
        })
        channel = {
            'id': 'copilot',
            'type': 'github-copilot',
            'provider': 'github-copilot',
            'base_url': 'https://api.githubcopilot.com',
            'api_key': 'copilot-token',
            'api_format': 'chat',
        }
        self.assertEqual(list(rp_arena.call_channel(
            channel, 'gpt-4.1', {'max_tokens': 20}, 'system',
            [{'role': 'user', 'content': 'ping'}], False,
        ))[0], 'pong')
        headers = post.call_args.kwargs['headers']
        self.assertEqual(headers['Authorization'], 'Bearer copilot-token')
        self.assertEqual(headers['Openai-Intent'], 'conversation-edits')
        self.assertNotIn('x-api-key', {key.lower(): value for key, value in headers.items()})

    @mock.patch.object(rp_arena.requests, 'post')
    def test_codex_strips_unsupported_fields_and_sets_identity(self, post):
        post.return_value = FakeResponse(events=[
            {'type': 'response.output_text.delta', 'delta': 'pong'},
            {
                'type': 'response.completed',
                'response': {'usage': {'input_tokens': 2, 'output_tokens': 1}},
            },
        ])
        channel = {
            'id': 'codex',
            'type': 'openai-codex',
            'provider': 'openai-codex-chatgpt-plus-pro',
            'base_url': 'https://chatgpt.com/backend-api/codex/responses',
            'api_key': 'codex-token',
            'account_id': 'acct-1',
        }
        chunks = list(rp_arena.call_channel(
            channel, 'gpt-5.4', {'max_tokens': 999, 'temperature': 0.5},
            'system', [{'role': 'user', 'content': 'ping'}], False,
        ))
        self.assertEqual(chunks[0], 'pong')
        payload = post.call_args.kwargs['json']
        self.assertNotIn('max_output_tokens', payload)
        self.assertNotIn('temperature', payload)
        self.assertIn('reasoning.encrypted_content', payload['include'])
        self.assertEqual(
            post.call_args.kwargs['headers']['Chatgpt-Account-Id'],
            'acct-1',
        )

    @mock.patch.object(rp_arena.requests, 'post')
    def test_ollama_ndjson_stream(self, post):
        post.return_value = FakeResponse(events=[
            ('json', {'message': {'content': 'po'}, 'done': False}),
            ('json', {
                'message': {'content': 'ng'}, 'done': True,
                'prompt_eval_count': 2, 'eval_count': 1,
            }),
        ])
        channel = {
            'id': 'ollama',
            'type': 'ollama',
            'provider': 'ollama-local',
            'base_url': 'http://localhost:11434/api',
            'api_key': '',
        }
        chunks = list(rp_arena.call_channel(
            channel, 'llama3', {'max_tokens': 20}, 'system',
            [{'role': 'user', 'content': 'ping'}], True,
        ))
        self.assertEqual(chunks[:2], ['po', 'ng'])
        self.assertEqual(chunks[-1]['usage'], {'in': 2, 'out': 1})
        self.assertEqual(post.call_args.args[0], 'http://localhost:11434/api/chat')

    @mock.patch.object(rp_arena.requests, 'post')
    def test_zed_completion_envelope(self, post):
        post.return_value = FakeResponse(events=[
            ('json', {'status': 'started'}),
            ('json', {
                'event': {'type': 'response.output_text.delta', 'delta': 'pong'},
            }),
            ('json', {'status': 'stream_ended'}),
        ])
        channel = {
            'id': 'zed',
            'type': 'zed',
            'provider': 'zed',
            'base_url': 'https://zed.dev',
            'api_key': 'zed-llm-token',
            'zed_upstream_provider': 'open_ai',
        }
        chunks = list(rp_arena.call_channel(
            channel, 'gpt-5.4', {}, 'system',
            [{'role': 'user', 'content': 'ping'}], True,
        ))
        self.assertEqual(chunks, ['pong'])
        self.assertEqual(post.call_args.args[0], 'https://cloud.zed.dev/completions')
        self.assertEqual(
            post.call_args.kwargs['headers']['Authorization'],
            'Bearer zed-llm-token',
        )


if __name__ == '__main__':
    unittest.main()
