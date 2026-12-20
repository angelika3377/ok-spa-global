"""A button held by the player delays the daily rewards instead of ending them."""
import os
import tempfile
import unittest
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import Mock, patch

import cv2
import numpy as np

from src.daily_rewards import DailyRewardsRunner, RewardsError, TaskRewardsSession


class _Session:
    def __init__(self, busy, code="user_busy"):
        self.busy, self.code = busy, code
        self.captures, self.clicks, self.now = 0, [], 0.0

    def capture(self):
        self.captures += 1
        return np.zeros((720, 1280, 3), np.uint8)

    def input_ready(self, *, owned_controls=()):
        if self.busy > 0:
            return False, self.code, "The user is holding Left mouse button; no synthetic input was sent."
        return True, "", ""

    def sleep(self, seconds):
        self.now += seconds
        self.busy -= 1

    def stopped(self):
        return False

    def foreground(self):
        return True

    def click(self, x, y):
        self.clicks.append((x, y))

    def log(self, text):
        pass


class TestHeldControls(unittest.TestCase):
    def runner(self, session):
        clock = patch("src.daily_rewards.time.monotonic", side_effect=lambda: session.now)
        clock.start()
        self.addCleanup(clock.stop)
        return DailyRewardsRunner(session, reader=object(), poll=0.1)

    def test_stable_reads_again_after_release(self):
        session = _Session(busy=5)
        runner = self.runner(session)
        seen = []
        # A reading taken while the button is down must not be used for a click.
        point = runner._stable(lambda _img: seen.append(session.busy) or (10, 20), "never")
        runner._click(*point)
        self.assertEqual(session.clicks, [(10, 20)])
        self.assertTrue(all(busy <= 0 for busy in seen))

    def test_frame_waits_for_release(self):
        session = _Session(busy=3)
        runner = self.runner(session)
        runner._free_capture()
        self.assertLessEqual(session.busy, 0)
        self.assertEqual(session.captures, 1)

    def test_button_that_stays_down_still_stops_without_input(self):
        session = _Session(busy=10 ** 6)
        runner = self.runner(session)
        for read in (runner._free_capture, lambda: runner._stable(lambda _img: 1, "never")):
            with self.assertRaises(RewardsError) as caught:
                read()
            self.assertEqual(caught.exception.code, "user_busy")
        self.assertEqual(session.clicks, [])

    def test_other_refusals_do_not_wait(self):
        session = _Session(busy=10 ** 6, code="not_foreground")
        self.runner(session)._free_capture()
        self.assertEqual(session.now, 0)


class TestStepAfterHeldButton(unittest.TestCase):
    def runner(self, session, step):
        clock = patch("src.daily_rewards.time.monotonic", side_effect=lambda: session.now)
        clock.start()
        self.addCleanup(clock.stop)
        runner = DailyRewardsRunner(session, reader=object(), poll=0.1, sections=("pass",))
        runner._pass = lambda: step(runner)
        runner._home = Mock(return_value=True)
        return runner

    def busy_first(self, session, before=lambda runner: None):
        calls = []

        def step(runner):
            calls.append(session.now)
            if len(calls) == 1:
                session.busy = 5  # Pressed between reading the page and clicking.
                before(runner)
            runner._click(1, 2)
            runner.report.sections["pass"] = "claimed"
        return calls, step

    def test_step_starts_again_after_release(self):
        session = _Session(busy=0)
        calls, step = self.busy_first(session)
        report = self.runner(session, step).run()
        self.assertEqual(len(calls), 2)
        self.assertEqual(session.clicks, [(1, 2)])
        self.assertEqual(report.sections["pass"], "claimed")
        self.assertEqual(report.outcome, "completed")

    def test_unproven_claim_or_spent_vitality_is_not_repeated(self):
        def claim(runner):
            runner._active_claim = {"section": "pass"}

        def trained(runner):
            runner._training_entered = True
        for before in (claim, trained):
            with self.subTest(before=before.__name__):
                session = _Session(busy=0)
                calls, step = self.busy_first(session, before)
                report = self.runner(session, step).run()
                self.assertEqual(len(calls), 1)
                self.assertEqual(report.sections["pass"], "failed")

    def test_button_held_for_a_minute_ends_the_step(self):
        session = _Session(busy=10 ** 6)
        calls = []
        report = self.runner(session, lambda r: (calls.append(1), r._click(1, 2))).run()
        self.assertEqual(len(calls), 1)
        self.assertEqual(report.sections["pass"], "failed")
        self.assertEqual(session.clicks, [])
        self.assertGreaterEqual(session.now, 60)


class TestSavedFrame(unittest.TestCase):
    def test_diagnostic_screen_is_saved_without_the_uid(self):
        task = SimpleNamespace(next_frame=lambda: np.full((1080, 1920, 3), 200, np.uint8),
                               log_info=self.fail)
        with tempfile.TemporaryDirectory() as folder:
            before = os.getcwd()
            os.chdir(folder)
            try:
                TaskRewardsSession(task).save_frame("stopped")
                saved = list(Path("logs/gauntlet").glob("*-stopped.png"))
                self.assertEqual(len(saved), 1)
                image = cv2.imread(str(saved[0]))
            finally:
                os.chdir(before)
        self.assertEqual(image[1060:, :240].max(), 0)
        self.assertEqual(image[500, 960].min(), 200)


class _PausedTask:
    """A framework task whose calls block while the game is behind a window."""

    def __init__(self, pauses):
        self.now, self.pauses, self.frames = 0.0, list(pauses), 0

    def next_frame(self):
        pause = self.pauses.pop(0) if self.pauses else 0
        self.now += pause or .05
        if pause:
            return None  # next_frame's own 6 s limit passed during the pause
        self.frames += 1
        return np.zeros((720, 1280, 3), np.uint8)

    def sleep(self, seconds):
        self.now += seconds

    def exit_is_set(self):
        return False

    def _is_foreground(self):
        return True

    def log_info(self, _text):
        pass


class TestPausedGame(unittest.TestCase):
    def runner(self, task):
        clock = patch("src.daily_rewards.time.monotonic", side_effect=lambda: task.now)
        clock.start()
        self.addCleanup(clock.stop)
        return DailyRewardsRunner(TaskRewardsSession(task), reader=object(), poll=0.1)

    def test_minute_behind_another_window_does_not_end_the_wait(self):
        task = _PausedTask([60, 45])
        self.assertEqual(self.runner(task)._stable(lambda _img: 7, "gave up", timeout=8), 7)
        self.assertEqual(task.frames, 2)

    def test_visible_game_still_times_out(self):
        task = _PausedTask([60])
        with self.assertRaisesRegex(RewardsError, "gave up"):
            self.runner(task)._stable(lambda _img: None, "gave up", timeout=8)
        self.assertLess(task.now, 60 + 9)

    def test_missing_frames_without_a_pause_still_fail(self):
        task = _PausedTask([6, 6])
        with self.assertRaises(RewardsError) as caught:
            self.runner(task)._capture()
        self.assertEqual(caught.exception.code, "capture")

    def test_focus_pause_time_is_not_subtracted_twice(self):
        from src.runtime_clock import ActiveClock
        now = [100.0]
        clock = ActiveClock(lambda: now[0])
        task = SimpleNamespace(_automation_clock=clock, log_info=lambda text: None)

        def sleep(seconds):
            clock.pause()
            now[0] += 60
            clock.resume()
            now[0] += seconds
        task.sleep = sleep
        session = TaskRewardsSession(task)
        before = session.active_time()
        session.sleep(1)
        self.assertAlmostEqual(session.active_time() - before, 1)


if __name__ == "__main__":
    unittest.main()
