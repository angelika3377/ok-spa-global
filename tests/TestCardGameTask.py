"""Offline tests for the card-game ok-script adapter, task and registration.

No game window, real OCR model or input backend is used here.  The pure
runner/recognition/strategy tests live in the other TestCard*.py modules.
"""
from __future__ import annotations

import unittest
from types import SimpleNamespace
from unittest.mock import Mock, patch

import numpy as np
from ok.task.exceptions import FinishedException, TaskDisabledException

from src.cardgame.adapter import CardSession, clean_ocr_text, reference_frame
from src.cardgame.runner import CardGameExit
from src.tasks.AutoCardGameTask import AutoCardGameTask


def make_task():
    task = Mock()
    task.exit_is_set.return_value = False
    task._is_foreground.return_value = True
    task.next_frame.return_value = np.zeros((1080, 1920, 3), dtype=np.uint8)
    return task


def box(name, x, y, width, height):
    return SimpleNamespace(name=name, x=x, y=y, width=width, height=height)


class TestCardSession(unittest.TestCase):
    def test_disabled_task_is_stopped_before_capture_or_click(self):
        task = make_task()
        task.enabled = False
        session = CardSession(task)
        for action in (session.screen, lambda: session.click(100, 100, delay=0)):
            with self.assertRaises(CardGameExit) as caught:
                action()
            self.assertEqual(str(caught.exception), "任务已停止")
        task.next_frame.assert_not_called()
        task.click_relative.assert_not_called()
        task.sleep.assert_not_called()

    def test_reference_frame_accepts_16_by_9_and_crops_title_bar(self):
        original = np.zeros((720, 1280, 3), dtype=np.uint8)
        resized = reference_frame(original)
        self.assertEqual(resized.shape, (1080, 1920, 3))
        self.assertEqual(resized.dtype, np.uint8)

        titled = np.zeros((1134, 1924, 3), dtype=np.uint8)
        titled[52:1132, :] = 73
        cropped = reference_frame(titled)
        self.assertEqual(cropped.shape, (1080, 1920, 3))
        self.assertTrue(np.all(cropped[20:40, 20:40] == 73))

    def test_reference_frame_rejects_missing_or_wrong_aspect(self):
        for frame in (None, np.zeros((1440, 2304, 3), dtype=np.uint8),
                      np.zeros((1080,), dtype=np.uint8)):
            with self.subTest(shape=getattr(frame, "shape", None)):
                with self.assertRaises(CardGameExit) as caught:
                    reference_frame(frame)
                self.assertIn("停止", str(caught.exception))
        with self.assertRaises(CardGameExit) as caught:
            reference_frame(np.zeros((1440, 2304, 3), dtype=np.uint8))
        self.assertIn("16:9", str(caught.exception))

    def test_move_only_moves_and_honours_stop(self):
        task = make_task()
        session = CardSession(task)
        session.move(960, 540)
        task.move_relative.assert_called_once_with(0.5, 0.5)
        task.click_relative.assert_not_called()
        task.exit_is_set.return_value = True
        with self.assertRaises(CardGameExit):
            session.move(960, 540)
        task.move_relative.assert_called_once()

    def test_ocr_text_cleanup_matches_reference(self):
        self.assertEqual(clean_ocr_text("开 始 竞 秘 \n"), "开始竞秘")
        self.assertEqual(clean_ocr_text("A B 挑战"), "A B 挑战")
        self.assertEqual(clean_ocr_text("  "), "")

    def test_screen_resizes_task_frame_and_honours_stop_and_focus(self):
        task = make_task()
        task.next_frame.return_value = np.zeros((720, 1280, 3), dtype=np.uint8)
        session = CardSession(task)
        self.assertEqual(session.screen().shape, (1080, 1920, 3))

        task.exit_is_set.return_value = True
        with self.assertRaises(CardGameExit) as caught:
            session.screen()
        self.assertIn("任务已停止", str(caught.exception))

        task = make_task()
        task._is_foreground.return_value = False
        with self.assertRaises(CardGameExit) as caught:
            CardSession(task).screen()
        self.assertIn("前台", str(caught.exception))
        task.next_frame.assert_not_called()

        task = make_task()
        task.next_frame.return_value = None
        with self.assertRaises(CardGameExit) as caught:
            CardSession(task).screen()
        self.assertIn("未捕获到游戏画面", str(caught.exception))

    def test_click_uses_relative_foreground_input_then_settle_delay(self):
        task = make_task()
        session = CardSession(task)
        with patch("src.cardgame.adapter.time.sleep") as sleep:
            session.click(960, 540, delay=0.7)
        task.click_relative.assert_called_once_with(
            0.5, 0.5, down_time=0.06, after_sleep=0.08)
        # 等待必须经过任务时钟，暂停期间不能按真实时间结束等待。
        task.sleep.assert_called_once_with(0.7)
        sleep.assert_not_called()

    def test_click_checks_foreground_before_and_after_input(self):
        task = make_task()
        task._is_foreground.side_effect = [True, False]
        with patch("src.cardgame.adapter.time.sleep") as sleep:
            with self.assertRaises(CardGameExit):
                CardSession(task).click(960, 540, delay=0.7)
        task.click_relative.assert_called_once()
        sleep.assert_not_called()
        task.sleep.assert_not_called()

    def test_ocr_normalises_lines_and_filters_account_id_corner(self):
        task = make_task()
        frame = np.zeros((1080, 1920, 3), dtype=np.uint8)
        task.ocr.return_value = [
            box("开 始 竞 秘", 10.4, 20.6, 100, 40),
            box("UID:123456789", 1500, 30, 200, 30),
            box("123456789", 10, 1040, 100, 20),
            box("  ", 800, 500, 20, 20),
        ]
        lines = CardSession(task).ocr(frame)
        task.ocr.assert_called_once_with(frame=frame)
        self.assertEqual(lines, [
            {"t": "开始竞秘", "x": 10, "y": 21, "cx": 60, "cy": 41},
        ])

    def test_ocr_honours_stop_before_invoking_model(self):
        task = make_task()
        task.exit_is_set.return_value = True
        with self.assertRaises(CardGameExit):
            CardSession(task).ocr(np.zeros((1080, 1920, 3), dtype=np.uint8))
        task.ocr.assert_not_called()

    def test_log_redacts_uids_and_save_is_best_effort(self):
        task = make_task()
        session = CardSession(task)
        session.log("UID: 123456789", "UID 987")
        task.log_info.assert_called_once_with("UID:**** UID:****")

        frame = np.zeros((1080, 1920, 3), dtype=np.uint8)
        session.save(frame, "bad tag/name")
        task.screenshot.assert_called_once_with(
            name="cardgame_bad_tag_name", frame=frame)
        task.screenshot.side_effect = OSError("disk full")
        session.save(frame, "state")  # must not raise

    def test_default_state_dir_is_ignored_configs_subfolder(self):
        session = CardSession(make_task())
        self.assertEqual(session.state_dir.as_posix(), "configs/cardgame")


