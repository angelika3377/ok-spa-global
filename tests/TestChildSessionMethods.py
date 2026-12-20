"""Tests for selecting the ChildSession capture/interaction with the child session."""
from __future__ import annotations

import types
import unittest
from unittest.mock import patch

from ok.device.DeviceManager import (
    ChildSessionInteraction,
    DeviceManager,
    PyDirectInteraction,
    PynputInteraction,
)

from src import child_session_methods as methods
from src.child_session_methods import (
    _PREVIOUS_ATTRIBUTE,
    restore_methods_after_child_session,
    switch_to_child_session,
)


class _FakeDeviceManager:
    """Build a real DeviceManager instance without its heavy constructor."""

    @staticmethod
    def build(capture="WGC", interaction="Pynput", *, preferred="pc", child_session=True):
        manager = object.__new__(DeviceManager)
        manager.config = {"preferred": preferred, "capture": capture, "interaction": interaction}
        manager.device_dict = {
            "pc": {"device": "windows"},
            "emu": {"device": "adb"},
        }
        manager.child_session_config = {"resolution": (1920, 1080)} if child_session else None
        manager.windows_capture_config = {
            "capture_method": ["WGC", "BitBlt_RenderFull", "BitBlt"],
            "interaction": ["Pynput", "PyDirect"],
        }
        manager.in_child_session = False
        manager._temp_capture = None
        manager._temp_interaction = None
        manager.win_interaction_class = PynputInteraction
        manager.restarts = []
        manager.start = lambda: manager.restarts.append(
            (manager.config.get("capture"), manager.config.get("interaction"))
        )
        return manager


class TestChildSessionMethods(unittest.TestCase):
    def test_switch_pairs_capture_and_interaction_and_remembers_previous(self):
        manager = _FakeDeviceManager.build()

        self.assertTrue(switch_to_child_session(manager))

        self.assertEqual(manager.config["capture"], "ChildSession")
        self.assertEqual(manager.config["interaction"], "ChildSession")
        self.assertIs(manager.win_interaction_class, ChildSessionInteraction)
        self.assertEqual(getattr(manager, _PREVIOUS_ATTRIBUTE), ("WGC", "Pynput"))
        self.assertEqual(manager.restarts, [("ChildSession", "ChildSession")])

    def test_restore_puts_back_pydirect_when_it_was_the_previous_interaction(self):
        manager = _FakeDeviceManager.build(interaction="PyDirect")
        switch_to_child_session(manager)
        manager.restarts.clear()

        self.assertTrue(restore_methods_after_child_session(manager))

        self.assertEqual(manager.config["capture"], "WGC")
        self.assertEqual(manager.config["interaction"], "PyDirect")
        self.assertIs(manager.win_interaction_class, PyDirectInteraction)
        self.assertFalse(hasattr(manager, _PREVIOUS_ATTRIBUTE))
        # Upstream restarts once from set_capture and once from set_interaction.
        self.assertTrue(manager.restarts)
        self.assertEqual(set(manager.restarts), {("WGC", "PyDirect")})

    def test_restore_falls_back_to_first_available_interaction_when_unset(self):
        manager = _FakeDeviceManager.build(interaction="")
        self.assertTrue(switch_to_child_session(manager))
        self.assertEqual(getattr(manager, _PREVIOUS_ATTRIBUTE), ("WGC", "Pynput"))

        self.assertTrue(restore_methods_after_child_session(manager))

        self.assertEqual(manager.config["capture"], "WGC")
        self.assertEqual(manager.config["interaction"], "Pynput")

    def test_restore_keeps_a_capture_the_user_picked_in_the_meantime(self):
        manager = _FakeDeviceManager.build()
        switch_to_child_session(manager)
        manager.config["capture"] = "BitBlt"
        manager.config["interaction"] = "Pynput"

        self.assertFalse(restore_methods_after_child_session(manager))

        self.assertEqual(manager.config["capture"], "BitBlt")
        self.assertEqual(manager.config["interaction"], "Pynput")
        self.assertFalse(hasattr(manager, _PREVIOUS_ATTRIBUTE))

    def test_restore_without_a_previous_switch_changes_nothing(self):
        manager = _FakeDeviceManager.build(capture="ChildSession", interaction="ChildSession")

        self.assertFalse(restore_methods_after_child_session(manager))

        self.assertEqual(manager.config["capture"], "ChildSession")
        self.assertEqual(manager.config["interaction"], "ChildSession")

    def test_restore_without_restart_only_writes_the_saved_config(self):
        manager = _FakeDeviceManager.build()
        switch_to_child_session(manager)
        manager.restarts.clear()

        self.assertTrue(restore_methods_after_child_session(manager, restart=False))

        self.assertEqual(manager.config["capture"], "WGC")
        self.assertEqual(manager.config["interaction"], "Pynput")
        self.assertEqual(manager.restarts, [])

    def test_manual_child_session_capture_is_not_recorded(self):
        manager = _FakeDeviceManager.build(capture="ChildSession", interaction="ChildSession")
        manager.restarts.clear()

        self.assertTrue(switch_to_child_session(manager))

        self.assertFalse(hasattr(manager, _PREVIOUS_ATTRIBUTE))
        self.assertEqual(manager.config["capture"], "ChildSession")

    def test_switch_is_skipped_for_non_windows_or_nested_or_disabled_sessions(self):
        for manager in (
            _FakeDeviceManager.build(preferred="emu"),
            _FakeDeviceManager.build(child_session=False),
        ):
            with self.subTest(config=manager.config):
                self.assertFalse(switch_to_child_session(manager))
                self.assertEqual(manager.config["capture"], "WGC")
                self.assertEqual(manager.config["interaction"], "Pynput")

        nested = _FakeDeviceManager.build()
        nested.in_child_session = True
        self.assertFalse(switch_to_child_session(nested))
        self.assertEqual(nested.config["capture"], "WGC")
        self.assertFalse(switch_to_child_session(None))


