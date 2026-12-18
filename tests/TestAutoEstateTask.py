import tempfile
import unittest
from pathlib import Path
from unittest.mock import Mock, patch

from ok.core.translation import get_translations
from src.estate import ESTATE, ESC, INCOME, EstateAction, EstateReading, EstateRun, EstateView
from src.estate_guard import EstateGuard
from src.tasks.AutoEstateTask import AutoEstateTask


def reading(view, buttons=None, reason=""):
    return EstateReading(view, buttons or {}, reason)


READY = EstateView(ESTATE, amount=(33, 0), rate=(1, 0), balance=(90, 40), available=True)


class TestAutoEstateTask(unittest.TestCase):
    def test_rate_change_restarts_stability_before_any_click(self):
        task = self.make_task()
        task._guard = EstateGuard(self.temp_guard())
        task._now = lambda: 1
        run = EstateRun(0)
        run.expected = ESTATE
        buttons = {INCOME: (370, 116)}
        initial = reading(READY, buttons)
        changed = reading(EstateView(ESTATE, amount=(34, 0), rate=(2, 0),
                                     balance=(90, 40), available=True), buttons)
        task._observe = lambda: changed
        self.assertIsNone(run.tick(initial, .1))
        self.assertTrue(task._execute(run.tick(initial, .2), run))
        task.click_relative.assert_not_called()
        self.assertIsNone(task._guard.pending())
        self.assertIsNone(run.pending)
        self.assertIsNone(run.tick(changed, 1.1))
        self.assertTrue(task._execute(run.tick(changed, 1.2), run))
        task.click_relative.assert_called_once()
        self.assertEqual(task._guard.pending()["before"]["amount"], [34, 0])

    def make_task(self):
        task = AutoEstateTask(Mock(), None)
        task.config = dict(task.default_config)
        task.sleep = Mock()
        task.info_set = Mock()
        task.log_info = Mock()
        task.log_warning = Mock()
        task.send_key = Mock()
        task.click_relative = Mock()
        task._is_foreground = lambda: True
        task.exit_is_set = Mock(return_value=False)
        return task

    def temp_guard(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        path = Path(tmp.name) / "configs" / "estate-guard.json"
        return path

    def test_default_config_and_validation(self):
        task = self.make_task()
        self.assertTrue(task.default_config["Read Only (No Claim)"])
        self.assertFalse(task.default_config["Accept One Extra Column"])
        self.assertIsNone(task.validate_config("Read Only (No Claim)", False))
        self.assertIsNotNone(task.validate_config("Read Only (No Claim)", 1))
        self.assertIsNotNone(task.validate_config("Accept One Extra Column", "yes"))
        self.assertIsNone(task.validate_config("OCR Threshold", 0.8))
        self.assertIsNotNone(task.validate_config("OCR Threshold", True))
        self.assertIsNotNone(task.validate_config("OCR Threshold", 0))
        self.assertIsNone(task.validate_config("Step Timeout (s)", 10))
        self.assertIsNotNone(task.validate_config("Step Timeout (s)", 1))
        self.assertIsNotNone(task.validate_config("Navigation Timeout (s)", 121))
        self.assertIsNone(task.validate_config("unknown", "ignored"))

    def test_compiled_task_list_translation(self):
        task = self.make_task()
        tr = get_translations("zh_CN").gettext
        self.assertEqual(tr(task.name), "城市地产收益")
        self.assertNotEqual(tr(task.description), task.description)
        for text in (*task.config_description.keys(), *task.config_description.values()):
            self.assertNotEqual(tr(text), text)

    def test_unverified_pending_blocks_all_input(self):
        task = self.make_task()
        path = self.temp_guard()
        task._guard_path = lambda: path
        EstateGuard(path).arm(READY)
        task._observe = Mock(side_effect=AssertionError("must not capture or send"))
        with patch("src.tasks.AutoEstateTask.record_event"):
            self.assertFalse(task.run())
        task.click_relative.assert_not_called()
        task.send_key.assert_not_called()
        task.info_set.assert_called_once()
        self.assertIn("Blocked", task.log_warning.call_args.args[0])
        self.assertIn(str(path), task.log_warning.call_args.args[0])

    def test_aspect_failure_stops_without_navigation(self):
        task = self.make_task()
        path = self.temp_guard()
        task._guard_path = lambda: path
        fake_reader = Mock()
        fake_reader.read.return_value = reading(EstateView(), reason="aspect")
        with patch("src.tasks.AutoEstateTask.EstateReader", return_value=fake_reader), \
                patch("src.tasks.AutoEstateTask.record_event"):
            self.assertFalse(task.run())
        task.send_key.assert_not_called()
        task.click_relative.assert_not_called()
        report = task.info_set.call_args.args[1]
        self.assertIn("not 16:9", report)
        self.assertFalse(path.exists())

    def test_execute_rechecks_fresh_frame_and_arms_guard_before_claim(self):
        task = self.make_task()
        task._guard = EstateGuard(self.temp_guard())
        run = EstateRun(0, step_timeout=10)
        run.before = READY
        run.pending = INCOME
        fresh = reading(READY, {INCOME: (371, 120)})
        task._observe = lambda: fresh
        action = EstateAction("click", INCOME, (370, 116), ESTATE)
        self.assertTrue(task._execute(action, run))
        self.assertIsNotNone(task._guard.pending())
        task.click_relative.assert_called_once_with(371 / 1920, 120 / 1080, after_sleep=0.35)
        task.send_key.assert_not_called()

    def test_execute_allows_income_ticking_before_click_and_guards_fresh_preview(self):
        task = self.make_task()
        task._guard = EstateGuard(self.temp_guard())
        run = EstateRun(0, step_timeout=10)
        run.before = READY
        run.pending = INCOME
        changed = EstateView(ESTATE, amount=(34, 0), rate=(1, 0),
                             balance=(90, 40), available=True)
        task._observe = Mock(return_value=reading(changed, {INCOME: (371, 120)}))
        self.assertTrue(task._execute(EstateAction("click", INCOME, (370, 116), ESTATE), run))
        self.assertEqual(run.before, changed)
        self.assertEqual(task._guard.pending()["before"]["amount"], [34, 0])
        task.click_relative.assert_called_once_with(371 / 1920, 120 / 1080, after_sleep=0.35)
        self.assertIn("Preview refreshed immediately before the claim", run.report())
        task._observe.assert_called_once()

    def test_execute_tolerates_one_unreadable_fresh_frame_without_skipping_recheck(self):
        task = self.make_task()
        task._guard = EstateGuard(self.temp_guard())
        run = EstateRun(0, step_timeout=10)
        run.before = READY
        run.pending = INCOME
        changed = EstateView(ESTATE, amount=(34, 0), rate=(1, 0),
                             balance=(90, 40), available=True)
        task._observe = Mock(side_effect=[
            reading(EstateView(), reason="panel_animating"),
            reading(changed, {INCOME: (371, 120)}),
        ])
        self.assertTrue(task._execute(EstateAction("click", INCOME, (370, 116), ESTATE), run))
        self.assertEqual(task._observe.call_count, 2)
        task.sleep.assert_called_once_with(0.15)
        self.assertEqual(run.before, changed)
        task.click_relative.assert_called_once_with(371 / 1920, 120 / 1080, after_sleep=0.35)

    def test_execute_refuses_when_income_rate_changed_before_click(self):
        task = self.make_task()
        task._guard = EstateGuard(self.temp_guard())
        run = EstateRun(0, step_timeout=10)
        run.before = READY
        run.pending = INCOME
        changed = EstateView(ESTATE, amount=(34, 0), rate=(2, 0),
                             balance=(90, 40), available=True)
        task._observe = lambda: reading(changed, {INCOME: (371, 120)})
        self.assertFalse(task._execute(EstateAction("click", INCOME, (370, 116), ESTATE), run))
        self.assertEqual(run.outcome, "confirmation_failed")
        self.assertIsNone(task._guard.pending())
        task.click_relative.assert_not_called()

    def recheck(self, frames, action):
        task = self.make_task()
        task._guard = EstateGuard(self.temp_guard())
        clock = [0.0]
        task._now = lambda: clock[0]
        task.sleep = lambda seconds: clock.__setitem__(0, clock[0] + seconds)
        run = EstateRun(0, step_timeout=10)
        run.before = READY
        run.pending = INCOME
        frames = iter(frames)
        last = []

        def observe():
            last[:] = [next(frames, last[0] if last else None)]
            return last[0]
        task._observe = observe
        return task, run, task._execute(action, run), clock[0]

    def test_an_animated_frame_is_read_again_before_input(self):
        animated = reading(EstateView(), reason="panel_animating")
        ready = reading(READY, {INCOME: (371, 120)})
        task, run, sent, _ = self.recheck(
            [animated, animated, ready], EstateAction("click", INCOME, (370, 116), ESTATE))
        self.assertTrue(sent)
        task.click_relative.assert_called_once()
        task, run, sent, _ = self.recheck(
            [animated, ready], EstateAction("key", ESC, source=ESTATE))
        self.assertTrue(sent)
        task.send_key.assert_called_once()

    def test_another_page_or_a_lasting_unknown_still_stops_without_input(self):
        animated = reading(EstateView(), reason="panel_animating")
        for frames, waited in (([reading(EstateView("CITY"))], 0), ([animated], 5)):
            task, run, sent, clock = self.recheck(
                frames, EstateAction("click", INCOME, (370, 116), ESTATE))
            self.assertFalse(sent)
            self.assertEqual(run.outcome, "confirmation_failed")
            self.assertAlmostEqual(clock, waited, delta=.3)
            task.click_relative.assert_not_called()
            self.assertIsNone(task._guard.pending())

    def test_execute_does_not_click_if_income_is_no_longer_claimable(self):
        task = self.make_task()
        task._guard = EstateGuard(self.temp_guard())
        run = EstateRun(0, step_timeout=10)
        run.before = READY
        run.pending = INCOME
        claimed = EstateView(ESTATE, amount=(0, 0), rate=(1, 0),
                             balance=(123, 40), cooldown=298)
        task._observe = lambda: reading(claimed, {INCOME: (371, 120)})
        self.assertFalse(task._execute(EstateAction("click", INCOME, (370, 116), ESTATE), run))
        self.assertEqual(run.outcome, "confirmation_failed")
        self.assertIsNone(task._guard.pending())
        task.click_relative.assert_not_called()

    def test_execute_refuses_non_unique_button_or_background(self):
        task = self.make_task()
        task._guard = EstateGuard(self.temp_guard())
        run = EstateRun(0, step_timeout=0)
        run.before = READY
        run.pending = INCOME
        task._observe = lambda: reading(READY, {})
        self.assertFalse(task._execute(EstateAction("click", INCOME, (370, 116), ESTATE), run))
        self.assertIsNone(task._guard.pending())
        self.assertEqual(run.outcome, "confirmation_failed")

        run = EstateRun(0, step_timeout=0)
        run.before = READY
        run.pending = INCOME
        task._observe = lambda: reading(READY, {INCOME: (371, 120)})
        task._is_foreground = lambda: False
        self.assertFalse(task._execute(EstateAction("click", INCOME, (370, 116), ESTATE), run))
        self.assertEqual(run.outcome, "not_foreground")
        self.assertIsNone(task._guard.pending())
        task.click_relative.assert_not_called()

    def test_send_error_keeps_armed_guard(self):
        task = self.make_task()
        task._guard = EstateGuard(self.temp_guard())
        run = EstateRun(0, step_timeout=10)
        run.before = READY
        run.pending = INCOME
        task._observe = lambda: reading(READY, {INCOME: (371, 120)})
        task.click_relative = Mock(side_effect=RuntimeError("boom"))
        self.assertFalse(task._execute(EstateAction("click", INCOME, (370, 116), ESTATE), run))
        self.assertEqual(run.outcome, "send_error")
        self.assertIsNotNone(task._guard.pending())

    def test_clear_guard_records_verified_receipt(self):
        task = self.make_task()
        task._guard = EstateGuard(self.temp_guard())
        task._guard.arm(READY)
        run = EstateRun(0)
        run.before = READY
        run.after = EstateView(ESTATE, amount=(0, 0), rate=(1, 0),
                               balance=(123, 40), cooldown=298)
        run.notes = ["ordinary income cleared"]
        task._clear_guard(run)
        self.assertIsNone(task._guard.pending())
        self.assertEqual(task._guard.load()["last_verified"]["note"], "ordinary income cleared")


if __name__ == "__main__":
    unittest.main()
