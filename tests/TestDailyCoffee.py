"""Coffee steps of the daily plan: settings, the way back to the world, and the steps after them."""
import json
from pathlib import Path
import tempfile
import unittest
from unittest.mock import Mock, patch

import cv2
import numpy as np

from src.coffee import leave, peak
from src.coffee.engine import CoffeeExit
from src.daily_plan import DAILY_STEPS, ORDER_KEY, PLAN_VERSION, STEP_BY_ID, VERSION_KEY, execution_groups
from src.daily_rewards_reader import RewardsReader, gray
from src.tasks import AutoDailyTask as daily

IMAGES = Path(__file__).parent / "images"


class FakeSession:
    """Coffeehouse pages that react to Esc and clicks."""

    def __init__(self, pages, cross=None):
        self.pages, self.cross = list(pages), cross
        self.sent, self.time, self.saved = [], 0.0, []
        self.task = Mock()

    def screen(self):
        return np.zeros((1080, 1920, 3), np.uint8)

    def now(self):
        return self.time

    def sleep(self, seconds):
        self.time += seconds

    def press(self, key):
        self.sent.append(key)
        if self.cross is None and len(self.pages) > 1:
            self.pages.pop(0)

    def click(self, x, y):
        self.sent.append((x, y))
        if self.cross and len(self.pages) > 1:
            self.pages.pop(0)

    def save(self, frame, tag):
        self.saved.append(tag)


class TestLeaveCoffeehouse(unittest.TestCase):
    def leave(self, session):
        with patch.object(leave, "read_page", side_effect=lambda *_: session.pages[0]):
            return leave.leave_coffeehouse(session)

    def test_menu_is_closed_with_one_esc(self):
        session = FakeSession(["menu", "world"])
        self.assertTrue(self.leave(session))
        self.assertEqual(session.sent, ["esc"])

    def test_nothing_is_pressed_in_the_world(self):
        session = FakeSession(["world"])
        self.assertTrue(self.leave(session))
        self.assertEqual(session.sent, [])

    def test_cross_is_clicked_when_esc_does_nothing(self):
        session = FakeSession(["menu", "world"], cross=True)
        self.assertTrue(self.leave(session))
        self.assertEqual(session.sent, ["esc", (1846, 61)])

    def test_reward_shift_and_unknown_pages_are_left_alone(self):
        for page in ("busy", None):
            session = FakeSession([page])
            self.assertFalse(self.leave(session))
            self.assertEqual((session.sent, session.saved), ([], ["coffee_not_left"]))

    def test_unfinished_route_is_closed_page_by_page(self):
        session = FakeSession(["route", "route", "world"])
        self.assertTrue(self.leave(session))
        self.assertEqual(session.sent, ["esc", "esc"])

    def test_closing_is_bounded(self):
        session = FakeSession(["route"])
        self.assertFalse(self.leave(session))
        self.assertEqual(len(session.sent), leave.MAX_CLOSES)

    def test_pages_are_told_apart(self):
        peak.load_templates()
        for name, page in (("claim", "busy"), ("exit2", "busy"), ("complete", "busy"), ("hdr_beans", "busy"),
                           ("start", "menu"), ("start_peak", "menu"), ("map_coffee", "route"),
                           ("menu_logo", "route"), ("prompt_coffee", "world")):
            frame = np.zeros((1440, 2560, 3), np.uint8)
            x, y, *_ = peak.SEARCH[name]
            t = peak.T[name]
            frame[y:y+t.shape[0], x:x+t.shape[1]] = t
            self.assertEqual(leave.read_page(frame, lambda _: False), page, name)
        blank = np.zeros((1440, 2560, 3), np.uint8)
        self.assertEqual(leave.read_page(blank, lambda _: True), "world")
        self.assertIsNone(leave.read_page(blank, lambda _: False))

    def test_game_screenshots_are_told_apart(self):
        """The Coffeehouse pictures are game screenshots with everything but the read areas blacked out."""
        peak.load_templates()
        reader = RewardsReader(None)

        def world(frame):
            return reader.world(gray(cv2.resize(frame, (1280, 720), interpolation=cv2.INTER_AREA)))

        for name, page in (("coffeehouse_menu_16x9", "menu"), ("coffeehouse_result_16x9", "busy"),
                           ("coffeehouse_shift_16x9", "busy"), ("exploration_hud_16x9", "world"),
                           ("activity_hub_16x9", None), ("combat_16x9_locked_a", None)):
            frame = cv2.resize(cv2.imread(str(IMAGES / f"{name}.png")), (2560, 1440))
            self.assertEqual(leave.read_page(frame, world), page, name)


