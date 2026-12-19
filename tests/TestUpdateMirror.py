import os
import unittest
from types import SimpleNamespace
from unittest.mock import Mock, patch

from src import update_mirror as um


class TestUpdateMirror(unittest.TestCase):
    def tearDown(self):
        if um._original_ordered_sources is not None:
            from pyappify import package_update
            package_update._ordered_sources = um._original_ordered_sources
            um._original_ordered_sources = None
        um._installed = False
        um._storage = None
        um._ui_installed = False

    def test_normalize_mirror(self):
        self.assertEqual(um.normalize_mirror(None), '')
        self.assertEqual(um.normalize_mirror('  '), '')
        self.assertEqual(um.normalize_mirror('off'), '')
        self.assertEqual(um.normalize_mirror('direct'), '')
        self.assertEqual(um.normalize_mirror('https://gh-proxy.com'), 'https://gh-proxy.com/')
        self.assertEqual(um.normalize_mirror('https://gh-proxy.com/'), 'https://gh-proxy.com/')
        self.assertEqual(um.normalize_mirror('https://m.example/{url}'), 'https://m.example/{url}')

    def test_rewrite_github_download_urls(self):
        mirror = 'https://gh-proxy.com/'
        release = 'https://github.com/yiboTvT/ok-spa/releases/download/v0.1.4/ok-spa.json'
        self.assertEqual(um.rewrite_github_url(release, mirror), mirror + release)
        latest = 'https://github.com/yiboTvT/ok-spa/releases/latest/download/ok-spa.json'
        self.assertEqual(um.rewrite_github_url(latest, mirror), mirror + latest)
        raw = 'https://raw.githubusercontent.com/yiboTvT/ok-spa/main/README.md'
        self.assertEqual(um.rewrite_github_url(raw, mirror), mirror + raw)
        template = 'https://m.example/fetch?u={url}'
        self.assertEqual(um.rewrite_github_url(release, template), template.replace('{url}', release))

    def test_non_github_urls_stay_direct(self):
        mirror = 'https://gh-proxy.com/'
        for url in (
            'https://api.github.com/repos/yiboTvT/ok-spa/releases',
            'https://mirrorchyan.example/download/ok-spa.zip',
            'https://objects.githubusercontent.com/signed-file',
            'http://github.com/yiboTvT/ok-spa/releases/download/v1/a.zip',
            'https://notgithub.com/yiboTvT/ok-spa',
        ):
            self.assertEqual(um.rewrite_github_url(url, mirror), url)
        release = 'https://github.com/yiboTvT/ok-spa/releases/download/v1/a.zip'
        self.assertEqual(um.rewrite_github_url(release, ''), release)

    def test_configured_mirror_reads_setting_and_env(self):
        um._storage = {um.STORAGE_KEY: 'https://gh-proxy.com'}
        with patch.dict(os.environ, {}, clear=False):
            os.environ.pop(um.ENV_MIRROR, None)
            self.assertEqual(um.configured_mirror(), 'https://gh-proxy.com/')
        with patch.dict(os.environ, {um.ENV_MIRROR: 'direct'}):
            self.assertEqual(um.configured_mirror(), '')
        with patch.dict(os.environ, {um.ENV_MIRROR: 'https://m.example/'}):
            self.assertEqual(um.configured_mirror(), 'https://m.example/')

    def test_save_mirror_strips_and_only_writes_changes(self):
        class FakeConfig(dict):
            def __init__(self):
                super().__init__({um.STORAGE_KEY: ''})
                self.writes = 0

            def __setitem__(self, key, value):
                self.writes += 1
                super().__setitem__(key, value)

        fake = FakeConfig()
        um._storage = fake
        um.save_mirror('  https://gh-proxy.com/  ')
        self.assertEqual(fake[um.STORAGE_KEY], 'https://gh-proxy.com/')
        self.assertEqual(fake.writes, 1)
        um.save_mirror('https://gh-proxy.com/')
        self.assertEqual(fake.writes, 1)
        um.save_mirror('   ')
        self.assertEqual(fake[um.STORAGE_KEY], '')
        self.assertEqual(fake.writes, 2)
        self.assertEqual(um.saved_mirror(), '')

    def test_update_card_gets_mirror_field(self):
        os.environ['QT_QPA_PLATFORM'] = 'offscreen'
        try:
            from PySide6.QtWidgets import QApplication, QLineEdit
            from ok.ui.qt.about import UpdateCard as update_card_module
        except Exception as e:
            self.skipTest(f'PySide6 unavailable: {e}')
        app = QApplication.instance() or QApplication([])
        original_init = update_card_module.UpdateCard.__init__
        um._storage = {um.STORAGE_KEY: 'https://gh-proxy.com/'}

        def fake_original_init(self, *args, **kwargs):
            from PySide6.QtWidgets import QVBoxLayout, QWidget
            super(update_card_module.UpdateCard, self).__init__()
            vbox = QVBoxLayout(self)
            vbox.addWidget(QWidget(self))
            vbox.addWidget(QWidget(self))

        with patch.object(update_card_module.UpdateCard, '__init__', fake_original_init):
            um.install_update_mirror_ui()
            card = update_card_module.UpdateCard()
        try:
            edit = card.findChild(QLineEdit)
            self.assertIsNotNone(edit)
            self.assertEqual(edit.text(), 'https://gh-proxy.com/')
            self.assertEqual(edit.toolTip(), um.mirror_tooltip())
            self.assertGreaterEqual(card.layout().itemAt(1).widget().layout().indexOf(edit), 0)
            edit.setText('https://m.example/')
            edit.editingFinished.emit()
            self.assertEqual(um.saved_mirror(), 'https://m.example/')
            self.assertEqual(um.configured_mirror(), 'https://m.example/')
        finally:
            update_card_module.UpdateCard.__init__ = original_init
            card.deleteLater()
            app.processEvents()

    def test_ordered_sources_follow_cdk_and_never_try_mirror_without_it(self):
        from pyappify import package_update
        github = {'type': package_update.SOURCE_GITHUB}
        mirrorchyan = {'type': package_update.SOURCE_MIRRORCHYAN}
        custom = {'type': 'http', 'url': 'https://updates.example/'}
        sources = [mirrorchyan, custom, github]
        with patch.object(package_update, '_cdk', return_value='') as cdk:
            ordered = um.ordered_update_sources('/app', sources)
        self.assertEqual(ordered, [github, custom])
        cdk.assert_called_once_with('/app')
        with patch.object(package_update, '_cdk', return_value='saved-cdk'):
            ordered = um.ordered_update_sources('/app', sources)
        self.assertEqual(ordered, [mirrorchyan, github, custom])

    def test_mirror_tooltip_follows_simplified_chinese_ui(self):
        with patch.object(um, '_uses_simplified_chinese_ui', return_value=True):
            self.assertEqual(um.mirror_tooltip(), um.MIRROR_TOOLTIP)
        with patch.object(um, '_uses_simplified_chinese_ui', return_value=False):
            self.assertEqual(um.mirror_tooltip(), um.MIRROR_TOOLTIP_EN)
            self.assertIn('Leave blank', um.mirror_tooltip())

    def test_installed_open_routes_release_index_through_mirror(self):
        from pyappify import package_range, package_update
        calls = []

        def fake_original(url, timeout, headers=None):
            calls.append((url, timeout, headers))
            response = Mock()
            response.__enter__ = Mock(return_value=response)
            response.__exit__ = Mock(return_value=False)
            response.read.return_value = b'{"version": "v0.1.4"}'
            return response

        with patch.object(package_update, '_open', fake_original), \
                patch.object(package_range.RemoteFile, '_open', Mock(name='original_range')), \
                patch.dict(os.environ, {um.ENV_MIRROR: 'https://gh-proxy.com/'}):
            um.install_update_mirror()
            index_url, base = package_update._index_location(
                {'type': package_update.SOURCE_GITHUB, 'repo': 'yiboTvT/ok-spa'},
                {'index_name': 'ok-spa.json'}, 'v0.1.4')
            index = package_update._get_json(index_url, 30)
            self.assertEqual(index['version'], 'v0.1.4')
            self.assertEqual(calls[0][0], 'https://gh-proxy.com/' + index_url)
            self.assertEqual(calls[0][1], 30)
            # Latest-index fallback used when the GitHub API is unavailable.
            latest = package_update.GITHUB_LATEST_DOWNLOAD.format(repo='yiboTvT/ok-spa', name='ok-spa.json')
            package_update._get_json(latest, 30)
            self.assertEqual(calls[1][0], 'https://gh-proxy.com/' + latest)

    def test_installed_open_keeps_api_direct_and_respects_off(self):
        from pyappify import package_range, package_update
        calls = []

        def fake_original(url, timeout, headers=None):
            calls.append(url)
            return Mock()

        api = 'https://api.github.com/repos/yiboTvT/ok-spa/releases?per_page=10'
        with patch.object(package_update, '_open', fake_original), \
                patch.object(package_range.RemoteFile, '_open', Mock(name='original_range')):
            with patch.dict(os.environ, {um.ENV_MIRROR: 'https://gh-proxy.com/'}):
                um.install_update_mirror()
                package_update._open(api, 30)
                self.assertEqual(calls[-1], api)
            with patch.dict(os.environ, {um.ENV_MIRROR: ''}):
                release = 'https://github.com/yiboTvT/ok-spa/releases/download/v1/a.zip'
                package_update._open(release, 30)
                self.assertEqual(calls[-1], release)

    def test_range_reads_go_through_mirror_and_skip_resolved_cache(self):
        from pyappify import package_range, package_update
        original_range = Mock(name='original_range')
        fake = SimpleNamespace(
            url='https://github.com/yiboTvT/ok-spa/releases/download/v0.1.4/ok-spa.zip',
            timeout=30, user_agent='pyappify-package-update',
            _resolved='https://objects.githubusercontent.com/signed-expiring-url')
        opened = Mock(return_value='response')
        with patch.object(package_update, '_open', Mock(name='original_open')), \
                patch.object(package_range.RemoteFile, '_open', original_range), \
                patch.object(um.urllib.request, 'urlopen', opened), \
                patch.dict(os.environ, {um.ENV_MIRROR: 'https://gh-proxy.com/'}):
            um.install_update_mirror()
            result = package_range.RemoteFile._open(fake, 100, 500)
            self.assertEqual(result, 'response')
            request = opened.call_args[0][0]
            self.assertEqual(request.full_url, 'https://gh-proxy.com/' + fake.url)
            self.assertEqual(request.get_header('Range'), 'bytes=100-499')
            self.assertEqual(request.get_header('User-agent'), 'pyappify-package-update')
            self.assertEqual(opened.call_args[1]['timeout'], 30)
            original_range.assert_not_called()

    def test_range_reads_stay_direct_when_mirror_off(self):
        from pyappify import package_range, package_update
        original_range = Mock(return_value='direct-response')
        with patch.object(package_update, '_open', Mock(name='original_open')), \
                patch.object(package_range.RemoteFile, '_open', original_range), \
                patch.object(um.urllib.request, 'urlopen', Mock(name='urlopen')), \
                patch.dict(os.environ, {um.ENV_MIRROR: ''}):
            um.install_update_mirror()
            fake = SimpleNamespace(url='https://github.com/a/b/releases/download/v1/a.zip')
            self.assertEqual(package_range.RemoteFile._open(fake, 0, 10), 'direct-response')
            original_range.assert_called_once_with(fake, 0, 10)

    def test_install_is_idempotent(self):
        from pyappify import package_range, package_update
        first_update = Mock()
        first_range = Mock()
        with patch.object(package_update, '_open', first_update), \
                patch.object(package_range.RemoteFile, '_open', first_range):
            um.install_update_mirror()
            wrapped_update = package_update._open
            wrapped_range = package_range.RemoteFile._open
            wrapped_sources = package_update._ordered_sources
            self.assertIsNot(wrapped_update, first_update)
            self.assertIsNot(wrapped_range, first_range)
            self.assertIs(wrapped_sources, um.ordered_update_sources)
            um.install_update_mirror()
            self.assertIs(package_update._open, wrapped_update)
            self.assertIs(package_range.RemoteFile._open, wrapped_range)
            self.assertIs(package_update._ordered_sources, wrapped_sources)


if __name__ == '__main__':
    unittest.main()
