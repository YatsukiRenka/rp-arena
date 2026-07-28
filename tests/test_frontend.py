# -*- coding: utf-8 -*-
# SPDX-License-Identifier: AGPL-3.0-only
import json
from pathlib import Path
import unittest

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
