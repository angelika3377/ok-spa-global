import ast
import sys
import types
import unittest
from pathlib import Path
from unittest.mock import patch

from src.compat.ok_script import install as install_ok_compat


def _module(name, **attributes):
    module = types.ModuleType(name)
    module.__dict__.update(attributes)
    return module


class TestOkScriptCompatibilityFacade(unittest.TestCase):
    def setUp(self):
        self.events = []

    def _installer(self, label):
        def install(*args, **kwargs):
            self.events.append((label, args, kwargs))

        return install

    def _modules(self):
        return {
            "src.config_guard": _module(
                "src.config_guard",
                install_config_guard=self._installer("config_guard"),
            ),
            "src.capture_health": _module(
                "src.capture_health",
                install_capture_health=self._installer("capture_health"),
            ),
            "src.capture_fallback": _module(
                "src.capture_fallback",
                install_capture_fallback=self._installer("capture_fallback"),
            ),
            "src.child_session_capture": _module(
                "src.child_session_capture",
                install_child_session_capture=self._installer("child_session_capture"),
            ),
            "src.wgc_compat": _module(
                "src.wgc_compat", install_wgc_compat=self._installer("wgc")
            ),
            "src.screenshot_privacy": _module(
                "src.screenshot_privacy",
                install_screenshot_privacy=self._installer("privacy"),
            ),
            "src.error_screenshots": _module(
                "src.error_screenshots",
                install_error_screenshots=self._installer("error_screenshots"),
            ),
            "src.log_export": _module(
                "src.log_export", install_log_export=self._installer("log_export")
            ),
            "src.shortcut_policy": _module(
                "src.shortcut_policy", disable_auto_shortcuts=self._installer("shortcuts")
            ),
            "src.startup_policy": _module(
                "src.startup_policy",
                disable_auto_start_game=self._installer("autostart"),
                prefer_manual_child_session_start=self._installer("child_session"),
            ),
            "src.child_session_python": _module(
                "src.child_session_python",
                install_child_session_python_patch=self._installer("child_session_python"),
            ),
            "src.child_session_launch_guard": _module(
                "src.child_session_launch_guard",
                install_child_session_launch_guard=self._installer("child_session_launch_guard"),
            ),
            "src.child_session_launch": _module(
                "src.child_session_launch",
                install_child_session_game_launch=self._installer("child_session_launch"),
            ),
            "src.mcp_task_guard": _module(
                "src.mcp_task_guard", install_mcp_task_guard=self._installer("mcp")
            ),
            "src.update_mirror": _module(
                "src.update_mirror",
                install_update_mirror=self._installer("mirror"),
                install_update_mirror_ui=self._installer("mirror_ui"),
            ),
            "src.update_versions": _module(
                "src.update_versions", install_update_versions=self._installer("versions")
            ),
            "src.dev_update_source": _module(
                "src.dev_update_source",
                install_dev_update_source=self._installer("dev_source"),
            ),
            "src.update_source_ui": _module(
                "src.update_source_ui", install_update_source_ui=self._installer("source_ui")
            ),
            "src.update_changelog_ui": _module(
                "src.update_changelog_ui",
                install_update_changelog_ui=self._installer("changelog_ui"),
            ),
            "src.task_ui_i18n": _module(
                "src.task_ui_i18n", install_task_ui_i18n=self._installer("task_i18n")
            ),
            "src.template_groups_ui": _module(
                "src.template_groups_ui",
                install_template_groups=self._installer("template_groups"),
            ),
            "src.ui_polish": _module(
                "src.ui_polish", install_ui_polish=self._installer("ui_polish")
            ),
            "src.run_bar_phase": _module(
                "src.run_bar_phase", install_run_bar_phase=self._installer("run_bar_phase")
            ),
            "src.child_session_methods": _module(
                "src.child_session_methods",
                install_child_session_methods=self._installer("child_session_methods"),
            ),
        }

    def _call(self, *args, **kwargs):
        with patch.dict(sys.modules, self._modules()):
            install_ok_compat(*args, **kwargs)
        return self.events

    def test_preconstruction_installs_foundations_and_wgc_probe(self):
        events = self._call()

        self.assertEqual(
            events,
            [
                ("config_guard", (), {}),
                ("capture_health", (), {}),
                ("capture_fallback", (), {}),
                ("child_session_capture", (), {}),
                ("wgc", (), {}),
            ],
        )

    def test_full_mode_preserves_startup_order_and_forwards_rid(self):
        app = object()
        events = self._call(app, rid="test-rid")

        self.assertEqual(
            events,
            [
                ("config_guard", (), {}),
                ("capture_health", (), {}),
                ("capture_fallback", (), {}),
                ("child_session_capture", (), {}),
                ("privacy", (app,), {}),
                ("error_screenshots", (app,), {}),
                ("log_export", (), {}),
                ("child_session_python", (), {}),
                ("child_session_launch_guard", (), {}),
                ("shortcuts", (app,), {}),
                ("autostart", (app,), {}),
                ("child_session", (), {}),
                ("child_session_launch", (app,), {}),
                ("mcp", (), {}),
                ("mirror", (), {}),
                ("versions", (), {}),
                ("dev_source", ("test-rid",), {}),
                ("source_ui", (), {}),
                ("mirror_ui", (), {}),
                ("changelog_ui", (), {}),
                ("task_i18n", (), {}),
                ("template_groups", (), {}),
                ("ui_polish", (), {}),
                ("run_bar_phase", (), {}),
                ("child_session_methods", (), {}),
            ],
        )

    def test_minimal_mode_keeps_debug_and_web_launchers_light(self):
        app = object()
        events = self._call(app, mode="minimal", rid="ignored")

        self.assertEqual(
            events,
            [
                ("config_guard", (), {}),
                ("capture_health", (), {}),
                ("capture_fallback", (), {}),
                ("child_session_capture", (), {}),
                ("error_screenshots", (app,), {}),
                ("log_export", (), {}),
                ("child_session_python", (), {}),
                ("child_session_launch_guard", (), {}),
                ("shortcuts", (app,), {}),
                ("autostart", (app,), {}),
                ("child_session", (), {}),
                ("child_session_launch", (app,), {}),
                ("task_i18n", (), {}),
                ("template_groups", (), {}),
                ("ui_polish", (), {}),
                ("run_bar_phase", (), {}),
                ("child_session_methods", (), {}),
            ],
        )

    def test_unknown_mode_fails_before_installing_anything(self):
        with self.assertRaises(ValueError):
            self._call(object(), mode="unknown")

        self.assertEqual(self.events, [])

    def test_entry_points_only_call_the_facade(self):
        root = Path(__file__).resolve().parent.parent
        legacy_names = {
            "install_wgc_compat",
            "install_screenshot_privacy",
            "install_error_screenshots",
            "install_log_export",
            "disable_auto_shortcuts",
            "disable_auto_start_game",
            "install_mcp_task_guard",
            "install_update_mirror",
            "install_update_mirror_ui",
            "install_update_versions",
            "install_dev_update_source",
            "install_update_source_ui",
            "install_update_changelog_ui",
            "install_task_ui_i18n",
            "install_template_groups",
            "install_ui_polish",
        }
        for filename, expected_calls in (
            ("main.py", 2),
            ("main_debug.py", 2),
            ("web_main.py", 2),
        ):
            tree = ast.parse((root / filename).read_text(encoding="utf-8"), filename)
            imported = {
                alias.name
                for node in ast.walk(tree)
                if isinstance(node, ast.ImportFrom)
                for alias in node.names
            }
            self.assertFalse(imported & legacy_names, filename)
            calls = [
                node
                for node in ast.walk(tree)
                if isinstance(node, ast.Call)
                and isinstance(node.func, ast.Name)
                and node.func.id == "install_ok_compat"
            ]
            self.assertEqual(len(calls), expected_calls, filename)


if __name__ == "__main__":
    unittest.main()
