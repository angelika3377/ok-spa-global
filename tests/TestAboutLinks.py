import os
import subprocess
import sys
import textwrap
import unittest

from src.config import config


QQ_GROUP_URL = 'https://qm.qq.com/q/gkZUCKG3x6'


class TestAboutLinks(unittest.TestCase):
    def test_config_exposes_qq_group_link(self):
        self.assertEqual(config['links']['default']['qq_group'], QQ_GROUP_URL)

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
