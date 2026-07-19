# -*- coding: utf-8 -*-
# SPDX-License-Identifier: AGPL-3.0-only
import unittest

import rp_arena


class FrontendLayoutTests(unittest.TestCase):
    def setUp(self):
        self.client = rp_arena.app.test_client()

    def test_index_uses_versioned_static_assets(self):
        response = self.client.get('/')
        self.assertEqual(response.status_code, 200)
        page = response.get_data(as_text=True)
        self.assertNotIn('<style', page)
        self.assertNotIn('<script>', page)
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


if __name__ == '__main__':
    unittest.main()