class AutoPeakTask:
    play = Mock()


class AutoStandardTask:
    play = Mock()


class TestDailyCoffeeSteps(unittest.TestCase):
    def setUp(self):
        self.events = []
        AutoPeakTask.play = lambda _, session: self.events.append("peak") or "1 shift"
        AutoStandardTask.play = lambda _, session: self.events.append("standard") or "Cleared"
        executor = Mock(onetime_tasks=[AutoPeakTask(), AutoStandardTask()])
        self.task = task = daily.AutoDailyTask(executor, None)
        task._enabled = True
        task.config = dict(task.default_config)
        task.config.update({step.config_key: False for step in DAILY_STEPS})
        task.config.update({"Read Only (No Claim)": False, VERSION_KEY: PLAN_VERSION})
        task.info_set = Mock()
        task.log_info = task.log_warning = task.sleep = Mock()
        task._uses_background_input = lambda: False
        task._run_rewards = Mock(side_effect=lambda members: self.events.append("roam") or daily.ModuleResult(
            module="daily_rewards", status="completed", success=True, returned_home=True))
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        task._reports_dir = lambda: Path(tmp.name)
        for name, value in (("CoffeeSession", Mock()), ("leave_coffeehouse", Mock(return_value=True))):
            patcher = patch.object(daily, name, value)
            setattr(self, name, patcher.start())
            self.addCleanup(patcher.stop)

    def run_steps(self, *order):
        for step_id in order:
            self.task.config[STEP_BY_ID[step_id].config_key] = True
        self.task.config[ORDER_KEY] = [*order, *(s.id for s in DAILY_STEPS if s.id not in order)]
        result = self.task.run()
        path, = self.task._reports_dir().glob("*.json")
        return result, json.loads(path.read_text(encoding="utf-8"))

    def test_steps_run_in_any_order_between_others(self):
        result, report = self.run_steps("peak", "roam", "standard")
        self.assertTrue(result)
        self.assertEqual(self.events, ["peak", "roam", "standard"])
        self.assertEqual(self.leave_coffeehouse.call_count, 2)
        self.assertIn("1 shift", report["message"])

    def test_adjacent_coffee_steps_stay_separate(self):
        steps = [STEP_BY_ID["peak"], STEP_BY_ID["standard"]]
        self.assertEqual(execution_groups(steps), [("coffee", ("peak",)), ("coffee", ("standard",))])

    def test_failed_service_that_was_left_does_not_block_later_steps(self):
        def fail(_, session):
            raise CoffeeExit("Free Time is unclear.")
        AutoPeakTask.play = fail
        result, report = self.run_steps("peak", "roam")
        self.assertFalse(result)
        self.assertEqual(self.events, ["roam"])
        self.assertIn("Free Time is unclear.", report["message"])

    def test_open_coffeehouse_stops_the_later_steps(self):
        self.leave_coffeehouse.return_value = False
        result, report = self.run_steps("peak", "roam")
        self.assertFalse(result)
        self.assertEqual(self.events, ["peak"])
        self.assertIn("Roam rewards=skipped", report["message"])

    def test_unexpected_error_also_stops_the_later_steps(self):
        def fail(_, session):
            raise KeyError("x")
        AutoPeakTask.play = fail
        self.assertFalse(self.run_steps("peak", "roam")[0])
        self.assertEqual(self.events, [])
        self.CoffeeSession.return_value.close.assert_called_once()

    def test_read_only_never_opens_the_coffeehouse(self):
        self.task.config["Read Only (No Claim)"] = True
        self.run_steps("peak")
        self.assertEqual(self.events, [])
        self.CoffeeSession.assert_not_called()

    def test_coffee_is_off_by_default(self):
        self.assertFalse(STEP_BY_ID["peak"].default_enabled or STEP_BY_ID["standard"].default_enabled)


if __name__ == "__main__":
    unittest.main()
