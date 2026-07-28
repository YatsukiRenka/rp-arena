# -*- coding: utf-8 -*-
# SPDX-License-Identifier: AGPL-3.0-only
import json
from pathlib import Path
import unittest
from unittest.mock import patch

import rp_arena


ROOT = Path(__file__).resolve().parents[1]


class FrontendLayoutTests(unittest.TestCase):
    def setUp(self):
        self.client = rp_arena.app.test_client()

    def get_text(self, path):
        response = self.client.get(path)
        try:
            self.assertEqual(response.status_code, 200)
            return response.get_data(as_text=True)
        finally:
            response.close()

    def source(self, path):
        return (ROOT / path).read_text(encoding='utf-8')

    def test_index_mounts_versioned_vue_build(self):
        page = self.get_text('/')
        self.assertIn('<div id="app"></div>', page)
        self.assertIn('type="module"', page)
        self.assertIn(
            f'/static/dist/app.js?v={rp_arena.APP_VERSION}', page)
        self.assertIn(
            f'/static/dist/app.css?v={rp_arena.APP_VERSION}', page)
        self.assertNotIn('type="importmap"', page)
        self.assertNotIn('/static/js/', page)
        self.assertNotRegex(page, r'\son(?:click|change|input|keydown)\s*=')

    def test_production_assets_are_served(self):
        for asset in ('dist/app.css', 'dist/app.js'):
            with self.subTest(asset=asset):
                response = self.client.get('/static/' + asset)
                try:
                    self.assertEqual(response.status_code, 200)
                    self.assertGreater(len(response.data), 1000)
                finally:
                    response.close()

    def test_vite_build_has_stable_outputs_and_api_proxy(self):
        config = self.source('vite.config.ts')
        self.assertIn("entryFileNames: 'app.js'", config)
        self.assertIn("'app.css'", config)
        self.assertIn("'/api'", config)
        self.assertIn('VITE_BACKEND_TARGET', config)

        package = json.loads(self.source('package.json'))
        self.assertEqual(package['dependencies']['vue'], '3.5.40')
        self.assertIn('vite', package['scripts']['dev'])
        self.assertIn('vue-tsc', package['scripts']['typecheck'])
        self.assertIn('vite build', package['scripts']['build'])

    def test_vue_source_preserves_core_interaction_contracts(self):
        app = self.source('frontend/src/App.vue')
        self.assertIn('<SessionGrid', app)
        self.assertIn('<SettingsDialog', app)

        store = self.source('frontend/src/stores/arena.ts')
        self.assertIn('new AbortController()', store)
        self.assertIn('activeSends: new Map()', store)
        self.assertIn("streamSession(id, content", store)
        self.assertIn("postJson('/api/config'", store)

        client = self.source('frontend/src/api/client.ts')
        self.assertIn("fetch('/api/send'", client)
        self.assertIn('signal,', client)
        self.assertIn('parseSseBlock', client)

        settings = self.source('frontend/src/components/SettingsDialog.vue')
        self.assertIn("'ArrowLeft'", settings)
        self.assertIn("event.key !== 'Tab'", settings)

    def test_performance_critical_frontend_paths_are_batched_and_bounded(self):
        store = self.source('frontend/src/stores/arena.ts')
        card = self.source('frontend/src/components/SessionCard.vue')
        bubble = self.source('frontend/src/components/MessageBubble.vue')
        usage = self.source(
            'frontend/src/components/settings/UsageSettings.vue')
        select = self.source('frontend/src/components/AppSelect.vue')
        grid = self.source('frontend/src/components/SessionGrid.vue')
        scheduler = self.source(
            'frontend/src/lib/streamRenderQueue.ts')
        package = json.loads(self.source('package.json'))
        gate = self.source('tests/perf_stream_gate.mjs')

        self.assertIn('const STREAM_RENDER_INTERVAL_MS = 40', store)
        self.assertIn('function queueStreamDelta', store)
        self.assertIn(
            "if (event.t === 'd') queueStreamDelta(id, event.text)",
            store,
        )
        self.assertIn('@scroll.passive="updateScrollIntent"', card)
        self.assertIn('const STREAM_MARKDOWN_INTERVAL_MS = 120', card)
        self.assertIn('const MESSAGE_WINDOW_SIZE = 80', card)
        self.assertIn('const streamMarkdown = computed', card)
        self.assertIn('const visibleMessages = computed', card)
        self.assertIn('class="sec history-load-older"', card)
        self.assertIn('queueStreamRender(commitStreamMarkdown)', card)
        self.assertIn('const jobs = new Set<StreamRenderJob>()', scheduler)
        self.assertIn(
            'window.requestAnimationFrame(flushNextJob)', scheduler)
        self.assertIn('jobs.delete(job)', scheduler)
        self.assertIn('const renderedMarkdown = computed', bubble)
        self.assertIn('let copyResetTimer: number | undefined', bubble)
        self.assertIn('window.clearTimeout(copyResetTimer)', bubble)
        self.assertIn('const PAGE_SIZE = 100', usage)
        self.assertIn('const visibleEvents = computed', usage)
        self.assertIn('let loadRequest = 0', usage)
        self.assertIn('if (requestId !== loadRequest) return', usage)
        self.assertIn('function attachGlobalListeners', select)
        self.assertIn('new ResizeObserver(updateDockHeight)', grid)
        self.assertIn('if (!mounted) return', grid)
        self.assertIn(
            "'--broadcast-dock-height': `${dockHeight.value}px`", grid)
        self.assertEqual(
            package['scripts']['perf:stream'],
            'node tests/perf_stream_gate.mjs',
        )
        self.assertIn('Emulation.setCPUThrottlingRate', gate)
        self.assertIn('result.layoutCount <= 80', gate)
        self.assertIn('result.taskMs <= 2000', gate)
        self.assertIn('result.frameP95 <= 50', gate)
        self.assertIn('result.broadcastFrameP95 <= 50', gate)
        self.assertIn('result.historyInitialCount === 80', gate)
        self.assertIn('result.historyAfterLoadCount === 160', gate)
        self.assertIn('result.historyAppendHiddenAfter === 40', gate)
        self.assertIn('result.frameSampleCount >= 30', gate)
        self.assertIn('Emulation.clearDeviceMetricsOverride', gate)
        self.assertIn('result.staleStreamTextLength === 0', gate)
        self.assertIn('result.renderedStrongCount === 240', gate)
        self.assertIn('result.renderedCodeCount === 240', gate)

    @patch.object(rp_arena, 'load_state')
    @patch.object(rp_arena, 'cur_profile', return_value='profile-a')
    @patch.object(rp_arena, 'load_cfg')
    def test_single_session_endpoint_loads_only_requested_session(
            self, load_cfg, _cur_profile, load_state):
        session = {
            'id': 'card one',
            'channel': 'openai',
            'model': 'model-a',
            'prompt': 'prompt-a',
        }
        load_cfg.return_value = {'sessions': [session]}
        load_state.return_value = {
            'messages': [{'role': 'assistant', 'content': 'hello'}],
        }

        response = self.client.get('/api/sessions/card%20one')
        try:
            self.assertEqual(response.status_code, 200)
            self.assertEqual(
                response.get_json(),
                {
                    **session,
                    'messages': [{'role': 'assistant', 'content': 'hello'}],
                },
            )
        finally:
            response.close()
        load_state.assert_called_once_with('card one', 'profile-a')

    @patch.object(rp_arena, 'load_state')
    @patch.object(rp_arena, 'load_cfg', return_value={'sessions': []})
    def test_single_session_endpoint_rejects_unknown_session(
            self, _load_cfg, load_state):
        response = self.client.get('/api/sessions/missing')
        try:
            self.assertEqual(response.status_code, 404)
            self.assertFalse(response.get_json()['ok'])
        finally:
            response.close()
        load_state.assert_not_called()

    def test_card_selectors_shrink_with_responsive_grid_tracks(self):
        app = self.source('static/css/app.css')
        tokens = self.source('static/css/tokens.css')
        card = self.source('frontend/src/components/SessionCard.vue')

        selector_start = app.index('.card-selectors{')
        selector_rule = app[selector_start:app.index('}', selector_start) + 1]
        self.assertIn('min-width:0', selector_rule)
        self.assertIn(
            'grid-template-columns:minmax(0,.85fr) '
            'minmax(0,1.3fr) minmax(0,1fr)',
            selector_rule,
        )

        markup_start = card.index('<div class="card-selectors">')
        selector_markup = card[markup_start:card.index('</div>', markup_start)]
        self.assertEqual(selector_markup.count('<AppSelect '), 3)
        self.assertIn(
            '.app-select{display:block;min-width:0;max-width:100%}',
            tokens,
        )
        self.assertIn(
            '.app-select__value{min-width:0;overflow:hidden;'
            'text-overflow:ellipsis;white-space:nowrap}',
            tokens,
        )

    def test_global_radius_hierarchy_and_main_chrome_align_to_grid_content(self):
        tokens = self.source('static/css/tokens.css')
        app = self.source('static/css/app.css')

        self.assertIn(
            '--radius-control:10px;--radius-card:16px;'
            '--radius-shell:18px;--radius-popover:14px;'
            '--radius-pill:999px',
            tokens,
        )
        self.assertIn(
            'button{min-height:36px;padding:7px 13px;border:0;'
            'border-radius:var(--radius-control)',
            tokens,
        )
        self.assertIn(
            '.top-dock,.broadcast-dock{width:min('
            'calc(100% - (var(--shell-gutter) * 2)),'
            'calc(var(--shell-max) - (var(--shell-gutter) * 2)))',
            app,
        )
        self.assertIn(
            '.card,#addcard{border-radius:var(--radius-popover)}',
            app,
        )
        self.assertIn(
            'padding:94px var(--shell-gutter) '
            'calc(var(--broadcast-dock-height,62px) + 42px)',
            app,
        )

    def test_scroll_surfaces_share_immersive_accessible_scrollbars(self):
        tokens = self.source('static/css/tokens.css')
        app = self.source('static/css/app.css')
        settings = self.source('static/css/settings.css')

        def rules(source, selector):
            found = []
            offset = 0
            while True:
                start = source.find(selector + '{', offset)
                if start < 0:
                    return found
                found.append(source[start:source.index('}', start) + 1])
                offset = start + len(selector) + 1

        def rule(source, selector):
            return rules(source, selector)[0]

        def assert_rule_contains(source, selector, declaration):
            self.assertTrue(
                any(declaration in candidate for candidate in rules(source, selector)),
                msg=f'{selector} 缺少 {declaration}',
            )

        self.assertIn('--scrollbar-size:10px', tokens)
        self.assertIn('html{scrollbar-gutter:stable', tokens)
        self.assertIn('*{scrollbar-width:thin;scrollbar-color:', tokens)
        self.assertIn('*::-webkit-scrollbar-thumb:hover', tokens)
        self.assertIn('@media (forced-colors:active)', tokens)
        self.assertIn('--scrollbar-thumb:', rule(tokens, 'body.light'))
        self.assertIn('scrollbar-gutter:stable', rule(tokens, 'textarea'))
        self.assertIn('scrollbar-gutter:stable', rule(tokens, '.app-select__menu'))

        for selector in ('.hist', '.pop'):
            assert_rule_contains(app, selector, 'scrollbar-gutter:stable')
            assert_rule_contains(app, selector, 'overscroll-behavior:contain')
        self.assertIn('overscroll-behavior-x:contain', rule(app, '.markdown pre'))
        self.assertIn('scrollbar-width:none', app)
        self.assertIn('.top-actions::-webkit-scrollbar{display:none}', app)

        for selector in (
            '.overlay',
            '.mlist',
            '.channel-list,.prompt-list',
            '.channel-detail,.prompt-detail',
            '.feedback-overlay',
        ):
            self.assertIn('scrollbar-gutter:stable', rule(settings, selector))
            self.assertIn('overscroll-behavior:contain', rule(settings, selector))
        self.assertIn('overscroll-behavior-x:contain', rule(settings, '.tablewrap'))

    def test_settings_pages_share_hierarchy_without_workspace_intro_rows(self):
        general = self.source(
            'frontend/src/components/settings/GeneralSettings.vue')
        channel = self.source(
            'frontend/src/components/settings/ChannelSettings.vue')
        prompt = self.source(
            'frontend/src/components/settings/PromptSettings.vue')
        usage = self.source(
            'frontend/src/components/settings/UsageSettings.vue')
        styles = self.source('static/css/settings.css')

        self.assertIn('class="settings-page general-settings"', general)
        self.assertIn('class="settings-page usage-settings"', usage)
        self.assertIn('.aboutcard,.settings-page,', styles)
        self.assertIn('.settings-page__head{', styles)
        self.assertIn('.settings-section{', styles)
        self.assertIn('.settings-note{', styles)

        channel_workspace = channel.index(
            '<div class="channel-workspace">')
        channel_note = channel.index('<div class="settings-note">')
        channel_detail = channel.index(
            '<div class="channel-detail__body">')
        self.assertLess(channel_workspace, channel_detail)
        self.assertLess(channel_detail, channel_note)

        prompt_workspace = prompt.index('<div class="prompt-workspace">')
        prompt_note = prompt.index('<div class="settings-note">')
        prompt_detail = prompt.index('<div class="prompt-detail__body">')
        self.assertLess(prompt_workspace, prompt_detail)
        self.assertLess(prompt_detail, prompt_note)

    def test_responsive_workspace_layers_preserve_outer_card_radius(self):
        styles = self.source('static/css/settings.css')
        responsive = styles[styles.index('@media (max-width:700px){'):]

        self.assertIn(
            '.channel-sidebar,.prompt-sidebar{'
            'border-radius:var(--radius-popover) '
            'var(--radius-popover) 0 0}',
            responsive,
        )
        self.assertIn(
            '.channel-detail,.prompt-detail{'
            'border-radius:0 0 var(--radius-popover) '
            'var(--radius-popover)}',
            responsive,
        )

    def test_desktop_settings_shell_has_stable_height_and_scrolling_panels(self):
        dialog = self.source('frontend/src/components/SettingsDialog.vue')
        styles = self.source('static/css/settings.css')
        mobile = styles[styles.index('@media (max-width:700px){'):]

        self.assertEqual(dialog.count('class="settings-tabpanel'), 5)
        self.assertEqual(
            dialog.count(
                'class="settings-tabpanel settings-tabpanel--workspace"'),
            2,
        )
        self.assertIn(
            '#settings .panel{height:min(760px,calc(100dvh - 48px));'
            'min-height:0;display:grid;grid-template-rows:auto '
            'minmax(0,1fr)}',
            styles,
        )
        self.assertIn(
            '.settings-tabpanel{min-height:0;overflow-y:auto;',
            styles,
        )
        self.assertIn(
            '#settings .panel{height:auto;min-height:100vh;'
            'min-height:100dvh;display:block}',
            mobile,
        )

    def test_usage_note_spacing_and_settings_hide_scrollbar_tracks(self):
        styles = self.source('static/css/settings.css')

        self.assertIn(
            '.statgrid+.settings-note{margin-top:10px}',
            styles,
        )
        self.assertIn(
            '#settings,#settings *{scrollbar-width:none;'
            '-ms-overflow-style:none}',
            styles,
        )
        self.assertIn(
            '#settings::-webkit-scrollbar,'
            '#settings *::-webkit-scrollbar{display:none}',
            styles,
        )

    def test_profile_operations_save_current_edits_before_refreshing(self):
        general = self.source(
            'frontend/src/components/settings/GeneralSettings.vue')

        def function_slice(name, next_name):
            start = general.index(f'async function {name}')
            end = general.index(f'async function {next_name}', start)
            return general[start:end]

        operations = (
            ('switchSelected', 'createProfile', "'load'"),
            ('createProfile', 'saveAsProfile', "'new'"),
            ('saveAsProfile', 'renameSelected', "'save'"),
            ('renameSelected', 'exportProfile', "'rename'"),
            ('deleteSelected', 'loadStorage', "'del'"),
        )
        for function_name, next_name, action in operations:
            with self.subTest(function=function_name):
                body = function_slice(function_name, next_name)
                save = body.index('await arena.saveConfig()')
                profile_action = body.index(
                    f'await arena.profileAction({action}')
                self.assertLess(save, profile_action)

        self.assertIn(
            'const canDeleteProfile = computed(() => '
            'Boolean(selectedProfile.value) && !isCurrentSelected.value',
            general,
        )
        self.assertIn(':disabled="!canDeleteProfile"', general)
        self.assertIn(
            "notify('当前正在使用的方案不能删除，请先切换到其他方案'",
            general,
        )
        self.assertIn("Array.from(cleaned).slice(0, 40).join('')", general)
        self.assertIn(
            "if (!name) throw new Error('请输入有效的方案名称')",
            general,
        )
        self.assertIn('selectedProfile.value = name', general)
        self.assertIn('已选中但尚未切换', general)

    def test_frontend_sources_are_typed_vue_components(self):
        component_files = sorted((ROOT / 'frontend/src/components').rglob('*.vue'))
        self.assertGreaterEqual(len(component_files), 10)
        for path in component_files:
            with self.subTest(path=path.name):
                source = path.read_text(encoding='utf-8')
                self.assertIn('<template>', source)
                self.assertIn('lang="ts"', source)
                self.assertNotRegex(
                    source, r'\son(?:click|change|input|keydown)\s*=')


if __name__ == '__main__':
    unittest.main()
