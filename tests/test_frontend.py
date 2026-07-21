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
