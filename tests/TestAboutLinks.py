import os
import subprocess
import sys
import textwrap
import unittest

from src.config import config


QQ_GROUP_URL = 'https://qm.qq.com/q/gkZUCKG3x6'
GITHUB_URL = 'https://github.com/angelika3377/ok-spa-global'
DOWNLOAD_URL = f'{GITHUB_URL}/releases/latest'
FAQ_URL = 'https://yibotvt.github.io/docs/faq/'


class TestAboutLinks(unittest.TestCase):
    def test_config_exposes_qq_group_link(self):
        links = config['links']['default']
        self.assertEqual(links['qq_group'], QQ_GROUP_URL)
        self.assertEqual(links['github'], GITHUB_URL)
        self.assertEqual(links['download'], DOWNLOAD_URL)
        self.assertEqual(links['faq'], FAQ_URL)
        # ok-script copies the share value directly to the clipboard.
        self.assertEqual(links['share'], GITHUB_URL)

    def test_about_link_labels_are_translated_for_chinese_ui(self):
        from unittest.mock import patch

        from src.app_ui_i18n import _AppUiTranslator

        translator = _AppUiTranslator()
        with patch('src.app_ui_i18n.uses_simplified_chinese_ui', return_value=True):
            self.assertEqual(translator.translate('LinksBar', 'Download'), '下载')
            self.assertEqual(translator.translate('LinksBar', 'FAQ'), '常见问题')
            self.assertEqual(translator.translate('LinksBar', 'Share'), '分享链接')
        with patch('src.app_ui_i18n.uses_simplified_chinese_ui', return_value=False):
            self.assertIsNone(translator.translate('LinksBar', 'Download'))

    def test_about_page_opens_qq_group_link(self):
        # Run Qt in a child process: ok-script's theme singleton cannot be
        # rebuilt in-process after the QApplication is destroyed.
        script = textwrap.dedent(f"""
            from types import SimpleNamespace
            from unittest.mock import patch
            from PySide6.QtCore import QUrl
            from PySide6.QtWidgets import QApplication
            from ok.ui.qt.about import AboutTab as about_module
            from src.config import config

            app = QApplication([])
            page = about_module.AboutTab(config, pyappify_module=SimpleNamespace())
            try:
                button = page.link_buttons.get('qq_group')
                assert button is not None, page.link_buttons
                assert button.text() == 'QQ群', button.text()
                with patch.object(about_module.QDesktopServices, 'openUrl') as open_url:
                    button.click()
                open_url.assert_called_once_with(QUrl({QQ_GROUP_URL!r}))
                for key, url in (
                    ('download', {DOWNLOAD_URL!r}),
                    ('faq', {FAQ_URL!r}),
                ):
                    button = page.link_buttons.get(key)
                    assert button is not None, page.link_buttons
                    with patch.object(about_module.QDesktopServices, 'openUrl') as open_url:
                        button.click()
                    open_url.assert_called_once_with(QUrl(url))
                assert 'share' in page.link_buttons, page.link_buttons
            finally:
                page.deleteLater()
                app.processEvents()
        """)
        env = os.environ.copy()
        env['QT_QPA_PLATFORM'] = 'offscreen'
        result = subprocess.run(
            [sys.executable, '-c', script],
            cwd=os.path.dirname(os.path.dirname(os.path.abspath(__file__))),
            env=env, capture_output=True, text=True, encoding='utf-8', errors='replace', timeout=60,
        )
        self.assertEqual(result.returncode, 0, result.stdout + result.stderr)


if __name__ == '__main__':
    unittest.main()
