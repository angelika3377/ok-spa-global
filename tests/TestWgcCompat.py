"""Offline tests for the Windows 10 WGC availability policy."""
import logging
from types import ModuleType, SimpleNamespace
import unittest

from src.wgc_compat import WGC_MIN_BUILD, install_wgc_compat, wgc_available


class TestWgcProbe(unittest.TestCase):
    def test_build_check_precedes_activation(self):
        called = []
        self.assertFalse(wgc_available(19040, activate=lambda: called.append(True),
                                       logger=logging.getLogger(__name__)))
        self.assertEqual(called, [])

    def test_windows_10_2004_and_newer_are_probed(self):
        called = []
        for build in (WGC_MIN_BUILD, 19045, 20348, 22631):
            self.assertTrue(wgc_available(build, activate=lambda: called.append(build)))
        self.assertEqual(called, [WGC_MIN_BUILD, 19045, 20348, 22631])

    def test_activation_failure_disables_wgc(self):
        def fail():
            raise OSError("GraphicsCaptureItem unavailable")
        self.assertFalse(wgc_available(19045, activate=fail))


class TestInstall(unittest.TestCase):
    def test_install_widens_probe_and_replaces_imported_aliases(self):
        original = lambda: False
        backend = SimpleNamespace(
            WINDOWS_BUILD_NUMBER=19045,
            windows_graphics_available=original,
        )
        facade = ModuleType("ok.util.window")
        facade.windows_graphics_available = original
        ok_package = ModuleType("ok")
        ok_package.windows_graphics_available = original
        device_manager = ModuleType("ok.device.DeviceManager")
        device_manager.windows_graphics_available = original
        unrelated = ModuleType("not_ok")
        unrelated.windows_graphics_available = original
        modules = {module.__name__: module
                   for module in (facade, ok_package, device_manager, unrelated)}

        self.assertTrue(install_wgc_compat(backend, facade, modules))
        self.assertIs(backend.windows_graphics_available, facade.windows_graphics_available)
        self.assertIs(ok_package.windows_graphics_available, facade.windows_graphics_available)
        self.assertIs(device_manager.windows_graphics_available, facade.windows_graphics_available)
        self.assertIs(unrelated.windows_graphics_available, original)
        self.assertTrue(facade.windows_graphics_available._ok_spa_wgc_compat)

        replaced = facade.windows_graphics_available
        self.assertTrue(install_wgc_compat(backend, facade, modules))
        self.assertIs(facade.windows_graphics_available, replaced)

    def test_install_retries_cleanly_when_probe_function_is_replaced(self):
        # Simulate only the backend failing to expose the expected API.
        missing = SimpleNamespace(WINDOWS_BUILD_NUMBER=19045)
        self.assertFalse(install_wgc_compat(missing, ModuleType("ok.util.window"), {}))


if __name__ == "__main__":
    unittest.main()
