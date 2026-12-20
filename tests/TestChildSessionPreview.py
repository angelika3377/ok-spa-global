"""Offscreen test of the actual ok-script tab with its native RDP view replaced."""
import os
from pathlib import Path
import subprocess
import sys
import textwrap
import unittest


class TestChildSessionPreview(unittest.TestCase):
    def test_expand_restore_and_next_connection_size(self):
        script = textwrap.dedent("""
            from types import SimpleNamespace
            from unittest.mock import patch
            from PySide6.QtCore import Signal
            from PySide6.QtWidgets import QApplication, QWidget, QVBoxLayout, QAbstractButton

            app = QApplication([])
            from ok.ui.qt.child_session import child_session_tab as page
            from src.child_session_methods import install_child_session_methods

            class View(QWidget):
                connected = Signal()
                login_complete = Signal()
                disconnected = Signal(int)
                logon_error = Signal(int)
                is_connected = True

                def set_view_only(self, value):
                    self.read_only = value

                def dispose(self):
                    pass

            settings = {"settings_open": True, "view_only": True}
            device = {"device": "windows"}
            capture = SimpleNamespace(_ok_spa_empty_frames=2)
            manager = SimpleNamespace(
                uses_child_session=lambda: True, get_preferred_device=lambda: device,
                hwnd_window=SimpleNamespace(is_child_session=True), capture_method=capture)
            config = {"child_session": {"resolution": (1920, 1080)}}
            assert install_child_session_methods()
            with (
                patch.object(page, "RdpView", View),
                patch.object(page.host, "settings", return_value=settings),
                patch.object(page.host, "sync_agent_config"),
                patch.object(page.ChildSessionTab, "refresh"),
                patch.object(page.ChildSessionTab, "_maybe_auto_start"),
                patch.object(page.ChildSessionTab, "_update_audio"),
                patch.object(page.ChildSessionTab, "_release_audio"),
                patch("src.ui_text.uses_simplified_chinese_ui", return_value=True),
            ):
                window = QWidget()
                window.resize(760, 650)
                layout = QVBoxLayout(window)
                tab = page.ChildSessionTab(config, manager, parent=window)
                layout.addWidget(tab)
                window.show()
                app.processEvents()
                info = {"exists": True, "width": 1920, "height": 1080, "elevated": True}
                tab.status_ready.emit({"agent": info, "generation": 0})
                assert "等待新画面" in tab.info_label.text()
                assert device["connected"]
                capture._ok_spa_empty_frames = 0
                tab.status_ready.emit({"agent": info, "generation": 0})
                assert "等待新画面" not in tab.info_label.text()
                expand = tab.findChild(QAbstractButton, "child_session_expand")
                low = tab.findChild(QAbstractButton, "child_session_720p")
                initial = tab.view.height()
                assert tab.settings_group.isVisible()
                expand.click()
                app.processEvents()
                assert window.isMaximized() and tab.view.height() > initial
                assert not tab.settings_group.isVisible()
                assert tab.view.parent() is tab.aspect_view and tab.view.read_only
                assert tab.start_button.isVisible() and tab.view_only_switch.isVisible()
                expand.click()
                app.processEvents()
                assert not window.isMaximized() and tab.settings_group.isVisible()
                assert settings == {"settings_open": True, "view_only": True}
                tab.settings_button.click()
                window.showMaximized()
                expand.click()
                expand.click()
                assert window.isMaximized() and tab.settings_group.isHidden()
                low.click()
                assert tab.resolution == (1280, 720)
                assert config["child_session"]["resolution"] == (1920, 1080)
                low.click()
                assert tab.resolution == (1920, 1080)
                tab.dispose()
                window.close()
            print("preview ok")
        """)
        result = subprocess.run(
            [sys.executable, "-c", script], cwd=Path(__file__).resolve().parents[1],
            env=dict(os.environ, QT_QPA_PLATFORM="offscreen", PYTHONIOENCODING="utf-8"),
            capture_output=True, text=True, encoding="utf-8", errors="replace", timeout=60,
        )
        self.assertEqual(result.returncode, 0, result.stdout + result.stderr)
        self.assertIn("preview ok", result.stdout)
