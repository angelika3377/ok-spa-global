import os
import unittest
from types import SimpleNamespace
from unittest.mock import patch

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

from PySide6.QtCore import QObject, Signal

from ok.core.events import communicate
import src.run_state_notify as run_state_notify
from src.run_state_notify import RunToggleNotifier, install_run_toggle_notifications


class FakeExecutor:
    def __init__(self, paused=True, connected=True):
        self.paused = paused
        self._connected = connected
        self.pause_calls = 0
        self.start_calls = 0

    def connected(self):
        return self._connected

    def pause(self):
        self.pause_calls += 1
        if not self.paused:
            self.paused = True
            communicate.executor_paused.emit(True)

    def start(self):
        self.start_calls += 1
        if self.paused:
            self.paused = False
            communicate.executor_paused.emit(False)


class FakeStartController:
    def __init__(self, executor=None, *, auto=True):
        self.executor = executor
        self.auto = auto
        self.start_calls = 0
        self.cancel_calls = 0

    def start(self):
        self.start_calls += 1
        # The framework announces progress from its worker thread; the start
        # result only arrives with a later starting_emulator(done=True) event.
        communicate.starting_emulator.emit(False, None, 30)
        if self.auto and self.executor is not None:
            self.executor.start()
            communicate.starting_emulator.emit(True, None, 0)

    def cancel_start(self):
        self.cancel_calls += 1


class FakeRunBar(QObject):
    toggle_requested = Signal()

    def __init__(self, executor, controller, action):
        super().__init__()
        self.executor = executor
        self.controller = controller
        self._state = SimpleNamespace(button=action)
        self.toggle_calls = 0
        self.toggle_requested.connect(self.toggle_executor)

    def _compute_state(self):
        return self._state

    def toggle_executor(self):
        self.toggle_calls += 1
        action = self._state.button
        if action == "disabled":
            return
        if action == "cancel":
            self.controller.cancel_start()
        elif action == "pause":
            self.executor.pause()
            self._state = SimpleNamespace(button="start")
        else:
            self.controller.start()
            self._state = SimpleNamespace(button="cancel")


class FakeNotificationManager:
    app_name = "ok-spa"

    def __init__(self):
        self.messages = []

    def notify_system(self, title, message, error=False, tray=True):
        self.messages.append((title, message))
        return True


class FakeWindow:
    def __init__(self, run_bar, manager):
        self.run_bar = run_bar
        self.notification_manager = manager


