"""Offline tests for synchronous error screenshots, log linkage and cleanup."""

from __future__ import annotations

import os
import tempfile
import time
import unittest
from pathlib import Path
from unittest.mock import patch

import numpy as np
from PIL import Image

import ok.task.TaskExecutor as executor_module
from src import error_screenshots
from src.error_screenshots import (
    ERROR_SCREENSHOT_KEEP,
    _forget_error_contexts,
    _prune_error_screenshots,
    install_error_screenshots,
)


class _FakeScreenshot:
    """Just enough of ok.core.screenshot.Screenshot for the adapter."""

    def __init__(self, folder):
        self.screenshot_folder = str(folder)
        self.click_screenshot_folder = None
        self.screenshot_folder_configured = False
        self.debug = False
        self.ui_dict = {}
        self.queued = []

    def add_task(self, frame, folder, name=None, show_box=False, frame_box=None):
        self.queued.append((frame, folder, name, show_box, frame_box))

    def _cleanup_folders(self):
        raise AssertionError("the stock cleanup wipes the error folder")

    def to_pil_image(self, frame, processor=None):
        return Image.fromarray(frame).copy()

    def save_pil_image(self, name, folder, pil_image):
        os.makedirs(folder, exist_ok=True)
        path = os.path.join(folder, f"{name}.png")
        pil_image.save(path)
        return os.path.abspath(path)

    def generate_screen_shot(self, frame, ui_dict, folder, name, show_box, frame_box, processor=None):
        os.makedirs(folder, exist_ok=True)
        original = self.save_pil_image(name + "_original", folder, self.to_pil_image(frame))
        if show_box and ui_dict:
            self.save_pil_image(name + "_boxed", folder, self.to_pil_image(frame))
        return original


