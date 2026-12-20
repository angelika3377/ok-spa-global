import importlib.util
import unittest
from pathlib import Path
from unittest.mock import patch

import pyappify
import pyappify.updates


ROOT = Path(__file__).resolve().parents[1]


def load_config_module():
    spec = importlib.util.spec_from_file_location(
        "src._config_runtime_version_test", ROOT / "src" / "config.py"
    )
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


class TestPackagedVersion(unittest.TestCase):
    def load_config(self, *, package_install, launcher, app_version):
        with patch.object(pyappify, "is_package_install", return_value=package_install), \
                patch.object(pyappify.updates, "uses_launcher", return_value=launcher), \
                patch.object(pyappify, "app_version", app_version):
            return load_config_module()

    def test_http_package_uses_bundled_release_version(self):
        module = self.load_config(package_install=True, launcher=False, app_version="v0.15.7")
        self.assertEqual(module.version, "v0.15.7")
        self.assertEqual(module.config["version"], "v0.15.7")
        self.assertFalse(module.config["mcp"]["enabled"])

    def test_git_launcher_install_uses_launcher_version(self):
        module = self.load_config(package_install=False, launcher=True, app_version="v0.15.7")
        self.assertEqual(module.version, "v0.15.7")
        self.assertFalse(module.config["mcp"]["enabled"])

    def test_packaged_without_version_is_not_development(self):
        module = self.load_config(package_install=True, launcher=False, app_version=None)
        self.assertEqual(module.version, "packaged")
        self.assertFalse(module.config["mcp"]["enabled"])

    def test_source_checkout_stays_on_development_version(self):
        module = self.load_config(package_install=False, launcher=False, app_version="v0.15.7")
        self.assertEqual(module.version, "dev")
        self.assertEqual(module.config["version"], "dev")
        self.assertTrue(module.config["mcp"]["enabled"])


if __name__ == "__main__":
    unittest.main()
