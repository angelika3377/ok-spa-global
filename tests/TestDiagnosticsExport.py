"""Offline tests for environment / capture / redacted-config diagnostics."""

from __future__ import annotations

import json
import tempfile
import unittest
import zipfile
from pathlib import Path

from src import diagnostics_export, log_export


class TestRedaction(unittest.TestCase):
    def test_sensitive_keys_paths_urls_and_emails_are_replaced(self):
        raw = {
            "SMTP Password": "hunter2",
            "Telegram Bot Token": "123:abc",
            "Game Path": "D:\\Games\\Secret Game\\game.exe",
            "Bark Device Key": "device-secret",
            "apiKey": "sk-live-123",
            "user_name": "someone",
            "normal_option": 5,
            "regions": {"left": 0.1, "right": 0.9},
            "nested": [
                {"cookie": "session-cookie"},
                "mail me at someone@example.com",
                "https://example.com/hook?token=abc",
                "log at C:\\Users\\me\\AppData\\Roaming\\file.log",
            ],
            "object": object(),
        }

        cleaned = diagnostics_export.redact_config_value(raw)
        text = json.dumps(cleaned, ensure_ascii=False)

        for secret in ("hunter2", "123:abc", "Secret Game", "device-secret", "sk-live-123", "someone", "session-cookie", "example.com", "AppData"):
            self.assertNotIn(secret, text)
        self.assertEqual("<redacted>", cleaned["SMTP Password"])
        self.assertEqual("<redacted>", cleaned["Game Path"])
        self.assertEqual("<redacted>", cleaned["apiKey"])
        self.assertEqual(5, cleaned["normal_option"])
        self.assertEqual({"left": 0.1, "right": 0.9}, cleaned["regions"])
        self.assertIn("<email>", cleaned["nested"][1])
        self.assertNotIn("someone@example.com", cleaned["nested"][1])
        self.assertEqual("<url>", cleaned["nested"][2])
        self.assertEqual("log at <path>", cleaned["nested"][3])
        self.assertEqual("<object>", cleaned["object"])

    def test_long_strings_and_huge_containers_are_truncated(self):
        cleaned = diagnostics_export.redact_config_value(
            {"text": "x" * 1000, "items": list(range(diagnostics_export._MAX_ITEMS + 5))}
        )

        self.assertTrue(cleaned["text"].endswith("…"))
        self.assertEqual(diagnostics_export._MAX_STRING, len(cleaned["text"]))
        self.assertEqual(diagnostics_export._MAX_ITEMS + 1, len(cleaned["items"]))
        self.assertIn("+5", cleaned["items"][-1])


class TestDiagnosticDocuments(unittest.TestCase):
    def setUp(self):
        self._tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self._tmp.cleanup)
        self.root = Path(self._tmp.name)

    def test_environment_has_versions_and_no_absolute_paths(self):
        snapshot = diagnostics_export.environment_snapshot(now=1_800_000_000)
        text = json.dumps(snapshot, ensure_ascii=False)

        self.assertEqual("ok-spa", snapshot["app"]["name"])
        self.assertIn("version", snapshot["framework"])
        self.assertIn("version", snapshot["python"])
        self.assertIn("system", snapshot["os"])
        self.assertIn("capture", snapshot)
        self.assertNotIn("D:\\\\", text)
        self.assertNotIn("C:\\\\", text)
        self.assertIn("2027-", snapshot["captured_at"])

    def test_task_configs_are_redacted_and_corrupt_files_marked(self):
        (self.root / "Notification.json").write_text(
            json.dumps({"Telegram Bot Token": "secret", "Enabled": True}), encoding="utf-8"
        )
        (self.root / "Broken.json").write_bytes(b'{"raw-secret": ')
        (self.root / "ignored.txt").write_text("not json", encoding="utf-8")

        snapshot = diagnostics_export.redacted_config_snapshot(config_dir=self.root, now=1_800_000_000)
        tasks = snapshot["task_configs"]
        text = json.dumps(snapshot, ensure_ascii=False)

        self.assertEqual({"__unreadable__": True}, tasks["Broken.json"])
        self.assertEqual("<redacted>", tasks["Notification.json"]["Telegram Bot Token"])
        self.assertTrue(tasks["Notification.json"]["Enabled"])
        self.assertNotIn("secret", text.lower())
        self.assertNotIn("ignored.txt", tasks)
        self.assertIn("app", snapshot)

    def test_documents_are_json_bytes_and_survive_failures(self):
        documents = diagnostics_export.diagnostic_documents(config_dir=self.root / "missing", now=1_800_000_000)

        self.assertEqual(
            [diagnostics_export.ENVIRONMENT_NAME, diagnostics_export.CAPTURE_NAME, diagnostics_export.CONFIG_NAME],
            [name for name, _ in documents],
        )
        for name, data in documents:
            payload = json.loads(data.decode("utf-8"))
            self.assertIsInstance(payload, dict, name)


class TestDiagnosticsInLogArchive(unittest.TestCase):
    def test_export_contains_the_three_documents_and_lists_them(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            logs = root / "logs"
            images = root / "images"
            logs.mkdir()
            images.mkdir()
            (logs / "run.log").write_text("hello\n", encoding="utf-8")
            zip_path = root / "out.zip"

            result = log_export.build_log_archive(
                str(zip_path), [(str(logs), "logs")], [(str(images), "images")], max_bytes=1_000_000, now=1_800_000_000
            )

            with zipfile.ZipFile(zip_path) as archive:
                names = archive.namelist()
                self.assertIsNone(archive.testzip())
                manifest = archive.read(log_export.MANIFEST_NAME).decode("utf-8")
                for document in (
                    diagnostics_export.ENVIRONMENT_NAME,
                    diagnostics_export.CAPTURE_NAME,
                    diagnostics_export.CONFIG_NAME,
                ):
                    self.assertIn(document, names)
                    self.assertIn(document, manifest)
                    self.assertIsInstance(json.loads(archive.read(document).decode("utf-8")), dict)
            self.assertIn(diagnostics_export.CAPTURE_NAME, result.included)
            self.assertLessEqual(result.size, 1_000_000)


if __name__ == "__main__":
    unittest.main()
