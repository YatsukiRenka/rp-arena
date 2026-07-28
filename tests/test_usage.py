# -*- coding: utf-8 -*-
# SPDX-License-Identifier: AGPL-3.0-only
from __future__ import annotations

import json
import os
from pathlib import Path
import tempfile
import unittest
from unittest import mock

import rp_arena


def write_json(path: Path, data: dict) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(data, ensure_ascii=False), encoding='utf-8')


def ledger_event(event_id: str, profile: str, date: str, session: str = '1',
                 known_tokens: int | None = 10, output_tokens: int = 0,
                 cache_creation: int = 0, cache_read: int = 0) -> dict:
    return {
        'schema': 1,
        'id': event_id,
        'ts': 1,
        'timestamp': f'{date}T12:00:00+08:00',
        'date': date,
        'profile': profile,
        'session': session,
        'channel': 'channel',
        'model': 'model',
        'prompt': 'prompt',
        'elapsed_ms': 1000,
        'usage': {
            'in': known_tokens,
            'out': output_tokens,
            'think': 0,
            'cache_creation': cache_creation,
            'cache_read': cache_read,
        }
        if known_tokens is not None else None,
        'estimated_output_tokens': 0 if known_tokens is not None else 4,
        'approx_date': False,
    }


class UsageLedgerTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.root = Path(self.temp.name)
        self.config = {
            'profile': 'alpha',
            'port': 7860,
            'channels': [],
            'prompts': [],
            'sessions': [{
                'id': '1',
                'channel': 'channel',
                'model': 'model',
                'prompt': 'prompt',
            }],
        }
        self.paths = {
            'CFG_PATH': self.root / 'config.json',
            'STATE_DIR': self.root / 'state',
            'PROF_DIR': self.root / 'configs',
            'USAGE_DIR': self.root / 'usage',
            'USAGE_PATH': self.root / 'usage' / 'events.jsonl',
            'USAGE_MIGRATION_PATH': self.root / 'usage' / '.state-migration-v1.json',
            'USAGE_RESET_PATH': self.root / 'usage' / '.reset.json',
        }
        self.old_paths = {name: getattr(rp_arena, name) for name in self.paths}
        for name, path in self.paths.items():
            setattr(rp_arena, name, str(path))
        self.paths['STATE_DIR'].mkdir()
        self.paths['PROF_DIR'].mkdir()
        self.paths['USAGE_DIR'].mkdir()
        write_json(self.paths['CFG_PATH'], self.config)
        self.client = rp_arena.app.test_client()

    def tearDown(self):
        for name, value in self.old_paths.items():
            setattr(rp_arena, name, value)
        self.temp.cleanup()

    def test_legacy_migration_survives_session_reset(self):
        state_path = self.paths['STATE_DIR'] / 'alpha' / '1.json'
        write_json(state_path, {
            'messages': [
                {'role': 'user', 'content': 'hello'},
                {'role': 'assistant', 'content': 'exact',
                 'meta': {'ms': 1200, 'usage': {'in': 3, 'out': 5, 'think': 1}}},
                {'role': 'assistant', 'content': 'abcd', 'meta': {'ms': 800}},
            ],
        })
        os.utime(state_path, (1_784_000_000, 1_784_000_000))

        before = rp_arena.collect_usage(self.config, 'alpha')
        self.assertEqual(before['summary']['requests'], 2)
        self.assertEqual(before['summary']['replies'], 2)
        self.assertEqual(before['summary']['known_tokens'], 9)
        self.assertEqual(before['summary']['estimated_output_tokens'], 2)
        self.assertEqual(before['summary']['approx_date_replies'], 2)
        self.assertEqual(before['summary']['cache_unknown_requests'], 2)
        self.assertTrue(self.paths['USAGE_PATH'].is_file())
        self.assertTrue(self.paths['USAGE_MIGRATION_PATH'].is_file())

        response = self.client.post('/api/reset', json={'id': '1'})
        self.assertEqual(response.status_code, 200)
        self.assertEqual(json.loads(state_path.read_text(encoding='utf-8'))['messages'], [])

        after = rp_arena.collect_usage(self.config, 'alpha')
        self.assertEqual(after['summary'], before['summary'])
        self.assertEqual(after['events'], before['events'])

    def test_filters_all_or_single_profile_and_inclusive_date_range(self):
        events = [
            ledger_event('a1', 'alpha', '2026-07-01'),
            ledger_event('b1', 'beta', '2026-07-10', known_tokens=20),
            ledger_event('a2', 'alpha', '2026-07-15', known_tokens=None),
        ]
        self.paths['USAGE_PATH'].write_text(
            ''.join(json.dumps(event, ensure_ascii=False) + '\n' for event in events),
            encoding='utf-8',
        )
        write_json(self.paths['USAGE_MIGRATION_PATH'], {'schema': 1})

        all_in_range = rp_arena.collect_usage(
            self.config, '*', '2026-07-10', '2026-07-15',
        )
        self.assertEqual(all_in_range['summary']['replies'], 2)
        self.assertEqual({row['profile'] for row in all_in_range['events']},
                         {'alpha', 'beta'})

        alpha = rp_arena.collect_usage(self.config, 'alpha')
        self.assertEqual(alpha['summary']['replies'], 2)
        self.assertEqual(alpha['summary']['known_tokens'], 10)
        self.assertEqual(alpha['summary']['estimated_output_tokens'], 4)
        self.assertEqual(alpha['profiles'], ['alpha', 'beta'])

        boundary = rp_arena.collect_usage(
            self.config, '*', '2026-07-10', '2026-07-10',
        )
        self.assertEqual(boundary['summary']['replies'], 1)
        self.assertEqual(boundary['events'][0]['profile'], 'beta')

    def test_aggregates_requested_cache_metrics_and_hit_rate(self):
        events = [
            ledger_event(
                'a1', 'alpha', '2026-07-10', known_tokens=100,
                output_tokens=20, cache_creation=30, cache_read=40,
            ),
            ledger_event(
                'a2', 'alpha', '2026-07-10', known_tokens=50,
                output_tokens=10, cache_creation=10, cache_read=0,
            ),
        ]
        self.paths['USAGE_PATH'].write_text(
            ''.join(json.dumps(event, ensure_ascii=False) + '\n' for event in events),
            encoding='utf-8',
        )
        write_json(self.paths['USAGE_MIGRATION_PATH'], {'schema': 1})

        summary = rp_arena.collect_usage(self.config, 'alpha')['summary']
        self.assertEqual(summary['requests'], 2)
        self.assertEqual(summary['input_tokens'], 150)
        self.assertEqual(summary['output_tokens'], 30)
        self.assertEqual(summary['cache_creation_tokens'], 40)
        self.assertEqual(summary['cache_read_tokens'], 40)
        self.assertEqual(summary['cache_known_input_tokens'], 150)
        self.assertEqual(summary['cache_hit_rate'], 26.7)
        self.assertEqual(summary['avg_ms'], 1000)
        self.assertEqual(summary['cache_unknown_requests'], 0)

    def test_cache_hit_rate_ignores_requests_without_cache_fields(self):
        cached = ledger_event(
            'a1', 'alpha', '2026-07-10', known_tokens=100,
            output_tokens=10, cache_creation=0, cache_read=90,
        )
        no_cache = ledger_event(
            'a2', 'alpha', '2026-07-10', known_tokens=1000, output_tokens=10,
        )
        del no_cache['usage']['cache_creation']
        del no_cache['usage']['cache_read']
        self.paths['USAGE_PATH'].write_text(
            json.dumps(cached) + '\n' + json.dumps(no_cache) + '\n',
            encoding='utf-8',
        )
        write_json(self.paths['USAGE_MIGRATION_PATH'], {'schema': 1})

        summary = rp_arena.collect_usage(self.config, 'alpha')['summary']
        self.assertEqual(summary['input_tokens'], 1100)
        self.assertEqual(summary['cache_known_input_tokens'], 100)
        self.assertEqual(summary['cache_hit_rate'], 90.0)
        self.assertEqual(summary['cache_unknown_requests'], 1)

    def test_events_are_request_log_newest_first(self):
        events = [
            ledger_event('a1', 'alpha', '2026-07-10'),
            ledger_event('a2', 'alpha', '2026-07-11', known_tokens=20,
                         output_tokens=7),
            ledger_event('a3', 'alpha', '2026-07-12', known_tokens=None),
        ]
        for offset, event in enumerate(events):
            event['ts'] = 100 + offset
        self.paths['USAGE_PATH'].write_text(
            ''.join(json.dumps(event) + '\n' for event in events),
            encoding='utf-8',
        )
        write_json(self.paths['USAGE_MIGRATION_PATH'], {'schema': 1})

        result = rp_arena.collect_usage(self.config, 'alpha')
        self.assertEqual([row['id'] for row in result['events']],
                         ['a3', 'a2', 'a1'])
        self.assertEqual(result['events_truncated'], 0)
        estimated, exact = result['events'][0], result['events'][1]
        self.assertTrue(estimated['estimated'])
        self.assertEqual(estimated['estimated_output_tokens'], 4)
        self.assertNotIn('input_tokens', estimated)
        self.assertFalse(exact['estimated'])
        self.assertEqual(exact['input_tokens'], 20)
        self.assertEqual(exact['output_tokens'], 7)
        self.assertEqual(exact['model'], 'model')
        self.assertEqual(exact['elapsed_ms'], 1000)

        capped = rp_arena.collect_usage(self.config, 'alpha', limit=1)
        self.assertEqual([row['id'] for row in capped['events']], ['a3'])
        self.assertEqual(capped['events_truncated'], 2)
        self.assertEqual(capped['summary']['requests'], 3)

    def test_usage_reset_clears_ledger_and_blocks_resurrection(self):
        self.paths['USAGE_PATH'].write_text(
            json.dumps(ledger_event('a1', 'alpha', '2026-07-10')) + '\n',
            encoding='utf-8',
        )
        write_json(self.paths['USAGE_MIGRATION_PATH'], {'schema': 1})
        write_json(self.paths['STATE_DIR'] / 'alpha' / '1.json', {
            'messages': [
                {'role': 'assistant', 'content': 'old',
                 'meta': {'usage_event_id': 'a1', 'usage_ts': 1_784_000_000,
                          'usage': {'in': 3, 'out': 5}}},
            ],
        })

        blocked = self.client.post('/api/usage/reset')
        self.assertEqual(blocked.status_code, 403)  # 非 JSON 请求被 CSRF 守卫拦下

        response = self.client.post('/api/usage/reset', json={})
        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.get_json(), {'ok': True, 'cleared': 1})

        after = rp_arena.collect_usage(self.config, 'alpha')
        self.assertEqual(after['summary']['requests'], 0)
        self.assertEqual(after['events'], [])

        record = rp_arena.record_usage(
            self.config, self.config['sessions'][0],
            {'ms': 100, 'usage': {'in': 5, 'out': 6}}, 'hello',
        )
        self.assertTrue(record['id'])
        fresh = rp_arena.collect_usage(self.config, 'alpha')
        self.assertEqual(fresh['summary']['requests'], 1)
        self.assertEqual(fresh['events'][0]['input_tokens'], 5)

    def test_usage_api_rejects_invalid_or_reversed_dates(self):
        write_json(self.paths['USAGE_MIGRATION_PATH'], {'schema': 1})
        invalid = self.client.get('/api/usage?profile=*&start=2026-02-30')
        self.assertEqual(invalid.status_code, 400)
        self.assertIn('YYYY-MM-DD', invalid.get_json()['error'])

        reversed_range = self.client.get(
            '/api/usage?profile=*&start=2026-07-20&end=2026-07-10',
        )
        self.assertEqual(reversed_range.status_code, 400)
        self.assertIn('不能晚于', reversed_range.get_json()['error'])

    def test_profile_rename_moves_historical_usage(self):
        self.paths['USAGE_PATH'].write_text(
            json.dumps(ledger_event('a1', 'alpha', '2026-07-10')) + '\n',
            encoding='utf-8',
        )
        write_json(self.paths['USAGE_MIGRATION_PATH'], {'schema': 1})

        rp_arena.rename_usage_profile('alpha', 'renamed')

        old = rp_arena.collect_usage(self.config, 'alpha')
        renamed = rp_arena.collect_usage(self.config, 'renamed')
        self.assertEqual(old['summary']['replies'], 0)
        self.assertEqual(renamed['summary']['replies'], 1)


