"""Offline tests for the error-aware log archive."""

from __future__ import annotations

import os
import random
import tempfile
import time
import unittest
import zipfile
from pathlib import Path
from unittest.mock import patch

import ok.util.log_export as framework_export
from src.log_export import (
    ERROR_SCREENSHOT_LIMIT,
    MANIFEST_NAME,
    build_log_archive,
    install_log_export,
)

NOW = 1_800_000_000.0
HOUR = 3600
DAY = 86400


def _write(path: Path, data: bytes, age_seconds: float = 0.0) -> Path:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_bytes(data)
    stamp = NOW - age_seconds
    os.utime(path, (stamp, stamp))
    return path


class TestErrorAwareLogExport(unittest.TestCase):
    def setUp(self):
        self._tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self._tmp.cleanup)
        self.root = Path(self._tmp.name)
        self.logs = self.root / "logs"
        self.shots = self.root / "screenshots"
        (self.shots / "error").mkdir(parents=True)
        (self.logs).mkdir(parents=True)
        self.zip_path = self.root / "out" / "ok-spa-log-test.zip"

    def _build(self, **kwargs):
        kwargs.setdefault("max_bytes", 1_000_000)
        kwargs.setdefault("max_age_seconds", DAY)
        kwargs.setdefault("now", NOW)
        result = build_log_archive(
            self.zip_path,
            [(self.logs, "logs")],
            [(self.shots, "screenshots")],
            **kwargs,
        )
        with zipfile.ZipFile(self.zip_path) as archive:
            self.assertIsNone(archive.testzip())
            names = archive.namelist()
            manifest = archive.read(MANIFEST_NAME).decode("utf-8")
        self.assertFalse(self.zip_path.with_name(self.zip_path.name + ".part").exists())
        self.assertEqual(result.size, self.zip_path.stat().st_size)
        self.assertLessEqual(result.size, kwargs["max_bytes"])
        self.assertEqual(names[-1], MANIFEST_NAME)
        return result, names, manifest

    def test_error_screenshots_come_first_and_ignore_the_age_window(self):
        newer = _write(self.shots / "error" / "new_error_original.png", b"n" * 2000, age_seconds=5 * DAY)
        older = _write(self.shots / "error" / "old_error_original.png", b"o" * 2000, age_seconds=10 * DAY)
        recent_shot = _write(self.shots / "recent.png", b"s" * 2000, age_seconds=HOUR)
        old_shot = _write(self.shots / "old.png", b"t" * 2000, age_seconds=3 * DAY)
        _write(self.logs / "ok-script.log", b"2026-12-19 INFO started\n" * 20, age_seconds=HOUR)

        result, names, manifest = self._build()

        self.assertEqual(
            names[:2],
            ["screenshots/error/new_error_original.png", "screenshots/error/old_error_original.png"],
        )
        self.assertIn("screenshots/error/new_error_original.png", result.included)
        self.assertIn("screenshots/error/old_error_original.png", result.included)
        self.assertIn("logs/ok-script.log", result.included)
        self.assertIn("screenshots/recent.png", result.included)
        self.assertNotIn("screenshots/old.png", names)
        # Only the ordinary old screenshot counts as aged out, never an error shot.
        self.assertEqual(result.skipped_old, 1)
        self.assertLess(names.index("screenshots/error/old_error_original.png"), names.index("logs/ok-script.log"))
        self.assertIn(f"error screenshot: screenshots/error/{newer.name}", manifest)
        self.assertIn(f"error screenshot: screenshots/error/{older.name}", manifest)
        self.assertIn("error screenshots: always included regardless of age", manifest)
        self.assertNotIn("screenshots/old.png", manifest)

    def test_log_folder_binaries_do_not_crowd_out_error_shots_or_logs(self):
        for index in range(6):
            _write(
                self.logs / "mcp" / "observations" / f"obs{index}.png",
                b"\x89PNG" + bytes([index]) * 300_000,
                age_seconds=HOUR - index,
            )
        _write(self.shots / "error" / "error_AutoEstateTask_RuntimeError_original.png", b"e" * 60_000, age_seconds=2 * HOUR)
        _write(self.logs / "ok-script.log", b"2026-12-19 ERROR task exception stopped\n" * 100, age_seconds=HOUR)
        _write(self.shots / "recent.png", b"s" * 50_000, age_seconds=HOUR)

        result, names, _manifest = self._build(max_bytes=200_000)

        self.assertEqual(names[0], "screenshots/error/error_AutoEstateTask_RuntimeError_original.png")
        self.assertIn("logs/ok-script.log", result.included)
        self.assertIn("screenshots/recent.png", result.included)
        for index in range(6):
            self.assertNotIn(f"logs/mcp/observations/obs{index}.png", names)
        self.assertTrue(any("mcp/observations" in name for name in result.skipped_too_large))
        self.assertNotIn("logs/mcp/observations/obs0.png", result.included)

    def test_log_folder_binaries_still_export_with_leftover_budget(self):
        obs = _write(self.logs / "mcp" / "observations" / "obs.png", b"\x89PNG" + b"x" * 10_000, age_seconds=HOUR)
        _write(self.logs / "ok-script.log", b"line\n" * 50, age_seconds=HOUR)
        _write(self.shots / "error" / "err.png", b"e" * 1000, age_seconds=2 * HOUR)

        result, names, _manifest = self._build(max_bytes=5_000_000)

        self.assertIn("screenshots/error/err.png", result.included)
        self.assertIn("logs/ok-script.log", result.included)
        self.assertIn("logs/mcp/observations/obs.png", result.included)
        self.assertGreater(names.index("logs/mcp/observations/obs.png"), names.index("logs/ok-script.log"))
        self.assertGreater(names.index("logs/mcp/observations/obs.png"), names.index("screenshots/error/err.png"))

    def test_error_share_leaves_room_for_logs(self):
        for index in range(10):
            _write(self.shots / "error" / f"error_{index:02d}.png", b"e" * 15_000, age_seconds=2 * HOUR + index)
        _write(self.logs / "ok-script.log", b"2026-12-19 ERROR stopped\n" * 100, age_seconds=HOUR)

        result, names, _manifest = self._build(max_bytes=100_000)

        error_names = [name for name in names if name.startswith("screenshots/error/")]
        self.assertEqual(len(error_names), 3)
        self.assertEqual(error_names, ["screenshots/error/error_00.png", "screenshots/error/error_01.png", "screenshots/error/error_02.png"])
        self.assertIn("logs/ok-script.log", result.included)
        self.assertEqual(len([name for name in result.skipped_too_large if name.startswith("screenshots/error/")]), 7)

    def test_newest_error_shot_is_kept_even_when_it_exceeds_its_share(self):
        _write(self.shots / "error" / "newest.png", b"e" * 70_000, age_seconds=2 * HOUR)
        _write(self.shots / "error" / "second.png", b"e" * 10_000, age_seconds=3 * HOUR)
        _write(self.logs / "ok-script.log", b"2026-12-19 ERROR stopped\n" * 100, age_seconds=HOUR)

        result, names, _manifest = self._build(max_bytes=100_000)

        self.assertIn("screenshots/error/newest.png", result.included)
        self.assertNotIn("screenshots/error/second.png", names)
        self.assertIn("logs/ok-script.log", result.included)

    def test_error_screenshot_count_is_capped(self):
        for index in range(ERROR_SCREENSHOT_LIMIT + 4):
            _write(self.shots / "error" / f"error_{index:02d}.png", b"e" * 100, age_seconds=HOUR + index)

        result, names, _manifest = self._build(max_bytes=1_000_000)

        error_names = [name for name in names if name.startswith("screenshots/error/")]
        self.assertEqual(len(error_names), ERROR_SCREENSHOT_LIMIT)
        self.assertEqual(error_names[0], "screenshots/error/error_00.png")
        self.assertNotIn("screenshots/error/error_09.png", names)
        self.assertEqual(len([name for name in result.skipped_too_large if name.startswith("screenshots/error/")]), 4)

    def test_oversized_logs_are_cut_to_newest_lines_within_budget(self):
        _write(self.shots / "error" / "err.png", b"e" * 1000, age_seconds=2 * HOUR)
        rng = random.Random(20261219)
        lines = [f"2026-12-19 line {index:06d} " + rng.randbytes(48).hex() for index in range(3000)]
        _write(self.logs / "ok-script.log", ("\n".join(lines) + "\n").encode("utf-8"), age_seconds=HOUR)

        result, names, _manifest = self._build(max_bytes=40_000)

        self.assertIn("screenshots/error/err.png", result.included)
        self.assertIn("logs/ok-script.log", result.included)
        self.assertIn("logs/ok-script.log", result.truncated)
        with zipfile.ZipFile(self.zip_path) as archive:
            tail = archive.read("logs/ok-script.log").decode("utf-8", "replace")
        self.assertTrue("line 002999" in tail)
        self.assertTrue("line 000000" not in tail)
        self.assertTrue(tail.endswith("\n"))

    def test_scripts_notes_and_archives_under_logs_are_not_exported(self):
        _write(self.logs / "_probe_capture.py", b"print('probe')\n" * 50, age_seconds=HOUR)
        _write(self.logs / "release-notes.md", b"# notes\n" * 50, age_seconds=HOUR)
        _write(self.logs / "tools" / "build.ps1", b"Write-Host hi\n" * 50, age_seconds=HOUR)
        _write(self.logs / "tools" / "run.bat", b"@echo off\n" * 50, age_seconds=HOUR)
        _write(self.logs / "icon-diag" / "patch.zip", b"PK" + b"z" * 20_000, age_seconds=HOUR)
        _write(self.logs / "ok-script.log", b"2026-12-19 INFO started\n" * 20, age_seconds=HOUR)
        _write(self.logs / "ok-script.2026-12-18.log", b"2026-12-18 INFO old\n" * 20, age_seconds=2 * HOUR)
        _write(self.logs / "ok-spa-diagnostics.jsonl", b'{"event": "start"}\n' * 20, age_seconds=HOUR)
        _write(self.logs / "ok-spa-diagnostics.jsonl.1", b'{"event": "rotated"}\n' * 20, age_seconds=HOUR)
        _write(self.logs / "mcp" / "connection.json", b'{"port": 8765}', age_seconds=HOUR)

        result, names, manifest = self._build()

        for expected in (
            "logs/ok-script.log",
            "logs/ok-script.2026-12-18.log",
            "logs/ok-spa-diagnostics.jsonl",
            "logs/ok-spa-diagnostics.jsonl.1",
            "logs/mcp/connection.json",
        ):
            self.assertIn(expected, names)
            self.assertIn(expected, result.included)
        for unwanted in (
            "logs/_probe_capture.py",
            "logs/release-notes.md",
            "logs/tools/build.ps1",
            "logs/tools/run.bat",
            "logs/icon-diag/patch.zip",
        ):
            self.assertNotIn(unwanted, names)
            self.assertNotIn(unwanted, result.skipped_too_large)
        # Development scratch is ignored, not reported as aged out.
        self.assertEqual(result.skipped_old, 0)

    def test_extracted_old_exports_and_scratch_dirs_are_skipped(self):
        old = self.logs / "analysis_20261219_132924"
        _write(old / "export_info.txt", b"included: 18\n", age_seconds=HOUR)
        _write(old / "logs" / "ok-script.log", b"2026-12-19 old export\n" * 20, age_seconds=HOUR)
        _write(old / "screenshots" / "error" / "old_error.png", b"\x89PNG" + b"o" * 5000, age_seconds=HOUR)
        _write(self.logs / "nested" / "logs" / "ok-script.log", b"nested copy\n" * 20, age_seconds=HOUR)
        _write(self.logs / "__pycache__" / "cached.json", b"{}", age_seconds=HOUR)
        _write(self.logs / "mcp" / "observations" / "obs.png", b"\x89PNG" + b"x" * 10_000, age_seconds=HOUR)
        _write(self.logs / "ok-script.log", b"line\n" * 50, age_seconds=HOUR)

        _result, names, _manifest = self._build()

        self.assertIn("logs/ok-script.log", names)
        self.assertIn("logs/mcp/observations/obs.png", names)
        self.assertEqual([name for name in names if name.startswith("logs/analysis_")], [])
        self.assertNotIn("logs/nested/logs/ok-script.log", names)
        self.assertNotIn("logs/__pycache__/cached.json", names)
        self.assertFalse(any("old_error.png" in name for name in names))

    def test_install_swaps_the_framework_builder_once(self):
        original = framework_export.build_log_archive
        self.addCleanup(setattr, framework_export, "build_log_archive", original)
        with patch.object(framework_export, "build_log_archive", original):
            install_log_export()
            patched = framework_export.build_log_archive
            self.assertIs(patched, build_log_archive)
            install_log_export()
            self.assertIs(framework_export.build_log_archive, patched)


if __name__ == "__main__":
    unittest.main()