class TestErrorScreenshots(unittest.TestCase):
    def setUp(self):
        _forget_error_contexts()
        self._tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self._tmp.cleanup)
        self._old_cwd = os.getcwd()
        os.chdir(self._tmp.name)
        self.addCleanup(os.chdir, self._old_cwd)
        self.folder = Path(self._tmp.name) / "screenshots"
        (self.folder / "error").mkdir(parents=True)
        install_error_screenshots(screenshot_cls=_FakeScreenshot, executor_cls=executor_module.TaskExecutor)

    def _stop(self, screenshot, task_name="AutoEstateTask", error_cls=RuntimeError, frame=None):
        """Mimic what TaskExecutor.execute does when a task raises."""
        task = type(task_name, (), {})()
        error = error_cls("boom")
        name = executor_module.error_screenshot_name(task, error)
        sub, leaf = name.rsplit("/", 1)
        if frame is None:
            frame = np.zeros((12, 20, 3), dtype=np.uint8)
        with patch.object(error_screenshots, "record_diagnostic") as diagnostic, \
                patch.object(error_screenshots, "record_event") as event, \
                patch.object(error_screenshots.logger, "error") as log_error:
            screenshot.add_task(frame, os.path.join(screenshot.screenshot_folder, sub), leaf, True, None)
        return diagnostic, event, log_error

    def test_error_screenshot_is_saved_synchronously_and_linked_in_logs(self):
        screenshot = _FakeScreenshot(self.folder)

        diagnostic, event, log_error = self._stop(screenshot)

        self.assertEqual(screenshot.queued, [], "error screenshots must not wait in the async queue")
        saved = list((self.folder / "error").glob("*_error_AutoEstateTask_RuntimeError_original.png"))
        self.assertEqual(len(saved), 1)
        with Image.open(saved[0]) as image:
            self.assertEqual(image.size, (20, 12))

        diagnostic.assert_called_once()
        self.assertEqual(diagnostic.call_args.args, ("AutoEstateTask", "error_screenshot"))
        fields = diagnostic.call_args.kwargs
        self.assertEqual(fields["screenshot"], f"screenshots/error/{saved[0].name}")
        self.assertEqual(fields["error"], "RuntimeError")
        self.assertIsNone(fields["boxed"])

        event.assert_called_once()
        self.assertEqual(event.call_args.args, ("AutoEstateTask", "error_screenshot"))
        self.assertEqual(event.call_args.kwargs["image"], os.path.abspath(saved[0]))

        log_error.assert_called_once()
        message = log_error.call_args.args[0]
        self.assertIn("AutoEstateTask error screenshot saved: screenshots/error/", message)
        self.assertIn(saved[0].name, message)

    def test_boxed_copy_is_reported_when_ui_boxes_were_drawn(self):
        screenshot = _FakeScreenshot(self.folder)
        screenshot.ui_dict = {"item": [object()]}

        diagnostic, event, log_error = self._stop(screenshot)

        original = list((self.folder / "error").glob("*_original.png"))[0]
        boxed = original.with_name(original.name.replace("_original.png", "_boxed.png"))
        self.assertTrue(boxed.exists())
        self.assertEqual(diagnostic.call_args.kwargs["boxed"], f"screenshots/error/{boxed.name}")
        self.assertIn(f"(boxed: screenshots/error/{boxed.name})", log_error.call_args.args[0])
        self.assertEqual(len(screenshot.queued), 0)

    def test_other_screenshots_still_use_the_async_queue(self):
        screenshot = _FakeScreenshot(self.folder)
        frame = np.zeros((4, 4, 3), dtype=np.uint8)
        with patch.object(error_screenshots, "record_diagnostic") as diagnostic, \
                patch.object(error_screenshots, "record_event") as event:
            screenshot.add_task(frame, str(self.folder), "manual_shot", False, None)
            screenshot.add_task(frame, str(self.folder / "other"), "error_AutoEstateTask_RuntimeError", True, None)

        self.assertEqual([item[2] for item in screenshot.queued], ["manual_shot", "error_AutoEstateTask_RuntimeError"])
        diagnostic.assert_not_called()
        event.assert_not_called()
        self.assertEqual(list((self.folder / "error").iterdir()), [])

    def test_failed_synchronous_save_falls_back_to_the_queue(self):
        screenshot = _FakeScreenshot(self.folder)

        def boom(*args, **kwargs):
            raise OSError("disk full")

        screenshot.generate_screen_shot = boom
        task = type("AutoEstateTask", (), {})()
        name = executor_module.error_screenshot_name(task, RuntimeError("x"))
        frame = np.zeros((4, 4, 3), dtype=np.uint8)
        with patch.object(error_screenshots, "record_diagnostic") as diagnostic, \
                patch.object(error_screenshots, "record_event") as event, \
                patch.object(error_screenshots.logger, "exception") as log_exception:
            screenshot.add_task(frame, str(self.folder / "error"), name.rsplit("/", 1)[1], True, None)

        self.assertEqual(len(screenshot.queued), 1)
        diagnostic.assert_not_called()
        event.assert_not_called()
        log_exception.assert_called_once()

    def test_install_is_idempotent(self):
        wrapped_add = _FakeScreenshot.add_task
        wrapped_cleanup = _FakeScreenshot._cleanup_folders
        wrapped_name = executor_module.error_screenshot_name

        install_error_screenshots(screenshot_cls=_FakeScreenshot, executor_cls=executor_module.TaskExecutor)

        self.assertIs(_FakeScreenshot.add_task, wrapped_add)
        self.assertIs(_FakeScreenshot._cleanup_folders, wrapped_cleanup)
        self.assertIs(executor_module.error_screenshot_name, wrapped_name)

    def _write(self, relative, age_days, data=b"png"):
        path = self.folder / relative
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_bytes(data)
        stamp = time.time() - age_days * 86400
        os.utime(path, (stamp, stamp))
        return path

    def test_cleanup_ages_other_screenshots_but_keeps_error_folder(self):
        old_shot = self._write("old.png", 8)
        recent_shot = self._write("recent.png", 0)
        old_nested = self._write("nested/old.png", 8)
        old_error = self._write("error/2026-01-01_error_Task_Error_original.png", 400)
        click_folder = Path(self._tmp.name) / "click_screenshots"
        old_click = click_folder / "old_click.png"
        old_click.parent.mkdir(parents=True)
        old_click.write_bytes(b"click")
        stamp = time.time() - 8 * 86400
        os.utime(old_click, (stamp, stamp))
        screenshot = _FakeScreenshot(self.folder)
        screenshot.click_screenshot_folder = str(click_folder)

        screenshot._cleanup_folders()

        self.assertFalse(old_shot.exists())
        self.assertFalse(old_nested.exists())
        self.assertFalse(old_click.exists())
        self.assertTrue(recent_shot.exists())
        self.assertTrue(old_error.exists(), "error screenshots must survive the 7-day aging")

        # Debug mode with a configured folder used to wipe everything.
        screenshot.debug = True
        screenshot.screenshot_folder_configured = True
        screenshot._cleanup_folders()

        self.assertFalse(recent_shot.exists())
        self.assertFalse((self.folder / "nested").exists())
        self.assertTrue(old_error.exists(), "error screenshots must survive the wipe")

    def test_error_folder_keeps_only_the_newest_files(self):
        error_dir = self.folder / "error"
        now = time.time()
        for index in range(ERROR_SCREENSHOT_KEEP + 5):
            path = error_dir / f"shot_{index:03d}.png"
            path.write_bytes(b"x")
            os.utime(path, (now - 10000 + index, now - 10000 + index))

        _prune_error_screenshots(error_dir)

        names = sorted(path.name for path in error_dir.iterdir())
        self.assertEqual(len(names), ERROR_SCREENSHOT_KEEP)
        self.assertNotIn("shot_000.png", names)
        self.assertIn(f"shot_{ERROR_SCREENSHOT_KEEP + 4:03d}.png", names)


if __name__ == "__main__":
    unittest.main()
