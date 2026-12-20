"""Offline tests for the passive capture-health counters."""

from __future__ import annotations

import unittest
from unittest.mock import patch

from src import capture_health
from src.capture_health import CaptureHealth


class FakeFrame:
    """Enough of a numpy-like frame for the coarse signature sampling."""

    def __init__(self, payload: bytes, shape=(8, 8, 3)):
        self._payload = payload
        self.shape = shape

    def __getitem__(self, _key):
        return self

    def tobytes(self):
        return self._payload


class TestCaptureHealthCounters(unittest.TestCase):
    def test_success_empty_error_and_consecutive_failures(self):
        health = CaptureHealth()
        frame = FakeFrame(b"frame")

        health.record("A", started=0.0, frame=frame)
        self.assertEqual(0, health.snapshot()["consecutive_failures"])
        health.record("A", started=0.0, frame=None)
        health.record("A", started=0.0, error=RuntimeError("boom at C:\\Users\\me\\shot.png"))
        snapshot = health.snapshot()

        self.assertEqual((3, 1, 1, 1), (snapshot["attempts"], snapshot["frames"], snapshot["empty"], snapshot["errors"]))
        self.assertEqual(2, snapshot["consecutive_failures"])
        backend = snapshot["backends"]["A"]
        self.assertEqual(2, backend["consecutive_failures"])
        self.assertEqual("RuntimeError", backend["last_error"]["type"])
        self.assertNotIn("Users", backend["last_error"]["message"])
        self.assertIn("<path>", backend["last_error"]["message"])
        self.assertIsNotNone(backend["last_ok_at"])
        self.assertIsNotNone(backend["last_error_at"])

        health.record("A", started=0.0, frame=frame)
        snapshot = health.snapshot()
        self.assertEqual(0, snapshot["consecutive_failures"])
        self.assertEqual(0, snapshot["backends"]["A"]["consecutive_failures"])
        self.assertEqual(2, snapshot["frames"])

    def test_backend_switch_is_counted_once_per_change(self):
        health = CaptureHealth()

        health.record("A", started=0.0, frame=FakeFrame(b"a"))
        health.record("A", started=0.0, frame=FakeFrame(b"a"))
        health.record("B", started=0.0, frame=FakeFrame(b"b"))
        health.record("B", started=0.0, frame=FakeFrame(b"b"))
        snapshot = health.snapshot()

        self.assertEqual(1, snapshot["backend_switches"])
        self.assertEqual("B", snapshot["active_backend"])
        self.assertEqual({"A", "B"}, set(snapshot["backends"]))
        self.assertEqual(2, snapshot["backends"]["A"]["attempts"])

    def test_unchanged_ratio_compares_only_consecutive_sampled_frames(self):
        health = CaptureHealth()
        same = FakeFrame(b"same")

        health.record("A", started=0.0, frame=same)
        self.assertIsNone(health.snapshot()["frame_change"]["unchanged_ratio"])
        health.record("A", started=0.0, frame=same)
        health.record("A", started=0.0, frame=FakeFrame(b"different"))
        change = health.snapshot()["frame_change"]

        self.assertEqual(3, change["sampled_frames"])
        self.assertEqual(2, change["comparisons"])
        self.assertEqual(1, change["unchanged"])
        self.assertEqual(0.5, change["unchanged_ratio"])

    def test_unsampled_frame_does_not_break_counting(self):
        health = CaptureHealth()

        health.record("A", started=0.0, frame=object())
        snapshot = health.snapshot()

        self.assertEqual(1, snapshot["frames"])
        self.assertEqual(0, snapshot["frame_change"]["sampled_frames"])
        self.assertIsNone(snapshot["frame_change"]["unchanged_ratio"])

    def test_timings_use_a_bounded_window_and_nearest_rank_percentiles(self):
        health = CaptureHealth(window=4)
        with patch.object(capture_health.time, "perf_counter", side_effect=[1.0, 2.0, 3.0, 4.0]):
            for _ in range(4):
                health.record("A", started=0.0, frame=FakeFrame(b"x"))
        snapshot = health.snapshot()

        self.assertEqual({"samples": 4, "p50": 2000.0, "p95": 4000.0, "max": 4000.0}, snapshot["attempt_ms"])
        self.assertEqual({"samples": 3, "p50": 1000.0, "p95": 1000.0, "max": 1000.0}, snapshot["frame_interval_ms"])

        with patch.object(capture_health.time, "perf_counter", side_effect=[5.0, 6.0, 7.0, 8.0]):
            for _ in range(4):
                health.record("A", started=0.0, frame=FakeFrame(b"x"))
        snapshot = health.snapshot()
        self.assertEqual(4, snapshot["attempt_ms"]["samples"])
        self.assertEqual(8, snapshot["attempts"])

    def test_snapshot_is_detached_from_later_records(self):
        health = CaptureHealth()
        health.record("A", started=0.0, frame=FakeFrame(b"a"))

        snapshot = health.snapshot()
        health.record("A", started=0.0, frame=FakeFrame(b"b"))

        self.assertEqual(1, snapshot["attempts"])
        self.assertEqual(1, snapshot["backends"]["A"]["attempts"])
        self.assertEqual(2, health.snapshot()["attempts"])


class FakeCaptureBase:
    def __init__(self, name="FakeCapture"):
        self.name = name
        self.result = None
        self.error = None

    def get_name(self):
        return self.name

    def get_frame(self, busy_wait=0):
        if self.error is not None:
            raise self.error
        return self.result


class TestCaptureHealthInstaller(unittest.TestCase):
    def setUp(self):
        capture_health.reset()
        self.addCleanup(capture_health.reset)

    def test_wrapper_records_results_errors_and_returns_them_unchanged(self):
        base = type("InjectedCaptureBase", (FakeCaptureBase,), {})
        self.assertTrue(capture_health.install_capture_health(base))
        self.assertTrue(capture_health.install_capture_health(base))

        capture = base("WGC")
        frame = FakeFrame(b"pixels")
        capture.result = frame
        self.assertIs(frame, capture.get_frame(busy_wait=1))

        capture.result = None
        self.assertIsNone(capture.get_frame())

        capture.error = RuntimeError("capture broke")
        with self.assertRaisesRegex(RuntimeError, "capture broke"):
            capture.get_frame()

        snapshot = capture_health.snapshot()
        self.assertEqual(3, snapshot["attempts"])
        self.assertEqual(1, snapshot["frames"])
        self.assertEqual(1, snapshot["empty"])
        self.assertEqual(1, snapshot["errors"])
        self.assertEqual(1, snapshot["backends"]["WGC"]["errors"])

    def test_backend_without_get_name_falls_back_to_class_name(self):
        base = type("InjectedCaptureBase", (FakeCaptureBase,), {})
        capture_health.install_capture_health(base)

        class Unnamed(base):
            pass

        instance = Unnamed(None)
        instance.result = FakeFrame(b"x")
        instance.get_frame()

        self.assertEqual(["Unnamed"], list(capture_health.snapshot()["backends"]))

    def test_real_framework_base_class_can_be_instrumented_once(self):
        from ok.device.capture_methods.base import BaseCaptureMethod

        self.assertTrue(capture_health.install_capture_health())
        self.assertTrue(capture_health.install_capture_health())
        self.assertTrue(hasattr(BaseCaptureMethod.get_frame, "_ok_spa_capture_health_original"))


if __name__ == "__main__":
    unittest.main()
