import sys
import tempfile
import unittest
from pathlib import Path
from unittest.mock import Mock, patch

from src.window_material import install_default_window_material, install_native_acrylic


class TestDefaultWindowMaterial(unittest.TestCase):
    def setUp(self):
        from ok.ui.qt.common import config as ui_config_module

        self.module = ui_config_module
        self.temp_dir = tempfile.TemporaryDirectory()
        self.addCleanup(self.temp_dir.cleanup)

    def _config(self, contents=None):
        path = Path(self.temp_dir.name) / "ui_config.json"
        if contents is not None:
            path.write_text(contents, encoding="utf-8")
        with patch.object(self.module, "DEFAULT_BACKDROP", "mica"):
            return self.module.UiConfig(str(path)), path

    def _install(self, config):
        with (
            patch.object(self.module, "DEFAULT_BACKDROP", "mica"),
            patch.object(self.module, "cfg", config),
        ):
            install_default_window_material()

    def test_fresh_and_fallback_configs_default_to_acrylic(self):
        for contents in (None, '{"backdrop": "invalid"}', '{"mica": true}'):
            with self.subTest(contents=contents):
                config, path = self._config(contents)
                self.assertEqual(config.backdrop, "mica")
                self._install(config)
                self.assertEqual(config.backdrop, "acrylic")
                self.assertEqual(path.read_text(encoding="utf-8") if path.exists() else None, contents)

    def test_explicit_saved_material_is_preserved(self):
        for material in ("mica", "none", "acrylic"):
            with self.subTest(material=material):
                config, _ = self._config('{"backdrop": "%s"}' % material)
                self._install(config)
                self.assertEqual(config.backdrop, material)

    def test_legacy_disabled_material_stays_disabled(self):
        config, _ = self._config('{"mica": false}')
        self.assertEqual(config.backdrop, "none")
        self._install(config)
        self.assertEqual(config.backdrop, "none")

    def test_unknown_preferred_material_is_rejected(self):
        with self.assertRaises(ValueError):
            install_default_window_material("glass")


class TestNativeAcrylic(unittest.TestCase):
    def setUp(self):
        from ok.ui.qt.kit.window import ContentLayer, KitWindow

        self.window_cls = KitWindow
        self.layer_cls = ContentLayer
        self.window_attrs = {
            name: KitWindow.__dict__[name]
            for name in ("_draws_mica", "_ok_spa_native_acrylic")
            if name in KitWindow.__dict__
        }
        self.layer_attrs = {
            name: ContentLayer.__dict__[name]
            for name in ("paintEvent", "_ok_spa_original_paint_event", "_ok_spa_transparent_acrylic")
            if name in ContentLayer.__dict__
        }

    def tearDown(self):
        for cls, saved in ((self.window_cls, self.window_attrs), (self.layer_cls, self.layer_attrs)):
            for name in ("_draws_mica", "_ok_spa_native_acrylic",
                         "paintEvent", "_ok_spa_original_paint_event", "_ok_spa_transparent_acrylic"):
                if name in saved:
                    setattr(cls, name, saved[name])
                elif name in cls.__dict__:
                    delattr(cls, name)

    def test_windows_keeps_the_acrylic_backdrop_for_the_whole_window(self):
        with patch.object(sys, "platform", "win32"):
            self.assertTrue(install_native_acrylic())
            self.assertTrue(install_native_acrylic())  # idempotent
        # Acrylic mode must no longer repaint Mica over everything below the title bar.
        self.assertFalse(self.window_cls._draws_mica(None))
        self.assertTrue(self.window_cls._ok_spa_native_acrylic)

    def test_content_layer_is_transparent_only_in_acrylic(self):
        from ok.ui.qt.kit.theme import Backdrop, theme

        with patch.object(sys, "platform", "win32"):
            install_native_acrylic()
        sentinel = Mock(return_value="painted")
        with patch.object(self.layer_cls, "_ok_spa_original_paint_event", sentinel):
            with patch.object(theme, "backdrop", return_value=Backdrop.ACRYLIC):
                self.assertIsNone(self.layer_cls.paintEvent(object(), "event"))
                sentinel.assert_not_called()
            for backdrop in (Backdrop.MICA, Backdrop.NONE):
                sentinel.reset_mock()
                with patch.object(theme, "backdrop", return_value=backdrop):
                    self.assertEqual(self.layer_cls.paintEvent(object(), "event"), "painted")
                sentinel.assert_called_once()
        self.assertTrue(self.layer_cls._ok_spa_transparent_acrylic)

    def test_other_platforms_are_left_alone(self):
        before_window = self.window_cls.__dict__.get("_draws_mica")
        before_layer = self.layer_cls.__dict__.get("paintEvent")
        with patch.object(sys, "platform", "linux"):
            self.assertFalse(install_native_acrylic())
        self.assertIs(self.window_cls.__dict__.get("_draws_mica"), before_window)
        self.assertIs(self.layer_cls.__dict__.get("paintEvent"), before_layer)


if __name__ == "__main__":
    unittest.main()