class TestChildSessionHooks(unittest.TestCase):
    def _fake_modules(self, manager):
        class FakeTab:
            def __init__(self, device_manager):
                self.device_manager = device_manager
                self.calls = []
                self._stopping = False
                self._status = {}
                self._disposed = False

            def _apply_status(self, status):
                if status.get("generation") == 1:
                    self._status = status

            def enable_child_sessions(self, *args, **kwargs):
                self.calls.append("enable")
                return "enabled"

            def _on_login_complete(self, *args, **kwargs):
                self.calls.append("login")

            def stop_session(self, *args, **kwargs):
                self.calls.append("stop")
                return "stopped"

        class FakeManager:
            def __init__(self, config):
                self.config = dict(config)
                self.closed = []

            def close(self, *args, **kwargs):
                self.closed.append(dict(self.config))
                return "closed"

        tab_module = types.ModuleType("fake_child_session_tab")
        tab_module.ChildSessionTab = FakeTab
        manager_module = types.ModuleType("fake_device_manager")
        manager_module.DeviceManager = FakeManager
        return tab_module, manager_module

    def _install(self, manager):
        tab_module, manager_module = self._fake_modules(manager)
        with patch.object(methods, "guard_ui_patch", return_value=True):
            self.assertTrue(methods.install_child_session_methods(tab_module, manager_module))
        return tab_module.ChildSessionTab(manager), manager_module.DeviceManager

    def test_delayed_child_window_updates_the_run_bar_only_for_active_session(self):
        manager = _FakeDeviceManager.build(capture="ChildSession", interaction="ChildSession")
        manager.hwnd_window = types.SimpleNamespace(is_child_session=True)
        manager.capture_method = types.SimpleNamespace()
        tab, _ = self._install(manager)
        device = manager.get_preferred_device()
        ready = {"exists": True, "width": 1920, "height": 1080}
        tab._apply_status({"generation": 1, "agent": {"exists": False}})
        self.assertFalse(device["connected"])
        tab._apply_status({"generation": 1, "agent": ready})
        self.assertTrue(device["connected"])
        self.assertEqual(device["resolution"], "1920x1080")
        tab._apply_status({"generation": 0, "agent": None})
        self.assertTrue(device["connected"])
        tab._apply_status({"generation": 1, "agent": None})
        self.assertFalse(device["connected"])
        manager.config["capture"] = "WGC"
        tab._apply_status({"generation": 1, "agent": ready})
        self.assertFalse(device["connected"])

    def test_enable_login_and_stop_switch_then_restore(self):
        manager = _FakeDeviceManager.build()
        tab_class, _ = self._install(manager)
        tab = tab_class
        tab._stopping = True

        with patch("ok.child_session.win_api.is_enabled", return_value=True):
            self.assertEqual(tab.enable_child_sessions(), "enabled")
        self.assertEqual(manager.config["capture"], "ChildSession")
        self.assertEqual(manager.config["interaction"], "ChildSession")

        tab._on_login_complete()
        self.assertEqual(manager.config["capture"], "ChildSession")
        self.assertEqual(getattr(manager, _PREVIOUS_ATTRIBUTE), ("WGC", "Pynput"))

        tab.stop_session()
        self.assertEqual(manager.config["capture"], "WGC")
        self.assertEqual(manager.config["interaction"], "Pynput")
        self.assertEqual(tab.calls, ["enable", "login", "stop"])

    def test_enable_without_windows_child_sessions_leaves_methods_alone(self):
        manager = _FakeDeviceManager.build()
        tab, _ = self._install(manager)

        with patch("ok.child_session.win_api.is_enabled", return_value=False):
            tab.enable_child_sessions()

        self.assertEqual(manager.config["capture"], "WGC")
        self.assertEqual(manager.config["interaction"], "Pynput")
        self.assertFalse(hasattr(manager, _PREVIOUS_ATTRIBUTE))

    def test_stop_that_was_not_confirmed_keeps_the_child_session_methods(self):
        manager = _FakeDeviceManager.build()
        tab, _ = self._install(manager)
        with patch("ok.child_session.win_api.is_enabled", return_value=True):
            tab.enable_child_sessions()

        tab.stop_session()

        self.assertEqual(manager.config["capture"], "ChildSession")
        self.assertEqual(manager.config["interaction"], "ChildSession")

    def test_close_restores_the_saved_config_before_closing(self):
        tab_class, manager_class = self._install(_FakeDeviceManager.build())
        manager = manager_class({"capture": "ChildSession", "interaction": "ChildSession"})
        setattr(manager, _PREVIOUS_ATTRIBUTE, ("WGC", "Pynput"))

        self.assertEqual(manager.close(), "closed")

        self.assertEqual(manager.closed, [{"capture": "WGC", "interaction": "Pynput"}])
        self.assertFalse(hasattr(manager, _PREVIOUS_ATTRIBUTE))

    def test_installing_twice_wraps_each_hook_only_once(self):
        manager = _FakeDeviceManager.build()
        tab_module, manager_module = self._fake_modules(manager)
        with patch.object(methods, "guard_ui_patch", return_value=True):
            methods.install_child_session_methods(tab_module, manager_module)
            methods.install_child_session_methods(tab_module, manager_module)

        tab = tab_module.ChildSessionTab(manager)
        with patch("ok.child_session.win_api.is_enabled", return_value=True):
            tab.enable_child_sessions()
        tab._on_login_complete()
        tab.stop_session()

        self.assertEqual(tab.calls, ["enable", "login", "stop"])

    def test_mismatched_upstream_installs_nothing(self):
        manager = _FakeDeviceManager.build()
        tab_module, manager_module = self._fake_modules(manager)
        original_enable = tab_module.ChildSessionTab.enable_child_sessions
        original_close = manager_module.DeviceManager.close
        with patch.object(methods, "guard_ui_patch", return_value=False):
            self.assertFalse(methods.install_child_session_methods(tab_module, manager_module))
        self.assertIs(tab_module.ChildSessionTab.enable_child_sessions, original_enable)
        self.assertIs(manager_module.DeviceManager.close, original_close)

    def test_upstream_contract_lists_every_wrapped_attribute(self):
        self.assertEqual(
            methods.CHILD_SESSION_METHODS_REQUIREMENTS,
            {
                "ok.ui.qt.child_session.child_session_tab": (
                    "ChildSessionTab",
                    "ChildSessionTab.__init__",
                    "ChildSessionTab._apply_status",
                    "ChildSessionTab.enable_child_sessions",
                    "ChildSessionTab._on_login_complete",
                    "ChildSessionTab.stop_session",
                ),
                "ok.device.DeviceManager": (
                    "DeviceManager",
                    "DeviceManager.close",
                ),
            },
        )


if __name__ == "__main__":
    unittest.main()
