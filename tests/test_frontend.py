# -*- coding: utf-8 -*-
# SPDX-License-Identifier: AGPL-3.0-only
import unittest

import rp_arena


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

    def test_index_uses_versioned_static_assets(self):
        response = self.client.get('/')
        self.assertEqual(response.status_code, 200)
        page = response.get_data(as_text=True)
        self.assertNotIn('<style', page)
        self.assertNotIn('<script>', page)
        self.assertIn('type="importmap"', page)
        self.assertIn('type="module"', page)
        self.assertNotRegex(page, r'\son(?:click|change|input|keydown)\s*=')
        for asset in (
            'css/tokens.css', 'css/app.css', 'css/settings.css',
            'js/api.js', 'js/state.js', 'js/render.js', 'js/sessions.js',
            'js/settings.js', 'js/about.js', 'js/main.js',
        ):
            self.assertIn(f'/static/{asset}?v={rp_arena.APP_VERSION}', page)

    def test_static_assets_are_served(self):
        for asset in ('css/tokens.css', 'css/app.css', 'css/settings.css',
                      'js/api.js', 'js/state.js', 'js/render.js',
                      'js/sessions.js', 'js/settings.js', 'js/about.js',
                      'js/main.js'):
            with self.subTest(asset=asset):
                response = self.client.get('/static/' + asset)
                try:
                    self.assertEqual(response.status_code, 200)
                finally:
                    response.close()

    def test_review_optimizations_are_present(self):
        page = self.get_text('/')
        self.assertIn('id="i-stop"', page)
        self.assertIn('aria-label="向所有会话群发"', page)
        self.assertIn('class="top-dock"', page)
        self.assertIn('class="broadcast-dock"', page)
        self.assertIn('id="up_status" role="status" aria-live="polite"', page)

        sessions = self.get_text('/static/js/sessions.js')
        self.assertIn('new AbortController()', sessions)
        self.assertIn('signal: controller.signal', sessions)
        self.assertIn('function sendOrStop', sessions)

        state = self.get_text('/static/js/state.js')
        self.assertIn('activeSends: new Map()', state)

        render = self.get_text('/static/js/render.js')
        self.assertIn('const autoMin =', render)
        self.assertIn('Math.min(autoFit, itemCount)', render)

        settings = self.get_text('/static/js/settings.js')
        self.assertIn('function trapDialogFocus', settings)
        main = self.get_text('/static/js/main.js')
        self.assertIn("'ArrowLeft'", main)

    def test_frontend_uses_native_modules_without_inline_handlers(self):
        page = self.get_text('/')
        self.assertIn('@rpa/api', page)
        self.assertIn('js/main.js', page)

        for asset in ('render.js', 'sessions.js', 'settings.js', 'about.js', 'main.js'):
            source = self.get_text('/static/js/' + asset)
            self.assertIn("from '@rpa/", source)
            self.assertNotRegex(source, r'\son(?:click|change|input|keydown)\s*=')


if __name__ == '__main__':
    unittest.main()
