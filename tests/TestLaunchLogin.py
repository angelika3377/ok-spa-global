import unittest
from types import SimpleNamespace
from unittest.mock import Mock, patch

from src.launch_login import (
    LOGIN_CANCELLED,
    LOGIN_CLICKED,
    LOGIN_NOT_SEEN,
    LOGIN_TEMPLATE,
    handle_launch_login,
)


class FakeClock:
    def __init__(self):
        self.now = 0.0

    def monotonic(self):
        return self.now

    def sleep(self, seconds):
        self.now += max(0.0, seconds)


class FakeExecutor:
    def __init__(self, frames, boxes=None, foreground=True, trigger_tasks=None):
        self.frames = list(frames)
        self.boxes = boxes
        self.foreground = foreground
        self.trigger_tasks = trigger_tasks or []
        self.click = Mock()
        self.find_feature = Mock(side_effect=self._find)
        self.method = SimpleNamespace(
            width=1920, height=1080, get_frame=self._get_frame
        )
        self.feature_set = SimpleNamespace(find_feature=self.find_feature)
        self.interaction = SimpleNamespace(click=self.click)
        self.device_manager = SimpleNamespace(
            hwnd_window=SimpleNamespace(is_foreground=lambda: self.foreground)
        )
        self.get_frame_calls = 0

    def _get_frame(self, busy_wait=0):
        self.get_frame_calls += 1
        if not self.frames:
            return None
        frame = self.frames.pop(0) if len(self.frames) > 1 else self.frames[0]
        return frame

    def _find(self, frame, name, threshold=0.8, limit=1):
        if frame == "login":
            return [SimpleNamespace(confidence=0.97)]
        return []


def login_config_task(threshold=0.8, cooldown=1.0):
    LoginTask = type("AutoLoginTask", (), {})
    task = LoginTask()
    task.config = {"Match Threshold": threshold, "Click Cooldown (s)": cooldown}
    return task