class FakeResponse:
    def __init__(self, payload=None, events=None, status_code=200, text=''):
        self.payload = payload or {}
        self.events = events or []
        self.status_code = status_code
        self.text = text

    def json(self):
        return self.payload

    def iter_lines(self, decode_unicode=False):
        del decode_unicode
        for event in self.events:
            yield ('data: ' + json.dumps(event)).encode('utf-8')

    def close(self):
        pass


class ProtocolCacheUsageTests(unittest.TestCase):
    def setUp(self):
        self.channel = {
            'id': 'channel',
            'base_url': 'https://example.invalid/v1',
            'api_key': 'test-key',
        }

    def test_openai_standard_cached_tokens_field(self):
        usage = rp_arena._openai_usage({
            'prompt_tokens': 80,
            'completion_tokens': 20,
            'prompt_tokens_details': {'cached_tokens': 30},
            'completion_tokens_details': {'reasoning_tokens': 5},
        })

        self.assertEqual(usage, {
            'in': 80,
            'out': 20,
            'think': 5,
            'cache_creation': 0,
            'cache_read': 30,
        })

    @mock.patch.object(rp_arena.requests, 'post')
    def test_openai_responses_stream_requests_and_parses_usage(self, post):
        post.return_value = FakeResponse(events=[
            {'type': 'response.output_text.delta', 'delta': 'done'},
            {
                'type': 'response.completed',
                'response': {
                    'usage': {
                        'input_tokens': 100,
                        'output_tokens': 20,
                        'output_tokens_details': {'reasoning_tokens': 5},
                    },
                },
            },
        ])

        chunks = list(rp_arena.call_openai(
            self.channel, 'model', {'max_tokens': 128, 'openai_reasoning_effort': 'high'}, 'system',
            [{'role': 'user', 'content': 'hello'}], True,
        ))

        self.assertEqual(chunks[0], 'done')
        self.assertEqual(chunks[-1]['usage'], {
            'in': 100,
            'out': 20,
            'think': 5,
        })
        payload = post.call_args.kwargs['json']
        self.assertEqual(post.call_args.args[0], 'https://example.invalid/v1/responses')
        self.assertTrue(payload['stream'])
        self.assertFalse(payload['store'])
        self.assertEqual(payload['instructions'], 'system')
        self.assertEqual(payload['max_output_tokens'], 128)
        self.assertEqual(payload['reasoning'], {'effort': 'high'})
        self.assertNotIn('stream_options', payload)

    @mock.patch.object(rp_arena.requests, 'post')
    def test_openai_incomplete_stream_rejects_partial_output(self, post):
        post.return_value = FakeResponse(events=[
            {'type': 'response.output_text.delta', 'delta': 'partial'},
            {
                'type': 'response.incomplete',
                'response': {
                    'status': 'incomplete',
                    'incomplete_details': {'reason': 'max_output_tokens'},
                },
            },
        ])

        with self.assertRaisesRegex(RuntimeError, 'max_output_tokens'):
            list(rp_arena.call_openai(
                self.channel, 'model', {}, 'system',
                [{'role': 'user', 'content': 'hello'}], True,
            ))

    @mock.patch.object(rp_arena.requests, 'post')
    def test_openai_incomplete_response_rejects_partial_output(self, post):
        post.return_value = FakeResponse(payload={
            'status': 'incomplete',
            'output_text': 'partial',
            'incomplete_details': {'reason': 'content_filter'},
        })

        with self.assertRaisesRegex(RuntimeError, 'content_filter'):
            list(rp_arena.call_openai(
                self.channel, 'model', {}, 'system',
                [{'role': 'user', 'content': 'hello'}], False,
            ))

    def test_openai_relay_cache_creation_added_to_total_input(self):
        usage = rp_arena._openai_usage({
            'prompt_tokens': 100,
            'completion_tokens': 20,
            'cache_creation_input_tokens': 60,
            'cache_read_input_tokens': 30,
        })

        self.assertEqual(usage, {
            'in': 160,
            'out': 20,
            'cache_creation': 60,
            'cache_read': 30,
        })

    def test_gemini_relay_cache_creation_added_to_total_input(self):
        usage = rp_arena._gemini_usage({
            'promptTokenCount': 100,
            'candidatesTokenCount': 10,
            'cacheCreationTokenCount': 40,
            'cachedContentTokenCount': 50,
        })

        self.assertEqual(usage, {
            'in': 140,
            'out': 10,
            'cache_creation': 40,
            'cache_read': 50,
        })

    def test_openai_cache_miss_is_not_cache_creation(self):
        usage = rp_arena._openai_usage({
            'prompt_tokens': 100,
            'completion_tokens': 20,
            'prompt_cache_miss_tokens': 60,
        })

        self.assertEqual(usage, {'in': 100, 'out': 20})

    @mock.patch.object(rp_arena.requests, 'post')
    def test_anthropic_stream_parses_cache_creation_and_read(self, post):
        post.return_value = FakeResponse(events=[
            {
                'type': 'message_start',
                'message': {
                    'usage': {
                        'input_tokens': 10,
                        'cache_creation_input_tokens': 20,
                        'cache_read_input_tokens': 30,
                        'output_tokens': 1,
                    },
                },
            },
            {
                'type': 'content_block_delta',
                'delta': {'type': 'text_delta', 'text': 'done'},
            },
            {'type': 'message_delta', 'usage': {'output_tokens': 8}},
        ])

        chunks = list(rp_arena.call_anthropic(
            self.channel, 'model', {'max_tokens': 100}, 'system',
            [{'role': 'user', 'content': 'hello'}], True,
        ))

        self.assertEqual(chunks[0], 'done')
        self.assertEqual(chunks[-1]['usage'], {
            'in': 60,
            'out': 8,
            'cache_creation': 20,
            'cache_read': 30,
        })

    @mock.patch.object(rp_arena.requests, 'post')
    def test_gemini_stream_parses_cached_content(self, post):
        post.return_value = FakeResponse(events=[
            {
                'candidates': [{
                    'content': {'parts': [{'text': 'done'}]},
                }],
                'usageMetadata': {
                    'promptTokenCount': 100,
                    'candidatesTokenCount': 10,
                    'cachedContentTokenCount': 50,
                },
            },
            {
                'usageMetadata': {
                    'promptTokenCount': 100,
                    'candidatesTokenCount': 20,
                    'thoughtsTokenCount': 5,
                },
            },
        ])

        chunks = list(rp_arena.call_gemini(
            self.channel, 'model', {'gemini_api_mode': 'generate-content'}, 'system',
            [{'role': 'user', 'content': 'hello'}], True,
        ))

        self.assertEqual(chunks[0], 'done')
        self.assertEqual(chunks[-1]['usage'], {
            'in': 100,
            'out': 20,
            'think': 5,
            'cache_creation': 0,
            'cache_read': 50,
        })

    @mock.patch.object(rp_arena.requests, 'post')
    def test_anthropic_adaptive_thinking_payload(self, post):
        post.return_value = FakeResponse(payload={
            'content': [{'type': 'text', 'text': 'done'}],
            'usage': {'input_tokens': 10, 'output_tokens': 5},
        })

        chunks = list(rp_arena.call_anthropic(
            self.channel, 'model', {
                'max_tokens': 100,
                'temperature': 0.7,
                'anthropic_thinking': 'adaptive',
                'anthropic_thinking_display': 'summarized',
                'anthropic_effort': 'high',
            }, 'system', [{'role': 'user', 'content': 'hello'}], False,
        ))

        self.assertEqual(chunks[0], 'done')
        payload = post.call_args.kwargs['json']
        self.assertEqual(payload['thinking'], {'type': 'adaptive', 'display': 'summarized'})
        self.assertEqual(payload['output_config'], {'effort': 'high'})
        self.assertNotIn('temperature', payload)

    @mock.patch.object(rp_arena.requests, 'post')
    def test_gemini_interactions_stream_payload_and_usage(self, post):
        post.return_value = FakeResponse(events=[
            {'event_type': 'step.delta', 'delta': {'type': 'text', 'text': 'done'}},
            {'event_type': 'interaction.completed', 'interaction': {'usage': {
                'input_tokens': 100,
                'output_tokens': 20,
                'thought_tokens': 5,
            }}},
        ])

        chunks = list(rp_arena.call_gemini(
            self.channel, 'model', {
                'gemini_thinking_level': 'high',
                'gemini_thinking_summaries': 'auto',
            }, 'system', [{'role': 'user', 'content': 'hello'}], True,
        ))

        self.assertEqual(chunks[0], 'done')
        self.assertEqual(chunks[-1]['usage'], {'in': 100, 'out': 20, 'think': 5})
        self.assertEqual(post.call_args.args[0], 'https://example.invalid/v1/v1beta/interactions')
        payload = post.call_args.kwargs['json']
        self.assertTrue(payload['stream'])
        self.assertFalse(payload['store'])
        self.assertEqual(payload['generation_config'], {
            'thinking_level': 'high',
            'thinking_summaries': 'auto',
        })

    @mock.patch.object(rp_arena.requests, 'post')
    def test_deepseek_thinking_omits_temperature(self, post):
        post.return_value = FakeResponse(payload={
            'choices': [{'message': {'content': 'done'}}],
        })

        chunks = list(rp_arena.call_deepseek(
            self.channel, 'model', {
                'temperature': 0.7,
                'deepseek_thinking': 'enabled',
                'deepseek_reasoning_effort': 'max',
            }, 'system', [{'role': 'user', 'content': 'hello'}], False,
        ))

        self.assertEqual(chunks, ['done'])
        payload = post.call_args.kwargs['json']
        self.assertEqual(payload['thinking'], {'type': 'enabled'})
        self.assertEqual(payload['reasoning_effort'], 'max')
        self.assertNotIn('temperature', payload)

    @mock.patch.object(rp_arena.requests, 'post')
    def test_glm_reasoning_effort_payload(self, post):
        post.return_value = FakeResponse(payload={
            'choices': [{'message': {'content': 'done'}}],
        })

        list(rp_arena.call_glm(
            self.channel, 'model', {
                'temperature': 0.7,
                'glm_thinking': 'enabled',
                'glm_reasoning_effort': 'xhigh',
            }, 'system', [{'role': 'user', 'content': 'hello'}], False,
        ))

        payload = post.call_args.kwargs['json']
        self.assertEqual(payload['thinking'], {'type': 'enabled'})
        self.assertEqual(payload['reasoning_effort'], 'xhigh')
        self.assertEqual(payload['temperature'], 0.7)

    def test_all_six_channel_callers_are_registered(self):
        self.assertEqual(set(rp_arena.CALLERS), {
            'openai', 'anthropic', 'gemini', 'deepseek', 'glm', 'openai-compatible',
        })


if __name__ == '__main__':
    unittest.main()
