"""Offline tests for crash-safe JSON config I/O and its installer."""

from __future__ import annotations

import json
import tempfile
import types
import unittest
from pathlib import Path

from src.config_guard import (
    atomic_write_json,
    backup_corrupt_json,
    install_config_guard,
    read_json_file_safely,
)


def _module(name, **attributes):
    module = types.ModuleType(name)
    module.__dict__.update(attributes)
    return module


class TestConfigGuardFiles(unittest.TestCase):
    def setUp(self):
        self._tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self._tmp.cleanup)
        self.root = Path(self._tmp.name)

    def test_atomic_write_round_trips_and_leaves_no_temp_file(self):
        path = self.root / "nested" / "config.json"

        self.assertTrue(atomic_write_json(path, {"name": "中文", "n": 3}))

        self.assertEqual({"name": "中文", "n": 3}, json.loads(path.read_text(encoding="utf-8")))
        self.assertEqual(["config.json"], [item.name for item in path.parent.iterdir()])

    def test_failed_write_keeps_the_previous_file(self):
        path = self.root / "config.json"
        atomic_write_json(path, {"good": True})

        with self.assertRaises(TypeError):
            atomic_write_json(path, {"bad": object()})

        self.assertEqual({"good": True}, json.loads(path.read_text(encoding="utf-8")))
        self.assertEqual(["config.json"], [item.name for item in self.root.iterdir()])

    def test_corrupt_file_is_reported_unreadable_and_copied_aside(self):
        path = self.root / "task.json"
        path.write_bytes(b'{"broken": ')

        self.assertIsNone(read_json_file_safely(path))

        backups = list(self.root.glob("task.corrupt-*.json"))
        self.assertEqual(1, len(backups))
        self.assertEqual(b'{"broken": ', backups[0].read_bytes())
        self.assertEqual(b'{"broken": ', path.read_bytes())

    def test_valid_and_missing_files_behave_like_the_framework_helper(self):
        path = self.root / "config.json"
        path.write_text('{"a": 1}', encoding="utf-8")

        self.assertEqual({"a": 1}, read_json_file_safely(path))
        self.assertIsNone(read_json_file_safely(self.root / "missing.json"))
        self.assertEqual([], list(self.root.glob("*.corrupt-*")))

    def test_backups_created_in_the_same_second_do_not_collide(self):
        path = self.root / "task.json"
        path.write_bytes(b"not json")

        first = backup_corrupt_json(path, now=1_800_000_000)
        second = backup_corrupt_json(path, now=1_800_000_000)

        self.assertIsNotNone(first)
        self.assertIsNotNone(second)
        self.assertNotEqual(first, second)
        self.assertEqual(b"not json", first.read_bytes())
        self.assertEqual(b"not json", second.read_bytes())

    def test_backup_of_missing_file_returns_none(self):
        self.assertIsNone(backup_corrupt_json(self.root / "missing.json"))


class TestConfigGuardInstaller(unittest.TestCase):
    def setUp(self):
        self._tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self._tmp.cleanup)
        self.root = Path(self._tmp.name)

        def original_read(file_path):
            with open(file_path, "r", encoding="utf-8") as file:
                return json.load(file)

        def original_write(file_path, data):
            with open(file_path, "w", encoding="utf-8") as file:
                json.dump(data, file)
            return True

        self.original_read = original_read
        self.original_write = original_write
        self.file_module = _module(
            "ok.util.file", read_json_file=original_read, write_json_file=original_write
        )
        self.config_module = _module(
            "ok.util.config", read_json_file=original_read, write_json_file=original_write
        )
        self.unrelated_module = _module("other.package", read_json_file=original_read)
        self.modules = {
            "ok.util.file": self.file_module,
            "ok.util.config": self.config_module,
            "other.package": self.unrelated_module,
        }

    def test_aliases_in_ok_modules_are_redirected_and_install_is_idempotent(self):
        self.assertTrue(install_config_guard(self.modules))

        safe_read = self.file_module.read_json_file
        safe_write = self.file_module.write_json_file
        self.assertIsNot(safe_read, self.original_read)
        self.assertIsNot(safe_write, self.original_write)
        self.assertIs(self.config_module.read_json_file, safe_read)
        self.assertIs(self.config_module.write_json_file, safe_write)
        self.assertIs(self.unrelated_module.read_json_file, self.original_read)

        path = self.root / "saved.json"
        self.assertTrue(self.config_module.write_json_file(path, {"a": 1}))
        self.assertEqual({"a": 1}, json.loads(path.read_text(encoding="utf-8")))

        self.assertTrue(install_config_guard(self.modules))
        self.assertIs(self.file_module.write_json_file, safe_write)
        self.assertIs(self.config_module.write_json_file, safe_write)

    def test_corrupt_read_through_the_alias_creates_a_backup(self):
        install_config_guard(self.modules)
        path = self.root / "config.json"
        path.write_bytes(b"{oops")

        self.assertIsNone(self.config_module.read_json_file(path))

        self.assertEqual(1, len(list(self.root.glob("config.corrupt-*.json"))))

    def test_missing_helpers_are_reported_not_raised(self):
        self.assertFalse(install_config_guard({"ok.util.file": _module("ok.util.file")}))
        self.assertFalse(install_config_guard({}))


class TestConfigGuardWithFrameworkConfig(unittest.TestCase):
    """Real ok.util.config.Config: corrupt file is preserved before the reset."""

    def test_corrupt_task_config_is_backed_up_then_reset(self):
        import ok.util.config as framework_config
        import ok.util.file as framework_file

        saved = (
            framework_file.read_json_file,
            framework_file.write_json_file,
            framework_config.read_json_file,
            framework_config.write_json_file,
        )
        self.addCleanup(lambda: self._restore(framework_file, framework_config, saved))

        self.assertTrue(install_config_guard())
        self._tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self._tmp.cleanup)
        folder = Path(self._tmp.name)
        corrupt = folder / "Example.json"
        corrupt.write_bytes(b'{"half": ')

        config = framework_config.Config("Example", {"half": 0, "other": 2}, folder=str(folder))

        self.assertEqual({"half": 0, "other": 2}, dict(config))
        self.assertEqual({"half": 0, "other": 2}, json.loads(corrupt.read_text(encoding="utf-8")))
        backups = list(folder.glob("Example.corrupt-*.json"))
        self.assertEqual(1, len(backups))
        self.assertEqual(b'{"half": ', backups[0].read_bytes())

    @staticmethod
    def _restore(framework_file, framework_config, saved):
        framework_file.read_json_file, framework_file.write_json_file = saved[0], saved[1]
        framework_config.read_json_file, framework_config.write_json_file = saved[2], saved[3]


if __name__ == "__main__":
    unittest.main()