class TestLaunchLogin(unittest.TestCase):
    def test_clicks_login_screen_then_returns_when_it_disappears(self):
        clock = FakeClock()
        executor = FakeExecutor(["login", "login", "home"])
        result = handle_launch_login(
            executor, sleep=clock.sleep, monotonic=clock.monotonic
        )
        self.assertEqual(result, LOGIN_CLICKED)
        executor.click.assert_called_once_with(960, 761, move=True, down_time=0.02)
        executor.find_feature.assert_any_call(
            "login", LOGIN_TEMPLATE, threshold=0.8, limit=1
        )

    def test_returns_not_seen_when_login_screen_never_appears(self):
        clock = FakeClock()
        executor = FakeExecutor(["home"])
        result = handle_launch_login(
            executor,
            appear_timeout=2.0,
            sleep=clock.sleep,
            monotonic=clock.monotonic,
        )
        self.assertEqual(result, LOGIN_NOT_SEEN)
        executor.click.assert_not_called()
        self.assertGreaterEqual(clock.now, 2.0)
        self.assertLess(clock.now, 3.0)

    def test_connected_game_without_login_screen_returns_immediately(self):
        clock = FakeClock()
        executor = FakeExecutor(["home"])
        result = handle_launch_login(
            executor, wait_for_appear=False, sleep=clock.sleep, monotonic=clock.monotonic
        )
        self.assertEqual(result, LOGIN_NOT_SEEN)
        executor.click.assert_not_called()
        self.assertEqual(clock.now, 0.0)

    def test_connected_game_on_login_screen_is_clicked(self):
        clock = FakeClock()
        executor = FakeExecutor(["login", "home"])
        result = handle_launch_login(
            executor, wait_for_appear=False, sleep=clock.sleep, monotonic=clock.monotonic
        )
        self.assertEqual(result, LOGIN_CLICKED)
        executor.click.assert_called_once()

    def test_cancelled_start_stops_without_capturing(self):
        clock = FakeClock()
        executor = FakeExecutor(["login"])
        controller = SimpleNamespace(_cancelled=Mock(return_value=True))
        result = handle_launch_login(
            executor,
            controller=controller,
            sleep=clock.sleep,
            monotonic=clock.monotonic,
        )
        self.assertEqual(result, LOGIN_CANCELLED)
        self.assertEqual(executor.get_frame_calls, 0)
        executor.click.assert_not_called()

    def test_window_must_be_foreground_before_clicking(self):
        clock = FakeClock()
        executor = FakeExecutor(["login", "login", "login"], foreground=False)
        result = handle_launch_login(
            executor,
            appear_timeout=1.0,
            sleep=clock.sleep,
            monotonic=clock.monotonic,
        )
        self.assertEqual(result, LOGIN_NOT_SEEN)
        executor.click.assert_not_called()

    def test_background_interaction_can_click_without_foreground(self):
        clock = FakeClock()
        executor = FakeExecutor(["login", "home"], foreground=False)
        with patch("src.input_guard.is_background_interaction", return_value=True):
            result = handle_launch_login(
                executor, sleep=clock.sleep, monotonic=clock.monotonic
            )
        self.assertEqual(result, LOGIN_CLICKED)
        executor.click.assert_called_once()

    def test_allow_focus_brings_window_forward_for_task_start(self):
        clock = FakeClock()
        executor = FakeExecutor(["login", "login", "home"], foreground=False)

        def focus(executor_arg):
            self.assertIs(executor_arg, executor)
            executor.foreground = True

        with patch("src.game_focus.focus_game_window", side_effect=focus) as focus_mock:
            result = handle_launch_login(
                executor,
                allow_focus=True,
                sleep=clock.sleep,
                monotonic=clock.monotonic,
            )
        self.assertEqual(result, LOGIN_CLICKED)
        focus_mock.assert_called_once_with(executor)
        executor.click.assert_called_once()

    def test_disabled_auto_login_config_is_still_reused(self):
        clock = FakeClock()
        executor = FakeExecutor(
            ["login", "login", "login", "login", "home"],
            trigger_tasks=[login_config_task(threshold=0.93, cooldown=2.0)],
        )
        result = handle_launch_login(
            executor, sleep=clock.sleep, monotonic=clock.monotonic
        )
        self.assertEqual(result, LOGIN_CLICKED)
        self.assertEqual(executor.click.call_count, 1)
        executor.find_feature.assert_any_call(
            "login", LOGIN_TEMPLATE, threshold=0.93, limit=1
        )

    def test_cooldown_allows_a_second_click_while_screen_stays(self):
        clock = FakeClock()
        executor = FakeExecutor(
            ["login"] * 8 + ["home"],
            trigger_tasks=[login_config_task(cooldown=2.0)],
        )
        result = handle_launch_login(
            executor, sleep=clock.sleep, monotonic=clock.monotonic
        )
        self.assertEqual(result, LOGIN_CLICKED)
        self.assertEqual(executor.click.call_count, 2)

    def test_retries_do_not_extend_the_wait_for_a_stuck_login_screen(self):
        clock = FakeClock()

        def sleep(seconds):
            clock.sleep(seconds)
            self.assertLess(clock.now, 30.0, "the login wait never ends")

        result = handle_launch_login(
            FakeExecutor(["login"], trigger_tasks=[login_config_task(cooldown=1.0)]),
            leave_timeout=20.0, sleep=sleep, monotonic=clock.monotonic,
        )
        self.assertEqual(result, LOGIN_CLICKED)
        self.assertGreaterEqual(clock.now, 20.0)

    def test_missing_template_is_not_fatal(self):
        clock = FakeClock()
        executor = FakeExecutor(["home"])
        executor.find_feature = Mock(side_effect=ValueError("missing template"))
        executor.feature_set = SimpleNamespace(find_feature=executor.find_feature)
        result = handle_launch_login(
            executor,
            appear_timeout=1.0,
            sleep=clock.sleep,
            monotonic=clock.monotonic,
        )
        self.assertEqual(result, LOGIN_NOT_SEEN)

    def test_missing_executor_or_method_is_not_fatal(self):
        result = handle_launch_login(None, sleep=lambda s: None, monotonic=lambda: 0.0)
        self.assertEqual(result, LOGIN_NOT_SEEN)
        result = handle_launch_login(
            SimpleNamespace(), sleep=lambda s: None, monotonic=lambda: 0.0
        )
        self.assertEqual(result, LOGIN_NOT_SEEN)


