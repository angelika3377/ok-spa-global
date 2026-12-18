import os
import subprocess
import sys
import textwrap
import unittest

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))


class TestUpdateSourceUi(unittest.TestCase):
    def test_mirrorchyan_controls_follow_the_selected_source(self):
        # Keep Qt isolated from TestMain, which needs its own QApplication.
        script = textwrap.dedent("""
            from PySide6.QtWidgets import QApplication
            from ok.ui.qt.about.MirrorChyan import MirrorChyanCard
            from src.update_source_ui import install_update_source_ui

            app = QApplication([])

            class FakePyAppify:
                def __init__(self, info):
                    self.info = info

                def get_update_sources(self):
                    return self.info

                def set_update_source(self, source):
                    self.info = dict(self.info, selected=source)
                    return self.info

            info = {
                'sources': ['github', 'mirrorchyan'],
                'selected': 'github',
                'chosen': True,
                'has_mirrorchyan_cdk': True,
                'mirrorchyan_rid': 'yiboTvT_ok-spa',
            }
            assert install_update_source_ui()
            assert install_update_source_ui()
            backend = FakePyAppify(info)
            card = MirrorChyanCard({'mirrorchyan_rid': 'yiboTvT_ok-spa'}, backend, info)
            assert card.selected_source() == 'github'
            for widget in (card.cdk_edit, card.save_button, card.buy_button, card.status_label):
                assert widget.isHidden()

            card.source_combo.setCurrentIndex(1)
            assert card.selected_source() == 'mirrorchyan'
            for widget in (card.cdk_edit, card.save_button, card.buy_button):
                assert not widget.isHidden()
            assert not card.status_label.isHidden()
            assert backend.info['has_mirrorchyan_cdk']

            card.source_combo.setCurrentIndex(0)
            assert card.selected_source() == 'github'
            for widget in (card.cdk_edit, card.save_button, card.buy_button, card.status_label):
                assert widget.isHidden()
            assert backend.info['has_mirrorchyan_cdk']
            card.deleteLater()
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
