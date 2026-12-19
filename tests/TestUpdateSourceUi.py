import os
import subprocess
import sys
import textwrap
import unittest

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))


class TestUpdateSourceUi(unittest.TestCase):
    def test_source_controls_are_merged_into_app_update(self):
        # Keep Qt isolated from TestMain, which needs its own QApplication.
        script = textwrap.dedent("""
            from types import SimpleNamespace
            from PySide6.QtWidgets import QApplication
            from ok.ui.qt.about import AboutTab as about_ui
            from ok.ui.qt.about import MirrorChyan as mirror_ui
            from src.config import config
            from src.update_source_ui import install_update_source_ui

            app = QApplication([])

            class FakePyAppify:
                def __init__(self, info):
                    self.info = info

                def get_version_list(self, **kwargs):
                    return []

                def get_update_sources(self):
                    return self.info

                def set_update_source(self, source):
                    return self.info

            info = {
                'sources': ['github', 'mirrorchyan'],
                'selected': 'github',
                'chosen': False,
                'has_mirrorchyan_cdk': False,
                'mirrorchyan_rid': 'yiboTvT_ok-spa',
            }
            backend = FakePyAppify(info)
            about_ui.setup_mirrorchyan = lambda _config, _module: info
            assert install_update_source_ui()
            assert install_update_source_ui()
            assert about_ui.should_choose_source(info) is False
            assert mirror_ui.should_choose_source(info) is False

            page = about_ui.AboutTab(config, pyappify_module=backend)
            try:
                update_card = page.update_card
                source_card = page.mirrorchyan_card
                assert source_card is not None
                assert source_card.parent() is update_card
                assert not source_card.isHidden()
                assert all(section.widget is not source_card for section in page.sections)
                assert page.vBoxLayout.indexOf(source_card) == -1
                layout = update_card.layout()
                assert layout.itemAt(1).widget() is source_card
                assert layout.itemAt(layout.count() - 1).widget() is update_card.notes_edit
                for widget in (source_card.cdk_edit, source_card.save_button,
                               source_card.buy_button):
                    assert not widget.isHidden()
                assert source_card.source_combo.isHidden()
                assert source_card.source_label.isHidden()
                assert source_card.selected_source() == 'github'

                backend.info = dict(info, selected='mirrorchyan', has_mirrorchyan_cdk=True)
                source_card.refresh()
                assert source_card.selected_source() == 'mirrorchyan'
                assert source_card.cdk_edit.placeholderText() != 'MirrorChyan CD-KEY'
                for widget in (source_card.cdk_edit, source_card.save_button,
                               source_card.buy_button, source_card.status_label):
                    assert not widget.isHidden()
            finally:
                page.deleteLater()
                app.processEvents()
        """)
        env = os.environ.copy()
        env['QT_QPA_PLATFORM'] = 'offscreen'
        result = subprocess.run(
            [sys.executable, '-c', script], cwd=ROOT, env=env, capture_output=True,
            text=True, encoding='utf-8', errors='replace', timeout=60,
        )
        self.assertEqual(result.returncode, 0, result.stdout + result.stderr)


if __name__ == '__main__':
    unittest.main()