class TestQuickLaunchLoginIntegration(unittest.TestCase):
    def _controller(self):
        return SimpleNamespace(
            start_device=Mock(return_value="original"),
            _wait_until_started_window_stable=Mock(return_value=True),
            _wait_until_device_ready=Mock(return_value=True),
            resize_to_requested_size=Mock(),
        )

    def _manager(self, device):
        return SimpleNamespace(
            get_preferred_device=lambda: device,
            uses_child_session=lambda: False,
        )

    @patch("src.launch_login.handle_launch_login", return_value=LOGIN_CLICKED)
    @patch("src.quick_launch.communicate")
    @patch("src.quick_launch.launch_via_official_launcher")
    @patch("src.quick_launch.is_game_running", return_value=False)
    def test_fresh_launch_runs_login_helper_before_emitting_done(
            self, running, launch, communicate, helper):
        from src import quick_launch as ql

        controller = self._controller()
        device = {"device": "windows", "connected": False}
        ql.install_game_launch(controller)
        executor = SimpleNamespace()
        with patch.object(__import__("ok").og, "device_manager", self._manager(device)), \
                patch.object(__import__("ok").og, "executor", executor, create=True):
            self.assertTrue(controller.start_device(initial_refresh_done=True))
        helper.assert_called_once()
        args, kwargs = helper.call_args
        self.assertIs(args[0], executor)
        self.assertTrue(kwargs["wait_for_appear"])
        communicate.starting_emulator.emit.assert_called_with(True, None, 0)

    @patch("src.launch_login.handle_launch_login", return_value=LOGIN_CANCELLED)
    @patch("src.quick_launch.communicate")
    @patch("src.quick_launch.launch_via_official_launcher")
    @patch("src.quick_launch.is_game_running", return_value=False)
    def test_cancel_during_login_wait_aborts_the_start(
            self, running, launch, communicate, helper):
        from src import quick_launch as ql

        controller = self._controller()
        device = {"device": "windows", "connected": False}
        ql.install_game_launch(controller)
        with patch.object(__import__("ok").og, "device_manager", self._manager(device)):
            self.assertFalse(controller.start_device(initial_refresh_done=True))
        communicate.starting_emulator.emit.assert_not_called()

    @patch("src.launch_login.handle_launch_login", return_value=LOGIN_NOT_SEEN)
    @patch("src.quick_launch.restore_game_window", return_value=12345)
    @patch("src.quick_launch.is_game_running", return_value=True)
    def test_connected_task_start_checks_login_screen(self, running, restore, helper):
        from src import quick_launch as ql

        controller = self._controller()
        controller.starting = True
        controller._active_task = object()
        device = {"device": "windows", "connected": True}
        ql.install_game_launch(controller)
        with patch.object(__import__("ok").og, "device_manager", self._manager(device)):
            self.assertEqual(controller.start_device(initial_refresh_done=True), "original")
        restore.assert_called_once_with()
        helper.assert_called_once()
        self.assertFalse(helper.call_args.kwargs["wait_for_appear"])

    @patch("src.launch_login.handle_launch_login", return_value=LOGIN_CLICKED)
    @patch("src.quick_launch.restore_game_window", return_value=12345)
    @patch("src.quick_launch.is_game_running", return_value=True)
    def test_connected_taskless_start_does_not_touch_login_screen(
            self, running, restore, helper):
        from src import quick_launch as ql

        controller = self._controller()
        controller.starting = True
        controller._active_task = None
        device = {"device": "windows", "connected": True}
        ql.install_game_launch(controller)
        with patch.object(__import__("ok").og, "device_manager", self._manager(device)):
            self.assertEqual(controller.start_device(initial_refresh_done=True), "original")
        restore.assert_not_called()
        helper.assert_not_called()


if __name__ == "__main__":
    unittest.main()