class TestAutoCardGameTask(unittest.TestCase):
    def make_task(self):
        task = AutoCardGameTask(Mock(), None)
        task.config = dict(task.default_config)
        task.info_set = Mock()
        task.log_info = Mock()
        task.log_warning = Mock()
        return task

    def test_config_is_opt_in_and_validated(self):
        task = self.make_task()
        self.assertIs(task.default_config["Claim Rewards"], False)
        self.assertIsNone(task.validate_config("Claim Rewards", True))
        self.assertIsNone(task.validate_config("Claim Rewards", False))
        self.assertIsNotNone(task.validate_config("Claim Rewards", 1))
        self.assertIsNotNone(task.validate_config("Claim Rewards", "true"))
        self.assertIsNone(task.validate_config("unknown", "ignored"))
        for text in (task.name, task.description, task.default_config["Claim Rewards"],
                     *task.config_description.values()):
            self.assertNotIn(text, ("", " "))

    def test_runs_campaign_with_rewards_disabled_by_default(self):
        task = self.make_task()
        session = object()
        with patch("src.tasks.AutoCardGameTask.CardSession", return_value=session) as session_cls, \
                patch("src.tasks.AutoCardGameTask.ensure_ready") as nav_cls, \
                patch("src.tasks.AutoCardGameTask.CardGameRunner") as runner_cls:
            runner_cls.return_value.run.return_value = "all_cleared"
            self.assertTrue(task.run())
        session_cls.assert_called_once_with(task)
        nav_cls.assert_called_once_with("vine", session)
        runner_cls.assert_called_once_with(
            session, rewards=False, mode="campaign", use_seals=True, sell_informants=True,
            double_speed=True)
        runner_cls.return_value.run.assert_called_once_with()
        message = task.info_set.call_args.args[1]
        self.assertIn("finished", message)
        task.log_info.assert_called_once_with(message, notify=True)
        task.log_warning.assert_not_called()

    def test_passes_enabled_rewards_and_handles_normal_status(self):
        task = self.make_task()
        task.config["Claim Rewards"] = True
        with patch("src.tasks.AutoCardGameTask.CardSession"), \
                patch("src.tasks.AutoCardGameTask.ensure_ready"), \
                patch("src.tasks.AutoCardGameTask.CardGameRunner") as runner_cls:
            runner_cls.return_value.run.return_value = "single_done"
            self.assertTrue(task.run())
        self.assertIs(runner_cls.call_args.kwargs["rewards"], True)
        self.assertIn("single_done", task.info_set.call_args.args[1])

    def test_expected_stops_are_reported_as_failure(self):
        for exc in (CardGameExit("行程不足，补充提示已取消"),
                    SystemExit("模板缺失：AS")):
            with self.subTest(exc=type(exc).__name__):
                task = self.make_task()
                with patch("src.tasks.AutoCardGameTask.CardSession"), \
                        patch("src.tasks.AutoCardGameTask.ensure_ready"), \
                        patch("src.tasks.AutoCardGameTask.CardGameRunner") as runner_cls:
                    runner_cls.return_value.run.side_effect = exc
                    self.assertFalse(task.run())
                self.assertEqual(task.info_set.call_args.args[1], str(exc))
                task.log_warning.assert_called_once_with(str(exc), notify=True)
                task.log_info.assert_not_called()

    def test_unexpected_exception_is_logged_and_returned_as_failure(self):
        task = self.make_task()
        with patch("src.tasks.AutoCardGameTask.CardSession"), \
                patch("src.tasks.AutoCardGameTask.ensure_ready"), \
                patch("src.tasks.AutoCardGameTask.CardGameRunner") as runner_cls, \
                patch("src.tasks.AutoCardGameTask.logger") as logger:
            runner_cls.return_value.run.side_effect = RuntimeError("secret detail")
            self.assertFalse(task.run())
        logger.exception.assert_called_once()
        message = task.info_set.call_args.args[1]
        self.assertIn("RuntimeError", message)
        self.assertNotIn("secret detail", message)
        task.log_warning.assert_called_once_with(message, notify=True)

    def test_task_cancellation_propagates_without_error_notification(self):
        for error_type in (TaskDisabledException, FinishedException):
            with self.subTest(error=error_type.__name__):
                task = self.make_task()
                with patch("src.tasks.AutoCardGameTask.CardSession"), \
                        patch("src.tasks.AutoCardGameTask.ensure_ready"), \
                        patch("src.tasks.AutoCardGameTask.CardGameRunner") as runner_cls, \
                        patch("src.tasks.AutoCardGameTask.logger") as logger:
                    runner_cls.return_value.run.side_effect = error_type()
                    with self.assertRaises(error_type):
                        task.run()
                logger.exception.assert_not_called()
                task.log_warning.assert_not_called()
                task.info_set.assert_not_called()

    def test_navigation_failure_stops_before_runner(self):
        from src.activity_nav import NavigationError

        task = self.make_task()
        with patch("src.tasks.AutoCardGameTask.CardSession"), \
                patch("src.tasks.AutoCardGameTask.ensure_ready",
                      side_effect=NavigationError("活动导航模板不完整")) as nav_cls, \
                patch("src.tasks.AutoCardGameTask.CardGameRunner") as runner_cls:
            self.assertFalse(task.run())
        nav_cls.assert_called_once()
        runner_cls.assert_not_called()
        self.assertEqual(task.info_set.call_args.args[1], "活动导航模板不完整")
        task.log_warning.assert_called_once_with("活动导航模板不完整", notify=True)
        task.log_info.assert_not_called()

    def test_both_new_tasks_are_registered_as_one_time_tasks(self):
        from src.config import config

        entries = config["onetime_tasks"]
        self.assertIn(["src.tasks.AutoCardGameTask", "AutoCardGameTask"], entries)
        self.assertNotIn(["src.tasks.AutoCoffeeTask", "AutoCoffeeTask"], entries)
        self.assertIn(["src.tasks.AutoEstateTask", "AutoEstateTask"], entries)


if __name__ == "__main__":
    unittest.main()