class TestRunStateNotify(unittest.TestCase):
    def make_notifier(self, executor, controller, action):
        bar = FakeRunBar(executor, controller, action)
        messages = []
        notifier = RunToggleNotifier(
            bar,
            lambda title, message: messages.append((title, message)) or True,
            executor=lambda: executor,
            translate=lambda zh, en: zh,
            title="ok-spa",
        )
        self.assertTrue(notifier.install())
        self.addCleanup(notifier.dispose)
        return bar, notifier, messages

    def test_hotkey_pause_reports_off(self):
        executor = FakeExecutor(paused=False)
        bar, _, messages = self.make_notifier(executor, FakeStartController(), "pause")

        bar.toggle_requested.emit()

        self.assertEqual(bar.toggle_calls, 1)
        self.assertTrue(executor.paused)
        self.assertEqual(messages, [("ok-spa", "已关闭")])

    def test_hotkey_resume_reports_on(self):
        executor = FakeExecutor(paused=True)
        controller = FakeStartController(executor)
        bar, _, messages = self.make_notifier(executor, controller, "start")

        bar.toggle_requested.emit()

        # The hotkey still goes through the framework start controller.
        self.assertEqual(controller.start_calls, 1)
        self.assertFalse(executor.paused)
        self.assertEqual(messages, [("ok-spa", "已开启")])

    def test_button_click_is_not_announced(self):
        executor = FakeExecutor(paused=False)
        bar, _, messages = self.make_notifier(executor, FakeStartController(), "pause")

        # Simulates executor_button.clicked -> toggle_executor (no hotkey signal).
        bar.toggle_executor()

        self.assertTrue(executor.paused)
        self.assertEqual(messages, [])

    def test_install_keeps_button_and_hotkey_working(self):
        executor = FakeExecutor(paused=False)
        bar, _, messages = self.make_notifier(executor, FakeStartController(executor), "pause")

        bar.toggle_executor()
        self.assertTrue(executor.paused)
        bar.toggle_requested.emit()
        self.assertFalse(executor.paused)
        self.assertEqual(bar.toggle_calls, 2)
        self.assertEqual(messages, [("ok-spa", "已开启")])

    def test_disabled_state_does_nothing(self):
        executor = FakeExecutor(paused=True)
        bar, _, messages = self.make_notifier(executor, FakeStartController(), "disabled")

        bar.toggle_requested.emit()

        self.assertEqual(bar.toggle_calls, 0)
        self.assertEqual(messages, [])

    def test_click_start_without_emitted_pause_event_still_reports_on(self):
        class SilentExecutor(FakeExecutor):
            def start(self):
                self.start_calls += 1
                self.paused = False

        executor = SilentExecutor(paused=True)
        bar, _, messages = self.make_notifier(executor, FakeStartController(executor), "start")

        bar.toggle_requested.emit()

        self.assertEqual(messages, [("ok-spa", "已开启")])

    def test_start_in_progress_waits_for_result(self):
        executor = FakeExecutor(paused=True)
        controller = FakeStartController(executor, auto=False)
        bar, _, messages = self.make_notifier(executor, controller, "start")

        bar.toggle_requested.emit()
        self.assertEqual(controller.start_calls, 1)
        self.assertEqual(messages, [])

        # The game comes up and the framework starts the executor.
        executor.start()
        communicate.starting_emulator.emit(True, None, 0)
        self.assertEqual(messages, [("ok-spa", "已开启")])

        # A late duplicate completion event does not announce again.
        communicate.starting_emulator.emit(True, None, 0)
        self.assertEqual(messages, [("ok-spa", "已开启")])

    def test_cancel_during_start_reports_off(self):
        executor = FakeExecutor(paused=True)
        controller = FakeStartController(executor, auto=False)
        bar, _, messages = self.make_notifier(executor, controller, "start")

        bar.toggle_requested.emit()
        self.assertEqual(messages, [])

        # While launching, the same hotkey cancels the start.
        bar._state = SimpleNamespace(button="cancel")
        bar.toggle_requested.emit()
        self.assertEqual(controller.cancel_calls, 1)
        self.assertEqual(messages, [])

        communicate.starting_emulator.emit(True, None, 0)
        self.assertEqual(messages, [("ok-spa", "已关闭")])

    def test_start_failure_with_error_is_not_announced(self):
        executor = FakeExecutor(paused=True)
        controller = FakeStartController(executor, auto=False)
        bar, _, messages = self.make_notifier(executor, controller, "start")

        bar.toggle_requested.emit()
        communicate.starting_emulator.emit(True, "Start game failed", 0)

        self.assertEqual(messages, [])
        # The failed attempt is over; a later unrelated completion is ignored.
        communicate.starting_emulator.emit(True, None, 0)
        self.assertEqual(messages, [])

    def test_unrelated_events_are_ignored(self):
        executor = FakeExecutor(paused=True)
        _, _, messages = self.make_notifier(executor, FakeStartController(), "start")

        communicate.executor_paused.emit(False)
        communicate.starting_emulator.emit(False, None, 10)
        communicate.starting_emulator.emit(True, None, 0)

        self.assertEqual(messages, [])

    def test_dispose_stops_announcing(self):
        executor = FakeExecutor(paused=False)
        bar, notifier, messages = self.make_notifier(executor, FakeStartController(), "pause")

        notifier.dispose()
        bar.toggle_requested.emit()
        communicate.executor_paused.emit(False)

        self.assertEqual(messages, [])

    def test_installer_is_idempotent_and_uses_manager(self):
        executor = FakeExecutor(paused=False)
        controller = FakeStartController()
        bar = FakeRunBar(executor, controller, "pause")
        manager = FakeNotificationManager()
        window = FakeWindow(bar, manager)

        with patch.object(run_state_notify, "_current_executor", lambda: executor):
            first = install_run_toggle_notifications(window)
        second = install_run_toggle_notifications(window)
        self.assertIsNotNone(first)
        self.assertIs(first, second)
        self.addCleanup(first.dispose)

        bar.toggle_requested.emit()

        # The installer uses the UI language, which other tests may have switched.
        self.assertEqual(len(manager.messages), 1)
        self.assertEqual(manager.messages[0][0], "ok-spa")
        self.assertIn(manager.messages[0][1], ("已关闭", "Off"))

    def test_installer_without_ui_parts_is_noop(self):
        self.assertIsNone(install_run_toggle_notifications(SimpleNamespace()))
        bar = FakeRunBar(FakeExecutor(), FakeStartController(), "pause")
        self.assertIsNone(install_run_toggle_notifications(FakeWindow(bar, None)))


if __name__ == "__main__":
    unittest.main()
