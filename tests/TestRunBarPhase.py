from __future__ import annotations

import types
import unittest
from unittest.mock import patch

from src import run_bar_phase


class _FakeLabel:
    def __init__(self, text=""):
        self._text = text

    def text(self):
        return self._text

    def setText(self, text):
        self._text = text


class _BaseRunBar:
    def __init__(self, starting=True, text="Launching Silver Palace"):
        self._starting = starting
        self.message_label = _FakeLabel()
        self._own_text = text

    def refresh(self):
        self.message_label.setText(self._own_text if self._starting else "")


def _new_bar_class():
    class Bar(_BaseRunBar):
        pass

    return Bar


class TestRunBarPhase(unittest.TestCase):
    def tearDown(self):
        run_bar_phase.set_starting_phase("")

    def test_compose_appends_phase_once(self):
        self.assertEqual(run_bar_phase.compose_starting_message("Launching Silver Palace", "更新中"), "Launching Silver Palace · 更新中")
        self.assertEqual(run_bar_phase.compose_starting_message("", "更新中"), "更新中")
        self.assertEqual(run_bar_phase.compose_starting_message("Launching Silver Palace", ""), "Launching Silver Palace")
        self.assertEqual(run_bar_phase.compose_starting_message("更新中 · 更新中", "更新中"), "更新中 · 更新中")

    def test_set_and_clear_phase(self):
        run_bar_phase.set_starting_phase("  正在等待官方启动器窗口出现 ")
        self.assertEqual(run_bar_phase.starting_phase(), "正在等待官方启动器窗口出现")
        run_bar_phase.set_starting_phase(None)
        self.assertEqual(run_bar_phase.starting_phase(), "")

    def test_refresh_shows_the_stage_while_starting(self):
        Bar = _new_bar_class()
        run_bar_phase.set_starting_phase("官方启动器正在更新：下载中")
        with patch.object(run_bar_phase, "guard_ui_patch", return_value=True):
            installed = run_bar_phase.install_run_bar_phase(types.SimpleNamespace(RunBar=Bar))
        self.assertIs(installed, Bar)
        bar = Bar(starting=True)
        bar.refresh()
        self.assertEqual(bar.message_label.text(), "Launching Silver Palace · 官方启动器正在更新：下载中")

        idle = Bar(starting=False)
        idle.refresh()
        self.assertEqual(idle.message_label.text(), "")

    def test_refresh_without_phase_keeps_upstream_text(self):
        Bar = _new_bar_class()
        run_bar_phase.set_starting_phase("")
        with patch.object(run_bar_phase, "guard_ui_patch", return_value=True):
            run_bar_phase.install_run_bar_phase(types.SimpleNamespace(RunBar=Bar))
        bar = Bar(starting=True)
        bar.refresh()
        self.assertEqual(bar.message_label.text(), "Launching Silver Palace")

    def test_install_is_idempotent(self):
        Bar = _new_bar_class()
        with patch.object(run_bar_phase, "guard_ui_patch", return_value=True):
            first = run_bar_phase.install_run_bar_phase(types.SimpleNamespace(RunBar=Bar))
            wrapped = first.refresh
            second = run_bar_phase.install_run_bar_phase(types.SimpleNamespace(RunBar=Bar))
        self.assertIs(first, second)
        self.assertIs(first.refresh, wrapped)

    def test_guard_rejection_leaves_run_bar_untouched(self):
        Bar = _new_bar_class()
        original = Bar.refresh
        with patch.object(run_bar_phase, "guard_ui_patch", return_value=False):
            self.assertIsNone(run_bar_phase.install_run_bar_phase(types.SimpleNamespace(RunBar=Bar)))
        self.assertIs(Bar.refresh, original)
        self.assertFalse(getattr(Bar, "_ok_spa_launch_phase_installed", False))


if __name__ == "__main__":
    unittest.main()
